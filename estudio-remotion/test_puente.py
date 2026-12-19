from __future__ import annotations

import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
for ruta in (ROOT, REPO):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

import puente

from compartido.workflow import create_manifest, load_manifest, save_manifest


def escribir_wav(ruta: Path, segundos: float, frecuencia: int = 48000) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(frecuencia)
        w.writeframes(b"\x00\x00" * int(segundos * frecuencia))


def historia_ejemplo(audio: str | None = "audios/narracion.wav") -> dict:
    return {
        "titulo": "Demo",
        "audio": audio,
        "bloques": [
            {
                "tipo": "titulo",
                "inicio": 0.0,
                "titulo": "Hola",
                "titulo2": "Remotion",
                "pie": "Demo",
            },
            {
                "tipo": "capas",
                "inicio": 2.0,
                "cabecera": "Torre",
                "capas": [
                    {"nombre": "Agua", "color": "#E01B24", "alto": 1.0, "densidad": "1.00"}
                ],
                "foto": "foto.png",
                "etiquetas_en": 3.0,
            },
            {
                "tipo": "cierre",
                "inicio": 5.0,
                "texto": "Gracias",
                "espera": 2.0,
            },
        ],
    }


class PuenteTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.public = self.tmp / "public"
        self.jobs = self.public / "jobs"
        self._p1 = patch.object(puente, "PUBLIC_DIR", self.public)
        self._p2 = patch.object(puente, "JOBS_DIR", self.jobs)
        self._p1.start()
        self._p2.start()

    def tearDown(self) -> None:
        self._p1.stop()
        self._p2.stop()
        self._tmp.cleanup()

    def crear_historia(self, datos: dict | None = None, *, con_audio: bool = True,
                       con_foto: bool = True) -> Path:
        proyecto = self.tmp / "proyecto"
        proyecto.mkdir(parents=True, exist_ok=True)
        historia = proyecto / "historia.json"
        historia.write_text(
            json.dumps(datos or historia_ejemplo(), ensure_ascii=False),
            encoding="utf-8",
        )
        if con_audio:
            escribir_wav(proyecto / "audios" / "narracion.wav", 8.0)
        if con_foto:
            (proyecto / "foto.png").write_bytes(b"png-falso")
        return historia

    # -- historia.json -----------------------------------------------------
    def test_props_historia_copia_audio_y_foto(self) -> None:
        historia = self.crear_historia()
        props, avisos = puente.normalizar_historia(historia, job="demo")
        self.assertEqual(props["fps"], 30)
        self.assertEqual(props["ancho"], 1920)
        self.assertEqual(props["alto"], 1080)
        self.assertEqual(props["duracion"], 8.0)
        self.assertEqual(props["audio"], "jobs/demo/narracion.wav")
        self.assertTrue((self.jobs / "demo" / "narracion.wav").is_file())
        self.assertTrue((historia.parent / "audios" / "narracion.wav").is_file())
        bloque_capas = props["bloques"][1]
        self.assertEqual(bloque_capas["foto"], "jobs/demo/foto.png")
        self.assertTrue((self.jobs / "demo" / "foto.png").is_file())
        self.assertEqual(avisos, [])

    def test_props_historia_sin_audio_usa_cierre(self) -> None:
        datos = historia_ejemplo(audio=None)
        datos["bloques"][1]["foto"] = None
        historia = self.crear_historia(datos, con_audio=False, con_foto=False)
        props, avisos = puente.normalizar_historia(historia, job="demo")
        self.assertIsNone(props["audio"])
        self.assertIsNone(props["bloques"][1]["foto"])
        self.assertEqual(props["duracion"], 7.0)  # 5.0 + espera 2.0
        self.assertTrue(any("sin audio" in aviso for aviso in avisos))

    def test_props_historia_duracion_explicita(self) -> None:
        historia = self.crear_historia()
        props, _ = puente.normalizar_historia(historia, job="demo", duracion=12.5)
        self.assertEqual(props["duracion"], 12.5)

    def test_props_historia_foto_ausente_se_omite(self) -> None:
        historia = self.crear_historia(con_foto=False)
        props, avisos = puente.normalizar_historia(historia, job="demo")
        self.assertIsNone(props["bloques"][1]["foto"])
        self.assertTrue(any("foto" in aviso for aviso in avisos))

    def test_historia_invalida_tipo_desconocido(self) -> None:
        datos = historia_ejemplo()
        datos["bloques"][0]["tipo"] = "inventado"
        historia = self.crear_historia(datos)
        with self.assertRaises(ValueError):
            puente.normalizar_historia(historia, job="demo")

    def test_historia_invalida_inicio_no_creciente(self) -> None:
        datos = historia_ejemplo()
        datos["bloques"][1]["inicio"] = 0.0
        historia = self.crear_historia(datos)
        with self.assertRaises(ValueError):
            puente.normalizar_historia(historia, job="demo")

    def test_historia_avisa_cues_fuera_de_bloque(self) -> None:
        datos = historia_ejemplo()
        datos["bloques"][1]["etiquetas_en"] = 6.0  # cae en el bloque cierre (5.0)
        historia = self.crear_historia(datos)
        _, avisos = puente.normalizar_historia(historia, job="demo")
        self.assertTrue(any("etiquetas_en" in aviso for aviso in avisos))

    # -- SFX y musica de fondo --------------------------------------------
    def test_historia_con_sfx_y_musica_de_biblioteca(self) -> None:
        datos = historia_ejemplo()
        datos["sfx"] = [
            {"en": 0.5, "archivo": "whoosh.wav"},
            {"frame": 60, "archivo": "click.wav", "volumen": 0.2},
        ]
        datos["musica"] = {"archivo": "dusk-between-stoops.mp3"}
        historia = self.crear_historia(datos)
        props, avisos = puente.normalizar_historia(historia, job="demo")

        self.assertEqual(avisos, [])
        self.assertEqual(len(props["sfx"]), 2)
        primero, segundo = props["sfx"]
        self.assertEqual(primero["frame"], 15)
        self.assertEqual(primero["archivo"], "jobs/demo/whoosh.wav")
        self.assertEqual(primero["volumen"], 0.3)  # catalogo de sfx-locales
        self.assertEqual(segundo["frame"], 60)
        self.assertEqual(segundo["archivo"], "jobs/demo/click.wav")
        self.assertEqual(segundo["volumen"], 0.2)
        self.assertTrue((self.jobs / "demo" / "whoosh.wav").is_file())
        self.assertTrue((self.jobs / "demo" / "click.wav").is_file())

        musica = props["musica"]
        self.assertIsNotNone(musica)
        self.assertEqual(musica["archivo"], "jobs/demo/dusk-between-stoops.mp3")
        self.assertEqual(musica["volumen"], 0.12)  # volumen_con_voz del catalogo
        self.assertEqual(musica["entrada"], 0.5)
        self.assertEqual(musica["salida"], 0.75)
        self.assertTrue(musica["bucle"])
        self.assertTrue((self.jobs / "demo" / "dusk-between-stoops.mp3").is_file())

    def test_historia_musica_por_situacion_y_archivo_local(self) -> None:
        proyecto = self.tmp / "proyecto"
        proyecto.mkdir(parents=True, exist_ok=True)
        (proyecto / "tema_local.mp3").write_bytes(b"mp3-falso")
        datos = historia_ejemplo()
        datos["musica"] = {
            "situacion": "estudio",
            "volumen": 0.1,
            "entrada": 1.0,
            "salida": 2.0,
            "bucle": False,
        }
        historia = self.crear_historia(datos)
        props, avisos = puente.normalizar_historia(historia, job="demo")
        self.assertEqual(avisos, [])
        self.assertEqual(
            props["musica"]["archivo"], "jobs/demo/2-am-debug-loop.mp3"
        )
        self.assertEqual(props["musica"]["volumen"], 0.1)
        self.assertEqual(props["musica"]["entrada"], 1.0)
        self.assertEqual(props["musica"]["salida"], 2.0)
        self.assertFalse(props["musica"]["bucle"])

        datos["musica"] = {"archivo": "tema_local.mp3"}
        historia = self.crear_historia(datos)
        props, _ = puente.normalizar_historia(historia, job="demo")
        self.assertEqual(props["musica"]["archivo"], "jobs/demo/tema_local.mp3")
        self.assertTrue((self.jobs / "demo" / "tema_local.mp3").is_file())

    def test_historia_musica_sin_voz_usa_volumen_sin_voz(self) -> None:
        datos = historia_ejemplo(audio=None)
        datos["bloques"][1]["foto"] = None
        datos["musica"] = {"archivo": "fireplace-loop.mp3"}
        historia = self.crear_historia(datos, con_audio=False, con_foto=False)
        props, _ = puente.normalizar_historia(historia, job="demo")
        self.assertIsNone(props["audio"])
        self.assertEqual(props["musica"]["volumen"], 0.2)

    def test_historia_sfx_y_musica_ausentes_avisan(self) -> None:
        datos = historia_ejemplo()
        datos["sfx"] = [{"en": 1.0, "archivo": "no_existe.wav"}]
        datos["musica"] = {"archivo": "no_existe.mp3"}
        historia = self.crear_historia(datos)
        props, avisos = puente.normalizar_historia(historia, job="demo")
        self.assertEqual(props["sfx"], [])
        self.assertIsNone(props["musica"])
        self.assertTrue(any("no_existe.wav" in aviso for aviso in avisos))
        self.assertTrue(any("no_existe.mp3" in aviso for aviso in avisos))

    def test_historia_sfx_fuera_de_duracion_se_omite(self) -> None:
        datos = historia_ejemplo()
        datos["sfx"] = [{"en": 99.0, "archivo": "click.wav"}]
        historia = self.crear_historia(datos)
        props, avisos = puente.normalizar_historia(historia, job="demo")
        self.assertEqual(props["sfx"], [])
        self.assertTrue(any("final" in aviso for aviso in avisos))

    def test_historia_sfx_validaciones(self) -> None:
        casos = [
            {"sfx": "click.wav"},
            {"sfx": [{"archivo": "click.wav", "volumen": 1.5}]},
            {"sfx": [{"archivo": "click.wav", "en": -1}]},
            {"sfx": [{"en": 1.0}]},
            {"musica": {"archivo": "dusk-between-stoops.mp3", "volumen": 2}},
            {"musica": {"archivo": "dusk-between-stoops.mp3", "bucle": "si"}},
            {"musica": {"situacion": "inventada"}},
        ]
        for extra in casos:
            datos = historia_ejemplo()
            datos.update(extra)
            historia = self.crear_historia(datos)
            with self.subTest(extra=extra):
                if extra.get("musica", {}).get("situacion") == "inventada":
                    props, avisos = puente.normalizar_historia(historia, job="demo")
                    self.assertIsNone(props["musica"])
                    self.assertTrue(any("situacion" in aviso for aviso in avisos))
                else:
                    with self.assertRaises(ValueError):
                        puente.normalizar_historia(historia, job="demo")

    def test_timeline_con_sfx_y_musica(self) -> None:
        timeline = self.crear_timeline()
        datos = json.loads(timeline.read_text(encoding="utf-8"))
        datos["sfx"] = [{"en": 1.0, "archivo": "ui_click_001.wav"}]
        datos["musica"] = {"situacion": "manga", "volumen": 0.09}
        timeline.write_text(json.dumps(datos), encoding="utf-8")
        props, avisos = puente.normalizar_timeline(timeline, job="manga")
        self.assertEqual(avisos, [])
        self.assertEqual(len(props["sfx"]), 1)
        self.assertEqual(props["sfx"][0]["frame"], 30)
        self.assertEqual(props["sfx"][0]["archivo"], "jobs/manga/ui_click_001.wav")
        self.assertEqual(props["sfx"][0]["volumen"], 0.22)
        self.assertEqual(props["musica"]["archivo"], "jobs/manga/freepd-action-strike.mp3")
        self.assertEqual(props["musica"]["volumen"], 0.09)
        self.assertTrue((self.jobs / "manga" / "ui_click_001.wav").is_file())
        self.assertTrue((self.jobs / "manga" / "freepd-action-strike.mp3").is_file())

    # -- timeline.json -----------------------------------------------------
    def crear_timeline(self) -> Path:
        build = self.tmp / "manga" / "build"
        build.mkdir(parents=True, exist_ok=True)
        timeline = build / "timeline.json"
        timeline.write_text(
            json.dumps(
                {
                    "schema": "local-timeline/v1",
                    "titulo": 0.5,
                    "cierre": 0.5,
                    "total": 3.0,
                    "modo": "lineas",
                    "lineas": [],
                    "cues": [
                        {"id": "L01", "start": 0.5, "end": 1.5, "text": "Hola", "panels": ["p1"]},
                        {"id": "L02", "start": 1.7, "end": 2.8, "text": "Mundo", "panels": ["p2"]},
                    ],
                }
            ),
            encoding="utf-8",
        )
        escribir_wav(build / "voice" / "narracion.wav", 3.0)
        return timeline

    def test_props_timeline_autodetecta_audio(self) -> None:
        timeline = self.crear_timeline()
        props, avisos = puente.normalizar_timeline(timeline)
        self.assertEqual(props["total"], 3.0)
        self.assertEqual(props["audio"], "jobs/timeline/narracion.wav")
        self.assertEqual(len(props["cues"]), 2)
        self.assertEqual(props["cues"][0]["text"], "Hola")
        self.assertTrue((self.jobs / "timeline" / "narracion.wav").is_file())
        self.assertEqual(avisos, [])

    def test_props_timeline_sin_audio(self) -> None:
        timeline = self.crear_timeline()
        props, avisos = puente.normalizar_timeline(timeline, sin_audio=True)
        self.assertIsNone(props["audio"])
        self.assertEqual(avisos, [])

    def test_timeline_invalido(self) -> None:
        timeline = self.crear_timeline()
        datos = json.loads(timeline.read_text(encoding="utf-8"))
        del datos["total"]
        timeline.write_text(json.dumps(datos), encoding="utf-8")
        with self.assertRaises(ValueError):
            puente.normalizar_timeline(timeline, sin_audio=True)

    # -- comando y render --------------------------------------------------
    def test_comando_render(self) -> None:
        cmd = puente.construir_comando_render(
            "C:/tmp/video.props.json",
            "C:/tmp/video.mp4",
            "Historia",
            escala=0.5,
            crf=20,
            concurrencia=4,
        )
        self.assertIn("remotion", cmd)
        self.assertIn("render", cmd)
        self.assertIn("Historia", cmd)
        self.assertIn("--props=C:/tmp/video.props.json", cmd)
        self.assertIn("--scale=0.5", cmd)
        self.assertIn("--crf=20", cmd)
        self.assertIn("--concurrency=4", cmd)
        self.assertTrue(cmd[0].lower().endswith(("npx", "npx.cmd", "npx.exe")))

    def _crear_manifiesto(self, fuente: Path, carpeta: Path) -> Path:
        carpeta.mkdir(parents=True, exist_ok=True)
        manifiesto = create_manifest(
            "video", str(fuente), title="Demo", output_dir=str(carpeta)
        )
        return save_manifest(carpeta / "proyecto.local.json", manifiesto)

    def test_render_registra_manifiesto_y_qa(self) -> None:
        historia = self.crear_historia()
        proyecto = self.tmp / "salida"
        manifiesto_path = self._crear_manifiesto(historia, proyecto)
        salida = proyecto / "video.mp4"
        llamadas = []

        def ejecutar_falso(cmd, cwd):
            llamadas.append((cmd, cwd))
            salida.write_bytes(b"mp4-falso")

        metadata = {
            "duration": 8.0,
            "width": 960,
            "height": 540,
            "fps": 30.0,
            "has_audio": True,
        }
        with patch.object(puente, "_ejecutar", side_effect=ejecutar_falso), patch.object(
            puente, "check_video", return_value=(metadata, [])
        ) as check:
            codigo = puente.main(
                [
                    "render",
                    "--historia",
                    str(historia),
                    "--salida",
                    str(salida),
                    "--escala",
                    "0.5",
                    "--manifiesto",
                    str(manifiesto_path),
                ]
            )

        self.assertEqual(codigo, 0)
        self.assertEqual(len(llamadas), 1)
        self.assertIn("--scale=0.5", llamadas[0][0])
        check.assert_called_once()
        kwargs = check.call_args.kwargs
        self.assertEqual(kwargs["width"], 960)
        self.assertEqual(kwargs["height"], 540)
        self.assertTrue(kwargs["require_audio"])
        self.assertEqual(kwargs["expected_duration"], 8.0)

        manifiesto = load_manifest(manifiesto_path)
        self.assertEqual(manifiesto["stages"]["render"]["status"], "done")
        self.assertEqual(manifiesto["stages"]["qa"]["status"], "done")
        self.assertEqual(manifiesto["artifacts"]["video"]["kind"], "video")
        self.assertEqual(manifiesto["artifacts"]["video"]["path"], "video.mp4")
        self.assertEqual(manifiesto["artifacts"]["props"]["path"], "video.props.json")
        self.assertEqual(
            manifiesto["artifacts"]["render_report"]["path"],
            "video_render_report.json",
        )
        report = json.loads((proyecto / "video_render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "approved")
        self.assertTrue((proyecto / "video.props.json").is_file())

    def test_render_qa_exige_audio_si_solo_hay_sfx_o_musica(self) -> None:
        datos = historia_ejemplo(audio=None)
        datos["bloques"][1]["foto"] = None
        datos["sfx"] = [{"en": 0.5, "archivo": "click.wav"}]
        datos["musica"] = {"archivo": "dusk-between-stoops.mp3", "bucle": False}
        historia = self.crear_historia(datos, con_audio=False, con_foto=False)
        salida = self.tmp / "salida" / "video.mp4"
        salida.parent.mkdir(parents=True, exist_ok=True)
        metadata = {
            "duration": 7.0,
            "width": 960,
            "height": 540,
            "fps": 30.0,
            "has_audio": True,
        }
        with patch.object(
            puente, "_ejecutar", side_effect=lambda cmd, cwd: salida.write_bytes(b"x")
        ), patch.object(
            puente, "check_video", return_value=(metadata, [])
        ) as check:
            codigo = puente.main(
                [
                    "render",
                    "--historia",
                    str(historia),
                    "--salida",
                    str(salida),
                    "--escala",
                    "0.5",
                    "--sin-audio",
                ]
            )
        self.assertEqual(codigo, 0)
        self.assertTrue(check.call_args.kwargs["require_audio"])
        props = json.loads(salida.with_suffix(".props.json").read_text(encoding="utf-8"))
        self.assertIsNone(props["audio"])
        self.assertEqual(len(props["sfx"]), 1)
        self.assertIsNotNone(props["musica"])

    def test_render_qa_rechazado_devuelve_1(self) -> None:
        historia = self.crear_historia()
        proyecto = self.tmp / "salida"
        manifiesto_path = self._crear_manifiesto(historia, proyecto)
        salida = proyecto / "video.mp4"
        metadata = {
            "duration": 2.0,
            "width": 960,
            "height": 540,
            "fps": 30.0,
            "has_audio": False,
        }
        with patch.object(
            puente, "_ejecutar", side_effect=lambda cmd, cwd: salida.write_bytes(b"x")
        ), patch.object(
            puente, "check_video", return_value=(metadata, ["No existe pista de audio."])
        ):
            codigo = puente.main(
                [
                    "render",
                    "--historia",
                    str(historia),
                    "--salida",
                    str(salida),
                    "--escala",
                    "0.5",
                    "--manifiesto",
                    str(manifiesto_path),
                ]
            )
        self.assertEqual(codigo, 1)
        manifiesto = load_manifest(manifiesto_path)
        self.assertEqual(manifiesto["stages"]["render"]["status"], "done")
        self.assertEqual(manifiesto["stages"]["qa"]["status"], "failed")
        report = json.loads(
            (proyecto / "video_render_report.json").read_text(encoding="utf-8")
        )
        self.assertEqual(report["status"], "rejected")

    def test_render_fallido_marca_etapa_failed(self) -> None:
        historia = self.crear_historia()
        proyecto = self.tmp / "salida"
        manifiesto_path = self._crear_manifiesto(historia, proyecto)
        salida = proyecto / "video.mp4"
        with patch.object(
            puente, "_ejecutar", side_effect=RuntimeError("Remotion terminó con código 1.")
        ):
            codigo = puente.main(
                [
                    "render",
                    "--historia",
                    str(historia),
                    "--salida",
                    str(salida),
                    "--manifiesto",
                    str(manifiesto_path),
                ]
            )
        self.assertEqual(codigo, 1)
        manifiesto = load_manifest(manifiesto_path)
        self.assertEqual(manifiesto["stages"]["render"]["status"], "failed")
        self.assertNotIn("qa", manifiesto["stages"])
        self.assertNotIn("video", manifiesto["artifacts"])

    def test_plantillas_remotion_registradas_y_sin_recursos_externos(self) -> None:
        raiz = Path(__file__).resolve().parent
        root = (raiz / "src" / "Root.tsx").read_text(encoding="utf-8")
        for ident in ("Prueba", "Historia", "Timeline",
                      "IntroOutro", "Comparativa", "GraficoBarras"):
            self.assertIn(f'id="{ident}"', root)
        for rel in (
            "src/componentes/FondoAnimado.tsx",
            "src/componentes/Intro.tsx",
            "src/componentes/Outro.tsx",
            "src/componentes/Comparativa.tsx",
            "src/componentes/GraficoBarras.tsx",
            "src/componentes/index.ts",
            "src/videos/plantillas/IntroOutro.tsx",
            "src/videos/plantillas/Comparativa.tsx",
            "src/videos/plantillas/GraficoBarras.tsx",
            "plantillas/componentes.md",
        ):
            self.assertTrue((raiz / rel).is_file(), rel)
        index = (raiz / "src" / "componentes" / "index.ts").read_text(encoding="utf-8")
        for export in ("FondoAnimado", "TarjetaIntro", "TarjetaOutro",
                       "Comparativa", "GraficoBarras"):
            self.assertIn(export, index)
        for archivo in (raiz / "src" / "componentes").glob("*.tsx"):
            contenido = archivo.read_text(encoding="utf-8")
            self.assertNotIn("http://", contenido)
            self.assertNotIn("https://", contenido)

    def test_render_solo_props_no_ejecuta_remotion(self) -> None:
        historia = self.crear_historia()
        salida = self.tmp / "out" / "video.mp4"
        with patch.object(puente, "_ejecutar") as ejecutar:
            codigo = puente.main(
                [
                    "render",
                    "--historia",
                    str(historia),
                    "--salida",
                    str(salida),
                    "--solo-props",
                ]
            )
        self.assertEqual(codigo, 0)
        ejecutar.assert_not_called()
        self.assertTrue(salida.with_suffix(".props.json").is_file())
        self.assertFalse(salida.exists())


if __name__ == "__main__":
    unittest.main()
