"""Pruebas offline del runner batch."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

import app
import batch_tts
from narration import PROFILE_DEFAULTS, default_segments


class BatchTtsTests(unittest.TestCase):
    def test_loads_manga_json_and_preserves_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "guion.json"
            path.write_text(json.dumps({
                "lineas": [
                    {"id": "L01", "texto": "Hola.", "paneles": ["P001"], "pausa": 0.3},
                    {"id": "L02", "texto": "Adiós.", "paneles": ["P002"]},
                ]
            }, ensure_ascii=False), encoding="utf-8")
            lines = batch_tts.load_script(path)
        self.assertEqual([line["id"] for line in lines], ["L01", "L02"])
        self.assertEqual(lines[0]["text"], "Hola.")
        self.assertEqual(lines[0]["pause"], 0.3)

    def test_loads_plain_text_as_blocks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "guion.txt"
            path.write_text("Primera línea.\nSegunda línea.\n\nTercer bloque.", encoding="utf-8")
            lines = batch_tts.load_script(path)
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(line["id"].startswith("L") for line in lines))

    def test_loads_json_with_utf8_bom(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "guion.json"
            path.write_text(json.dumps({"lineas": ["Prueba"]}, ensure_ascii=False), encoding="utf-8-sig")
            lines = batch_tts.load_script(path)
        self.assertEqual(lines[0]["text"], "Prueba")

    def test_map_director_segments_preserves_all_fragments_per_line(self):
        lines = [
            {"id": "L01", "text": "Hola. ¿Qué pasa?", "panels": ["P001"], "pause": 0.3},
            {"id": "L02", "text": "Corre ahora.", "panels": ["P002"], "pause": 0.5},
        ]
        director_segments = [
            {"text": "Hola. ", "emotion": "Neutral"},
            {"text": "¿Qué pasa?\n", "emotion": "Sorprendido"},
            {"text": "Corre ahora.", "emotion": "Asustado"},
        ]
        mapped = batch_tts.map_director_segments_to_lines(
            lines,
            director_segments,
            "Neutral",
            PROFILE_DEFAULTS,
            default_segments,
            app._profile_values,
        )
        self.assertEqual([s["emotion"] for s in mapped[0]], ["Neutral", "Sorprendido"])
        self.assertEqual([s["emotion"] for s in mapped[1]], ["Asustado"])

    def test_main_runs_director_sleeps_proxy_normalizes_and_writes_wavs(self):
        class FakeModel:
            sr = 24_000
            device = "cpu"

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            guion = root / "guion.json"
            out_dir = root / "voz"
            guion.write_text(json.dumps({
                "lineas": [
                    {"id": "L01", "texto": "Hola IA.", "paneles": ["P001"], "pausa": 0.4},
                ]
            }, ensure_ascii=False), encoding="utf-8")

            original_prefs = dict(app.PREFERENCES)
            app.PREFERENCES["lexicon"] = {"IA": "I A"}
            app.PREFERENCES["normalize_output"] = True
            seen_texts = []

            def fake_render(_model, segments, *_args, **_kwargs):
                seen_texts.extend(s["text"] for s in segments)
                return np.full(2400, 0.05, dtype="float32"), False, len(segments)

            try:
                with patch("narration.analyze_with_director", return_value=[
                    {"text": "Hola IA.", "emotion": "Feliz", "speed": 1.06}
                ]) as director_call, patch.object(
                    app, "_sleep_qwen_proxy", return_value=(True, "asleep")
                ) as sleep_call, patch.object(
                    app, "_get_model", return_value=(FakeModel(), "cuda", "RTX")
                ), patch.object(
                    app, "_render_narration_segments", side_effect=fake_render
                ):
                    rc = batch_tts.main([
                        "--guion", str(guion),
                        "--salida-dir", str(out_dir),
                        "--director",
                    ])
            finally:
                app.PREFERENCES.clear()
                app.PREFERENCES.update(original_prefs)

            self.assertEqual(rc, 0)
            director_call.assert_called_once()
            self.assertIn("127.0.0.1:8082", director_call.call_args.args[1])
            sleep_call.assert_called_once_with(wait=True)
            self.assertEqual(seen_texts, ["Hola I A."])
            self.assertTrue((out_dir / "L01.wav").is_file())
            manifest = json.loads((out_dir / "lote_resultado.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["lines"][0]["profile"], "Feliz")
            self.assertIsNotNone(manifest["normalized_lufs"])
            director_manifest = json.loads(
                (out_dir / "director_segmentos.json").read_text(encoding="utf-8")
            )
            self.assertEqual(director_manifest["schema"], "local-tts-director/v1")
            self.assertEqual(director_manifest["segments"][0]["emotion"], "Feliz")

    def test_manga_chatterbox_uses_argument_vector_without_shell_and_respects_guion(self):
        manga_audio = Path(__file__).resolve().parents[1] / "estudio-manga" / "herramientas" / "audio.py"
        source = manga_audio.read_text(encoding="utf-8")
        self.assertIn("shell=False", source)
        self.assertIn('"chatterbox"', source)
        self.assertIn("guion_archivo", source)
        self.assertIn("forzar_reconvertir=True", source)

    def test_director_preview_only_writes_segments_without_synthesizing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            guion = root / "guion.json"
            out_dir = root / "voz"
            guion.write_text(json.dumps({
                "lineas": [
                    {"id": "L01", "texto": "Estaba feliz. Luego grité de susto.", "pausa": 0.22},
                ]
            }, ensure_ascii=False), encoding="utf-8")

            with patch("narration.analyze_with_director", return_value=[
                {"text": "Estaba feliz.", "emotion": "Feliz"},
                {"text": " Luego grité de susto.", "emotion": "Asustado"},
            ]), patch.object(
                app, "_sleep_qwen_proxy", return_value=(True, "asleep")
            ), patch.object(app, "_get_model") as get_model:
                rc = batch_tts.main([
                    "--guion", str(guion),
                    "--salida-dir", str(out_dir),
                    "--director",
                    "--solo-analizar-director",
                ])

            self.assertEqual(rc, 0)
            get_model.assert_not_called()
            director = json.loads(
                (out_dir / "director_segmentos.json").read_text(encoding="utf-8")
            )
            self.assertEqual(
                [segment["emotion"] for segment in director["segments"]],
                ["Feliz", "Asustado"],
            )
            self.assertFalse((out_dir / "L01.wav").exists())


if __name__ == "__main__":
    unittest.main()
