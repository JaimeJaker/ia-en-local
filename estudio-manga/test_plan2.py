from __future__ import annotations

import json
import sys
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / "herramientas"
PIPELINE = ROOT / "pipeline"
sys.path.insert(0, str(PIPELINE))
sys.path.insert(0, str(TOOLS))

import assets
import audio
import cortar
import extraer_cbz
import fusionar_guion
import guion_lotes
import paneles
import render


class MangaPlan2Tests(unittest.TestCase):
    def run_script(self, module, *args):
        previous = sys.argv
        sys.argv = [module.__file__, *args]
        try:
            module.main()
        finally:
            sys.argv = previous

    def create_project(self, root):
        config = {
            "serie": "Prueba",
            "capitulo": 1,
            "parte": 1,
            "ancho": 320,
            "alto": 180,
            "fps": 12,
            "titulo_dur": 0.5,
            "cierre_dur": 0.5,
            "direccion_lectura": "rtl",
        }
        with open(root / "proyecto.json", "w", encoding="utf-8") as handle:
            json.dump(config, handle)
        return config

    def create_grid_page(self, path):
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (600, 600), "white")
        draw = ImageDraw.Draw(image)
        boxes = [
            (8, 8, 292, 292, (180, 30, 30)),
            (308, 8, 592, 292, (30, 180, 30)),
            (8, 308, 292, 592, (30, 30, 180)),
            (308, 308, 592, 592, (180, 180, 30)),
        ]
        for x0, y0, x1, y1, color in boxes:
            draw.rectangle((x0, y0, x1, y1), fill=color)
            draw.line((x0 + 20, y0 + 20, x1 - 20, y1 - 20), fill="white", width=5)
        image.save(path)

    def test_rejects_invented_panel_before_render(self):
        obj = {"lineas": [
            {"texto": "Hola", "paneles": ["P001"]},
            {"texto": "Adiós", "paneles": ["P002"]},
            {"texto": "Hasta luego", "paneles": ["P999"]},
        ]}
        error = guion_lotes.validar_lote(obj, {"P001", "P002"})
        self.assertIn("P999", error)

    def test_accepts_only_existing_panel_ids(self):
        obj = {"lineas": [
            {"texto": "Hola", "paneles": ["P001"]},
            {"texto": "Después", "paneles": ["P002"]},
            {"texto": "Fin", "paneles": ["P001", "P002"], "pausa": 0.5},
        ]}
        self.assertIsNone(guion_lotes.validar_lote(obj, {"P001", "P002"}))

    def test_batch_requires_three_to_six_lines_and_bounded_pause(self):
        obj = {"lineas": [
            {"texto": "Uno", "paneles": ["P001"]},
            {"texto": "Dos", "paneles": ["P001"]},
            {"texto": "Tres", "paneles": ["P001"], "pausa": 0.9},
        ]}
        self.assertIn("0.2 y 0.8", guion_lotes.validar_lote(obj, {"P001"}))
        self.assertIn(
            "entre 3 y 6",
            guion_lotes.validar_lote({"lineas": obj["lineas"][:2]}, {"P001"}),
        )

    def test_gutter_detection_honors_rtl_ltr_and_manual_boxes(self):
        from PIL import Image

        image = Image.new("RGB", (600, 600), "white")
        from PIL import ImageDraw
        draw = ImageDraw.Draw(image)
        for x0, y0, x1, y1, color in [
            (8, 8, 292, 292, (180, 30, 30)),
            (308, 8, 592, 292, (30, 180, 30)),
            (8, 308, 292, 592, (30, 30, 180)),
            (308, 308, 592, 592, (180, 180, 30)),
        ]:
            draw.rectangle((x0, y0, x1, y1), fill=color)
            draw.line((x0 + 20, y0 + 20, x1 - 20, y1 - 20), fill="white", width=5)
        rtl = cortar.detectar_paneles(image, "rtl")
        ltr = cortar.detectar_paneles(image, "ltr")
        self.assertEqual(len(rtl), 4)
        self.assertGreater(rtl[0][0], rtl[1][0])
        self.assertLess(ltr[0][0], ltr[1][0])
        with self.assertRaises(ValueError):
            cortar.detectar_paneles(image, "vertical")

    def test_cut_detection_keeps_trailing_blank_band(self):
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (256, 512), (120, 120, 120))
        ImageDraw.Draw(image).rectangle((0, 320, 255, 511), fill="white")
        cuts = cortar.buscar_cortes(image, escala=8, hueco=36)
        self.assertTrue(cuts)
        self.assertGreater(cuts[-1], 320)

    def test_manual_page_boxes_are_applied_and_reported(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            (root / "paginas").mkdir()
            self.create_grid_page(root / "paginas" / "001.png")
            (root / "paneles_manual.json").write_text(
                json.dumps({"001.png": [[0, 0, 300, 600], [300, 0, 600, 600]]}),
                encoding="utf-8",
            )
            self.run_script(cortar, "--proyecto", str(root))
            report = json.loads((root / "cortes.json").read_text(encoding="utf-8"))
            page = report["paginas"][0]
            self.assertEqual(page["deteccion"], "manual")
            self.assertEqual(len(page["recortes"]), 2)
            self.assertEqual([item["x0"] for item in page["recortes"]], [0, 300])

    def test_page_to_contact_sheet_manifest_and_strict_fusion(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            (root / "paginas").mkdir()
            self.create_grid_page(root / "paginas" / "001.png")

            self.run_script(cortar, "--proyecto", str(root))
            self.run_script(paneles, "--proyecto", str(root))

            panels = json.loads((root / "paneles.json").read_text(encoding="utf-8"))
            manifest = json.loads(
                (root / "hojas" / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(len(panels), 4)
            self.assertEqual(manifest["sheets"]["sheet_01.jpg"], [p["id"] for p in panels])

            lines = [
                {"texto": f"Narración {index}", "paneles": [panels[index % 4]["id"]], "pausa": 0.25}
                for index in range(3)
            ]
            (root / "lotes").mkdir(exist_ok=True)
            (root / "lotes" / "lote_01.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8"
            )
            self.run_script(fusionar_guion, "--proyecto", str(root))
            merged = json.loads((root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual([line["id"] for line in merged["lineas"]], ["L01", "L02", "L03"])

            prior = (root / "guion.json").read_text(encoding="utf-8")
            lines[0]["paneles"] = ["P999"]
            (root / "lotes" / "lote_01.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8"
            )
            with self.assertRaises(SystemExit):
                self.run_script(fusionar_guion, "--proyecto", str(root))
            self.assertEqual((root / "guion.json").read_text(encoding="utf-8"), prior)

    def test_batch_generation_ignores_stale_unregistered_contact_sheets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            from comun import dirs

            paths = dirs({"_raiz": str(root)})
            (root / "hojas" / "sheet_01.jpg").write_bytes(b"current")
            (root / "hojas" / "sheet_02.jpg").write_bytes(b"stale")
            (root / "hojas" / "manifest.json").write_text(json.dumps({
                "schema": "manga-sheets/v1",
                "sheets": {"sheet_01.jpg": ["P001"]},
            }), encoding="utf-8")
            generated = {
                "lineas": [
                    {"texto": "Uno", "paneles": ["P001"]},
                    {"texto": "Dos", "paneles": ["P001"]},
                    {"texto": "Tres", "paneles": ["P001"]},
                ]
            }
            response = {
                "choices": [{"message": {"content": json.dumps(generated)}}],
                "usage": {},
            }
            with patch.object(guion_lotes, "data_uri", return_value="data:image/jpeg;base64,"):
                with patch.object(guion_lotes, "pedir", return_value=(response, 0.1)):
                    self.run_script(guion_lotes, "--proyecto", str(root))
            self.assertTrue(Path(paths["lotes"], "lote_01.json").is_file())
            self.assertFalse(Path(paths["lotes"], "lote_02.json").exists())

    def test_cbz_limits_preserve_existing_pages_on_rejection(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pages = root / "paginas"
            pages.mkdir()
            existing = pages / "001.jpg"
            existing.write_bytes(b"existing page")
            cbz = root / "sample.cbz"
            with zipfile.ZipFile(cbz, "w") as archive:
                archive.writestr("page1.jpg", b"page 1")
                archive.writestr("page2.jpg", b"page 2")
            with self.assertRaises(SystemExit):
                extraer_cbz.extraer(str(cbz), str(pages), limpiar=True, max_pages=1)
            self.assertEqual(existing.read_bytes(), b"existing page")
            self.assertEqual(sorted(path.name for path in pages.iterdir()), ["001.jpg"])

    def test_shot_cache_reuses_only_matching_inputs_and_parameters(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bg, fg, shots = root / "bg", root / "fg", root / "shots"
            for directory in (bg, fg, shots):
                directory.mkdir()
            for directory in (bg, fg):
                (directory / "P001.png").write_bytes(b"synthetic image")
            directories = {"bg": str(bg), "fg": str(fg), "shots": str(shots)}
            meta = {"P001": {"pan": 0}}
            config = {"crf": 20, "preset": "fast"}
            args = ({"panel": "P001", "start": 0, "end": 1}, 0, directories,
                    meta, 320, 180, 240, 12, config)

            def fake_ffmpeg(command, _description):
                Path(command[-1]).write_bytes(b"x" * 10001)

            with patch.object(render, "correr_ffmpeg", side_effect=fake_ffmpeg) as run:
                render.render_shot(*args)
                render.render_shot(*args)
                self.assertEqual(run.call_count, 1)
                config["crf"] = 21
                render.render_shot(*args)
                self.assertEqual(run.call_count, 2)

    def test_edge_mode_is_rejected_as_local_only(self):
        source = (TOOLS / "audio.py").read_text(encoding="utf-8")
        self.assertNotIn("edge_tts", source)
        self.assertNotIn("asyncio", source)
        with self.assertRaises(SystemExit) as raised:
            self.run_script(audio, "--proyecto", "no-existe", "--modo", "edge")
        message = str(raised.exception)
        self.assertIn("retirado", message)
        self.assertIn("local", message)

    def test_synthetic_audio_to_render_pipeline_passes_ffprobe_qa(self):
        from comun import cargar_proyecto, dirs

        from compartido.media import resolve_ffprobe

        try:
            resolve_ffprobe()
            import imageio_ffmpeg
            imageio_ffmpeg.get_ffmpeg_exe()
        except (RuntimeError, ImportError) as error:
            self.skipTest(f"FFmpeg/FFprobe no disponible: {error}")

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            project_config = json.loads((root / "proyecto.json").read_text(encoding="utf-8"))
            project_config.update({
                "crf": 30, "preset": "ultrafast",
                "musica": "musica/bg.wav", "musica_db": -20,
            })
            (root / "proyecto.json").write_text(json.dumps(project_config), encoding="utf-8")
            cfg = cargar_proyecto(str(root))
            paths = dirs(cfg)

            from PIL import Image, ImageDraw
            image = Image.new("RGB", (240, 320), (40, 90, 150))
            ImageDraw.Draw(image).line((10, 10, 220, 310), fill="white", width=8)
            image.save(Path(paths["cortes"]) / "001_001.jpg")
            (root / "paneles.json").write_text(json.dumps([
                {"id": "P001", "archivo": "001_001.jpg", "pagina": "001.jpg",
                 "w": 240, "h": 320},
            ]), encoding="utf-8")
            lines = [
                {"id": f"L{index:02d}", "texto": f"Frase sintética {index}",
                 "paneles": ["P001"], "pausa": 0.25}
                for index in range(1, 4)
            ]
            (root / "guion.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8"
            )
            for index in range(1, 4):
                audio_path = Path(paths["voz"]) / f"L{index:02d}.wav"
                with wave.open(str(audio_path), "wb") as output:
                    output.setnchannels(1)
                    output.setsampwidth(2)
                    output.setframerate(48000)
                    output.writeframes(b"\x10\x00" * 12000)
            music_dir = root / "musica"
            music_dir.mkdir()
            with wave.open(str(music_dir / "bg.wav"), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(48000)
                output.writeframes(b"\x05\x00" * 24000)

            audio.modo_lineas(cfg, paths, {"lineas": lines})
            self.run_script(assets, "--proyecto", str(root))
            self.run_script(render, "--proyecto", str(root), "--escala", "1")

            report_path = next((root / "build" / "final").glob("*_render_report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "approved")
            self.assertEqual((report["width"], report["height"]), (320, 180))
            self.assertTrue(report["has_audio"])
            self.assertAlmostEqual(report["duration"], 2.5, delta=1 / 12)

    def test_render_contains_sidechain_ducking_filter(self):
        source = (ROOT / "pipeline" / "render.py").read_text(encoding="utf-8")
        self.assertIn("sidechaincompress", source)
        self.assertIn("musica_db", source)

    def test_opencode_manga_command_exists(self):
        command = ROOT.parent / ".opencode" / "commands" / "crear-manga.md"
        self.assertTrue(command.is_file())
        self.assertIn("guion_lotes.py", command.read_text(encoding="utf-8"))

    def test_shared_alignment_normalizes_spanish_accents(self):
        import comun

        from compartido.alineacion import alinear_texto

        self.assertEqual(comun.normalizar("¡Acción rápida, 2026!"), ["accion", "rapida", "2026"])
        mapa = alinear_texto(["accion", "rapida"], ["otra", "accion", "rapida"])
        self.assertEqual(mapa, {0: 1, 1: 2})

    def test_common_manifest_and_timeline_round_trip(self):
        from compartido.workflow import (
            create_manifest,
            load_manifest,
            save_manifest,
            validate_timeline,
        )
        manifest = create_manifest("manga", "guion.json", title="Prueba")
        timeline = {
            "schema": "local-timeline/v1",
            "total": 10.0,
            "cues": [
                {"id": "L01", "start": 0.0, "end": 4.0},
                {"id": "L02", "start": 4.5, "end": 9.0},
            ],
        }
        self.assertEqual(validate_timeline(timeline), [])
        self.assertTrue(validate_timeline({
            "schema": "local-timeline/v1",
            "total": float("inf"),
            "cues": [{"id": "bad", "start": 0, "end": float("nan")}],
        }))
        with tempfile.TemporaryDirectory() as directory:
            route = save_manifest(directory, manifest)
            loaded = load_manifest(route)
            self.assertEqual(loaded["type"], "manga")

    def test_render_qa_rejects_duration_outside_one_frame_tolerance(self):
        from compartido.qa import check_video

        metadata = {
            "width": 320,
            "height": 180,
            "fps": 12.0,
            "duration": 5.0,
            "has_audio": True,
        }
        with patch("compartido.qa.probe_video", return_value=metadata):
            _, findings = check_video(
                "synthetic.mp4", width=320, height=180, fps=12,
                expected_duration=5.0, duration_tolerance=1 / 12,
            )
            self.assertEqual(findings, [])
            metadata["duration"] = 5.2
            _, findings = check_video(
                "synthetic.mp4", width=320, height=180, fps=12,
                expected_duration=5.0, duration_tolerance=1 / 12,
            )
            self.assertTrue(any("Duración" in finding for finding in findings))
            metadata["duration"] = float("nan")
            _, findings = check_video(
                "synthetic.mp4", width=320, height=180, fps=12,
                expected_duration=5.0, duration_tolerance=1 / 12,
            )
            self.assertTrue(any("duración válida" in finding for finding in findings))

    def test_build_shots_rejects_incomplete_render_timeline(self):
        timeline = {
            "titulo": 0.5,
            "cierre": 0.5,
            "total": 2.0,
            "lineas": [{
                "id": "L01", "inicio": 0.5, "fin": 1.5,
                "paneles": ["P001"],
            }],
        }
        shots = render.build_shots(timeline, {"P001": {"pan": 0}})
        self.assertEqual(len(shots), 3)
        timeline["lineas"][0]["fin"] = float("inf")
        with self.assertRaises(SystemExit):
            render.build_shots(timeline, {"P001": {"pan": 0}})


if __name__ == "__main__":
    unittest.main()
