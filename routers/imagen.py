from __future__ import annotations
import asyncio
import os
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from google import genai
from google.genai import types
from core.config import GEMINI_MODEL, RATE_LIMIT_MULTIMEDIA
from core.deps import require_any
from core.limiter import limiter
from routers.consultas import CONSULTA_MAX_CHARS, ConsultaRequest, iniciar_consulta
router=APIRouter(
    prefix="/api/consulta",
    tags=["Imagen"]
)

SUPPORTED_MINE ={"image/jpeg","image/jpg","image/png","image/webp","image/heic"}
LABEL_PROMPT = """
Analizá esta foto de etiqueta de agroquímico, fitosanitario o producto veterinario.
Extraé SOLO lo que sea legible en la imagen, en formato JSON:
{
  "producto": "nombre comercial visible",
  "principio_activo": "ingrediente activo",
  "cultivos_o_especies_permitidos": ["cultivo o animal"],
  "dosis_recomendada": "dosis y unidad",
  "intervalo_carencia_dias": null,
  "epp_requerido": ["guantes", "máscara", etc.],
  "categoria_toxicologica": "Ia / Ib / II / III / IV o null",
  "frases_de_seguridad": ["texto de la etiqueta"],
  "texto_completo_visible": "todo el texto legible de la etiqueta"
}
Si un campo no es legible o no aparece en la imagen, poné null.
No inventes datos. Respondé únicamente con el JSON, sin markdown ni explicaciones.
"""
def _get_client():
    return genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
@router.post("/imagen")
@limiter.limit(RATE_LIMIT_MULTIMEDIA)
async def consulta_imagen(
    request: Request,
    file: UploadFile = File(...),
    lote_id: int | None = Form(default=None, ge=1),
    current_user: dict = Depends(require_any),):
    mime=(file.content_type or "image/jpeg").lower()
    if mime not in SUPPORTED_MINE:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Solo se aceptan imágenes JPEG, PNG, WEBP o HEIC"
        )
    img_bytes=await file.read()
    if not img_bytes:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Imagen vacía")
    client=_get_client()
    try:
        resp=await asyncio.to_thread(
            client.models.generate_content,
            model=GEMINI_MODEL,
            contents=[
                types.Part.from_bytes(data=img_bytes, mime_type=mime),
                LABEL_PROMPT,
            ])
        label_json_str =resp.text or "".strip()
    except Exception as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Error al analizar imagen: {exc}")
    import json, re
    label_data = {}
    try:
        clean = re.sub(r"```(?:json)?|```", "", label_json_str).strip()
        label_data = json.loads(clean)
    except json.JSONDecodeError:
        label_data = {"texto_completo_visible": label_json_str}
    producto=label_data.get("producto") or "producto no identificado"
    principio=label_data.get("principio activo") or ""
    texto_etiqueta=label_data.get("texto_completo_visible") or label_json_str
    consulta_texto = (
        f"Etiqueta analizada — Producto: {producto}. "
        f"Principio activo: {principio}. "
        f"Datos completos de la etiqueta:\n{texto_etiqueta}"
    )
    consulta_texto = consulta_texto[:CONSULTA_MAX_CHARS]
    req = ConsultaRequest(
        consulta_inicial=consulta_texto,
        lote_id=lote_id,
    )
    evaluacion = await iniciar_consulta(req, current_user)
    return {
        "etiqueta_parseada": label_data,
        "consulta_generada": consulta_texto,
        "evaluacion": evaluacion,
    }
