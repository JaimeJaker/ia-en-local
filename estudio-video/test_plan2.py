from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GENERADOR = ROOT / "generador"
sys.path.insert(0, str(GENERADOR))

import bloques
import generar


class VideoPlan2Tests(unittest.TestCase):
    def test_four_new_block_types_are_registered(self):
        for tipo in ("linea_tiempo", "codigo", "grafica", "diagrama"):
            self.assertIn(tipo, bloques.EMISORES)

    def test_validator_accepts_new_blocks(self):
        historia = {
            "bloques": [
                {"tipo": "linea_tiempo", "inicio": 0.0, "hitos": [{"fecha": "2026", "etiqueta": "Inicio", "en": 1.0}]},
                {"tipo": "codigo", "inicio": 2.0, "codigo": "print('hola')", "rangos": [{"desde": 1, "hasta": 1, "en": 3.0}]},
                {"tipo": "grafica", "inicio": 4.0, "valores": [{"etiqueta": "A", "valor": 10}]},
                {"tipo": "diagrama", "inicio": 6.0, "nodos": [{"id": "api", "x": 0, "y": 0, "etiqueta": "API"}]},
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "historia.json"
            path.write_text(json.dumps(historia, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(generar.validar_historia(str(path)), 0)

    def test_validator_rejects_empty_codigo(self):
        historia = {"bloques": [{"tipo": "codigo", "inicio": 0.0, "codigo": "   "}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "historia.json"
            path.write_text(json.dumps(historia, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(generar.validar_historia(str(path)), 1)


if __name__ == "__main__":
    unittest.main()
