import json
import unittest

from scripts.dataset_prep import anonymize_text, example_from_row, stratified_split


def valid_evaluation(risk_level="BAJO"):
    return {
        "confianza": 91,
        "nivel_riesgo": risk_level,
        "dominios_detectados": ["clima_extremo"],
        "evidencia_suficiente": True,
        "justificacion": "La evidencia alcanza para la evaluación.",
        "riesgos_detectados": ["viento"],
        "informacion_faltante": [],
        "preguntas_seguimiento": [],
        "debe_abstenerse": False,
        "marco_regulatorio_aplicable": [],
        "requiere_profesional": False,
    }


class DatasetPrepTests(unittest.TestCase):
    def test_anonymizes_sensitive_history_values(self):
        text = "Lote: El Amanecer (15 ha) | contactar a Ana ana@example.com +54 11 5555-1234, -34.6037, -58.3816"

        sanitized = anonymize_text(text)

        self.assertNotIn("Amanecer", sanitized)
        self.assertNotIn("ana@example.com", sanitized)
        self.assertNotIn("5555", sanitized)
        self.assertNotIn("-34.6037", sanitized)
        self.assertNotIn("Ana", sanitized)

    def test_anonymizes_lowercase_and_labeled_plot_names(self):
        sanitized = anonymize_text("lote: La Esperanza\nNombre del lote=El Molino")

        self.assertNotIn("Esperanza", sanitized)
        self.assertNotIn("Molino", sanitized)

    def test_creates_anonymized_supported_non_abstaining_example(self):
        row = {
            "session_state": {
                "historial_consulta": ["CONSULTA INICIAL: Llamar a 1122334455 desde Lote: Norte"],
                "ultima_evaluacion": valid_evaluation(),
                "verificacion": {"supported": True},
            }
        }

        example = example_from_row(row)
        assistant = json.loads(example["messages"][2]["content"])

        self.assertEqual(example["risk_level"], "BAJO")
        self.assertEqual(assistant["nivel_riesgo"], "BAJO")
        self.assertNotIn("1122334455", example["messages"][1]["content"])

    def test_split_is_deterministic_and_disjoint(self):
        examples = [
            {"risk_level": "BAJO", "id": index}
            for index in range(10)
        ]

        first = stratified_split(examples, seed=19)
        second = stratified_split(examples, seed=19)
        ids = [example["id"] for split in first.values() for example in split]

        self.assertEqual(first, second)
        self.assertEqual(len(first["train"]), 8)
        self.assertEqual(len(first["validation"]), 1)
        self.assertEqual(len(first["test"]), 1)
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
