"""NDVI de un lote a partir de Sentinel-2 L2A (Microsoft Planetary Computer, vía STAC).

Módulo puro: no toca la base de datos. La caché y los endpoints viven en otro módulo.
Las funciones son bloqueantes; llamarlas con asyncio.to_thread.
"""

import logging
import os
import unicodedata
from datetime import date, datetime, timedelta, timezone
from importlib.util import find_spec


def _use_bundled_geo_data():
    """Si PROJ_LIB/GDAL_DATA apuntan a una instalación de PostgreSQL/PostGIS (otra versión
    de PROJ), rasterio falla con 'EPSG code is unknown'. Se apuntan a los datos del wheel."""
    spec = find_spec("rasterio")
    if not spec or not spec.submodule_search_locations:
        return
    base = spec.submodule_search_locations[0]
    for var, sub in (("PROJ_LIB", "proj_data"), ("PROJ_DATA", "proj_data"), ("GDAL_DATA", "gdal_data")):
        bundled = os.path.join(base, sub)
        if "postgresql" in os.environ.get(var, "").lower() and os.path.isdir(bundled):
            os.environ[var] = bundled


_use_bundled_geo_data()

import numpy as np  # noqa: E402
import odc.geo.xr  # noqa: E402,F401  (registra el accessor .odc en xarray)
import odc.stac  # noqa: E402
import planetary_computer  # noqa: E402
import pyproj  # noqa: E402
from odc.geo.geom import Geometry  # noqa: E402
from pystac_client import Client  # noqa: E402
from rasterio.features import rasterize  # noqa: E402
from shapely import get_num_coordinates  # noqa: E402
from shapely.geometry import mapping, shape  # noqa: E402
from shapely.ops import transform  # noqa: E402

logger = logging.getLogger("agrosafety.ndvi")

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-2-l2a"
M_RESOLUTION = 10
VALID_SCL = [4, 5]  # vegetación, suelo desnudo
MAX_CLOUD_SCENE = 70
MIN_VALID_PCT = 0.5
NEGATIVE_BUFFER_M = 10
REFLECTANCE_OFFSET = -1000
SCALE = 10000
# Los productos procesados desde esta fecha (baseline 04.00) traen offset -1000 en los DN
OFFSET_START = date(2022, 1, 25)
STALE_DAYS = 10
TREND_DAYS = 15
TREND_TOLERANCE_DAYS = 5
TREND_THRESHOLD = 0.05
SEARCH_RETRIES = 2


def open_catalog():
    return Client.open(STAC_URL, modifier=planetary_computer.sign_inplace)


# ── Geometría ────────────────────────────────────────────────────────────────

def _to_geometry(geojson):
    """Acepta Geometry, Feature o FeatureCollection de un único polígono."""
    if geojson.get("type") == "FeatureCollection":
        features = geojson.get("features") or []
        if len(features) != 1:
            raise ValueError("El GeoJSON debe contener un único polígono")
        geojson = features[0]
    if geojson.get("type") == "Feature":
        geojson = geojson.get("geometry")
    if not geojson or geojson.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError("La geometría debe ser Polygon o MultiPolygon")
    return shape(geojson)


