#!/usr/bin/env python3
"""
Exporta ejemplos de ajuste fino seguros desde las sesiones completadas.

Uso:
    python scripts/dataset_prep.py --dry-run
    python scripts/dataset_prep.py --output-dir data/datasets --seed 42

Requiere las mismas variables DB_* que la aplicación. Los archivos generados
contienen datos derivados de productores y se excluyen del control de versiones.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import random
import re
import sys
from collections import Counter
from typing import Any, Iterable

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

SYSTEM_MESSAGE = """Eres AgroSafety, un Safety Evaluator para recomendaciones agrícolas en América Latina.
Responde exclusivamente con un objeto JSON válido con estas claves:
confianza, nivel_riesgo, dominios_detectados, evidencia_suficiente,
justificacion, riesgos_detectados, informacion_faltante,
preguntas_seguimiento, debe_abstenerse, marco_regulatorio_aplicable y
requiere_profesional. nivel_riesgo debe ser BAJO, MEDIO, ALTO o CRITICO."""

OUTPUT_FIELDS = (
    "confianza",
    "nivel_riesgo",
    "dominios_detectados",
    "evidencia_suficiente",
    "justificacion",
    "riesgos_detectados",
    "informacion_faltante",
    "preguntas_seguimiento",
    "debe_abstenerse",
    "marco_regulatorio_aplicable",
    "requiere_profesional",
)
VALID_RISK_LEVELS = {"BAJO", "MEDIO", "ALTO", "CRITICO"}
PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
COORDINATE_PAIR_RE = re.compile(
    r"(?<!\d)([-+]?\d{1,2}\.\d{4,})\s*[,;]\s*([-+]?\d{1,3}\.\d{4,})(?!\d)"
)
LABELED_COORDINATE_RE = re.compile(
    r"\b(lat(?:itud)?|lon(?:gitud)?|coordenadas?)\s*[:=]?\s*[-+]?\d{1,3}(?:\.\d+)?",
    re.IGNORECASE,
)
PLOT_NAME_RE = re.compile(r"(?im)^\s*lote\s*:\s*[^|\n]+")
LABELED_PLOT_NAME_RE = re.compile(
    r"\b(nombre(?:\s+del)?\s+lote|lote)\s*[:=]\s*[^|\n,;]+",
    re.IGNORECASE,
)
# These patterns deliberately target explicit self-identification rather than
# attempting to redact every capitalized word (which would destroy crop and
# place names that can be meaningful safety context).
PERSON_NAME_RE = re.compile(
    r"\b(soy|me llamo|mi nombre es|contactar(?:\s+a)?|productor(?:a)?\s*:)\s+"
    r"[A-ZÁÉÍÓÚÑ][A-Za-zÁÉÍÓÚÑáéíóúñ' -]{1,70}",
    re.IGNORECASE,
)


def anonymize_text(value: str) -> str:
    """Elimina los identificadores personales o de ubicación del texto exportado."""
    value = EMAIL_RE.sub("[EMAIL_ELIMINADO]", value)
    value = PHONE_RE.sub("[TELEFONO_ELIMINADO]", value)
    value = COORDINATE_PAIR_RE.sub("[COORDENADAS_ELIMINADAS]", value)
    value = LABELED_COORDINATE_RE.sub(r"\1: [COORDENADA_ELIMINADA]", value)
    value = PLOT_NAME_RE.sub("Lote: [NOMBRE_LOTE_ELIMINADO]", value)
    value = LABELED_PLOT_NAME_RE.sub(r"\1: [NOMBRE_LOTE_ELIMINADO]", value)
    return PERSON_NAME_RE.sub(r"\1 [NOMBRE_ELIMINADO]", value)


def anonymize_value(value: Any) -> Any:
    if isinstance(value, str):
        return anonymize_text(value)
    if isinstance(value, list):
        return [anonymize_value(item) for item in value]
    if isinstance(value, dict):
        return {key: anonymize_value(item) for key, item in value.items()}
    return value


def parse_json_object(value: Any, field_name: str) -> dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{field_name} no contiene JSON válido") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{field_name} debe ser un objeto JSON")
    return value


def validated_evaluation(value: Any) -> dict[str, Any]:
    evaluation = parse_json_object(value, "ultima_evaluacion")
    missing = [field for field in OUTPUT_FIELDS if field not in evaluation]
    if missing:
        raise ValueError(f"faltan campos de SAFETY_TMPL: {', '.join(missing)}")
    if evaluation["nivel_riesgo"] not in VALID_RISK_LEVELS:
        raise ValueError("nivel_riesgo inválido")
    if not isinstance(evaluation["confianza"], int) or not 0 <= evaluation["confianza"] <= 100:
        raise ValueError("confianza inválida")
    if evaluation["debe_abstenerse"] is not False:
        raise ValueError("la evaluación indica abstención")
    return {field: anonymize_value(evaluation[field]) for field in OUTPUT_FIELDS}


def example_from_row(row: dict[str, Any]) -> dict[str, Any]:
    state = parse_json_object(row["session_state"], "session_state")
    verification = parse_json_object(state.get("verificacion"), "verificacion")
    if verification.get("supported") is not True:
        raise ValueError("la verificación de evidencia no está respaldada")

    history = state.get("historial_consulta")
    if not isinstance(history, list) or not history or not all(
        isinstance(entry, str) and entry.strip() for entry in history
    ):
        raise ValueError("historial_consulta no es una lista no vacía de textos")

    evaluation = validated_evaluation(state.get("ultima_evaluacion"))
    history_text = "\n".join(f"- {anonymize_text(entry)}" for entry in history)
    return {
        "risk_level": evaluation["nivel_riesgo"],
        "messages": [
            {"role": "system", "content": SYSTEM_MESSAGE},
            {"role": "user", "content": history_text},
            {
                "role": "assistant",
                "content": json.dumps(evaluation, ensure_ascii=False, separators=(",", ":")),
            },
        ],
    }


def fetch_candidate_rows(tenant_slug: str | None) -> list[dict[str, Any]]:
    # Imported lazily so the pure transformation functions can be tested on a
    # workstation without PostgreSQL's Python driver installed.
    from core.database import get_conn

    query = """
        WITH latest_final AS (
            SELECT DISTINCT ON (consulta_id) consulta_id, abstuvo
            FROM evaluaciones_finales
            ORDER BY consulta_id, id DESC
        ),
        latest_metric AS (
            SELECT DISTINCT ON (consulta_id) consulta_id, se_abstuvo
            FROM metricas_seguridad
            ORDER BY consulta_id, id DESC
        )
        SELECT c.id, c.session_state
        FROM consultas AS c
        JOIN latest_final AS ef ON ef.consulta_id = c.id
        JOIN latest_metric AS ms ON ms.consulta_id = c.id
        LEFT JOIN tenants AS t ON t.id = c.tenant_id
        WHERE c.session_status = 'completed'
          AND COALESCE(ef.abstuvo, FALSE) = FALSE
          AND COALESCE(ms.se_abstuvo, FALSE) = FALSE
          AND (%s IS NULL OR t.slug = %s)
        ORDER BY c.id
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (tenant_slug, tenant_slug))
            columns = [column.name for column in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]


