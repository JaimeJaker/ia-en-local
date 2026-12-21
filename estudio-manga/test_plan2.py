from __future__ import annotations

import json
import math
import os
import struct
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
import audio_ambiente
import cortar
import extraer_cbz
import fusionar_guion
import guion_lotes
import paneles
import render


def tono_wav(segundos=0.25, frecuencia=440, frecuencia_muestreo=48000, amplitud=12000):
    n = int(frecuencia_muestreo * segundos)
    datos = [
        int(amplitud * math.sin(2 * math.pi * frecuencia * i / frecuencia_muestreo))
        for i in range(n)
    ]
    return struct.pack(f"<{n}h", *datos)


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

    def test_data_uri_resizes_contact_sheet_in_memory(self):
        import base64
        import io

        from PIL import Image

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sheet.jpg"
            Image.new("RGB", (1200, 600), (10, 20, 30)).save(path, quality=90)
            original = path.read_bytes()

            sin_cambio = guion_lotes.data_uri(str(path))
            self.assertTrue(sin_cambio.startswith("data:image/jpeg;base64,"))
            self.assertEqual(
                base64.b64decode(sin_cambio.split(",", 1)[1]), original
            )

            reducido = guion_lotes.data_uri(str(path), max_px=300_000)
            self.assertTrue(reducido.startswith("data:image/jpeg;base64,"))
            with Image.open(
                io.BytesIO(base64.b64decode(reducido.split(",", 1)[1]))
            ) as image:
                self.assertLessEqual(image.width * image.height, 300_000)
                self.assertAlmostEqual(image.width / image.height, 2.0, delta=0.05)
                self.assertEqual(image.format, "JPEG")
            self.assertEqual(path.read_bytes(), original)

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
            from PIL import Image
            for directory in (bg, fg):
                Image.new("RGB", (120, 90), (120, 60, 40)).save(
                    directory / "P001.png")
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

    def test_assets_contain_trims_white_margins_and_fits_frame(self):
        from PIL import Image, ImageDraw
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            cortes = root / "cortes"
            cortes.mkdir()
            page = Image.new("RGB", (300, 900), "white")
            ImageDraw.Draw(page).rectangle((10, 300, 289, 700), fill=(120, 40, 40))
            page.save(cortes / "001_001.jpg")
            (root / "paneles.json").write_text(json.dumps([
                {"id": "P001", "archivo": "001_001.jpg", "pagina": "001.jpg",
                 "w": 300, "h": 900},
            ]), encoding="utf-8")
            self.run_script(assets, "--proyecto", str(root))
            meta = json.loads(
                (root / "build" / "paneles_meta.json").read_text(encoding="utf-8")
            )["P001"]
            self.assertEqual(meta["encuadre"], "contain")
            self.assertEqual(meta["pan"], 0)
            self.assertLess(meta["recorte"][1], 500)
            self.assertLessEqual(meta["fg_h"], 180)
            self.assertLessEqual(meta["fg_w"], 320)
            self.assertGreater(meta["fg_h"], 150)
            with Image.open(root / "build" / "fg" / "P001.png") as fg:
                self.assertEqual(fg.size, (meta["fg_w"], meta["fg_h"]))
            with Image.open(root / "build" / "bg" / "P001.png") as bg:
                self.assertEqual(bg.size, (320, 180))
            blanca = Image.new("RGB", (50, 200), "white")
            self.assertEqual(assets.recortar_margenes(blanca).size, (50, 200))

    def test_render_contain_is_centered_and_scales_with_draft(self):
        from PIL import Image
        meta = {"P001": {"encuadre": "contain", "fg_w": 120, "fg_h": 90, "pan": 0}}
        params = render.kb_params("P001", 0, meta, 180)
        self.assertEqual(params, render.kb_params("P001", 0, meta, 180))
        self.assertIn(params["modo"], render.MODOS_MOVIMIENTO)
        modos = {render.kb_params(f"P00{i}", i, meta, 180)["modo"]
                 for i in range(1, 9)}
        self.assertGreaterEqual(len(modos), 4)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("bg", "fg", "shots"):
                (root / name).mkdir()
            Image.new("RGB", (320, 180), (20, 20, 30)).save(root / "bg" / "P001.png")
            Image.new("RGB", (120, 90), (200, 40, 40)).save(root / "fg" / "P001.png")
            directories = {name: str(root / name) for name in ("bg", "fg", "shots")}
            commands = []
            bases = []

            def fake_ffmpeg(command, _description):
                commands.append(command)
                with Image.open(command[1]) as base_img:
                    rgb = base_img.convert("RGB")
                    bases.append((base_img.size, rgb.copy()))
                Path(command[-1]).write_bytes(b"x" * 10001)

            with patch.object(render, "correr_ffmpeg", side_effect=fake_ffmpeg):
                render.render_shot(
                    {"panel": "P001", "start": 0, "end": 1}, 0, directories, meta,
                    160, 90, 999, 12, {"crf": 20, "preset": "fast", "ancho": 320})
            command = commands[0]
            graph = command[command.index("-filter_complex") + 1]
            self.assertIn("zoompan=", graph)
            self.assertIn("s=160x90", graph)
            self.assertIn("-frames:v", command)
            size, rojo = bases[0]
            self.assertEqual(size, (320, 180))
            pix = rojo.load()
            xs = [x for x in range(320) if pix[x, 90][0] > 150 and pix[x, 90][1] < 90]
            self.assertGreater(len(xs), 100)
            self.assertLess(len(xs), 140)
            self.assertLess(abs((xs[0] + xs[-1]) / 2 - 160), 4)

    def test_audio_trims_edge_silence_and_timeline_duration(self):
        from comun import cargar_proyecto, dirs
        silencio = b"\x00\x00" * 24000
        recortado = audio.recortar_silencio(silencio + tono_wav() + silencio)
        segundos = len(recortado) / (2 * 48000)
        self.assertGreater(segundos, 0.30)
        self.assertLess(segundos, 0.45)
        self.assertEqual(audio.recortar_silencio(silencio), silencio)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            cfg = cargar_proyecto(str(root))
            paths = dirs(cfg)
            with wave.open(str(Path(paths["voz"]) / "L01.wav"), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(48000)
                output.writeframes(silencio + tono_wav() + silencio)
            timeline = audio.modo_lineas(cfg, paths, {"lineas": [
                {"id": "L01", "texto": "Hola", "paneles": ["P001"], "pausa": 0.25},
            ]})
            dur = timeline["lineas"][0]["dur"]
            self.assertGreater(dur, 0.30)
            self.assertLess(dur, 0.45)

    def test_audio_ambiente_proposes_catalog_music_and_spaced_sfx(self):
        textos = [
            ("L01", "Todo empieza en la escuela."),
            ("L02", "El cristal de la ventana estalla."),
            ("L03", "Un mensaje suena en el telefono."),
            ("L04", "Los pasos se acercan por el pasillo."),
            ("L05", "Nadie dice nada."),
            ("L06", "El golpe lo lanza contra la pared."),
            ("L07", "Las monedas caen al suelo."),
            ("L08", "El libro se abre lentamente."),
            ("L09", "Se abre la puerta y entra la luz."),
            ("L10", "La tension crece en silencio."),
        ]
        lineas = []
        for i, (ident, texto) in enumerate(textos):
            inicio = 4.0 + i * 4.0
            lineas.append({"id": ident, "texto": texto, "inicio": inicio,
                           "fin": inicio + 3.0, "paneles": ["P001"]})
        timeline = {"titulo": 4.0, "cierre": 4.0, "total": 60.0,
                    "lineas": lineas}
        pistas = audio_ambiente.cargar_catalogo_musica()
        efectos = audio_ambiente.cargar_catalogo_sfx()
        propuesta, situacion = audio_ambiente.proponer(
            timeline, pistas, efectos, max_sfx=4)
        self.assertEqual(situacion, "accion")
        musica = propuesta["musica"]
        self.assertTrue(os.path.exists(os.path.join(
            audio_ambiente.RAIZ_REPO, "musica-fondo", "pistas",
            musica["archivo"])))
        self.assertGreaterEqual(musica["volumen"], 0.10)
        self.assertLessEqual(musica["volumen"], 0.14)
        self.assertTrue(musica["bucle"])
        sfx = propuesta["sfx"]
        self.assertGreaterEqual(len(sfx), 1)
        self.assertLessEqual(len(sfx), 4)
        for cue in sfx:
            self.assertTrue(os.path.exists(os.path.join(
                audio_ambiente.SFX_WAV, cue["archivo"])))
            self.assertGreaterEqual(cue["en"], 3.0)
            self.assertLessEqual(cue["en"], 60.0 - 4.0 - 1.0)
            self.assertGreaterEqual(cue["volumen"], 0.18)
            self.assertLessEqual(cue["volumen"], 0.26)
        anteriores = [cue["en"] for cue in sfx]
        self.assertEqual(anteriores, sorted(anteriores))
        for a, b in zip(anteriores, anteriores[1:]):
            self.assertGreaterEqual(b - a, 12.0)
        self.assertIn("impact_glass_001.wav",
                      [cue["archivo"] for cue in sfx])
        self.assertEqual(audio_ambiente.elegir_musica(
            [""], pistas, situacion="suspense")[1], "suspense")

    def test_audio_ambiente_writes_project_without_touching_other_keys(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "build").mkdir()
            with open(root / "proyecto.json", "w", encoding="utf-8") as handle:
                json.dump({"serie": "Demo", "titulo": "DEMO"}, handle)
            lineas = []
            for i in range(8):
                inicio = 4.0 + i * 15.0
                lineas.append({
                    "id": f"L{i + 1:02d}",
                    "texto": "La puerta se abre con un golpe." if i % 3 == 0
                    else "Despues hay calma.",
                    "inicio": inicio, "fin": inicio + 6.0,
                    "paneles": ["P001"],
                })
            with open(root / "build" / "timeline.json", "w",
                      encoding="utf-8") as handle:
                json.dump({"titulo": 4.0, "cierre": 4.0, "total": 140.0,
                           "lineas": lineas}, handle)
            self.run_script(audio_ambiente, "--proyecto", str(root),
                            "--escribir")
            datos = json.loads((root / "proyecto.json").read_text(
                encoding="utf-8"))
            self.assertEqual(datos["serie"], "Demo")
            self.assertEqual(datos["titulo"], "DEMO")
            self.assertIn("archivo", datos["musica"])
            self.assertTrue(datos["sfx"])
            original = json.dumps(datos["musica"], sort_keys=True)
            self.run_script(audio_ambiente, "--proyecto", str(root),
                            "--escribir")
            datos = json.loads((root / "proyecto.json").read_text(
                encoding="utf-8"))
            self.assertEqual(json.dumps(datos["musica"], sort_keys=True),
                             original)
            self.run_script(audio_ambiente, "--proyecto", str(root),
                            "--escribir", "--forzar",
                            "--situacion", "suspense")
            datos = json.loads((root / "proyecto.json").read_text(
                encoding="utf-8"))
            self.assertEqual(datos["musica"]["archivo"],
                             audio_ambiente.elegir_musica(
                                 [""], audio_ambiente.cargar_catalogo_musica(),
                                 situacion="suspense")[0]["archivo"])

    def test_edge_mode_is_rejected_as_local_only(self):
        source = (TOOLS / "audio.py").read_text(encoding="utf-8")
        self.assertNotIn("edge_tts", source)
        self.assertNotIn("asyncio", source)
        with self.assertRaises(SystemExit) as raised:
            self.run_script(audio, "--proyecto", "no-existe", "--modo", "edge")
        message = str(raised.exception)
        self.assertIn("retirado", message)
        self.assertIn("local", message)

    def test_batch_accepts_four_panels_and_rotulo(self):
        validos = {"P001", "P002", "P003", "P004"}
        obj = {"lineas": [
            {"texto": "Uno", "paneles": ["P001", "P002", "P003", "P004"],
             "pausa": 0.55, "rotulo": "  Heo   Seol-Jin "},
            {"texto": "Dos", "paneles": ["P001"], "pausa": 0.25,
             "caption": {"texto": "Park"}},
            {"texto": "Tres", "paneles": ["P002"], "pausa": 0.25},
        ]}
        self.assertIsNone(guion_lotes.validar_lote(obj, validos))
        normal = guion_lotes.normalizar_lote(obj)
        self.assertEqual(normal["lineas"][0]["rotulo"], "Heo Seol-Jin")
        self.assertEqual(normal["lineas"][1]["rotulo"], "Park")
        self.assertNotIn("rotulo", normal["lineas"][2])

        cinco = {"lineas": [
            dict(obj["lineas"][0], paneles=[
                "P001", "P002", "P003", "P004", "P001",
            ]),
            obj["lineas"][1],
            obj["lineas"][2],
        ]}
        self.assertIn("entre 1 y 4", guion_lotes.validar_lote(cinco, validos))
        largo = {"lineas": [
            {"texto": "Uno", "paneles": ["P001"], "pausa": 0.25,
             "rotulo": "x" * 65},
            {"texto": "Dos", "paneles": ["P001"], "pausa": 0.25},
            {"texto": "Tres", "paneles": ["P001"], "pausa": 0.25},
        ]}
        self.assertIn("rótulo", guion_lotes.validar_lote(largo, {"P001"}))

    def test_fusionar_guion_preserves_rotulo_and_rejects_long(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            (root / "paginas").mkdir()
            self.create_grid_page(root / "paginas" / "001.png")
            self.run_script(cortar, "--proyecto", str(root))
            self.run_script(paneles, "--proyecto", str(root))
            panels = json.loads((root / "paneles.json").read_text(encoding="utf-8"))
            ids = [p["id"] for p in panels]
            lines = [
                {"texto": "Cuatro paneles", "paneles": ids[:4], "pausa": 0.55,
                 "rotulo": "  Heo   Seol-Jin "},
                {"texto": "Con caption", "paneles": [ids[0]], "pausa": 0.25,
                 "caption": {"texto": "Park"}},
                {"texto": "Sin rótulo", "paneles": [ids[1]], "pausa": 0.25},
            ]
            (root / "lotes").mkdir(exist_ok=True)
            (root / "lotes" / "lote_01.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8")
            self.run_script(fusionar_guion, "--proyecto", str(root))
            merged = json.loads((root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual(merged["lineas"][0]["rotulo"], "Heo Seol-Jin")
            self.assertEqual(len(merged["lineas"][0]["paneles"]), 4)
            self.assertEqual(merged["lineas"][1]["rotulo"], "Park")
            self.assertNotIn("rotulo", merged["lineas"][2])

            prior = (root / "guion.json").read_text(encoding="utf-8")
            lines[0]["rotulo"] = "x" * 65
            (root / "lotes" / "lote_01.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8")
            with self.assertRaises(SystemExit):
                self.run_script(fusionar_guion, "--proyecto", str(root))
            self.assertEqual((root / "guion.json").read_text(encoding="utf-8"), prior)

    def test_rotulo_overlay_and_four_panel_shots(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            meta = {f"P00{i}": {"pan": 0} for i in range(1, 5)}
            timeline = {
                "titulo": 0.5, "cierre": 0.5, "total": 3.0,
                "lineas": [{
                    "id": "L01", "inicio": 0.5, "fin": 2.5,
                    "texto": "Acción", "paneles": ["P001", "P002", "P003", "P004"],
                    "rotulo": {"texto": "Heo Seol-Jin", "posicion": "inferior_derecha",
                               "tamano": 0.06, "color": "#FFD93D"},
                }],
            }
            shots = render.build_shots(timeline, meta)
            self.assertEqual(len(shots), 3)
            self.assertEqual(shots[1]["paneles"], ["P001", "P002", "P003", "P004"])
            self.assertEqual(shots[1]["rotulo"]["texto"], "Heo Seol-Jin")
            self.assertEqual(shots[1]["rotulo"]["posicion"], "inferior_derecha")
            self.assertNotIn("rotulo", shots[0])
            self.assertNotIn("rotulo", shots[-1])

            normalizado = render.normalizar_rotulo({
                "texto": "  Park  ", "color": "rojo", "posicion": "rara",
                "tamano": 9,
            })
            self.assertEqual(normalizado, {
                "texto": "Park", "color": "#FFD93D",
                "posicion": "inferior_izquierda", "tamano": 0.055,
            })
            self.assertIsNone(render.normalizar_rotulo("   "))

            overlay = render.crear_overlay_rotulo(
                normalizado, 320, 180, str(root / "overlays"))
            self.assertTrue(overlay.endswith(".png"))
            self.assertEqual(overlay, render.crear_overlay_rotulo(
                normalizado, 320, 180, str(root / "overlays")))
            from PIL import Image

            with Image.open(overlay) as image:
                self.assertEqual(image.mode, "RGBA")
                self.assertEqual(image.size, (320, 180))
                self.assertGreater(image.getchannel("A").getextrema()[1], 0)

    def test_sfx_and_music_catalogs_build_ffmpeg_graph(self):
        def evaluar(valor, etiqueta):
            return render._volumen_0_1(valor, etiqueta)

        self.assertEqual(evaluar(0.3, "x"), 0.3)
        with self.assertRaises(SystemExit):
            evaluar(1.5, "x")

        cfg = {
            "_raiz": str(ROOT),
            "sfx": [
                {"en": 1.25, "archivo": "click.wav"},
                {"frame": 30, "archivo": "click.wav", "volumen": 0.5},
                {"en": 99.0, "archivo": "click.wav"},
                {"en": 0.1, "archivo": "no-existe.wav"},
            ],
        }
        cues = render.preparar_sfx(cfg, total=5.0, fps=10)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0]["inicio"], 1.25)
        self.assertEqual(cues[0]["volumen"], 0.25)
        self.assertEqual(cues[1]["inicio"], 3.0)
        self.assertEqual(cues[1]["volumen"], 0.5)
        self.assertTrue(cues[0]["archivo"].lower().endswith("click.wav"))

        with self.assertRaises(SystemExit):
            render.preparar_sfx({"_raiz": str(ROOT), "sfx": [{
                "en": 0.0, "archivo": "click.wav", "volumen": 1.5,
            }]}, total=5.0, fps=10)

        musica = render.preparar_musica({
            "_raiz": str(ROOT),
            "musica": {"situacion": "estudio", "volumen": 0.1,
                       "entrada": 0.5, "salida": 0.75},
        }, total=5.0)
        self.assertTrue(musica["archivo"].lower().endswith("2-am-debug-loop.mp3"))
        self.assertEqual((musica["volumen"], musica["usar_db"]), (0.1, False))
        self.assertEqual((musica["entrada"], musica["salida"]), (0.5, 0.75))
        self.assertTrue(musica["bucle"])

        por_db = render.preparar_musica({
            "_raiz": str(ROOT),
            "musica": {"archivo": "2-am-debug-loop.mp3", "volumen_db": -18,
                       "bucle": False},
        }, total=5.0)
        self.assertEqual((por_db["usar_db"], por_db["volumen_db"]), (True, -18.0))
        self.assertFalse(por_db["bucle"])

        legacy = render.preparar_musica({
            "_raiz": str(ROOT), "musica": "musica/bg.mp3", "musica_db": -22,
        }, total=5.0)
        self.assertIsNone(legacy)
        with tempfile.TemporaryDirectory() as temporary:
            legacy_root = Path(temporary)
            (legacy_root / "musica").mkdir()
            (legacy_root / "musica" / "bg.mp3").write_bytes(b"bg")
            legacy = render.preparar_musica({
                "_raiz": str(legacy_root), "musica": "musica/bg.mp3",
                "musica_db": -20,
            }, total=5.0)
            self.assertEqual(legacy["usar_db"], True)
            self.assertEqual(legacy["volumen_db"], -20.0)
            self.assertTrue(legacy["bucle"])
            self.assertTrue(legacy["archivo"].endswith("bg.mp3"))
        legacy_cadenas, legacy_entradas, _ = render.construir_grafo_audio(
            legacy, [], 5.0)
        self.assertIn("-stream_loop", legacy_entradas)
        self.assertIn("volume=-20.0dB", legacy_cadenas[1])
        self.assertIsNone(render.preparar_musica({"_raiz": str(ROOT)}, total=5.0))
        self.assertIsNone(render.preparar_musica({
            "_raiz": str(ROOT), "musica": {"situacion": "inexistente"},
        }, total=5.0))

        cadenas, entradas, mezclas = render.construir_grafo_audio(musica, cues, 5.0)
        self.assertIn("-stream_loop", entradas)
        self.assertEqual(len(mezclas), 4)
        unido = ";".join(cadenas)
        self.assertIn("sidechaincompress", unido)
        self.assertIn("adelay=delays=1250:all=1", unido)
        self.assertIn("adelay=delays=3000:all=1", unido)
        self.assertIn("volume=0.100", unido)
        self.assertIn("afade=t=in:st=0:d=0.500", unido)
        self.assertIn("afade=t=out:st=4.250:d=0.750", unido)

        sin_bucle, entradas_sin_bucle, _ = render.construir_grafo_audio(por_db, [], 5.0)
        self.assertNotIn("-stream_loop", entradas_sin_bucle)
        self.assertIn("volume=-18.0dB", sin_bucle[1])

        solo_sfx = render.construir_grafo_audio(None, cues, 5.0)
        self.assertEqual(solo_sfx[2], ["[1:a]", "[s0]", "[s1]"])
        self.assertEqual(render.construir_grafo_audio(None, [], 5.0), ([], [], []))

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
                    output.writeframes(tono_wav())
            music_dir = root / "musica"
            music_dir.mkdir()
            with wave.open(str(music_dir / "bg.wav"), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(48000)
                output.writeframes(tono_wav(segundos=0.5, frecuencia=220, amplitud=600))

            audio.modo_lineas(cfg, paths, {"lineas": lines})
            self.run_script(assets, "--proyecto", str(root))
            self.run_script(render, "--proyecto", str(root), "--escala", "1")

            report_path = next((root / "build" / "final").glob("*_render_report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "approved")
            self.assertEqual((report["width"], report["height"]), (320, 180))
            self.assertTrue(report["has_audio"])
            self.assertAlmostEqual(report["duration"], 2.5, delta=1 / 12)

    def test_catalog_sfx_music_and_rotulo_render_with_visual_review(self):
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
                "sfx": [
                    {"en": 0.6, "archivo": "click.wav", "volumen": 0.25},
                    {"frame": 18, "archivo": "beep.wav"},
                ],
                "musica": {
                    "situacion": "estudio", "volumen": 0.1,
                    "entrada": 0.2, "salida": 0.2,
                },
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
                {"id": "P002", "archivo": "001_001.jpg", "pagina": "001.jpg",
                 "w": 240, "h": 320},
            ]), encoding="utf-8")
            lines = [
                {"id": "L01", "texto": "Primera frase con rótulo",
                 "paneles": ["P001", "P002"], "pausa": 0.25,
                 "rotulo": "Heo Seol-Jin"},
                {"id": "L02", "texto": "Segunda frase", "paneles": ["P001"], "pausa": 0.25},
                {"id": "L03", "texto": "Tercera frase", "paneles": ["P002"], "pausa": 0.25},
            ]
            (root / "guion.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8")
            for index in range(1, 4):
                audio_path = Path(paths["voz"]) / f"L{index:02d}.wav"
                with wave.open(str(audio_path), "wb") as output:
                    output.setnchannels(1)
                    output.setsampwidth(2)
                    output.setframerate(48000)
                    output.writeframes(tono_wav())

            audio.modo_lineas(cfg, paths, {"lineas": lines})
            timeline = json.loads((root / "build" / "timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(timeline["lineas"][0]["rotulo"], "Heo Seol-Jin")
            self.assertEqual(len(timeline["lineas"][0]["paneles"]), 2)
            self.run_script(assets, "--proyecto", str(root))
            self.run_script(render, "--proyecto", str(root), "--escala", "1")

            final_dir = root / "build" / "final"
            report_path = next(final_dir.glob("*_render_report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "approved")
            self.assertAlmostEqual(report["duration"], 2.5, delta=1 / 12)
            visual_path = next(final_dir.glob("*_revision_visual.json"))
            visual = json.loads(visual_path.read_text(encoding="utf-8"))
            self.assertEqual(visual["schema"], "revision-visual/v1")
            self.assertEqual(visual["estado"], "sin_intervalos_sospechosos")
            self.assertEqual(visual["tramos"], [])
            self.assertTrue(list((root / "build" / "overlays").glob("rotulo_*.png")))

    def test_render_contains_sidechain_ducking_filter(self):
        source = (ROOT / "pipeline" / "render.py").read_text(encoding="utf-8")
        self.assertIn("sidechaincompress", source)
        self.assertIn("musica_db", source)
        self.assertIn("alimiter=limit=0.89", source)
        self.assertIn("level=disabled", source)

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

    def test_zero_intro_timeline_and_assets_skip_title_card(self):
        from comun import cargar_proyecto, dirs

        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = self.create_project(root)
            config["titulo_dur"] = 0.0
            config["cierre_dur"] = 0.5
            (root / "proyecto.json").write_text(json.dumps(config), encoding="utf-8")
            (root / "cortes").mkdir()
            image = Image.new("RGB", (240, 320), (40, 90, 150))
            ImageDraw.Draw(image).line((10, 10, 220, 310), fill="white", width=8)
            image.save(root / "cortes" / "001_001.jpg")
            (root / "paneles.json").write_text(json.dumps([
                {"id": "P001", "archivo": "001_001.jpg", "pagina": "001.jpg",
                 "w": 240, "h": 320},
            ]), encoding="utf-8")
            cfg = cargar_proyecto(str(root))
            paths = dirs(cfg)
            with wave.open(str(Path(paths["voz"]) / "L01.wav"), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(48000)
                output.writeframes(tono_wav())
            timeline = audio.modo_lineas(cfg, paths, {"lineas": [
                {"id": "L01", "texto": "Hola", "paneles": ["P001"], "pausa": 0.25},
            ]})
            self.assertEqual(timeline["titulo"], 0.0)
            self.assertAlmostEqual(timeline["lineas"][0]["inicio"], 0.0, places=3)
            self.run_script(assets, "--proyecto", str(root))
            self.assertFalse((root / "build" / "bg" / "_titulo.png").exists())
            self.assertTrue((root / "build" / "bg" / "_cierre.png").exists())
            meta = json.loads(
                (root / "build" / "paneles_meta.json").read_text(encoding="utf-8"))
            shots = render.build_shots(timeline, meta)
            self.assertEqual(shots[0]["panel"], "P001")
            self.assertFalse(any(shot["panel"] == "_titulo" for shot in shots))

    def test_assets_classifies_text_blank_and_splits_tall_panels(self):
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            cortes = root / "cortes"
            cortes.mkdir()
            art = Image.new("RGB", (300, 450), (80, 140, 190))
            draw = ImageDraw.Draw(art)
            for x in range(0, 300, 30):
                draw.rectangle((x, 40, x + 15, 410), fill=(200, 120, 60))
            art.save(cortes / "001_001.jpg")
            texto = Image.new("RGB", (300, 450), "white")
            draw = ImageDraw.Draw(texto)
            for k in range(5):
                draw.rectangle((40, 80 + k * 40, 260, 90 + k * 40), fill=(0, 0, 0))
            texto.save(cortes / "001_002.jpg")
            alto = Image.new("RGB", (300, 900), (40, 40, 60))
            draw = ImageDraw.Draw(alto)
            for k in range(9):
                draw.rectangle(
                    (0, k * 100, 299, k * 100 + 90),
                    fill=((60 + k * 20) % 255, (120 + k * 10) % 255, 160),
                )
            alto.save(cortes / "001_003.jpg")
            Image.new("RGB", (300, 450), "white").save(cortes / "001_004.jpg")
            (root / "paneles.json").write_text(json.dumps([
                {"id": "P001", "archivo": "001_001.jpg", "pagina": "001.jpg"},
                {"id": "P002", "archivo": "001_002.jpg", "pagina": "001.jpg"},
                {"id": "P003", "archivo": "001_003.jpg", "pagina": "001.jpg"},
                {"id": "P004", "archivo": "001_004.jpg", "pagina": "001.jpg"},
            ]), encoding="utf-8")
            self.run_script(assets, "--proyecto", str(root))
            meta = json.loads(
                (root / "build" / "paneles_meta.json").read_text(encoding="utf-8"))
            self.assertTrue(meta["P001"]["util"])
            self.assertEqual(meta["P001"]["tipo"], "arte")
            self.assertFalse(meta["P002"]["util"])
            self.assertEqual(meta["P002"]["tipo"], "texto")
            self.assertEqual(meta["P002"]["sustituto"], "P003")
            self.assertFalse(meta["P004"]["util"])
            self.assertEqual(meta["P004"]["tipo"], "blanco")
            self.assertEqual(meta["P004"]["sustituto"], "P003")
            partes = meta["P003"]["partes"]
            self.assertEqual(partes, ["P003_1", "P003_2"])
            for parte in partes:
                self.assertTrue(meta[parte]["util"])
                self.assertEqual(meta[parte]["parte_de"], "P003")
                self.assertLessEqual(meta[parte]["fg_h"], 180)
                self.assertTrue((root / "build" / "fg" / f"{parte}.png").is_file())
                self.assertTrue((root / "build" / "bg" / f"{parte}.png").is_file())

    def test_build_shots_substitutes_filters_and_expands_parts(self):
        meta = {
            "P001": {"util": True, "encuadre": "contain", "pan": 0},
            "P002": {"util": False, "sustituto": "P001", "encuadre": "contain", "pan": 0},
            "P003": {"util": True, "encuadre": "contain", "pan": 0},
            "P004": {"util": False, "sustituto": "P003", "encuadre": "contain", "pan": 0},
            "P005": {"util": True, "encuadre": "contain", "pan": 0,
                     "partes": ["P005_1", "P005_2"]},
            "P005_1": {"util": True, "parte_de": "P005"},
            "P005_2": {"util": True, "parte_de": "P005"},
        }
        timeline = {
            "titulo": 0.0, "cierre": 0.5, "total": 10.0,
            "lineas": [
                {"id": "L01", "inicio": 0.0, "fin": 1.0, "paneles": ["P002"]},
                {"id": "L02", "inicio": 1.0, "fin": 3.0, "paneles": ["P001", "P003"]},
                {"id": "L03", "inicio": 3.0, "fin": 5.0, "paneles": ["P004"]},
                {"id": "L04", "inicio": 5.0, "fin": 7.0, "paneles": ["P005"]},
            ],
        }
        shots = render.build_shots(timeline, meta)
        self.assertEqual(shots[0]["panel"], "P001")
        self.assertEqual(shots[1]["paneles"], ["P001", "P003"])
        self.assertEqual((shots[1]["start"], shots[1]["end"]), (1.0, 3.0))
        self.assertEqual(shots[2]["panel"], "P003")
        self.assertEqual([s["panel"] for s in shots[3:5]], ["P005_1", "P005_2"])
        self.assertEqual(shots[4]["end"], 9.5)
        self.assertEqual(shots[-1]["panel"], "_cierre")
        self.assertFalse(any(shot.get("panel") in {"P002", "P004"} for shot in shots))

    def test_collage_render_uses_staggered_entrance_and_motion(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("bg", "fg", "shots", "build"):
                (root / name).mkdir()
            for nombre, color in (("P001", (180, 60, 60)), ("P002", (60, 120, 180))):
                Image.new("RGB", (200, 300), color).save(root / "bg" / f"{nombre}.png")
                Image.new("RGB", (120, 90), color).save(root / "fg" / f"{nombre}.png")
            directories = {"bg": str(root / "bg"), "fg": str(root / "fg"),
                           "shots": str(root / "shots"), "build": str(root / "build")}
            meta = {
                "P001": {"util": True, "encuadre": "contain", "fg_w": 120, "fg_h": 90},
                "P002": {"util": True, "encuadre": "contain", "fg_w": 120, "fg_h": 90},
            }
            commands = []

            def fake_ffmpeg(command, _description):
                commands.append(command)
                Path(command[-1]).write_bytes(b"x" * 10001)

            with patch.object(render, "correr_ffmpeg", side_effect=fake_ffmpeg):
                render.render_shot(
                    {"paneles": ["P001", "P002"], "start": 0, "end": 1},
                    0, directories, meta, 160, 90, 240, 12,
                    {"crf": 20, "preset": "fast", "ancho": 320})
            command = commands[0]
            graph = command[command.index("-filter_complex") + 1]
            self.assertIn("zoompan=", graph)
            self.assertEqual(graph.count("fade=t=in"), 2)
            self.assertIn("st=0.000", graph)
            self.assertIn("st=0.140", graph)
            self.assertIn("clip((t-", graph)
            self.assertIn("overlay=x=", graph)
            self.assertIn("-frames:v", command)

    def test_voice_cleanup_adds_deesser_and_can_be_disabled(self):
        self.assertIn("deesser", audio.filtro_voz({}))
        self.assertEqual(audio.filtro_voz({"limpiar_voz": False}), "")
        self.assertEqual(
            audio.filtro_voz({"filtro_voz": "highpass=f=80"}), "highpass=f=80")
        calls = []

        def fake(_args, _description):
            calls.append(_args)

        with patch.object(audio, "correr_ffmpeg", side_effect=fake):
            audio.convertir_wav("entrada.wav", "salida.wav",
                                audio.FILTRO_VOZ_DEFECTO)
            self.assertIn("-af", calls[0])
            self.assertIn("deesser",
                          calls[0][calls[0].index("-af") + 1])
            audio.convertir_wav("entrada.wav", "salida.wav")
            self.assertNotIn("-af", calls[1])

    def test_hasta_truncates_timeline_and_build_shots(self):
        from compartido.workflow import validate_timeline

        timeline = {
            "schema": "local-timeline/v1",
            "titulo": 0.0, "cierre": 4.5, "total": 20.0,
            "lineas": [
                {"id": "L01", "texto": "a", "inicio": 0.0, "fin": 3.0,
                 "paneles": ["P001"]},
                {"id": "L02", "texto": "b", "inicio": 3.2, "fin": 8.0,
                 "paneles": ["P001"]},
                {"id": "L03", "texto": "c", "inicio": 8.2, "fin": 15.5,
                 "paneles": ["P001"]},
            ],
            "cues": [
                {"id": "L01", "start": 0.0, "end": 3.0},
                {"id": "L02", "start": 3.2, "end": 8.0},
                {"id": "L03", "start": 8.2, "end": 15.5},
            ],
        }
        recortada = render.recortar_timeline(timeline, 5.0)
        self.assertEqual(recortada["total"], 5.0)
        self.assertEqual(recortada["cierre"], 0.0)
        self.assertEqual(len(recortada["lineas"]), 2)
        self.assertEqual(recortada["lineas"][-1]["fin"], 5.0)
        self.assertEqual(validate_timeline(recortada), [])
        shots = render.build_shots(recortada, {
            "P001": {"util": True, "encuadre": "contain", "pan": 0}})
        self.assertEqual(shots[-1]["end"], 5.0)
        self.assertEqual(timeline["total"], 20.0)
        self.assertEqual(render.recortar_timeline(timeline, 25.0)["total"], 20.0)


if __name__ == "__main__":
    unittest.main()