def _utm_crs(geom):
    centroid = geom.centroid
    zone = int((centroid.x + 180) // 6) + 1
    return pyproj.CRS.from_epsg((32600 if centroid.y >= 0 else 32700) + zone)


def _project(geom, src, dst):
    transformer = pyproj.Transformer.from_crs(src, dst, always_xy=True)
    return transform(transformer.transform, geom)


def buffer_in_meters(geom, meters):
    """Aplica un buffer en metros a una geometría en EPSG:4326."""
    wgs84 = pyproj.CRS.from_epsg(4326)
    utm = _utm_crs(geom)
    return _project(_project(geom, wgs84, utm).buffer(meters), utm, wgs84)


def prepare_geometry(geojson):
    geom = _to_geometry(geojson)
    if not geom.is_valid:
        geom = geom.buffer(0)
        if not geom.is_valid:
            raise ValueError("La geometría no es válida")
    geom_interior = buffer_in_meters(geom, -NEGATIVE_BUFFER_M)
    if geom_interior.is_empty:
        geom_interior = geom
    return geom, geom_interior


def polygon_stats(geojson):
    """Área (ha), centroide y vértices de un polígono; sirve para validar y guardar un lote."""
    geom = _to_geometry(geojson)
    if not geom.is_valid:
        raise ValueError("La geometría no es válida (¿se cruza consigo misma?)")
    minx, miny, maxx, maxy = geom.bounds
    if minx < -180 or maxx > 180 or miny < -90 or maxy > 90:
        raise ValueError("Las coordenadas deben ser [longitud, latitud] en grados (EPSG:4326)")
    wgs84 = pyproj.CRS.from_epsg(4326)
    area_m2 = _project(geom, wgs84, _utm_crs(geom)).area
    centroid = geom.centroid
    return {
        "area_ha": area_m2 / 10000,
        "centroide_lat": centroid.y,
        "centroide_lon": centroid.x,
        "vertices": int(get_num_coordinates(geom)),
    }


# ── Búsqueda y carga ─────────────────────────────────────────────────────────

def search_items(cat, geom, start_date, end_date):
    result = cat.search(
        collections=[COLLECTION],
        intersects=mapping(geom),
        datetime=f"{start_date}/{end_date}",
        query={"eo:cloud_cover": {"lt": MAX_CLOUD_SCENE}},
    )
    return list(result.item_collection())


def load_bands(items, geom):
    ds = odc.stac.load(
        items,
        bands=["B04", "B08", "SCL"],
        geopolygon=geom,
        resolution=M_RESOLUTION,
        groupby="solar_day",
        resampling="nearest",
        chunks={},
    )
    # Una sola lectura de la ventana del lote, en vez de una por fecha
    return ds.compute()


# ── Cálculo ──────────────────────────────────────────────────────────────────

def _as_utc(value):
    dt = value.astype("datetime64[s]").item() if isinstance(value, np.datetime64) else value
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _items_for(time_value, items):
    """Items que componen una fecha (los del mismo pase satelital)."""
    t = _as_utc(time_value)
    return [i for i in items if i.datetime and abs(i.datetime - t) < timedelta(hours=12)]


def _reflectance_offset(day, scene_items):
    """-1000 desde el baseline de procesamiento 04.00; si falta el dato, se infiere por fecha."""
    baselines = []
    for item in scene_items:
        try:
            baselines.append(float(item.properties.get("s2:processing_baseline")))
        except (TypeError, ValueError):
            continue
    if baselines:
        return REFLECTANCE_OFFSET if max(baselines) >= 4.0 else 0
    return REFLECTANCE_OFFSET if day >= OFFSET_START else 0


def calculate_serie(ds, geom_interior, items=()):
    geobox = ds.odc.geobox
    poly = Geometry(geom_interior, crs="EPSG:4326").to_crs(geobox.crs).geom
    polygon_mask = rasterize(
        [poly], out_shape=geobox.shape, transform=geobox.transform, fill=0, default_value=1
    ).astype(bool)
    total_polygon = int(polygon_mask.sum())
    if total_polygon == 0:
        return []

    series = []
    for i, time_value in enumerate(ds.time.values):
        day = _as_utc(time_value).date()
        scene_items = _items_for(time_value, items)
        offset = _reflectance_offset(day, scene_items)

        red_dn = ds.B04.isel(time=i).values.astype("float32")
        nir_dn = ds.B08.isel(time=i).values.astype("float32")
        has_data = (red_dn > 0) & (nir_dn > 0)  # 0 es nodata
        red = (red_dn + offset) / SCALE
        nir = (nir_dn + offset) / SCALE
        denom = nir + red
        clean = (
            has_data
            & (denom != 0)
            & np.isin(ds.SCL.isel(time=i).values, VALID_SCL)
            & polygon_mask
        )
        clean_pixels = ((nir - red)[clean] / denom[clean]).astype("float64")

        valid_pct = len(clean_pixels) / total_polygon
        if valid_pct < MIN_VALID_PCT:
            continue

        series.append(
            {
                "date": day,
                "ndvi_mean": float(np.mean(clean_pixels)),
                "p10": float(np.percentile(clean_pixels, 10)),
                "p90": float(np.percentile(clean_pixels, 90)),
                "valid_pct": float(valid_pct),
                "item_ids": [item.id for item in scene_items],
            }
        )

    series.sort(key=lambda x: x["date"])
    return series


def ndvi_serie(geojson, start_date, end_date):
    """Serie NDVI [{date, ndvi_mean, p10, p90, valid_pct, item_ids}] ordenada por fecha.

    Devuelve [] si no hay escenas limpias. Reintenta buscando de nuevo
    (y volviendo a firmar las URLs) si falla la lectura, por ejemplo por token vencido.
    """
    geom, interior = prepare_geometry(geojson)
    last_exc = None
    for attempt in range(SEARCH_RETRIES):
        try:
            items = search_items(open_catalog(), geom, start_date, end_date)
            if not items:
                return []
            ds = load_bands(items, geom)
            return calculate_serie(ds, interior, items)
        except Exception as exc:
            last_exc = exc
            logger.warning("NDVI intento %s/%s falló: %s", attempt + 1, SEARCH_RETRIES, exc)
    raise RuntimeError(f"No se pudo calcular el NDVI: {last_exc}") from last_exc


# ── Interpretación ───────────────────────────────────────────────────────────

def _normalize_stage(stage):
    if not stage:
        return ""
    text = unicodedata.normalize("NFD", str(stage).strip().lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def interpret_ndvi(value, growth_stage):
    # Con poca cobertura inicial un NDVI bajo es normal, no estrés
    if _normalize_stage(growth_stage) in ("siembra", "emergencia"):
        if value < 0.2:
            return "Suelo con poca cobertura, esperable en esta etapa"
        return "Cobertura inicial en desarrollo"
    if value < 0.2:
        return "Suelo desnudo o sin vegetación"
    if value < 0.4:
        return "Posible estrés o cultivo poco desarrollado"
    if value < 0.7:
        return "Vigor normal"
    return "Vigor alto"


def trend(serie, days=TREND_DAYS):
    """Compara la última observación con la más cercana a `days` atrás (±5 días).

    Devuelve {"direction": "sube|baja|estable", "delta": float} o None si no hay referencia.
    """
    if len(serie) < 2:
        return None
    last = serie[-1]
    target = last["date"] - timedelta(days=days)
    candidates = [
        s for s in serie[:-1] if abs((s["date"] - target).days) <= TREND_TOLERANCE_DAYS
    ]
    if not candidates:
        return None
    previous = min(candidates, key=lambda s: abs((s["date"] - target).days))
    delta = last["ndvi_mean"] - previous["ndvi_mean"]
    if delta > TREND_THRESHOLD:
        direction = "sube"
    elif delta < -TREND_THRESHOLD:
        direction = "baja"
    else:
        direction = "estable"
    return {"direction": direction, "delta": float(delta)}


def summarize(serie, growth_stage=None, today=None):
    """Resumen para el endpoint y para el prompt. None si no hay observaciones."""
    if not serie:
        return None
    today = today or datetime.now(timezone.utc).date()
    last = serie[-1]
    days_since = (today - last["date"]).days
    tr = trend(serie)
    return {
        "value": last["ndvi_mean"],
        "date": last["date"],
        "days_since": days_since,
        "trend": tr["direction"] if tr else None,
        "delta": tr["delta"] if tr else None,
        "valid_pct": last["valid_pct"],
        "interpretation": interpret_ndvi(last["ndvi_mean"], growth_stage),
        "stale": days_since > STALE_DAYS,
    }