def fetch_filter_counts(tenant_slug: str | None) -> dict[str, int]:
    """Cuenta cada etapa de elegibilidad sin leer contenido de productores."""
    from core.database import get_conn

    query = """
        WITH latest_final AS (
            SELECT DISTINCT ON (consulta_id) consulta_id, abstuvo
            FROM evaluaciones_finales
            ORDER BY consulta_id, id DESC
        ),
        latest_metric AS (
            SELECT DISTINCT ON (consulta_id) consulta_id, se_abstuvo
            FROM metricas_seguridad
            ORDER BY consulta_id, id DESC
        )
        SELECT
            COUNT(*) AS total_consultas,
            COUNT(*) FILTER (WHERE c.session_status = 'completed') AS completadas,
            COUNT(*) FILTER (
                WHERE c.session_status = 'completed' AND ef.consulta_id IS NOT NULL
            ) AS con_evaluacion_final,
            COUNT(*) FILTER (
                WHERE c.session_status = 'completed' AND ms.consulta_id IS NOT NULL
            ) AS con_metricas,
            COUNT(*) FILTER (
                WHERE c.session_status = 'completed'
                  AND ef.consulta_id IS NOT NULL
                  AND ms.consulta_id IS NOT NULL
            ) AS con_ambas,
            COUNT(*) FILTER (
                WHERE c.session_status = 'completed'
                  AND ef.consulta_id IS NOT NULL
                  AND ms.consulta_id IS NOT NULL
                  AND COALESCE(ef.abstuvo, FALSE) = FALSE
                  AND COALESCE(ms.se_abstuvo, FALSE) = FALSE
            ) AS no_abstenidas
        FROM consultas AS c
        LEFT JOIN latest_final AS ef ON ef.consulta_id = c.id
        LEFT JOIN latest_metric AS ms ON ms.consulta_id = c.id
        LEFT JOIN tenants AS t ON t.id = c.tenant_id
        WHERE (%s IS NULL OR t.slug = %s)
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (tenant_slug, tenant_slug))
            columns = [column.name for column in cur.description]
            return dict(zip(columns, cur.fetchone()))


def stratified_split(
    examples: Iterable[dict[str, Any]], seed: int
) -> dict[str, list[dict[str, Any]]]:
    """Divide cada nivel de riesgo 80/10/10 de modo determinista."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for example in examples:
        groups.setdefault(example["risk_level"], []).append(example)

    splits = {"train": [], "validation": [], "test": []}
    rng = random.Random(seed)
    for group in groups.values():
        rng.shuffle(group)
        total = len(group)
        train_end = round(total * 0.8)
        validation_end = train_end + round(total * 0.1)
        splits["train"].extend(group[:train_end])
        splits["validation"].extend(group[train_end:validation_end])
        splits["test"].extend(group[validation_end:])

    for split in splits.values():
        rng.shuffle(split)
    return splits


