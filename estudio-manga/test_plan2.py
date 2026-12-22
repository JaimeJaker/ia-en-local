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

import aplicar_edicion
import assets
import audio
import audio_ambiente
import benchmark
import cortar
import continuar_capitulo
import donde
import editar_proyecto
import extraer_cbz
import fusionar_guion
import guion_lotes
import nuevo_proyecto
import paneles
import podar_paneles
import qa_capitulo
import render
import verificar_mp4
import verificar_aceptacion
import contratos
import guion
import memoria
import montaje
import validar_contratos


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

    def test_new_project_creates_general_contracts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.run_script(
                nuevo_proyecto,
                "--destino",
                str(root),
                "--serie",
                "Otra serie",
                "--capitulo",
                "12",
                "--personajes",
                "Ada, Bruno",
            )
            serie = json.loads((root / "serie.json").read_text(encoding="utf-8"))
            capitulo = json.loads((root / "capitulo.json").read_text(encoding="utf-8"))
            memoria = json.loads((root / "memoria.json").read_text(encoding="utf-8"))
            manifiesto = json.loads((root / "manifiesto.json").read_text(encoding="utf-8"))
            self.assertFalse(contratos.validar_serie(serie))
            self.assertFalse(contratos.validar_capitulo(capitulo))
            self.assertFalse(contratos.validar_memoria(memoria))
            self.assertFalse(contratos.validar_manifiesto(manifiesto))
            self.assertEqual(capitulo["numero"], 12)
            self.assertEqual([p["nombre"] for p in serie["personajes"]], ["Ada", "Bruno"])

    def test_contract_validates_line_with_three_panels_and_rejects_four(self):
        linea = {
            "schema": "manga-linea/v1",
            "id": "L01",
            "texto": "Ada encontró una pista mientras Bruno vigilaba la puerta.",
            "paneles": ["P001"],
            "pausa": 0.3,
        }
        self.assertFalse(contratos.validar_linea(linea))
        linea["paneles"] = ["P001", "P002", "P003"]
        self.assertFalse(contratos.validar_linea(linea))
        linea["paneles"].append("P004")
        self.assertIn("entre 1 y 3", " ".join(contratos.validar_linea(linea)))

    def test_contract_validates_scene_and_memory(self):
        escena = {
            "schema": "manga-escena/v1",
            "id": 1,
            "linea_inicio": "L01",
            "linea_fin": "L05",
            "personajes": ["Ada"],
            "lugar": "Estación",
            "conflicto": "Una pista desaparece",
            "acciones": ["Buscar"],
            "consecuencia": "La búsqueda continúa",
            "animo": "suspense",
        }
        memoria = {
            "schema": "manga-memoria/v1",
            "serie": "Otra serie",
            "memoria_corta": {},
            "memoria_capitulo": {},
            "memoria_serie": {},
        }
        self.assertFalse(contratos.validar_escena(escena))
        self.assertFalse(contratos.validar_memoria(memoria))

    def test_short_chapter_and_series_memory_build_compact_context(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            mem = memoria.cargar_memoria(str(root), "Prueba")
            lineas = [
                {
                    "id": "L01",
                    "texto": "Ada encontró una pista junto a la estación.",
                    "paneles": ["P001"],
                    "pausa": 0.3,
                    "personajes": ["Ada"],
                    "hechos": ["Ada encontró una pista"],
                },
                {
                    "id": "L02",
                    "texto": "Bruno decidió vigilar la puerta trasera.",
                    "paneles": ["P002"],
                    "pausa": 0.3,
                    "rotulo": "Bruno",
                },
            ]
            memoria.actualizar_memoria_corta(mem, lineas)
            memoria.actualizar_memoria_capitulo(mem, lineas)
            memoria.actualizar_memoria_serie(mem)
            memoria.guardar_memoria(str(root), mem)

            cargada = memoria.cargar_memoria(str(root), "Prueba")
            contexto = memoria.contexto_para_prompt(cargada)
            self.assertIn("Ada encontró una pista", contexto)
            self.assertIn("Bruno", contexto)
            self.assertIn(
                "Ada encontró una pista",
                cargada["memoria_serie"]["hechos_confirmados"],
            )

    def test_imported_series_memory_reaches_next_chapter(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            origen = root / "cap1"
            destino = root / "cap2"
            origen.mkdir()
            destino.mkdir()
            self.create_project(origen)
            cfg2 = self.create_project(destino)
            cfg2["capitulo"] = 2
            (destino / "proyecto.json").write_text(json.dumps(cfg2), encoding="utf-8")

            mem_origen = memoria.cargar_memoria(str(origen), "Prueba")
            mem_origen["memoria_serie"]["hechos_confirmados"] = ["Ada encontró la pista"]
            mem_origen["memoria_serie"]["hilos_abiertos"] = ["La puerta trasera sigue vigilada"]
            mem_origen["hilos_abiertos"] = ["La puerta trasera sigue vigilada"]
            mem_origen["memoria_capitulo"]["resumen"] = "Ada encontró una pista en la estación."
            mem_origen["memoria_capitulo"]["personajes"] = ["Ada", "Bruno"]
            memoria.guardar_memoria(str(origen), mem_origen)

            heredada = memoria.importar_desde(str(origen), str(destino))
            contexto = memoria.contexto_para_prompt(heredada)
            self.assertIn("Ada encontró la pista", contexto)
            self.assertIn("puerta trasera", contexto)
            self.assertIn("Ada encontró una pista", contexto)

    def test_series_memory_import_rejects_cross_series_context(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            origen = root / "serie_a"
            destino = root / "serie_b"
            origen.mkdir()
            destino.mkdir()
            cfg_origen = self.create_project(origen)
            cfg_origen["serie"] = "Serie A"
            (origen / "proyecto.json").write_text(
                json.dumps(cfg_origen), encoding="utf-8"
            )
            cfg_destino = self.create_project(destino)
            cfg_destino["serie"] = "Serie B"
            (destino / "proyecto.json").write_text(
                json.dumps(cfg_destino), encoding="utf-8"
            )
            memoria.guardar_memoria(
                str(origen),
                {**memoria.memoria_vacia("Serie A"),
                 "memoria_serie": {"hechos_confirmados": ["Solo de A"],
                                   "hilos_abiertos": [], "arcos": []}},
            )
            with self.assertRaisesRegex(SystemExit, "series distintas"):
                memoria.importar_desde(str(origen), str(destino))
            actual = memoria.cargar_memoria(str(destino), "Serie B")
            self.assertEqual(actual["memoria_serie"]["hechos_confirmados"], [])

    def test_continue_chapter_copies_series_context_without_chapter_assets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            origen = root / "Serie A" / "Capitulo 1"
            destino = root / "Serie A" / "Capitulo 2"
            origen.mkdir(parents=True)
            cfg = self.create_project(origen)
            cfg.update({
                "serie": "Serie A",
                "capitulo": 1,
                "musica": [{"en_linea": "L01", "situacion": "suspense"}],
                "sfx": [{"en_linea": "L01", "archivo": "click.wav"}],
            })
            (origen / "proyecto.json").write_text(json.dumps(cfg), encoding="utf-8")
            nuevo_proyecto.crear_contratos(
                str(origen), "Serie A", 1, personajes="Ada, Bruno"
            )
            resumen_dir = origen / "build" / "final"
            resumen_dir.mkdir(parents=True)
            resumen_path = resumen_dir / "Serie_A_cap01_resumen_qa.json"
            resumen_path.write_text(json.dumps({
                "schema": "manga-final-summary/v1",
                "estado": "qa_tecnico_aprobado",
            }), encoding="utf-8")
            manifiesto = json.loads(
                (origen / "manifiesto.json").read_text(encoding="utf-8")
            )
            manifiesto["etapas"]["final"] = {
                "estado": "ok",
                "resumen": str(resumen_path),
            }
            (origen / "manifiesto.json").write_text(
                json.dumps(manifiesto), encoding="utf-8"
            )
            glossary = {"canonicos": {"Ada": "Ada"}}
            (origen / "glosario_serie.json").write_text(
                json.dumps(glossary), encoding="utf-8"
            )
            mem = memoria.memoria_vacia("Serie A")
            mem["memoria_serie"]["hechos_confirmados"] = ["Ada encontró una pista"]
            mem["memoria_capitulo"]["resumen"] = "Ada encontró una pista."
            mem["memoria_capitulo"]["personajes"] = ["Ada"]
            memoria.guardar_memoria(str(origen), mem)
            (origen / "paginas").mkdir()
            (origen / "paginas" / "001.jpg").write_bytes(b"origen")

            resultado = continuar_capitulo.crear_siguiente(str(origen), str(destino))
            cfg_nuevo = json.loads((destino / "proyecto.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg_nuevo["capitulo"], 2)
            self.assertEqual(cfg_nuevo["fps"], cfg["fps"])
            self.assertNotIn("musica", cfg_nuevo)
            self.assertNotIn("sfx", cfg_nuevo)
            self.assertEqual(
                json.loads((destino / "serie.json").read_text(encoding="utf-8")),
                json.loads((origen / "serie.json").read_text(encoding="utf-8")),
            )
            self.assertEqual(
                json.loads((destino / "glosario_serie.json").read_text(encoding="utf-8")),
                glossary,
            )
            mem_nueva = memoria.cargar_memoria(str(destino), "Serie A")
            self.assertEqual(
                mem_nueva["memoria_serie"]["hechos_confirmados"],
                ["Ada encontró una pista"],
            )
            self.assertEqual(mem_nueva["contexto_anterior"]["capitulo"], 1)
            self.assertFalse((destino / "paginas" / "001.jpg").exists())
            self.assertEqual(resultado["capitulo"], 2)
            with self.assertRaisesRegex(SystemExit, "no está vacío"):
                continuar_capitulo.crear_siguiente(str(origen), str(destino))

    def test_benchmark_aggregates_final_summaries_by_series(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cases = [
                ("Serie A", 1, 45.0, 9.0, "qa_tecnico_aprobado"),
                ("Serie A", 2, 60.0, 12.0, "requiere_revision_visual"),
                ("Serie B", 1, 30.0, 6.0, "rechazado"),
            ]
            for serie, capitulo, duracion, render_s, estado in cases:
                ruta = root / serie / f"capitulo-{capitulo}" / "build" / "final"
                ruta.mkdir(parents=True)
                (ruta / "video_resumen_qa.json").write_text(json.dumps({
                    "schema": "manga-final-summary/v1",
                    "estado": estado,
                    "serie": serie,
                    "capitulo": capitulo,
                    "video": str(ruta / "video.mp4"),
                    "duracion_s": duracion,
                    "tiempo_render_s": render_s,
                    "lineas_narradas": 10,
                    "audio": {"segmentos_musica": 2, "sfx": 3},
                    "revision_visual": {"tramos_sospechosos": 1},
                    "qa_tecnico": {
                        "estado": "failed" if estado == "rechazado" else "approved",
                        "hallazgos": [],
                    },
                }), encoding="utf-8")
            informe = benchmark.crear_benchmark(str(root))
            self.assertEqual(informe["metricas"]["capitulos"], 3)
            self.assertEqual(informe["metricas"]["qa_tecnico_aprobado"], 2)
            self.assertEqual(informe["series"]["Serie A"]["capitulos"], 2)
            self.assertEqual(informe["metricas"]["sfx"], 9)
            self.assertEqual(informe["metricas"]["duracion_media_s"], 45.0)
            self.assertAlmostEqual(
                informe["metricas"]["qa_tecnico_aprobado_pct"], 200 / 3, places=1)
            self.assertAlmostEqual(
                informe["metricas"]["factor_tiempo_real_medio"], 0.2, places=4)

    def test_glossary_normalizes_aliases_before_script_validation(self):
        glosario = {
            "canonicos": {
                "Lee Myoung-jun": "Lee Myeong-jun",
                "Hyundo": "Hyeondo",
            },
            "aliases": {
                "Yoon Garam": ["Garam", "la desertora norcoreana"],
            },
        }
        texto = "Garam se encontró con Lee Myoung-jun en el Grupo Hyundo."
        canonico = guion.texto_canonico(texto, glosario)
        self.assertIn("Yoon Garam", canonico)
        self.assertIn("Lee Myeong-jun", canonico)
        self.assertIn("Hyeondo", canonico)

    def test_script_validation_rejects_part_and_vignette_descriptions(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            (root / "guion.json").write_text(json.dumps({
                "serie": "Prueba",
                "capitulo": 1,
                "lineas": [
                    {
                        "id": "L01",
                        "texto": "Parte 1: en la imagen se ve a Ada cerrar la puerta.",
                        "paneles": ["P001"],
                        "pausa": 0.3,
                    }
                ],
            }), encoding="utf-8")
            errores, avisos, _ = guion.validar_guion(str(root))
            self.assertTrue(errores)
            self.assertTrue(any("Parte 1" in error for error in errores))
            self.assertTrue(any("viñeta" in error for error in errores))

    def test_script_approval_hash_changes_when_script_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cfg = self.create_project(root)
            (root / "guion.json").write_text(json.dumps({
                "serie": "Prueba",
                "capitulo": 1,
                "lineas": [
                    {
                        "id": "L01",
                        "texto": "Ada encontró una pista junto a la puerta.",
                        "paneles": ["P001"],
                        "pausa": 0.3,
                    }
                ],
            }), encoding="utf-8")
            resultado = guion.aprobar_guion(str(root))
            aprobado, _ = guion.verificar_aprobacion(str(root))
            self.assertTrue(aprobado)
            with open(root / "guion.json", "w", encoding="utf-8") as handle:
                json.dump({
                    "serie": "Prueba",
                    "capitulo": 1,
                    "lineas": [
                        {
                            "id": "L01",
                            "texto": "Ada abrió la puerta para seguir la pista.",
                            "paneles": ["P001"],
                            "pausa": 0.3,
                        }
                    ],
                }, handle)
            aprobado, motivo = guion.verificar_aprobacion(str(root))
            self.assertFalse(aprobado)
            self.assertIn("cambió", motivo)

    def test_montaje_allows_three_panels_and_rejects_panel_without_art(self):
        timeline = {
            "titulo": 0.0,
            "cierre": 0.0,
            "total": 8.0,
            "lineas": [
                {"id": "L01", "texto": "Una acción.", "paneles": ["P001", "P002", "P003"],
                 "inicio": 0.0, "fin": 3.0},
                {"id": "L02", "texto": "Otro plano.", "paneles": ["P004"],
                 "inicio": 3.0, "fin": 6.0},
            ],
        }
        meta = {
            "P001": {"util": True, "encuadre": "contain"},
            "P002": {"util": True, "encuadre": "contain"},
            "P003": {"util": True, "encuadre": "contain"},
            "P004": {"util": False, "tipo": "texto", "encuadre": "contain"},
        }
        resultado = montaje.analizar_montaje(timeline, meta)
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["metricas"]["tres_imagenes"], 1)
        self.assertTrue(any("sin arte" in error for error in resultado["errores"]))
        self.assertEqual(montaje.pasos_montaje(timeline)[0]["modo"], "simultaneo")

    def test_montaje_sequences_legacy_lines_with_more_than_three_panels(self):
        resultado = montaje.analizar_montaje({
            "lineas": [{
                "id": "L01", "paneles": ["P001", "P002", "P003", "P004"],
                "inicio": 0.0, "fin": 4.0,
            }],
        }, {f"P00{i}": {"util": True} for i in range(1, 5)})
        self.assertTrue(resultado["ok"], resultado["errores"])
        self.assertEqual(resultado["metricas"]["lineas_secuenciales"], 1)
        paso = montaje.pasos_montaje({
            "lineas": [{
                "id": "L01", "paneles": ["P001", "P002", "P003", "P004"],
                "inicio": 0.0, "fin": 4.0,
            }],
        })[0]
        self.assertEqual(paso["modo"], "secuencial")
        self.assertTrue(all(
            len(grupo) <= contratos.MAX_PANELES_SIMULTANEOS
            for grupo in paso["grupos"]
        ))

    def test_montaje_allows_two_simultaneous_and_flags_repetition(self):
        timeline = {
            "titulo": 0.0,
            "cierre": 0.0,
            "total": 8.0,
            "lineas": [
                {"id": "L01", "texto": "Ada mira la puerta.", "paneles": ["P001", "P002"],
                 "inicio": 0.0, "fin": 4.0},
                {"id": "L02", "texto": "Ada sigue mirando.", "paneles": ["P001", "P002"],
                 "inicio": 4.0, "fin": 8.0},
            ],
        }
        meta = {
            "P001": {"util": True, "encuadre": "contain"},
            "P002": {"util": True, "encuadre": "contain"},
        }
        resultado = montaje.analizar_montaje(timeline, meta)
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["metricas"]["dos_imagenes"], 2)
        self.assertEqual(resultado["metricas"]["paneles_repetidos"], 1)
        pasos = montaje.pasos_montaje(timeline)
        self.assertEqual(pasos[0]["modo"], "simultaneo")
        self.assertEqual(pasos[0]["paneles"], ["P001", "P002"])

    def test_render_build_shots_allows_three_panels_simultaneously(self):
        timeline = {
            "titulo": 0.0,
            "cierre": 0.0,
            "total": 6.0,
            "lineas": [
                {"id": "L01", "texto": "Tres acciones.", "paneles": ["P001", "P002", "P003"],
                 "inicio": 0.0, "fin": 6.0},
            ],
        }
        meta = {
            "P001": {"util": True, "encuadre": "contain"},
            "P002": {"util": True, "encuadre": "contain"},
            "P003": {"util": True, "encuadre": "contain"},
        }
        shots = render.build_shots(timeline, meta)
        self.assertEqual(shots[0]["paneles"], ["P001", "P002", "P003"])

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
            {"texto": "Tres", "paneles": ["P001"], "pausa": 0.6},
        ]}
        self.assertIn("0.2 y 0.5", guion_lotes.validar_lote(obj, {"P001"}))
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
                with patch.object(
                    guion_lotes, "pedir", return_value=(response, 0.1)
                ) as pedir:
                    self.run_script(guion_lotes, "--proyecto", str(root))
            self.assertEqual(pedir.call_args.args[0], guion_lotes.DEFAULT_URL)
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
        audio.validar_duracion_linea("L01", 1.5)
        with self.assertRaisesRegex(SystemExit, "al menos 1.5s"):
            audio.validar_duracion_linea("L01", 1.499)
        with tempfile.TemporaryDirectory() as temporary:
            invalid_wav = Path(temporary) / "invalid.wav"
            invalid_wav.write_bytes(b"not a wav file")
            with self.assertRaisesRegex(SystemExit, "Audio WAV inválido"):
                audio.leer_frames(str(invalid_wav))

        silencio = b"\x00\x00" * 24000
        recortado = audio.recortar_silencio(
            silencio + tono_wav(segundos=1.6) + silencio)
        segundos = len(recortado) / (2 * 48000)
        self.assertGreater(segundos, 1.5)
        self.assertLess(segundos, 1.8)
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
            with self.assertRaisesRegex(SystemExit, "al menos 1.5s"):
                audio.modo_lineas(cfg, paths, {"lineas": [
                    {"id": "L01", "texto": "Hola", "paneles": ["P001"], "pausa": 0.25},
                ]})
            with wave.open(str(Path(paths["voz"]) / "L01.wav"), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(48000)
                output.writeframes(silencio + tono_wav(segundos=1.6) + silencio)
            timeline = audio.modo_lineas(cfg, paths, {"lineas": [
                {"id": "L01", "texto": "Hola", "paneles": ["P001"], "pausa": 0.25},
            ]})
            dur = timeline["lineas"][0]["dur"]
            self.assertGreater(dur, 1.5)
            self.assertLess(dur, 1.8)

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
            self.assertGreaterEqual(cue["volumen"], 0.12)
            self.assertLessEqual(cue["volumen"], 0.18)
        anteriores = [cue["en"] for cue in sfx]
        self.assertEqual(anteriores, sorted(anteriores))
        for a, b in zip(anteriores, anteriores[1:]):
            self.assertGreaterEqual(b - a, 12.0)
        self.assertIn("impact_glass_001.wav",
                      [cue["archivo"] for cue in sfx])
        self.assertEqual(audio_ambiente.elegir_musica(
            [""], pistas, situacion="suspense")[1], "suspense")

    def test_audio_ambiente_only_proposes_sfx_for_real_actions(self):
        timeline = {
            "total": 40.0,
            "lineas": [
                {"id": "L01", "texto": "El cristal estaba junto a la ventana.",
                 "inicio": 4.0, "fin": 8.0},
                {"id": "L02", "texto": "El protagonista guardó el libro.",
                 "inicio": 18.0, "fin": 22.0},
                {"id": "L03", "texto": "El cristal de la ventana estalló.",
                 "inicio": 32.0, "fin": 36.0},
            ],
        }
        efectos = audio_ambiente.cargar_catalogo_sfx()
        propuesta = audio_ambiente.elegir_sfx(timeline, efectos)
        self.assertEqual(len(propuesta), 1)
        self.assertEqual(propuesta[0]["en_linea"], "L03")
        self.assertEqual(propuesta[0]["archivo"], "impact_glass_001.wav")
        self.assertLessEqual(propuesta[0]["volumen"], 0.18)

        sin_acciones = {
            "total": 30.0,
            "lineas": [
                {"id": "L01", "texto": "La puerta y el teléfono seguían allí.",
                 "inicio": 4.0, "fin": 8.0},
                {"id": "L02", "texto": "Recordó el libro y las monedas.",
                 "inicio": 20.0, "fin": 24.0},
            ],
        }
        self.assertEqual(audio_ambiente.elegir_sfx(sin_acciones, efectos), [])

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

    def test_batch_accepts_two_panels_and_rotulo(self):
        validos = {"P001", "P002", "P003", "P004"}
        obj = {"lineas": [
            {"texto": "Uno", "paneles": ["P001", "P002"],
             "pausa": 0.45, "rotulo": "  Heo   Seol-Jin "},
            {"texto": "Dos", "paneles": ["P001"], "pausa": 0.25,
             "caption": {"texto": "Park"}},
            {"texto": "Tres", "paneles": ["P002"], "pausa": 0.25},
        ]}
        self.assertIsNone(guion_lotes.validar_lote(obj, validos))
        normal = guion_lotes.normalizar_lote(obj)
        self.assertEqual(normal["lineas"][0]["rotulo"], "Heo Seol-Jin")
        self.assertEqual(normal["lineas"][1]["rotulo"], "Park")
        self.assertNotIn("rotulo", normal["lineas"][2])

        tres = {"lineas": [
            dict(obj["lineas"][0], paneles=["P001", "P002", "P003"]),
            obj["lineas"][1],
            obj["lineas"][2],
        ]}
        self.assertIsNone(guion_lotes.validar_lote(tres, validos))
        cuatro = {"lineas": [
            dict(obj["lineas"][0], paneles=["P001", "P002", "P003", "P004"]),
            obj["lineas"][1],
            obj["lineas"][2],
        ]}
        self.assertIn("entre 1 y 3", guion_lotes.validar_lote(cuatro, validos))
        pausa_larga = {"lineas": [
            dict(obj["lineas"][0], pausa=0.55),
            obj["lineas"][1],
            obj["lineas"][2],
        ]}
        self.assertIn("0.2 y 0.5", guion_lotes.validar_lote(pausa_larga, validos))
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
                {"texto": "Dos paneles", "paneles": ids[:2], "pausa": 0.45,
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
            self.assertEqual(len(merged["lineas"][0]["paneles"]), 2)
            self.assertEqual(merged["lineas"][1]["rotulo"], "Park")
            self.assertNotIn("rotulo", merged["lineas"][2])
            self.assertNotIn("parte", merged)

            prior = (root / "guion.json").read_text(encoding="utf-8")
            lines[0]["paneles"] = ids[:3]
            (root / "lotes" / "lote_01.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8")
            self.run_script(fusionar_guion, "--proyecto", str(root))
            merged = json.loads((root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual(len(merged["lineas"][0]["paneles"]), 3)
            prior = (root / "guion.json").read_text(encoding="utf-8")

            lines[0]["paneles"] = ids[:4]
            (root / "lotes" / "lote_01.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8")
            with self.assertRaises(SystemExit):
                self.run_script(fusionar_guion, "--proyecto", str(root))
            self.assertEqual((root / "guion.json").read_text(encoding="utf-8"), prior)

            lines[0]["paneles"] = ids[:2]
            lines[0]["rotulo"] = "x" * 65
            (root / "lotes" / "lote_01.json").write_text(
                json.dumps({"lineas": lines}), encoding="utf-8")
            with self.assertRaises(SystemExit):
                self.run_script(fusionar_guion, "--proyecto", str(root))
            self.assertEqual((root / "guion.json").read_text(encoding="utf-8"), prior)

    def test_rotulo_overlay_and_sequential_shots_max_three(self):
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
            self.assertEqual(len(shots), 4)
            self.assertEqual(shots[1]["paneles"], ["P001", "P002"])
            self.assertEqual(shots[2]["paneles"], ["P003", "P004"])
            self.assertEqual((shots[1]["start"], shots[1]["end"]), (0.5, 1.5))
            self.assertEqual((shots[2]["start"], shots[2]["end"]), (1.5, 2.5))
            for shot in shots:
                self.assertLessEqual(
                    len(shot.get("paneles", [])), contratos.MAX_PANELES_SIMULTANEOS)
            for shot in (shots[1], shots[2]):
                self.assertEqual(shot["rotulo"]["texto"], "Heo Seol-Jin")
                self.assertEqual(shot["rotulo"]["posicion"], "inferior_derecha")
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
                    output.writeframes(tono_wav(segundos=1.6))
            music_dir = root / "musica"
            music_dir.mkdir()
            with wave.open(str(music_dir / "bg.wav"), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(48000)
                output.writeframes(tono_wav(segundos=0.5, frecuencia=220, amplitud=600))

            timeline = audio.modo_lineas(cfg, paths, {"lineas": lines})
            self.run_script(assets, "--proyecto", str(root))
            self.run_script(render, "--proyecto", str(root), "--escala", "0.5")
            draft_dir = root / "build" / "borrador"
            draft_report = json.loads(next(
                draft_dir.glob("*_render_report.json")
            ).read_text(encoding="utf-8"))
            self.assertEqual(draft_report["stage"], "borrador")
            self.assertEqual((draft_report["width"], draft_report["height"]), (160, 90))
            self.assertTrue((draft_dir / "Prueba_cap01_borrador.mp4").is_file())
            self.run_script(render, "--proyecto", str(root), "--escala", "1")

            report_path = next((root / "build" / "final").glob("*_render_report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "approved")
            self.assertEqual((report["width"], report["height"]), (320, 180))
            self.assertTrue(report["has_audio"])
            self.assertAlmostEqual(report["duration"], timeline["total"], delta=1 / 12)
            resumen = json.loads(next(
                (root / "build" / "final").glob("*_resumen_qa.json")
            ).read_text(encoding="utf-8"))
            self.assertEqual(resumen["schema"], "manga-final-summary/v1")
            self.assertEqual(resumen["estado"], "qa_tecnico_aprobado")
            self.assertGreater(resumen["tiempo_render_s"], 0)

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
                    output.writeframes(tono_wav(segundos=1.6))

            timeline = audio.modo_lineas(cfg, paths, {"lineas": lines})
            timeline = json.loads((root / "build" / "timeline.json").read_text(encoding="utf-8"))
            self.assertEqual(timeline["lineas"][0]["rotulo"], "Heo Seol-Jin")
            self.assertEqual(len(timeline["lineas"][0]["paneles"]), 2)
            self.run_script(assets, "--proyecto", str(root))
            self.run_script(render, "--proyecto", str(root), "--escala", "1")

            final_dir = root / "build" / "final"
            report_path = next(final_dir.glob("*_render_report.json"))
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "approved")
            self.assertAlmostEqual(report["duration"], timeline["total"], delta=1 / 12)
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

    def test_prompt_and_skill_teach_general_manga_editing(self):
        skill = (
            ROOT.parent / ".opencode" / "skills" / "estudio-manga" / "SKILL.md"
        ).read_text(encoding="utf-8")
        prompt = (ROOT / "prompts" / "lote.md").read_text(encoding="utf-8")
        plantilla = guion_lotes.PLANTILLA

        for texto in (skill, prompt, plantilla):
            for regla in (
                "Acción",
                "Drama",
                "Misterio",
                "collage",
                "conector",
                "partid",
                "rotulo",
            ):
                if texto is plantilla:
                    continue
                self.assertIn(regla.lower(), texto.lower())
        self.assertIn("Mal vs Bien", prompt)
        self.assertIn("glosario_serie.json", skill)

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

    def test_final_render_gate_requires_visual_approval_and_current_sources(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.create_project(root)
            (root / "guion.json").write_text(
                json.dumps({"lineas": [{"id": "L01", "texto": "Inicio."}]}),
                encoding="utf-8",
            )
            (root / "manifiesto.json").write_text(json.dumps({
                "schema": "manga-manifiesto/v1",
                "serie": "Prueba",
                "capitulo": 1,
                "etapas": {"borrador": {"estado": "pendiente"}},
            }), encoding="utf-8")
            (root / "build").mkdir()
            (root / "build" / "timeline.json").write_text(
                json.dumps({"total": 1.0, "lineas": []}), encoding="utf-8"
            )
            with patch.object(render, "validate_timeline", return_value=[]):
                with self.assertRaisesRegex(SystemExit, "Render final bloqueado"):
                    self.run_script(render, "--proyecto", str(root))

            draft_dir = root / "build" / "borrador"
            draft_dir.mkdir(parents=True, exist_ok=True)
            video = draft_dir / "Prueba_cap01_borrador.mp4"
            video.write_bytes(b"video aprobado")
            video_sha = qa_capitulo._sha256(video)
            render_report = draft_dir / "Prueba_cap01_borrador_render_report.json"
            render_report.write_text(json.dumps({
                "video": str(video),
                "stage": "borrador",
                "status": "approved",
                "deep": True,
                "video_sha256": video_sha,
            }), encoding="utf-8")
            visual_report = draft_dir / "Prueba_cap01_borrador_revision_visual.json"
            visual_report.write_text(json.dumps({
                "schema": "revision-visual/v1",
                "video": str(video),
                "estado": "revisado",
                "tramos": [{"id": "T01"}],
                "video_sha256": video_sha,
            }), encoding="utf-8")

            permitido, motivo = qa_capitulo.verificar_borrador_aprobado(str(root))
            self.assertFalse(permitido)
            self.assertIn("no aprobado", motivo)
            with patch.object(qa_capitulo, "verificar_aceptacion",
                              return_value={"ok": True, "errores": []}):
                with self.assertRaisesRegex(SystemExit, "confirmar-visual"):
                    qa_capitulo.aprobar_borrador(str(root))
                qa_capitulo.aprobar_borrador(
                    str(root), confirmar_visual=True,
                )

            permitido, _ = qa_capitulo.verificar_borrador_aprobado(str(root))
            self.assertTrue(permitido)
            (root / "guion.json").write_text(
                json.dumps({"lineas": [{"id": "L01", "texto": "Cambio."}]}),
                encoding="utf-8",
            )
            permitido, motivo = qa_capitulo.verificar_borrador_aprobado(str(root))
            self.assertFalse(permitido)
            self.assertIn("cambiaron los archivos fuente", motivo)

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
                output.writeframes(tono_wav(segundos=1.5))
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
            for nombre, color in (
                ("P001", (180, 60, 60)),
                ("P002", (60, 120, 180)),
                ("P003", (60, 150, 90)),
            ):
                Image.new("RGB", (200, 300), color).save(root / "bg" / f"{nombre}.png")
                Image.new("RGB", (120, 90), color).save(root / "fg" / f"{nombre}.png")
            directories = {"bg": str(root / "bg"), "fg": str(root / "fg"),
                           "shots": str(root / "shots"), "build": str(root / "build")}
            meta = {
                "P001": {"util": True, "encuadre": "contain", "fg_w": 120, "fg_h": 90},
                "P002": {"util": True, "encuadre": "contain", "fg_w": 120, "fg_h": 90},
                "P003": {"util": True, "encuadre": "contain", "fg_w": 120, "fg_h": 90},
            }
            commands = []

            def fake_ffmpeg(command, _description):
                commands.append(command)
                Path(command[-1]).write_bytes(b"x" * 10001)

            with patch.object(render, "correr_ffmpeg", side_effect=fake_ffmpeg):
                render.render_shot(
                    {"paneles": ["P001", "P002", "P003"], "start": 0, "end": 1},
                    0, directories, meta, 160, 90, 240, 12,
                    {"crf": 20, "preset": "fast", "ancho": 320})
            command = commands[0]
            graph = command[command.index("-filter_complex") + 1]
            self.assertIn("zoompan=", graph)
            self.assertEqual(graph.count("fade=t=in"), 3)
            self.assertIn("st=0.000", graph)
            self.assertIn("st=0.140", graph)
            self.assertIn("st=0.280", graph)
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

    def test_editar_proyecto_guion_operations_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.create_project(root)
            (root / "paneles.json").write_text(
                json.dumps([
                    {"id": "P001"}, {"id": "P002"},
                    {"id": "P003"}, {"id": "P004"},
                ]),
                encoding="utf-8",
            )
            (root / "guion.json").write_text(
                json.dumps({
                    "serie": "Prueba",
                    "capitulo": 1,
                    "parte": 1,
                    "lineas": [
                        {"id": "L01", "texto": "Yun Gar Ram entra.", "paneles": ["P001"], "pausa": 0.3},
                        {"id": "L02", "texto": "Luego mira a Yun Gar Ram.", "paneles": ["P002", "P003"], "pausa": 0.4},
                    ],
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            self.run_script(
                editar_proyecto, "editar-linea",
                "--proyecto", str(root), "--id", "L01",
                "--paneles", "P001,P002", "--pausa", "0.5",
                "--rotulo", "Yun Gar Ram", "--emocion", "tension",
            )
            self.run_script(
                editar_proyecto, "reemplazar-nombre",
                "--proyecto", str(root), "--buscar", "Yun Gar Ram", "--poner", "Yoon Garam",
            )
            guion = json.loads((root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual(guion["lineas"][0]["texto"], "Yoon Garam entra.")
            self.assertEqual(guion["lineas"][0]["rotulo"], "Yoon Garam")
            self.assertEqual(guion["lineas"][0]["emocion"], "tension")
            self.assertEqual(guion["lineas"][0]["paneles"], ["P001", "P002"])
            self.assertEqual(guion["lineas"][1]["texto"], "Luego mira a Yoon Garam.")

            self.run_script(
                editar_proyecto, "dividir-linea",
                "--proyecto", str(root), "--id", "L02",
                "--texto1", "Parte uno.", "--paneles1", "P002",
                "--texto2", "Parte dos.", "--paneles2", "P003",
            )
            guion = json.loads((root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual([ln["id"] for ln in guion["lineas"]], ["L01", "L02", "L03"])
            self.assertEqual(guion["lineas"][0]["paneles"], ["P001", "P002"])

            self.run_script(
                editar_proyecto, "unir-lineas",
                "--proyecto", str(root), "--id1", "L02", "--id2", "L03",
            )
            guion = json.loads((root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual([ln["id"] for ln in guion["lineas"]], ["L01", "L02"])
            self.assertEqual(guion["lineas"][1]["texto"], "Parte uno. Parte dos.")
            self.assertEqual(guion["lineas"][1]["paneles"], ["P002", "P003"])

            with self.assertRaises(SystemExit):
                self.run_script(
                    editar_proyecto, "editar-linea",
                    "--proyecto", str(root), "--id", "L01", "--paneles", "P999",
                )
            self.run_script(
                editar_proyecto, "editar-linea",
                "--proyecto", str(root), "--id", "L01",
                "--paneles", "P001,P002,P003",
            )
            guion = json.loads((root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual(guion["lineas"][0]["paneles"], ["P001", "P002", "P003"])
            with self.assertRaises(SystemExit):
                self.run_script(
                    editar_proyecto, "editar-linea",
                    "--proyecto", str(root), "--id", "L01",
                    "--paneles", "P001,P002,P003,P004",
                )
            with self.assertRaises(SystemExit):
                self.run_script(
                    editar_proyecto, "editar-linea",
                    "--proyecto", str(root), "--id", "L01", "--pausa", "1.5",
                )
            with self.assertRaises(SystemExit):
                self.run_script(
                    editar_proyecto, "editar-linea",
                    "--proyecto", str(root), "--id", "L01", "--pausa", "0.6",
                )

    def test_audio_por_escenas_cubre_todas_las_lineas_sin_huecos(self):
        timeline = {
            "titulo": 0.0,
            "cierre": 0.0,
            "total": 20.0,
            "lineas": [
                {"id": "L01", "texto": "El protagonista sintió una tensión creciente.", "inicio": 0.0, "fin": 4.0},
                {"id": "L02", "texto": "Escuchó pasos detrás de la puerta.", "inicio": 4.0, "fin": 8.0},
                {"id": "L03", "texto": "La pelea comenzó de pronto.", "inicio": 8.0, "fin": 12.0},
                {"id": "L04", "texto": "Después recordó su triste pasado.", "inicio": 12.0, "fin": 16.0},
                {"id": "L05", "texto": "La revelación lo dejó emotivo.", "inicio": 16.0, "fin": 20.0},
            ],
        }
        pistas = audio_ambiente.cargar_catalogo_musica()
        escenas = [
            {"en_linea": "L01", "hasta_linea": "L02", "situacion": "suspense"},
            {"en_linea": "L03", "hasta_linea": "L03", "situacion": "accion"},
            {"en_linea": "L04", "hasta_linea": "L05", "situacion": "emotivo"},
        ]
        propuesta = audio_ambiente.proponer_musicas_por_escenas(
            timeline, pistas, escenas=escenas,
        )
        self.assertEqual(
            [(item["en_linea"], item["hasta_linea"]) for item in propuesta],
            [("L01", "L02"), ("L03", "L03"), ("L04", "L05")],
        )
        self.assertGreaterEqual(len({item["situacion"] for item in propuesta}), 2)
        self.assertEqual(propuesta[0]["en_linea"], "L01")
        self.assertEqual(propuesta[-1]["hasta_linea"], "L05")

    def test_revisor_audio_detecta_hueco_musica_y_sfx_juntos(self):
        timeline = {
            "titulo": 0.0,
            "cierre": 0.0,
            "total": 20.0,
            "lineas": [
                {"id": "L01", "inicio": 0.0, "fin": 4.0},
                {"id": "L02", "inicio": 4.0, "fin": 8.0},
                {"id": "L03", "inicio": 8.0, "fin": 12.0},
                {"id": "L04", "inicio": 12.0, "fin": 16.0},
            ],
        }
        cfg = {
            "_raiz": str(ROOT),
            "musica": [
                {"situacion": "suspense", "en_linea": "L01", "hasta_linea": "L02", "volumen": 0.12},
                {"situacion": "accion", "en_linea": "L04", "hasta_linea": "L04", "volumen": 0.12},
            ],
            "sfx": [
                {"en_linea": "L01", "archivo": "whoosh.wav", "volumen": 0.25},
                {"en_linea": "L02", "archivo": "impacto.wav", "volumen": 0.25},
            ],
        }
        resultado = audio_ambiente.revisar_audio(
            cfg,
            timeline,
            audio_ambiente.cargar_catalogo_musica(),
            audio_ambiente.cargar_catalogo_sfx(),
            raiz=str(ROOT),
        )
        self.assertFalse(resultado["ok"])
        self.assertTrue(any("hueco de música" in error for error in resultado["errores"]))
        self.assertTrue(any("SFX demasiado juntos" in error for error in resultado["errores"]))
        self.assertTrue(any(
            "fuera del rango recomendado 0.12–0.18 con voz" in aviso
            for aviso in resultado["avisos"]
        ))

    def test_editar_proyecto_config_musica_and_sfx(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.create_project(root)

            self.run_script(
                editar_proyecto, "configurar",
                "--proyecto", str(root), "--titulo-dur", "0",
                "--encuadre", "contain", "--limpiar-voz", "false",
            )
            self.run_script(
                editar_proyecto, "set-musica",
                "--proyecto", str(root), "--situacion", "suspense", "--volumen", "0.12",
            )
            self.run_script(
                editar_proyecto, "add-sfx",
                "--proyecto", str(root), "--archivo", "sub_drop.wav", "--en", "12.5",
            )
            self.run_script(
                editar_proyecto, "add-sfx",
                "--proyecto", str(root), "--archivo", "whoosh.wav", "--en", "2.0",
            )
            self.run_script(
                editar_proyecto, "desplazar-sfx",
                "--proyecto", str(root), "--delta", "-4.0",
            )
            cfg = json.loads((root / "proyecto.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["titulo_dur"], 0.0)
            self.assertFalse(cfg["limpiar_voz"])
            self.assertEqual(cfg["musica"]["situacion"], "suspense")
            self.assertEqual(cfg["sfx"][0]["archivo"], "whoosh.wav")
            self.assertEqual(cfg["sfx"][0]["en"], 0.0)
            self.assertEqual(cfg["sfx"][1]["en"], 8.5)

            self.run_script(
                editar_proyecto, "remove-sfx",
                "--proyecto", str(root), "--archivo", "whoosh.wav",
            )
            cfg = json.loads((root / "proyecto.json").read_text(encoding="utf-8"))
            self.assertEqual(len(cfg["sfx"]), 1)

            with self.assertRaises(SystemExit):
                self.run_script(
                    editar_proyecto, "add-sfx",
                    "--proyecto", str(root), "--archivo", "no_existe_123.wav", "--en", "1.0",
                )
            with self.assertRaises(SystemExit):
                self.run_script(
                    editar_proyecto, "set-musica",
                    "--proyecto", str(root), "--situacion", "situacion_inexistente",
                )

    def test_en_linea_anchoring_for_sfx_and_musica(self):
        timeline = {
            "schema": "local-timeline/v1",
            "titulo": 0.0,
            "cierre": 2.0,
            "total": 15.0,
            "lineas": [
                {"id": "L01", "texto": "Inicio triste.", "paneles": ["P001"], "inicio": 0.0, "fin": 4.0},
                {"id": "L02", "texto": "Golpe fuerte.", "paneles": ["P002"], "inicio": 4.5, "fin": 9.0},
                {"id": "L03", "texto": "Final.", "paneles": ["P003"], "inicio": 9.5, "fin": 13.0},
            ],
        }
        cfg = {
            "_raiz": str(ROOT),
            "musica": [
                {"situacion": "emotivo", "en_linea": "L01", "hasta_linea": "L01", "volumen": 0.11},
                {"situacion": "accion", "en_linea": "L02", "hasta_linea": "L03", "volumen": 0.12},
            ],
            "sfx": [
                {"en_linea": "L02", "offset": 0.25, "archivo": "click.wav", "volumen": 0.3},
            ],
        }
        musicas = render.preparar_musicas(cfg, total=15.0, timeline=timeline)
        self.assertEqual(len(musicas), 2)
        self.assertEqual((musicas[0]["inicio"], musicas[0]["fin"]), (0.0, 4.0))
        self.assertEqual((musicas[1]["inicio"], musicas[1]["fin"]), (4.5, 13.0))

        cues = render.preparar_sfx(cfg, total=15.0, fps=30, timeline=timeline)
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0]["inicio"], 4.75)
        pista = audio_ambiente.cargar_catalogo_musica()[0]["archivo"]
        with self.assertRaisesRegex(SystemExit, "L99"):
            render.preparar_musicas(
                {"_raiz": str(ROOT), "musica": [
                    {"archivo": pista, "en_linea": "L02", "hasta_linea": "L99"},
                ]},
                total=15.0,
                timeline=timeline,
            )
        with self.assertRaisesRegex(SystemExit, "L99"):
            render.preparar_sfx(
                {"_raiz": str(ROOT), "sfx": [
                    {"en_linea": "L99", "archivo": "click.wav"},
                ]},
                total=15.0,
                fps=30,
                timeline=timeline,
            )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.create_project(root)
            (root / "guion.json").write_text(
                json.dumps({"lineas": timeline["lineas"]}),
                encoding="utf-8",
            )
            self.run_script(
                editar_proyecto, "add-sfx",
                "--proyecto", str(root), "--archivo", "sub_drop.wav",
                "--en-linea", "L02", "--offset", "-0.2",
            )
            saved = json.loads((root / "proyecto.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["sfx"][0]["en_linea"], "L02")
            self.assertEqual(saved["sfx"][0]["offset"], -0.2)
            self.run_script(
                editar_proyecto, "remove-sfx",
                "--proyecto", str(root), "--en-linea", "L02",
            )
            saved = json.loads((root / "proyecto.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["sfx"], [])

    def test_donde_inspects_second_and_line_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = self.create_project(root)
            cfg["musica"] = [{"situacion": "emotivo", "en_linea": "L01", "hasta_linea": "L02", "volumen": 0.11}]
            cfg["sfx"] = [{"en_linea": "L02", "offset": 0.1, "archivo": "click.wav", "volumen": 0.25}]
            (root / "proyecto.json").write_text(json.dumps(cfg), encoding="utf-8")
            (root / "guion.json").write_text(json.dumps({
                "lineas": [
                    {"id": "L01", "texto": "Primera.", "paneles": ["P001"], "pausa": 0.3, "rotulo": "Garam"},
                    {"id": "L02", "texto": "Segunda.", "paneles": ["P002"], "pausa": 0.4, "emocion": "tension"},
                ],
            }), encoding="utf-8")
            build = root / "build"
            build.mkdir(exist_ok=True)
            (build / "timeline.json").write_text(json.dumps({
                "schema": "local-timeline/v1",
                "titulo": 0.5, "cierre": 0.5, "total": 6.0,
                "lineas": [
                    {"id": "L01", "texto": "Primera.", "paneles": ["P001"], "inicio": 0.5, "fin": 2.5, "dur": 2.0},
                    {"id": "L02", "texto": "Segunda.", "paneles": ["P002"], "inicio": 2.8, "fin": 5.5, "dur": 2.7},
                ],
            }), encoding="utf-8")
            (build / "paneles_meta.json").write_text(json.dumps({
                "P001": {"src": "001_001.jpg", "util": True, "tipo": "arte", "encuadre": "contain", "w": 690, "h": 900},
                "P002": {"src": "001_002.jpg", "util": True, "tipo": "arte", "encuadre": "contain", "w": 690, "h": 900},
            }), encoding="utf-8")

            info_t = donde.inspeccionar_proyecto(str(root), segundo=3.0)
            self.assertEqual(info_t["zona"], "linea")
            self.assertEqual(info_t["linea"]["id"], "L02")
            self.assertEqual(info_t["linea"]["emocion"], "tension")
            self.assertEqual(info_t["shot"]["paneles"], ["P002"])
            self.assertEqual(len(info_t["sfx_cercanos"]), 1)
            self.assertEqual(info_t["sfx_cercanos"][0]["en"], 2.9)
            self.assertEqual(info_t["musica_activa"][0]["situacion"], "emotivo")

            info_l = donde.inspeccionar_proyecto(str(root), linea_id="L01")
            self.assertEqual(info_l["linea"]["rotulo"], "Garam")
            self.assertEqual(info_l["shot"]["paneles"], ["P001"])

    def test_aplicar_edicion_plans_only_affected_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = self.create_project(root)
            (root / "guion.json").write_text(json.dumps({
                "lineas": [{"id": "L01", "texto": "Hola.", "paneles": ["P001"], "pausa": 0.3}],
            }), encoding="utf-8")
            (root / "paneles.json").write_text(json.dumps([{"id": "P001"}]), encoding="utf-8")
            build = root / "build"
            (build / "voice").mkdir(parents=True, exist_ok=True)
            (build / "timeline.json").write_text(json.dumps({"total": 2.0}), encoding="utf-8")
            (build / "voice" / "narracion.wav").write_bytes(b"RIFF0000")
            (build / "paneles_meta.json").write_text("{}", encoding="utf-8")

            llamadas = []

            def fake_exec(script_path, extra_args, nombre):
                llamadas.append((nombre, extra_args))

            with patch.object(aplicar_edicion, "_ejecutar_script", side_effect=fake_exec):
                self.run_script(aplicar_edicion, "--proyecto", str(root), "--dry-run")
                self.assertEqual(llamadas, [])
                self.assertFalse((build / ".edicion_state.json").exists())

                self.run_script(aplicar_edicion, "--proyecto", str(root), "--escala", "0.5", "--hasta", "60")
                self.assertEqual([c[0] for c in llamadas], ["audio.py", "assets.py", "render.py"])
                llamadas.clear()

                # Cambiar solo musica/sfx no debe re-ejecutar audio.py ni assets.py
                cfg["sfx"] = [{"en": 1.0, "archivo": "click.wav"}]
                (root / "proyecto.json").write_text(json.dumps(cfg), encoding="utf-8")
                self.run_script(aplicar_edicion, "--proyecto", str(root))
                self.assertEqual([c[0] for c in llamadas], ["render.py"])
                llamadas.clear()

                # Cambiar guion.json re-ejecuta audio.py + render.py (no assets.py)
                (root / "guion.json").write_text(json.dumps({
                    "lineas": [{"id": "L01", "texto": "Hola editado.", "paneles": ["P001"], "pausa": 0.3}],
                }), encoding="utf-8")
                self.run_script(aplicar_edicion, "--proyecto", str(root))
                self.assertEqual([c[0] for c in llamadas], ["audio.py", "render.py"])
                llamadas.clear()

                # Cambiar encuadre re-ejecuta assets.py + render.py (no audio.py)
                cfg["encuadre"] = "ancho"
                (root / "proyecto.json").write_text(json.dumps(cfg), encoding="utf-8")
                self.run_script(aplicar_edicion, "--proyecto", str(root))
                self.assertEqual([c[0] for c in llamadas], ["assets.py", "render.py"])

    def test_4a_bn_manga_colored_gutters_frame_trim_and_pronunciacion(self):
        from PIL import Image, ImageDraw
        import comun

        # 1. cortar.buscar_cortes detecta banda uniforme gris/color en webtoon
        tira = Image.new("RGB", (200, 300), (30, 60, 120))
        dr = ImageDraw.Draw(tira)
        dr.rectangle((10, 10, 190, 90), fill=(220, 80, 40))
        dr.rectangle((0, 100, 200, 160), fill=(120, 125, 130))  # banda uniforme gris
        dr.rectangle((10, 170, 190, 290), fill=(40, 180, 90))
        cortes_y = cortar.buscar_cortes(tira)
        self.assertTrue(any(100 <= y <= 160 for y in cortes_y))

        # 2. recortar_margenes atraviesa marco fino de 2px con blanco detrás
        panel = Image.new("RGB", (200, 200), "white")
        dp = ImageDraw.Draw(panel)
        dp.rectangle((2, 2, 197, 197), outline=(10, 10, 10), width=2)
        dp.rectangle((30, 30, 170, 170), fill=(100, 120, 140))
        recortado = assets.recortar_margenes(panel)
        self.assertLess(recortado.width, 170)
        self.assertLess(recortado.height, 170)

        negra = Image.new("RGB", (200, 200), (20, 20, 20))
        ImageDraw.Draw(negra).rectangle((20, 20, 179, 179), fill=(120, 140, 160))
        recortada_negra = assets.recortar_margenes(negra)
        self.assertLess(recortada_negra.width, 200)
        self.assertLess(recortada_negra.height, 200)

        # 3. metricas_panel en modo B/N acepta arte sin color
        bn = Image.new("RGB", (200, 200), "white")
        dbn = ImageDraw.Draw(bn)
        for y in range(20, 180, 8):
            dbn.line((20, y, 180, y), fill=(90, 90, 90), width=2)
        self.assertTrue(assets.metricas_panel(bn, es_bn=True)["util"])

        # 4. glosario_serie y pronunciacion TTS
        with tempfile.TemporaryDirectory() as tmp:
            serie_dir = Path(tmp)
            cap_dir = serie_dir / "cap1"
            cap_dir.mkdir()
            (serie_dir / "glosario_serie.json").write_text(
                json.dumps({
                    "canonicos": {"Yun Gar Ram": "Yoon Garam"},
                    "pronunciacion": {"Myeong-jun": "Miong-yun"},
                }),
                encoding="utf-8",
            )
            glosario = comun.cargar_glosario_serie(str(cap_dir))
            self.assertEqual(glosario["pronunciacion"]["Myeong-jun"], "Miong-yun")
            mapa_canonicos = {"Yun Gar Ram": "Yoon Garam"}
            self.assertEqual(
                audio.aplicar_canonicos("Yun Gar Ram entra.", mapa_canonicos),
                "Yoon Garam entra.",
            )
            self.assertEqual(
                audio.aplicar_pronunciacion("Lee Myeong-jun habla.", glosario["pronunciacion"]),
                "Lee Miong-yun habla.",
            )

    def test_4a_no_duplicate_collage_scroll_vertical_and_short_subs(self):
        from PIL import Image, ImageDraw

        meta = {
            "P005": {"util": True, "encuadre": "contain", "pan": 0},
            "P006": {"util": False, "sustituto": "P007", "encuadre": "contain", "pan": 0},
            "P007": {"util": True, "encuadre": "contain", "pan": 0},
            "P008": {"util": True, "encuadre": "contain", "pan": 0, "partes": ["P008_1", "P008_2"]},
            "P008_1": {"util": True, "parte_de": "P008"},
            "P008_2": {"util": True, "parte_de": "P008"},
        }
        tl = {
            "titulo": 0.0, "cierre": 0.0, "total": 6.0,
            "lineas": [
                {"id": "L01", "texto": "Texto largo que debe dividirse en bloques cortos para lectura rapida.", "paneles": ["P005", "P006"], "inicio": 0.0, "fin": 2.0},
                {"id": "L02", "texto": "Siguiente.", "paneles": ["P007"], "inicio": 2.0, "fin": 4.0},
                {"id": "L03", "texto": "Panel alto.", "paneles": ["P008"], "inicio": 4.0, "fin": 6.0},
            ],
        }
        shots = render.build_shots(tl, meta, scroll_altos=True)
        # L01 no debe duplicar P007 en collage porque L02 ya muestra P007
        self.assertEqual(shots[0].get("panel"), "P005")
        self.assertNotIn("paneles", shots[0])
        self.assertEqual(shots[1].get("panel"), "P007")
        self.assertEqual(shots[2].get("panel"), "P008")
        self.assertEqual(shots[2].get("scroll"), "vertical")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for sub in ("cortes", "build/bg", "build/fg", "build/shots", "build/final/subs"):
                (root / sub).mkdir(parents=True, exist_ok=True)
            tall = Image.new("RGB", (200, 700), (40, 80, 120))
            ImageDraw.Draw(tall).rectangle((20, 20, 180, 680), fill=(200, 120, 60))
            tall.save(root / "cortes" / "tall.jpg")
            Image.new("RGB", (320, 180), (20, 20, 30)).save(root / "build" / "bg" / "P008.png")
            d_dirs = {
                "cortes": str(root / "cortes"),
                "bg": str(root / "build" / "bg"),
                "fg": str(root / "build" / "fg"),
                "shots": str(root / "build" / "shots"),
                "build": str(root / "build"),
                "subs": str(root / "build" / "final" / "subs"),
            }
            meta_tall = {"P008": {"src": "tall.jpg", "util": True, "encuadre": "contain", "pan": 0}}
            cfg = {"ancho": 320, "alto": 180, "fg_ancho": 200, "fps": 12, "crf": 23, "preset": "ultrafast"}
            out_mp4 = render.render_shot(
                {"panel": "P008", "scroll": "vertical", "start": 0.0, "end": 1.0},
                0, d_dirs, meta_tall, 320, 180, 200, 12, cfg,
            )
            self.assertTrue(os.path.isfile(out_mp4))
            _, srt = render.escribir_subs(tl, d_dirs, "test", 1.0)
            srt_lines = [ln for ln in Path(srt).read_text(encoding="utf-8").splitlines() if "Texto" in ln or "lectura" in ln]
            self.assertTrue(all(len(ln) <= 44 for ln in srt_lines))


    def test_defaults_without_intro_or_parte_and_slug(self):
        from comun import DEFAULTS, slug

        self.assertEqual(DEFAULTS["titulo_dur"], 0.0)
        self.assertEqual(DEFAULTS["cierre_dur"], 0.0)
        self.assertNotIn("parte", DEFAULTS)
        self.assertNotIn("PARTE", DEFAULTS["subtitulo"].upper())
        self.assertEqual(slug({"serie": "Plaything", "capitulo": 1}), "Plaything_cap01")
        self.assertEqual(slug({"serie": "Mi Serie", "capitulo": 12}), "Mi_Serie_cap12")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.run_script(
                nuevo_proyecto, "--destino", str(root),
                "--serie", "Prueba", "--capitulo", "2",
            )
            cfg = json.loads((root / "proyecto.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["titulo_dur"], 0.0)
            self.assertEqual(cfg["cierre_dur"], 0.0)
            self.assertNotIn("parte", cfg)
            self.assertIn("CAPÍTULO 2", cfg["subtitulo"])
            self.assertNotIn("PARTE", cfg["subtitulo"].upper())
            self.assertEqual(cfg["siguiente"], "CAPÍTULO 3")
            plan = (root / "plan.md").read_text(encoding="utf-8")
            self.assertIn("Prueba · Capítulo 2", plan)
            self.assertIn("Fase A", plan)
            self.assertIn("Fase H", plan)
            self.assertIn("voz_de_narrador", plan)

    def test_verificador_aceptacion_aprueba_guion_y_audio_por_escenas(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = {
                "serie": "Prueba",
                "titulo": "RESUMEN · CAPÍTULO 1",
                "subtitulo": "PRUEBA · CAPÍTULO 1",
                "siguiente": "CAPÍTULO 2",
                "titulo_dur": 0,
                "cierre_dur": 0,
                "encuadre": "contain",
                "musica": [
                    {"situacion": "suspense", "en_linea": "L01", "hasta_linea": "L02", "volumen": 0.12},
                    {"situacion": "accion", "en_linea": "L03", "hasta_linea": "L04", "volumen": 0.12},
                ],
                "sfx": [],
            }
            (root / "proyecto.json").write_text(json.dumps(cfg), encoding="utf-8")
            (root / "plan.md").write_text("# Plan\n", encoding="utf-8")
            lineas = [
                {"id": f"L{i:02d}", "texto": f"El protagonista continuó su camino en la escena {i}.", "paneles": [f"P{i:03d}"]}
                for i in range(1, 5)
            ]
            (root / "guion.json").write_text(json.dumps({"lineas": lineas}), encoding="utf-8")
            build = root / "build"
            build.mkdir()
            (build / "paneles_meta.json").write_text(json.dumps({
                f"P{i:03d}": {"util": True, "tipo": "arte"}
                for i in range(1, 5)
            }), encoding="utf-8")
            timeline_lineas = [
                {"id": f"L{i:02d}", "paneles": [f"P{i:03d}"],
                 "inicio": (i - 1) * 4.0, "fin": i * 4.0}
                for i in range(1, 5)
            ]
            (build / "timeline.json").write_text(json.dumps({
                "titulo": 0.0,
                "cierre": 0.0,
                "total": 16.0,
                "lineas": timeline_lineas,
            }), encoding="utf-8")

            resultado = verificar_aceptacion.verificar_aceptacion(str(root))
            self.assertTrue(resultado["ok"], resultado["errores"])
            self.assertEqual(resultado["metricas"]["porcentaje_un_panel"], 100.0)

            lineas[0]["paneles"] = ["P001", "P002", "P003"]
            (root / "guion.json").write_text(json.dumps({"lineas": lineas}), encoding="utf-8")
            resultado = verificar_aceptacion.verificar_aceptacion(str(root))
            self.assertTrue(resultado["ok"], resultado["errores"])
            self.assertEqual(resultado["metricas"]["tres_imagenes"], 1)

            lineas[0]["paneles"].append("P004")
            (root / "guion.json").write_text(json.dumps({"lineas": lineas}), encoding="utf-8")
            resultado = verificar_aceptacion.verificar_aceptacion(str(root))
            self.assertFalse(resultado["ok"])
            self.assertTrue(any(">3" in error for error in resultado["errores"]))

    def test_verificar_mp4_rechaza_nombre_y_campos_con_parte(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = {
                "serie": "Prueba",
                "titulo": "RESUMEN",
                "subtitulo": "PRUEBA · PARTE 1",
                "siguiente": "Parte 2",
            }
            (root / "proyecto.json").write_text(json.dumps(cfg), encoding="utf-8")
            problemas = verificar_mp4.validar_sin_parte(
                str(root / "Prueba_parte1.mp4"),
                str(root),
            )
            self.assertTrue(any("nombre de archivo" in item for item in problemas))
            self.assertTrue(any("subtitulo" in item for item in problemas))
            self.assertTrue(any("siguiente" in item for item in problemas))

            cfg["subtitulo"] = "PRUEBA · CAPÍTULO 1"
            cfg["siguiente"] = "CAPÍTULO 2"
            (root / "proyecto.json").write_text(json.dumps(cfg), encoding="utf-8")
            self.assertFalse(verificar_mp4.validar_sin_parte(
                str(root / "Prueba_cap01.mp4"),
                str(root),
            ))

    def test_podar_paneles_filters_with_meta_and_creates_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.create_project(root)
            (root / "build").mkdir(exist_ok=True)
            ids = ["P001", "P002", "P003", "P004"]
            paneles = [{"id": pid, "archivo": f"{pid}.jpg"} for pid in ids]
            (root / "paneles.json").write_text(
                json.dumps(paneles), encoding="utf-8")
            meta = {
                "P001": {"util": True, "tipo": "arte"},
                "P002": {"util": False, "tipo": "texto", "sustituto": "P001"},
                "P003": {"util": True, "tipo": "arte"},
                "P004": {"util": False, "tipo": "blanco", "sustituto": "P003"},
            }
            (root / "build" / "paneles_meta.json").write_text(
                json.dumps(meta), encoding="utf-8")
            guion = {
                "serie": "Prueba", "capitulo": 1,
                "lineas": [
                    {"id": "L01", "texto": "Uno.", "paneles": ["P002"], "pausa": 0.25},
                    {"id": "L02", "texto": "Dos.", "paneles": ["P003"], "pausa": 0.25},
                    {"id": "L03", "texto": "Tres.", "paneles": ["P004", "P001"], "pausa": 0.25},
                    {"id": "L04", "texto": "Cuatro.", "paneles": ["P002"], "pausa": 0.25},
                ],
            }
            (root / "guion.json").write_text(
                json.dumps(guion, ensure_ascii=False), encoding="utf-8")
            guion_original = (root / "guion.json").read_text(encoding="utf-8")

            self.run_script(podar_paneles, "--proyecto", str(root), "--dry-run")
            self.assertEqual(
                (root / "guion.json").read_text(encoding="utf-8"), guion_original)
            self.assertFalse((root / "guion.json.bak").exists())

            self.run_script(podar_paneles, "--proyecto", str(root))
            nuevo_guion = json.loads(
                (root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual(
                [ln["paneles"] for ln in nuevo_guion["lineas"]],
                [["P001"], ["P003"], ["P001"], ["P003"]],
            )
            nuevos_paneles = json.loads(
                (root / "paneles.json").read_text(encoding="utf-8"))
            self.assertEqual([p["id"] for p in nuevos_paneles], ["P001", "P003"])
            self.assertTrue(all(
                p["util"] is True and p["tipo"] == "arte"
                for p in nuevos_paneles
            ))
            self.assertTrue((root / "guion.json.bak").is_file())
            self.assertTrue((root / "paneles.json.bak").is_file())
            self.assertEqual(
                json.loads((root / "guion.json.bak").read_text(encoding="utf-8")),
                json.loads(guion_original),
            )
            self.assertEqual(
                len(json.loads((root / "paneles.json.bak").read_text(encoding="utf-8"))),
                4,
            )
            self.assertTrue((root / "build" / "paneles_podados.json").is_file())

            self.run_script(podar_paneles, "--proyecto", str(root))
            self.assertEqual(
                json.loads((root / "guion.json").read_text(encoding="utf-8")),
                nuevo_guion,
            )

    def test_podar_paneles_clasifica_desde_cortes_si_falta_meta(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.create_project(root)
            cortes = root / "cortes"
            cortes.mkdir()
            Image.new("RGB", (200, 200), (128, 128, 128)).save(cortes / "P001.jpg")
            Image.new("RGB", (200, 200), (255, 255, 255)).save(cortes / "P002.jpg")
            Image.new("RGB", (200, 200), (128, 128, 128)).save(cortes / "P003.jpg")
            paneles = [{"id": pid, "archivo": f"{pid}.jpg"}
                       for pid in ("P001", "P002", "P003")]
            (root / "paneles.json").write_text(
                json.dumps(paneles), encoding="utf-8")
            guion = {
                "serie": "Prueba", "capitulo": 1,
                "lineas": [
                    {"id": "L01", "texto": "A.", "paneles": ["P002"], "pausa": 0.25},
                    {"id": "L02", "texto": "B.", "paneles": ["P003"], "pausa": 0.25},
                ],
            }
            (root / "guion.json").write_text(
                json.dumps(guion), encoding="utf-8")
            self.run_script(podar_paneles, "--proyecto", str(root))
            nuevo = json.loads((root / "guion.json").read_text(encoding="utf-8"))
            self.assertEqual(nuevo["lineas"][0]["paneles"], ["P001"])
            restantes = json.loads(
                (root / "paneles.json").read_text(encoding="utf-8"))
            self.assertEqual([p["id"] for p in restantes], ["P001", "P003"])


if __name__ == "__main__":
    unittest.main()
