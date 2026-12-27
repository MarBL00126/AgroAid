"""
routers/lotes.py
================
Lotes del productor y su NDVI satelital (Sentinel-2 vía Planetary Computer).

Los lotes pertenecen a un usuario registrado: invitados y API keys no tienen
user_id y se rechazan. Un lote ajeno responde 404 para no revelar su existencia.
"""
from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from core import lotes_repo, ndvi, ndvi_service
from core.config import RATE_LIMIT_NDVI_REFRESH
from core.deps import (
    get_tenant_id_from_user,
    get_user_id_from_user,
    require_any,
)
from core.limiter import limiter

router = APIRouter(prefix="/api/lotes", tags=["Lotes"])

MAX_AREA_HA = 2000
MIN_AREA_HA = 0.1
MAX_VERTICES = 2000
MAX_LOTES_POR_USUARIO = 50


class LoteCreate(BaseModel):
    nombre: str = Field(..., min_length=1, max_length=100)
    cultivo: str | None = Field(default=None, max_length=50)
    etapa: str | None = Field(default=None, max_length=50)
    geojson: dict


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", value)).strip()
    return text or None


def _owner(current_user: dict) -> tuple[int, int]:
    user_id = get_user_id_from_user(current_user)
    if user_id is None:
        raise HTTPException(
            403, "Los lotes requieren una cuenta registrada (no invitado ni API key)."
        )
    return get_tenant_id_from_user(current_user), user_id


async def _load_lote(lote_id: int, current_user: dict) -> dict:
    tenant_id, user_id = _owner(current_user)
    lote = await asyncio.to_thread(lotes_repo.get_lote, lote_id, tenant_id, user_id)
    if lote is None:
        raise HTTPException(404, f"Lote {lote_id} no encontrado.")
    return lote


def _public(lote: dict) -> dict:
    return {k: v for k, v in lote.items() if k not in ("tenant_id", "user_id")}


@router.post("", status_code=201)
async def crear_lote(req: LoteCreate, current_user: dict = Depends(require_any)):
    tenant_id, user_id = _owner(current_user)

    nombre = _clean(req.nombre)
    if not nombre:
        raise HTTPException(422, "El nombre del lote es obligatorio.")

    try:
        stats = await asyncio.to_thread(ndvi.polygon_stats, req.geojson)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    if stats["vertices"] > MAX_VERTICES:
        raise HTTPException(422, f"El polígono supera {MAX_VERTICES} vértices.")
    if stats["area_ha"] > MAX_AREA_HA:
        raise HTTPException(422, f"El lote supera el máximo de {MAX_AREA_HA} ha.")
    if stats["area_ha"] < MIN_AREA_HA:
        raise HTTPException(422, f"El lote es demasiado chico (mínimo {MIN_AREA_HA} ha).")

    total = await asyncio.to_thread(lotes_repo.count_lotes, tenant_id, user_id)
    if total >= MAX_LOTES_POR_USUARIO:
        raise HTTPException(409, f"Máximo de {MAX_LOTES_POR_USUARIO} lotes por usuario.")

    lote = await asyncio.to_thread(
        lotes_repo.create_lote,
        tenant_id,
        user_id,
        nombre,
        _clean(req.cultivo),
        _clean(req.etapa),
        req.geojson,
        stats["area_ha"],
        stats["centroide_lat"],
        stats["centroide_lon"],
    )

    # Precalienta la caché para que el primer NDVI no espere ~20 s
    ndvi_service.schedule_refresh(lote)
    return _public(lote)


@router.get("")
async def listar_lotes(current_user: dict = Depends(require_any)):
    tenant_id, user_id = _owner(current_user)
    lotes = await asyncio.to_thread(lotes_repo.list_lotes, tenant_id, user_id)
    return [_public(lote) for lote in lotes]


@router.get("/{lote_id}")
async def get_lote(lote_id: int, current_user: dict = Depends(require_any)):
    return _public(await _load_lote(lote_id, current_user))


@router.delete("/{lote_id}")
async def eliminar_lote(lote_id: int, current_user: dict = Depends(require_any)):
    tenant_id, user_id = _owner(current_user)
    deleted = await asyncio.to_thread(lotes_repo.delete_lote, lote_id, tenant_id, user_id)
    if not deleted:
        raise HTTPException(404, f"Lote {lote_id} no encontrado.")
    return {"ok": True, "lote_id": lote_id}


@router.get("/{lote_id}/ndvi")
async def get_ndvi(lote_id: int, current_user: dict = Depends(require_any)):
    lote = await _load_lote(lote_id, current_user)
    return await ndvi_service.get_ndvi_response(lote)


@router.post("/{lote_id}/ndvi/refresh")
@limiter.limit(RATE_LIMIT_NDVI_REFRESH)
async def refrescar_ndvi(
    request: Request,
    lote_id: int,
    current_user: dict = Depends(require_any),
):
    lote = await _load_lote(lote_id, current_user)
    ndvi_service.schedule_refresh(lote)
    data = await ndvi_service.get_ndvi_response(lote)
    data["estado"] = "actualizando"
    return data