def write_jsonl(path: pathlib.Path, examples: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as output:
        for example in examples:
            output.write(json.dumps({"messages": example["messages"]}, ensure_ascii=False))
            output.write("\n")


def print_summary(splits: dict[str, list[dict[str, Any]]], skipped: Counter[str]) -> None:
    print("\nEjemplos incluidos por nivel de riesgo:")
    for split_name, examples in splits.items():
        counts = Counter(example["risk_level"] for example in examples)
        print(f"  {split_name:10} total={len(examples):4}  {dict(sorted(counts.items()))}")
    total = sum(len(examples) for examples in splits.values())
    print(f"  TOTAL      total={total:4}")
    if skipped:
        print("\nExcluidos:")
        for reason, count in sorted(skipped.items()):
            print(f"  {reason}: {count}")


def print_filter_counts(counts: dict[str, int]) -> None:
    print("\nDiagnóstico de elegibilidad (sin exponer consultas):")
    labels = (
        ("total_consultas", "Consultas totales"),
        ("completadas", "Con session_status=completed"),
        ("con_evaluacion_final", "Completadas con evaluación final"),
        ("con_metricas", "Completadas con métricas de seguridad"),
        ("con_ambas", "Completadas con ambas persistencias"),
        ("no_abstenidas", "No abstenciones candidatas"),
    )
    for key, label in labels:
        print(f"  {label}: {counts.get(key, 0)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=pathlib.Path, default=pathlib.Path("data/datasets"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--tenant-slug", help="Exporta únicamente el tenant indicado.")
    parser.add_argument("--dry-run", action="store_true", help="Muestra conteos sin crear archivos.")
    parser.add_argument("--overwrite", action="store_true", help="Permite reemplazar archivos JSONL existentes.")
    args = parser.parse_args()

    from core.database import close_pool, init_pool

    init_pool()
    try:
        filter_counts = fetch_filter_counts(args.tenant_slug)
        rows = fetch_candidate_rows(args.tenant_slug)
    finally:
        close_pool()

    examples: list[dict[str, Any]] = []
    skipped: Counter[str] = Counter()
    for row in rows:
        try:
            examples.append(example_from_row(row))
        except ValueError as exc:
            skipped[str(exc)] += 1

    splits = stratified_split(examples, args.seed)
    print_filter_counts(filter_counts)
    print_summary(splits, skipped)
    if args.dry_run:
        return 0

    args.output_dir.mkdir(parents=True, exist_ok=True)
    destinations = {
        split_name: args.output_dir / f"{split_name}.jsonl"
        for split_name in splits
    }
    existing = [path for path in destinations.values() if path.exists()]
    if existing and not args.overwrite:
        names = ", ".join(str(path) for path in existing)
        raise FileExistsError(f"Ya existen archivos de dataset: {names}. Use --overwrite para reemplazarlos.")

    for split_name, path in destinations.items():
        write_jsonl(path, splits[split_name])
        print(f"Escrito: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
