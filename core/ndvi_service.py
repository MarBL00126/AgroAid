
"""Servicio de caché y actualización de NDVI por lote."""

import asyncio
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone

from core import ndvi, lotes_repo

logger = logging.getLogger("agrosafety.ndvi_service")

CACHE_REFRESH_HOURS = 12
STALE_DATA_DAYS = 5
INITIAL_LOOKBACK_DAYS = 90
SERIE_DAYS = 90
FAILURE_COOLDOWN_S = 300

# Válido para un único worker de la aplicación.
_lotes_en_proceso: set[int] = set()
_lock = asyncio.Lock()
_tareas: set[asyncio.Task] = set()
_ultimo_fallo: dict[int, float] = {}


def _as_date(value):
    """Convierte fechas de PostgreSQL o ISO al tipo esperado por ndvi.py."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value[:10])
    raise ValueError(f"Fecha NDVI inválida: {value!r}")


def _as_datetime(value):
    """Normaliza timestamps para compararlos en UTC."""
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, date) and not isinstance(value, datetime):
        value = datetime.combine(value, datetime.min.time())
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _row_to_observation(row):
    """Convierte una fila de PostgreSQL al formato de ndvi.py."""
    fecha = _as_date(row.get("fecha", row.get("date")))
    valid_pct = row.get("pct_valido", row.get("valid_pct"))

    return {
        "date": fecha,
        "ndvi_mean": float(row.get("ndvi_medio", row.get("ndvi_mean"))),
        "p10": (
            float(row["p10"]) if row.get("p10") is not None else None
        ),
        "p90": (
            float(row["p90"]) if row.get("p90") is not None else None
        ),
        "valid_pct": float(valid_pct),
        "item_ids": row.get("item_ids") or [],
    }


def _get_cached_series(lote_id, desde=None):
    """Lee la caché y normaliza las filas."""
    rows = lotes_repo.get_serie(lote_id, desde) or []
    serie = [_row_to_observation(row) for row in rows]
    serie.sort(key=lambda item: item["date"])
    return serie


async def refresh_lote(lote):
    """Actualiza la caché de un lote sin bloquear el event loop.

    Devuelve True si ejecutó la actualización y False si ya había
    otra actualización en curso para ese lote.
    """
    lote_id = int(lote["id"])

    async with _lock:
        if lote_id in _lotes_en_proceso:
            return False
        _lotes_en_proceso.add(lote_id)

    try:
        serie_cacheada = await asyncio.to_thread(
            _get_cached_series, lote_id
        )

        hoy = datetime.now(timezone.utc).date()

        if serie_cacheada:
            desde = serie_cacheada[-1]["date"] - timedelta(days=1)
        else:
            desde = hoy - timedelta(days=INITIAL_LOOKBACK_DAYS)

        geojson = lote["geojson"]
        if isinstance(geojson, str):
            geojson = json.loads(geojson)

        # ndvi_serie es bloqueante: ejecutar en un thread.
        serie_nueva = await asyncio.to_thread(
            ndvi.ndvi_serie,
            geojson,
            desde,
            hoy,
        )

        if serie_nueva:
            await asyncio.to_thread(
                lotes_repo.upsert_observaciones,
                lote_id,
                serie_nueva,
            )

        # Registrar también las consultas sin observaciones limpias:
        # evita repetir el mismo cálculo en cada request.
        await asyncio.to_thread(
            lotes_repo.mark_updated, lote_id
        )
        _ultimo_fallo.pop(lote_id, None)

        logger.info(
            "NDVI actualizado: lote=%s, observaciones_nuevas=%s",
            lote_id,
            len(serie_nueva),
        )
        return True

    except Exception:
        _ultimo_fallo[lote_id] = time.monotonic()
        logger.exception("Error actualizando NDVI del lote %s", lote_id)
        raise

    finally:
        async with _lock:
            _lotes_en_proceso.discard(lote_id)


def _en_enfriamiento(lote_id):
    fallo = _ultimo_fallo.get(lote_id)
    return fallo is not None and time.monotonic() - fallo < FAILURE_COOLDOWN_S


def schedule_refresh(lote):
    """Programa una actualización en segundo plano."""
    task = asyncio.create_task(refresh_lote(lote))
    _tareas.add(task)
    task.add_done_callback(_tareas.discard)

    # Recuperar la excepción para evitar warnings de tareas no atendidas.
    def _log_task_error(done_task):
        if done_task.cancelled():
            return
        exc = done_task.exception()
        if exc is not None:
            logger.error(
                "Falló la actualización NDVI en segundo plano: %s",
                exc,
            )

    task.add_done_callback(_log_task_error)


async def get_ndvi_response(lote):
    """Devuelve el resumen, la serie y el estado de actualización."""
    lote_id = int(lote["id"])

    # Las funciones del repositorio son síncronas.
    serie = await asyncio.to_thread(
        _get_cached_series, lote_id
    )
    ultima_actualizacion = await asyncio.to_thread(
        lotes_repo.last_update, lote_id
    )

    ahora = datetime.now(timezone.utc)
    actualizado_at = _as_datetime(ultima_actualizacion)

    ultima_fecha = serie[-1]["date"] if serie else None
    edad_dato = (
        (ahora.date() - ultima_fecha).days
        if ultima_fecha is not None
        else None
    )

    edad_actualizacion = (
        ahora - actualizado_at
        if actualizado_at is not None
        else None
    )

    # Si una búsqueda terminó sin observaciones, no volver a consultar
    # Planetary Computer hasta que venza el período de actualización.
    sin_cache = not serie
    nunca_actualizado = actualizado_at is None
    actualizacion_vencida = (
        edad_actualizacion is not None
        and edad_actualizacion >= timedelta(hours=CACHE_REFRESH_HOURS)
    )
    dato_antiguo = edad_dato is None or edad_dato > STALE_DATA_DAYS

    necesita_refresh = (
        nunca_actualizado
        or (
            actualizacion_vencida
            and (sin_cache or dato_antiguo)
        )
    ) and not _en_enfriamiento(lote_id)

    if necesita_refresh:
        schedule_refresh(lote)

    async with _lock:
        actualizando = lote_id in _lotes_en_proceso

    # La tarea recién creada puede no haber empezado todavía.
    if necesita_refresh:
        actualizando = True

    resumen = ndvi.summarize(serie, lote.get("etapa"))

    if resumen is None:
        if actualizando:
            estado = "actualizando"
        elif _en_enfriamiento(lote_id):
            estado = "error_fuente"
        else:
            estado = "sin_imagen_limpia"
        return {
            "valor": None,
            "ndvi_actual": None,
            "fecha": None,
            "dias_desde_imagen": None,
            "tendencia_15d": None,
            "tendencia": None,
            "pct_nubes": None,
            "nubosidad": None,
            "serie": [],
            "interpretacion": None,
            "desactualizado": True,
            "estado": estado,
        }

    ultima = serie[-1]
    tendencia = ndvi.trend(serie)
    pct_nubes = 1.0 - ultima["valid_pct"]

    limite = hoy_utc() - timedelta(days=SERIE_DAYS)
    serie_salida = [
        {
            "fecha": obs["date"].isoformat(),
            "valor": obs["ndvi_mean"],
            "ndvi": obs["ndvi_mean"],
            "p10": obs["p10"],
            "p90": obs["p90"],
            "valid_pct": obs["valid_pct"],
            "pct_nubes": 1.0 - obs["valid_pct"],
        }
        for obs in serie
        if obs["date"] >= limite
    ]

    return {
        "valor": resumen["value"],
        "ndvi_actual": resumen["value"],
        "fecha": resumen["date"].isoformat(),
        "dias_desde_imagen": resumen["days_since"],
        "tendencia_15d": tendencia,
        "tendencia": _tendencia_texto(tendencia),
        "pct_nubes": pct_nubes,
        "nubosidad": round(pct_nubes * 100),
        "serie": serie_salida,
        "interpretacion": resumen["interpretation"],
        "desactualizado": resumen["stale"],
        "estado": "actualizando" if actualizando else "ok",
    }


def hoy_utc():
    return datetime.now(timezone.utc).date()


def _tendencia_texto(tendencia):
    if not tendencia:
        return None
    return f"{tendencia['delta']:+.2f} vs {ndvi.TREND_DAYS} días"


# ── Contexto para el prompt de la consulta ───────────────────────────────────

def _clean_text(value, max_len=60):
    """Los textos del lote los escribe el usuario: se limpian antes de ir al prompt."""
    text = re.sub(r"[\x00-\x1f\x7f\[\]{}<>`]", " ", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()[:max_len]


def format_lote_context(lote, ndvi_data):
    """Arma el bloque [ESTADO DEL LOTE] en texto compacto.

    Devuelve (texto, ndvi_ctx); ndvi_ctx alimenta la regla de confianza.
    """
    nombre = _clean_text(lote.get("nombre")) or "Sin nombre"
    area = lote.get("area_ha")
    cultivo = _clean_text(lote.get("cultivo")) or "no informado"
    etapa = _clean_text(lote.get("etapa")) or "no informada"
    cabecera = f"Lote: {nombre}"
    if area:
        cabecera += f" ({float(area):.0f} ha)"
    cabecera += f" | Cultivo: {cultivo} | Etapa: {etapa}"

    valor = ndvi_data.get("valor")
    if valor is None:
        detalle = (
            "NDVI actual: sin imagen satelital limpia reciente. "
            "No se dispone de dato satelital del lote."
        )
        ctx = {"disponible": False, "stale": True, "valid_pct": 0.0, "dias": None}
        return f"[ESTADO DEL LOTE]\n{cabecera}\n{detalle}", ctx

    fecha = date.fromisoformat(ndvi_data["fecha"]).strftime("%d/%m")
    partes = f"NDVI actual: {valor:.2f} ({fecha})"
    tendencia = ndvi_data.get("tendencia_15d")
    if tendencia:
        sentido = {"sube": "en aumento", "baja": "en descenso", "estable": "estable"}[
            tendencia["direction"]
        ]
        partes += f", {ndvi_data['tendencia']}"
        interpretacion = f"{ndvi_data['interpretacion'].lower()}, {sentido}"
    else:
        interpretacion = ndvi_data["interpretacion"].lower()
    partes += f" → {interpretacion}"

    dias = ndvi_data["dias_desde_imagen"]
    calidad = f"Calidad del dato: {ndvi_data['nubosidad']}% nubes, imagen de hace {dias} días"
    if ndvi_data["desactualizado"]:
        calidad += " (puede estar desactualizado)"
    advertencia = (
        "Nota: el NDVI mide vigor de la vegetación y no identifica la causa; "
        "un valor bajo no implica plaga ni enfermedad."
    )
    ctx = {
        "disponible": True,
        "stale": bool(ndvi_data["desactualizado"]),
        "valid_pct": 1.0 - ndvi_data["pct_nubes"],
        "dias": dias,
    }
    texto = f"[ESTADO DEL LOTE]\n{cabecera}\n{partes}\n{calidad}\n{advertencia}"
    return texto, ctx
