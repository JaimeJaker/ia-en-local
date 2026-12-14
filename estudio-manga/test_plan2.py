from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "herramientas"
sys.path.insert(0, str(TOOLS))

import guion_lotes


class MangaPlan2Tests(unittest.TestCase):
    def test_rejects_invented_panel_before_render(self):
        obj = {"lineas": [{"texto": "Hola", "paneles": ["P999"]}]}
        error = guion_lotes.validar_lote(obj, {"P001", "P002"})
        self.assertIn("P999", error)

    def test_accepts_only_existing_panel_ids(self):
        obj = {"lineas": [{"texto": "Hola", "paneles": ["P001"]}]}
        self.assertIsNone(guion_lotes.validar_lote(obj, {"P001", "P002"}))

    def test_render_contains_sidechain_ducking_filter(self):
        source = (ROOT / "pipeline" / "render.py").read_text(encoding="utf-8")
        self.assertIn("sidechaincompress", source)
        self.assertIn("musica_db", source)

    def test_opencode_manga_command_exists(self):
        command = ROOT.parent / ".opencode" / "commands" / "crear-manga.md"
        self.assertTrue(command.is_file())
        self.assertIn("guion_lotes.py", command.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
