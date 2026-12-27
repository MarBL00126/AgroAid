"""Acceso a datos de lotes y de su caché de NDVI (tablas lotes y ndvi_diario)."""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from core.database import (
    db_exec,
    db_execute_returning_one,
    db_fetch_all,
    db_fetch_one,
)

_LOTE_COLUMNS = """
    id, tenant_id, user_id, nombre, cultivo, etapa, geojson,
    area_ha, centroide_lat, centroide_lon, created_at, ndvi_actualizado_at
"""


def create_lote(
    tenant_id: int,
    user_id: int,
    nombre: str,
    cultivo: str | None,
    etapa: str | None,
    geojson: dict[str, Any],
    area_ha: float,
    centroide_lat: float,
    centroide_lon: float,
) -> dict | None:
    return db_execute_returning_one(
        f"""
        INSERT INTO lotes (
            tenant_id, user_id, nombre, cultivo, etapa, geojson,
            area_ha, centroide_lat, centroide_lon
        )
        VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
        RETURNING {_LOTE_COLUMNS}
        """,
        (
            tenant_id,
            user_id,
            nombre,
            cultivo,
            etapa,
            json.dumps(geojson),
            area_ha,
            centroide_lat,
            centroide_lon,
        ),
    )


def list_lotes(tenant_id: int, user_id: int) -> list[dict]:
    return db_fetch_all(
        f"""
        SELECT {_LOTE_COLUMNS}
        FROM lotes
        WHERE tenant_id = %s AND user_id = %s
        ORDER BY id DESC
        """,
        (tenant_id, user_id),
    )


def count_lotes(tenant_id: int, user_id: int) -> int:
    row = db_fetch_one(
        "SELECT COUNT(*) AS n FROM lotes WHERE tenant_id = %s AND user_id = %s",
        (tenant_id, user_id),
    )
    return int(row["n"]) if row else 0


def get_lote(lote_id: int, tenant_id: int, user_id: int) -> dict | None:
    return db_fetch_one(
        f"""
        SELECT {_LOTE_COLUMNS}
        FROM lotes
        WHERE id = %s AND tenant_id = %s AND user_id = %s
        """,
        (lote_id, tenant_id, user_id),
    )


def delete_lote(lote_id: int, tenant_id: int, user_id: int) -> bool:
    row = db_execute_returning_one(
        """
        DELETE FROM lotes
        WHERE id = %s AND tenant_id = %s AND user_id = %s
        RETURNING id
        """,
        (lote_id, tenant_id, user_id),
    )
    return row is not None


def get_serie(lote_id: int, start_date: date | None = None) -> list[dict]:
    if start_date is None:
        return db_fetch_all(
            """
            SELECT fecha, item_ids, ndvi_medio, p10, p90, pct_valido
            FROM ndvi_diario
            WHERE lote_id = %s
            ORDER BY fecha ASC
            """,
            (lote_id,),
        )
    return db_fetch_all(
        """
        SELECT fecha, item_ids, ndvi_medio, p10, p90, pct_valido
        FROM ndvi_diario
        WHERE lote_id = %s AND fecha >= %s
        ORDER BY fecha ASC
        """,
        (lote_id, start_date),
    )


def upsert_observaciones(
    lote_id: int,
    serie: Iterable[Mapping[str, Any]],
) -> int:
    """Guarda observaciones con el formato que devuelve core.ndvi.ndvi_serie."""
    sql = """
        INSERT INTO ndvi_diario (
            lote_id, fecha, item_ids, ndvi_medio, p10, p90, pct_valido
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (lote_id, fecha)
        DO UPDATE SET
            item_ids = EXCLUDED.item_ids,
            ndvi_medio = EXCLUDED.ndvi_medio,
            p10 = EXCLUDED.p10,
            p90 = EXCLUDED.p90,
            pct_valido = EXCLUDED.pct_valido
    """
    count = 0
    for obs in serie:
        item_ids = obs.get("item_ids") or []
        if isinstance(item_ids, str):
            item_ids = [item_ids]
        db_exec(
            sql,
            (
                lote_id,
                obs["date"],
                list(item_ids),
                obs["ndvi_mean"],
                obs.get("p10"),
                obs.get("p90"),
                obs["valid_pct"],
            ),
        )
        count += 1
    return count


def mark_updated(lote_id: int) -> None:
    db_exec(
        "UPDATE lotes SET ndvi_actualizado_at = NOW() WHERE id = %s",
        (lote_id,),
    )


def last_update(lote_id: int):
    """Timestamp de la última actualización de NDVI, o None si nunca se actualizó."""
    row = db_fetch_one(
        "SELECT ndvi_actualizado_at FROM lotes WHERE id = %s",
        (lote_id,),
    )
    return row["ndvi_actualizado_at"] if row else None
