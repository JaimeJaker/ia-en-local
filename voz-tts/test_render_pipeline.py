"""Pruebas del render por segmentos con un TTS simulado (no carga pesos)."""
from __future__ import annotations

import inspect
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.pop("VOZ_SOLO_UI", None)
import app
import torch
from gradio.helpers import special_args

ROOT = Path(__file__).resolve().parent


class DummyTTS:
    sr = 24_000
    device = "cpu"

    def __init__(self, cancel_after_first: bool = False):
        self.calls = []
        self.cancel_after_first = cancel_after_first

    def generate(self, text, **kwargs):
        self.calls.append((text, dict(kwargs)))
        if self.cancel_after_first and len(self.calls) == 1:
            app._CANCEL_REQUESTED.set()
        return torch.full((1, 2400), 0.05, dtype=torch.float32)


class SegmentedRenderTests(unittest.TestCase):
    def tearDown(self):
        app._CANCEL_REQUESTED.clear()
        app._GENERATION_ACTIVE.clear()
        app._GENERATION_QUEUED.clear()
        app._set_generation_progress(0, "", visible=False)

    def test_ui_exposes_automatic_emotion_preview(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Detectar emociones automáticamente", source)
        self.assertIn("Analizar emociones (solo vista previa)", source)
        self.assertIn("La generación automática siempre libera ambos modelos por turnos", source)
        self.assertIn("esta opción solo afecta al análisis de vista previa", source)
        self.assertIn("fn=analyze_text_for_ui", source)
        self.assertIn('choices=["Automático", *EMOTIONS]', source)
        self.assertIn('choices=["Automático", "Libre"', source)

    def test_sampling_progress_does_not_hide_cancel_feedback(self):
        for function in (app.generate_speech, app.generate_advanced_speech, app.generate_comparison):
            progress = inspect.signature(function).parameters["progress"].default
            self.assertFalse(progress.track_tqdm)

    def test_gradio_generation_event_tracks_progress(self):
        self.assertIsNotNone(special_args(app.generate_advanced_speech)[1])

    def test_generation_progress_html_exposes_percentage_and_escapes_text(self):
        app._set_generation_progress(0.53, "<Generando audio>")

        markup = app.generation_progress_html()

        self.assertIn('role="progressbar"', markup)
        self.assertIn('aria-valuenow="53"', markup)
        self.assertIn("<strong>53%</strong>", markup)
        self.assertIn("&lt;Generando audio&gt;", markup)
        self.assertNotIn("<Generando audio>", markup)

    def test_generation_progress_updates_shared_page_state(self):
        updates = []
        app._report_generation_progress(
            lambda fraction, desc: updates.append((fraction, desc)),
            0.4,
            "Generando audio",
        )

        self.assertEqual(updates, [(0.4, "Generando audio · 40%")])
        self.assertIn("aria-valuenow=\"40\"", app.generation_progress_html())

    def test_progress_component_is_connected_to_browser_polling(self):
        config = app.demo.config
        component = next(
            item for item in config["components"]
            if item.get("props", {}).get("elem_id") == "generation-progress"
        )
        endpoint = next(
            item for item in config["dependencies"]
            if item.get("api_name") == "generation_progress_html"
        )
        polling_script = next(
            item["js"] for item in config["dependencies"]
            if item.get("js") and "generation_progress_html" in item["js"]
        )

        self.assertIn(component["id"], endpoint["outputs"])
        self.assertIn("/gradio_api/run/generation_progress_html", polling_script)

    def test_audio_output_folder_is_shown_in_the_page(self):
        folder_component = next(
            item for item in app.demo.config["components"]
            if item.get("props", {}).get("elem_id") == "output-folder-path"
        )

        self.assertIn(str(app.OUTPUT_DIR), folder_component["props"]["value"])

    def test_generation_controls_are_available_in_a_collapsible_sidebar(self):
        controls = next(
            item for item in app.demo.config["components"]
            if item.get("props", {}).get("elem_id") == "tts-side"
        )

        self.assertEqual(controls["type"], "accordion")
        self.assertEqual(controls["props"]["label"], "Controles de generación")

    def test_compact_generation_controls_use_a_collapsible_sidebar_rail(self):
        responsive_script = next(
            item["js"] for item in app.demo.config["dependencies"]
            if item.get("js") and 'panel.classList.toggle("compact"' in item["js"]
        )

        self.assertIn('panel.classList.toggle("expanded"', responsive_script)
        self.assertIn('"controls-compact"', responsive_script)
        self.assertIn("content.scrollHeight + toggle.offsetHeight + 24", responsive_script)
        self.assertIn("#tts-side.compact:not(.expanded)", app.STUDIO_CSS)
        self.assertIn("flex-wrap: nowrap !important", app.STUDIO_CSS)
        self.assertIn("inset: 0 0 0 auto !important", app.STUDIO_CSS)
        self.assertIn("padding-right: 72px !important", app.STUDIO_CSS)
        self.assertIn("#tts-side > button.label-wrap::before", app.STUDIO_CSS)

    def test_audio_player_uses_supported_file_playback_configuration(self):
        player = next(
            item for item in app.demo.config["components"]
            if item.get("props", {}).get("elem_id") == "audio-output"
        )

        self.assertEqual(player["props"]["type"], "filepath")
        self.assertEqual(player["props"]["format"], "wav")
        self.assertTrue(player["props"]["waveform_options"]["show_recording_waveform"])

    def test_profile_editor_clamps_speeds_to_natural_minimum(self):
        speed_spec = next(spec for spec in app.PROFILE_CONTROL_SPECS if spec[0] == "speed")
        self.assertEqual(speed_spec[2], 1.0)
        self.assertEqual(
            app._profile_values({"Triste": {"speed": 0.8}}, "Triste")["speed"],
            1.0,
        )

    def test_trim_edge_silence_keeps_pauses_inside_the_utterance(self):
        np = __import__("numpy")
        speech = np.full(200, 0.1, dtype=np.float32)
        silence = np.zeros(200, dtype=np.float32)
        audio = np.concatenate([
            np.zeros(300, dtype=np.float32),
            speech,
            silence,
            speech,
            np.zeros(300, dtype=np.float32),
        ])

        trimmed = app._trim_edge_silence(audio, sample_rate=1000)

        head = int(1000 * app.TRIM_HEAD_PADDING_SECONDS)
        tail = int(1000 * app.TRIM_TAIL_PADDING_SECONDS)
        self.assertEqual(len(trimmed), head + 400 + 200 + tail)
        self.assertTrue(np.all(trimmed[:head] == 0))
        self.assertTrue(np.all(trimmed[head : head + 200] == 0.1))
        self.assertTrue(np.all(trimmed[head + 200 : head + 400] == 0))
        self.assertTrue(np.all(trimmed[head + 400 : head + 600] == 0.1))
        self.assertTrue(np.all(trimmed[-tail:] == 0))

    def test_trim_edge_silence_keeps_quiet_tails_and_adds_completion_margin(self):
        np = __import__("numpy")
        loud = np.full(100, 0.5, dtype=np.float32)
        quiet_tail = np.full(120, 0.0008, dtype=np.float32)
        audio = np.concatenate([
            np.zeros(200, dtype=np.float32),
            loud,
            np.zeros(50, dtype=np.float32),
            quiet_tail,
            np.zeros(300, dtype=np.float32),
        ])

        trimmed = app._trim_edge_silence(audio, sample_rate=1000)

        self.assertTrue(np.any(np.isclose(trimmed, 0.0008, atol=1e-6)))
        quiet_positions = np.flatnonzero(np.isclose(trimmed, 0.0008, atol=1e-6))
        self.assertEqual(len(quiet_positions), len(quiet_tail))
        tail = int(1000 * app.TRIM_TAIL_PADDING_SECONDS)
        self.assertTrue(np.all(trimmed[-tail:] == 0))

        ends_with_speech = np.concatenate([
            np.zeros(100, dtype=np.float32),
            np.full(200, 0.25, dtype=np.float32),
        ])
        completed = app._trim_edge_silence(ends_with_speech, sample_rate=1000)
        self.assertTrue(np.all(completed[-tail:] == 0))
        self.assertIn(0.25, completed)
        faded = app._fade_audio(completed, 1000)
        self.assertEqual(float(faded[-1]), 0.0)

    def test_director_preview_and_auto_analysis_are_available(self):
        config = app.demo.config
        self.assertTrue(
            any(
                "Detectar emociones automáticamente"
                in str(component.get("props", {}))
                for component in config["components"]
            )
        )
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Analizar emociones (solo vista previa)", source)
        generation_event = next(
            dependency for dependency in config["dependencies"]
            if dependency.get("api_name") == "generate_advanced_speech"
        )
        auto_analysis_state = app.demo.blocks[generation_event["inputs"][17]]
        self.assertIsInstance(auto_analysis_state, app.gr.Checkbox)
        self.assertIs(auto_analysis_state.value, bool(app.PREFERENCES.get("director_enabled", False)))

    def test_segment_progress_reports_percent_and_leaves_room_for_wav_save(self):
        updates = []
        segments = [{
            "text": "Primera frase. Segunda frase.",
            "emotion": "Neutral",
            "speed": 1.0,
            "intensity": 1.0,
        }]

        app._render_narration_segments(
            DummyTTS(), segments, None, "Corta", 0.1, None,
            progress=lambda fraction, desc: updates.append((fraction, desc)),
        )

        self.assertTrue(any("0%" in desc for _, desc in updates))
        self.assertIn("95%", updates[-1][1])
        self.assertEqual(updates[-1][0], 0.95)

    def test_auto_device_requires_four_point_five_gib_to_load_on_gpu(self):
        total_bytes = 6 * 1024**3
        with patch.object(app.torch.cuda, "is_available", return_value=True), patch.object(
            app.torch.cuda, "mem_get_info"
        ) as mem_get_info, patch.object(app.torch.cuda, "get_device_name", return_value="RTX"), patch.object(
            app, "_MODEL", None
        ), patch.object(app, "_MODEL_DEVICE", None):
            mem_get_info.return_value = (app.GPU_LOAD_MIN_FREE_BYTES - 1, total_bytes)
            self.assertEqual(app._device_choice()[0], "cpu")

            mem_get_info.return_value = (app.GPU_LOAD_MIN_FREE_BYTES, total_bytes)
            self.assertEqual(app._device_choice()[0], "cuda")

    def test_selected_device_is_saved_in_preferences(self):
        original_preferences = dict(app.PREFERENCES)
        try:
            with patch.object(app, "save_preferences"):
                settings = app._persist_ui_preferences(
                    "Voz integrada", "CPU", "Neutral", 0.65, "Libre",
                    1.0, 0.5, 0.5, 0.8, 2.0, 0.05, 1.0, "",
                    "Normal", 0.22, False,
                    "http://127.0.0.1:8080/v1/chat/completions", "qwen4", True, True,
                )
            self.assertEqual(settings["device"], "CPU")
        finally:
            app.PREFERENCES.clear()
            app.PREFERENCES.update(original_preferences)

    def test_cancel_request_sets_flag_and_explains_in_flight_wait(self):
        app._GENERATION_ACTIVE.set()

        message = app.request_cancel()

        self.assertTrue(app._CANCEL_REQUESTED.is_set())
        self.assertIn("Cancelación solicitada", message)
        self.assertIn("terminar la frase TTS", message)

    def test_cancel_request_removes_generation_waiting_in_queue(self):
        app._GENERATION_QUEUED.set()

        message = app.request_cancel()

        self.assertTrue(app._CANCEL_REQUESTED.is_set())
        self.assertFalse(app._GENERATION_QUEUED.is_set())
        self.assertIn("en cola", message)

    def test_prepare_generation_marks_request_as_queued(self):
        app._CANCEL_REQUESTED.set()

        app.prepare_generation_request()

        self.assertFalse(app._CANCEL_REQUESTED.is_set())
        self.assertTrue(app._GENERATION_QUEUED.is_set())
        self.assertIn("aria-valuenow=\"0\"", app.generation_progress_html())

    def test_passes_supported_controls_and_voice_prompt_once(self):
        model = DummyTTS()
        prompt = Path(app.VOICES_DIR) / "voz_de_narrador.wav"
        segments = [
            {"text": "Primera frase.", "emotion": "Neutral", "intensity": 1, "speed": 1, "exaggeration": 0.6, "cfg_weight": 0.4, "temperature": 0.7, "pause_after": 0.02},
            {"text": "Segunda frase.", "emotion": "Dramático", "intensity": 1, "speed": 1, "exaggeration": 0.8, "cfg_weight": 0.3, "temperature": 0.9, "pause_after": 0},
        ]
        audio, cancelled, completed = app._render_narration_segments(
            model, segments, prompt, "Corta", 0.1, 123, None,
            repetition_penalty=2.2, min_p=0.07, top_p=0.95,
        )
        self.assertFalse(cancelled)
        self.assertEqual(completed, 2)
        self.assertEqual(len(model.calls), 2)
        self.assertEqual(model.calls[0][1]["audio_prompt_path"], str(prompt))
        self.assertNotIn("audio_prompt_path", model.calls[1][1])
        for _, kwargs in model.calls:
            self.assertEqual(kwargs["language_id"], "es")
            self.assertEqual(kwargs["repetition_penalty"], 2.2)
            self.assertEqual(kwargs["min_p"], 0.07)
            self.assertEqual(kwargs["top_p"], 0.95)
        self.assertEqual(model.calls[0][1]["exaggeration"], 0.6)
        self.assertEqual(model.calls[1][1]["cfg_weight"], 0.3)
        self.assertIsNotNone(audio)
        self.assertGreater(len(audio), 4800)

    def test_cancel_stops_between_model_calls_and_keeps_partial_audio(self):
        model = DummyTTS(cancel_after_first=True)
        segments = [
            {"text": "Primera frase.", "emotion": "Neutral", "speed": 1, "intensity": 1},
            {"text": "Segunda frase.", "emotion": "Neutral", "speed": 1, "intensity": 1},
        ]
        audio, cancelled, completed = app._render_narration_segments(
            model, segments, None, "Corta", 0.1, None,
        )
        self.assertTrue(cancelled)
        self.assertEqual(completed, 1)
        self.assertEqual(len(model.calls), 1)
        self.assertIsNotNone(audio)

    def test_profile_comparison_runs_four_jobs_sequentially(self):
        model = DummyTTS()
        seen_profiles = []

        def fake_render(_model, segments, *_args, **_kwargs):
            first = segments[0]
            seen_profiles.append((first["emotion"], first["speed"], first["exaggeration"], first["cfg_weight"]))
            return __import__("numpy").zeros(16, dtype="float32"), False, 1

        with patch.object(app, "_get_model", return_value=(model, "cpu", "CPU simulado")), patch.object(
            app, "_render_narration_segments", side_effect=fake_render
        ), patch.object(app, "_save_audio", side_effect=lambda _audio, _sr, prefix="voz": prefix + ".wav"):
            results = app.generate_comparison(
                "Misma frase.", "Voz integrada", 0.65, 2.0, 0.05, 1.0,
                "Corta", 0.1, "123", False,
            )
        self.assertEqual([item[0] for item in seen_profiles], ["Neutral", "Feliz", "Triste", "Dramático"])
        self.assertEqual(len(set(seen_profiles)), 4)
        self.assertEqual(len(results), 5)
        self.assertEqual(results[:4], ("comparacion_neutral.wav", "comparacion_feliz.wav", "comparacion_triste.wav", "comparacion_dramático.wav"))
        self.assertIn("4/4", results[4])

    def test_profile_slider_values_are_saved_by_profile_and_parameter(self):
        values = [
            profile[key]
            for profile in app.PROFILE_DEFAULTS.values()
            for key, _, _, _, _ in app.PROFILE_CONTROL_SPECS
        ]
        values[0] = 1.08
        values[1] = 0.81
        original_preferences = dict(app.PREFERENCES)

        try:
            with patch.object(app, "save_preferences") as save:
                message = app.save_profile_editor(*values)

            saved = save.call_args.args[1]
            self.assertEqual(saved["profiles"]["Neutral"]["speed"], 1.08)
            self.assertEqual(saved["profiles"]["Neutral"]["exaggeration"], 0.81)
            self.assertIn("Perfiles guardados", message)
        finally:
            app.PREFERENCES.clear()
            app.PREFERENCES.update(original_preferences)

    def test_generated_audio_uses_safe_user_filename_and_returns_player_value(self):
        segments = [{"text": "Hola.", "emotion": "Neutral", "speed": 1.0, "intensity": 1.0}]
        fake_audio_path = str(Path(app.OUTPUT_DIR) / "Mi_historia_20261213.wav")
        with patch.object(app, "_persist_ui_preferences", return_value={"seed": None}), patch.object(
            app, "_segments_for_generation", return_value=(segments, False)
        ), patch.object(
            app, "_get_model", return_value=(DummyTTS(), "cpu", "CPU simulado")
        ), patch.object(
            app, "_render_narration_segments", return_value=(__import__("numpy").zeros(16, dtype="float32"), False, 1)
        ), patch.object(
            app, "_save_audio", return_value=fake_audio_path
        ) as save_audio:
            result = app.generate_advanced_speech(
                "Hola.", "Mi historia.wav", "Voz integrada", "Neutral", 0.65, "Libre",
                "CPU", 1.0, 0.5, 0.5, 0.8, 2.0, 0.05, 1.0, "",
                "Normal", 0.22, False, "http://127.0.0.1:8080/v1/chat/completions",
                "qwen4", True, True, "", None,
                *[
                    profile[key]
                    for profile in app.PROFILE_DEFAULTS.values()
                    for key, _, _, _, _ in app.PROFILE_CONTROL_SPECS
                ],
            )

        self.assertEqual(save_audio.call_args.args[2], "Mi_historia")
        self.assertEqual(result[0], fake_audio_path)
        self.assertIn("Mi_historia_20261213.wav", result[1])

    def test_automatic_profile_and_style_activate_qwen_director(self):
        segments = [{"text": "Hola.", "emotion": "Neutral", "speed": 1.0, "intensity": 1.0}]
        fake_audio_path = str(Path(app.OUTPUT_DIR) / "Mi_historia.wav")
        with patch.object(app, "_persist_ui_preferences", return_value={"seed": None}), patch.object(
            app, "_segments_for_generation", return_value=(segments, True)
        ) as segment_request, patch.object(
            app, "_get_model", return_value=(DummyTTS(), "cpu", "CPU simulado")
        ), patch.object(
            app, "_render_narration_segments", return_value=(__import__("numpy").zeros(16, dtype="float32"), False, 1)
        ), patch.object(
            app, "_save_audio", return_value=fake_audio_path
        ), patch.object(
            app, "_release_model"
        ), patch.object(
            app, "_handoff_qwen_proxy", return_value=(True, "asleep")
        ), patch.object(
            app, "_resume_qwen_proxy", return_value=(True, "awake")
        ):
            app.generate_advanced_speech(
                "Hola.", "Mi historia.wav", "Voz integrada", "Automático", 0.65, "Automático",
                "CPU", 1.0, 0.5, 0.5, 0.8, 2.0, 0.05, 1.0, "",
                "Normal", 0.22, False, "http://127.0.0.1:8082/v1/chat/completions",
                "qwen4", True, True, "", None,
                *[
                    profile[key]
                    for profile in app.PROFILE_DEFAULTS.values()
                    for key, _, _, _, _ in app.PROFILE_CONTROL_SPECS
                ],
            )

        self.assertTrue(segment_request.call_args.args[2])

    def test_automatic_generation_hands_resources_from_qwen_to_chatterbox_and_back(self):
        events = []
        segments = [{"text": "Hola.", "emotion": "Neutral", "speed": 1.0, "intensity": 1.0}]
        fake_audio_path = str(Path(app.OUTPUT_DIR) / "Mi_historia.wav")

        def segment_request(*args, **kwargs):
            events.append("analyze_qwen")
            return segments, True

        def release_model():
            events.append("release_chatterbox")

        def get_model(*args, **kwargs):
            events.append("load_chatterbox")
            return DummyTTS(), "cpu", "CPU simulado"

        def render(*args, **kwargs):
            events.append("synthesize")
            return __import__("numpy").zeros(16, dtype="float32"), False, 1

        def save_audio(*args, **kwargs):
            events.append("save_audio")
            return fake_audio_path

        def handoff():
            events.append("handoff_qwen")
            return True, "asleep"

        def resume():
            events.append("reload_qwen")
            return True, "awake"

        with patch.object(app, "_persist_ui_preferences", return_value={"seed": None}), patch.object(
            app, "_segments_for_generation", side_effect=segment_request
        ), patch.object(
            app, "_release_model", side_effect=release_model
        ), patch.object(
            app, "_handoff_qwen_proxy", side_effect=handoff
        ), patch.object(
            app, "_get_model", side_effect=get_model
        ), patch.object(
            app, "_render_narration_segments", side_effect=render
        ), patch.object(
            app, "_save_audio", side_effect=save_audio
        ), patch.object(
            app, "_resume_qwen_proxy", side_effect=resume
        ):
            result = app.generate_advanced_speech(
                "Hola.", "Mi historia.wav", "Voz integrada", "Automático", 0.65, "Automático",
                "CPU", 1.0, 0.5, 0.5, 0.8, 2.0, 0.05, 1.0, "",
                "Normal", 0.22, False, "http://127.0.0.1:8082/v1/chat/completions",
                "qwen4", True, True, "", None,
                *[
                    profile[key]
                    for profile in app.PROFILE_DEFAULTS.values()
                    for key, _, _, _, _ in app.PROFILE_CONTROL_SPECS
                ],
            )

        self.assertEqual(
            events,
            [
                "release_chatterbox",
                "analyze_qwen",
                "handoff_qwen",
                "load_chatterbox",
                "synthesize",
                "save_audio",
                "release_chatterbox",
                "reload_qwen",
            ],
        )
        self.assertEqual(result[0], fake_audio_path)
        self.assertIn("Qwen se recargó", result[1])

    def test_automatic_generation_does_not_synthesize_without_confirmed_handoff(self):
        segments = [{"text": "Hola.", "emotion": "Neutral", "speed": 1.0, "intensity": 1.0}]
        with patch.object(app, "_persist_ui_preferences", return_value={"seed": None}), patch.object(
            app, "_segments_for_generation", return_value=(segments, True)
        ), patch.object(
            app, "_release_model"
        ), patch.object(
            app, "_handoff_qwen_proxy", return_value=(False, "backend externo")
        ), patch.object(
            app, "_get_model"
        ) as load_model:
            with self.assertRaisesRegex(app.gr.Error, "backend externo"):
                app.generate_advanced_speech(
                    "Hola.", "Mi historia.wav", "Voz integrada", "Automático", 0.65, "Automático",
                    "CPU", 1.0, 0.5, 0.5, 0.8, 2.0, 0.05, 1.0, "",
                    "Normal", 0.22, False, "http://127.0.0.1:8082/v1/chat/completions",
                    "qwen4", True, True, "", None,
                    *[
                        profile[key]
                        for profile in app.PROFILE_DEFAULTS.values()
                        for key, _, _, _, _ in app.PROFILE_CONTROL_SPECS
                    ],
                )

        load_model.assert_not_called()

    def test_auto_director_keeps_distinct_emotions_for_narration_segments(self):
        source_segments = [
            {"text": "¡Qué alegría!", "emotion": "Feliz", "intensity": 0.8},
            {"text": "No volverá...", "emotion": "Triste", "intensity": 0.6},
        ]
        with patch.object(app, "analyze_with_director", return_value=source_segments) as analyze:
            segments, used_director = app._segments_for_generation(
                "¡Qué alegría!No volverá...", "", True,
                "http://127.0.0.1:8082/v1/chat/completions", "qwen4", True,
                "Neutral", 1.0, 1.0, 0.5, 0.5, 0.8, "Normal", 0.22,
            )

        self.assertTrue(used_director)
        analyze.assert_called_once()
        self.assertEqual([item["emotion"] for item in segments], ["Feliz", "Triste"])
        self.assertEqual(
            [item["speed"] for item in segments],
            [
                app._profile_values(app.PREFERENCES.get("profiles", {}), "Feliz")["speed"],
                app._profile_values(app.PREFERENCES.get("profiles", {}), "Triste")["speed"],
            ],
        )
        app._DIRECTOR_WAS_USED.clear()

    def test_output_name_is_safe_and_requires_nonempty_name(self):
        self.assertEqual(app._safe_output_name("  Mi historia.wav "), "Mi_historia")
        self.assertEqual(app._safe_output_name(r"..\cuento:terror"), "cuento_terror")
        with self.assertRaisesRegex(app.gr.Error, "Escribe un nombre"):
            app._safe_output_name(" . / ")

    def test_source_has_no_double_encoded_text(self):
        source = Path(app.__file__).read_text(encoding="utf-8")
        for marker in ("Ã", "Â", "â€"):
            self.assertNotIn(marker, source)

    def test_output_preferences_are_persisted(self):
        original = dict(app.PREFERENCES)
        try:
            with patch.object(app, "save_preferences") as save:
                message = app.save_output_preferences("mp3", True)
            saved = save.call_args.args[1]
            self.assertEqual(saved["output_format"], "mp3")
            self.assertTrue(saved["normalize_output"])
            self.assertIn("MP3", message)
        finally:
            app.PREFERENCES.clear()
            app.PREFERENCES.update(original)

    def test_output_retention_removes_oldest_local_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            original = app.OUTPUT_DIR
            app.OUTPUT_DIR = Path(directory)
            try:
                for index in range(103):
                    path = app.OUTPUT_DIR / f"voz_{index:03d}.wav"
                    path.write_bytes(b"x")
                    os.utime(path, (index, index))
                app._enforce_output_retention(limit=100)
                remaining = list(app.OUTPUT_DIR.glob("*.wav"))
                self.assertEqual(len(remaining), 100)
                self.assertFalse((app.OUTPUT_DIR / "voz_000.wav").exists())
            finally:
                app.OUTPUT_DIR = original

    def test_render_uses_torch_inference_mode(self):
        source = inspect.getsource(app._render_narration_segments)
        self.assertIn("torch.inference_mode()", source)

    def test_phase2_exports_segments_and_saves_chapter_queue(self):
        original = dict(app.PREFERENCES)
        try:
            app.PREFERENCES["lexicon"] = {"IA": "I A"}
            exported = app.export_segmented_json(
                "IA funciona.", "Neutral", 0.65, 1.0,
            )
            self.assertIn("I A funciona.", exported)
            with patch.object(app, "save_preferences"):
                message = app.save_chapter_queue("Capítulo uno.\n\nCapítulo dos.")
            self.assertIn("2 capítulos", message)
        finally:
            app.PREFERENCES.clear()
            app.PREFERENCES.update(original)

    def test_phase2_render_supports_speaker_voice_map(self):
        source = inspect.getsource(app._render_narration_segments)
        self.assertIn("speaker_voice_map", source)
        self.assertIn("streaming_prefix", source)

    def test_phase3_uses_central_configuration(self):
        self.assertEqual(str(app.PROJECT_DIR), app.CONFIG["project_dir"])
        self.assertEqual(str(app.MODEL_DIR), app.CONFIG["model_dir"])
        self.assertEqual(str(app.CACHE_DIR), app.CONFIG["cache_dir"])
        self.assertGreater(app.GPU_LOAD_MIN_FREE_BYTES, app.GPU_KEEP_MIN_FREE_BYTES)

    def test_import_external_manga_script_previews_speakers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "guion.json"
            path.write_text(
                __import__("json").dumps({
                    "lineas": [
                        {"texto": "Hola.", "speaker": "Ana"},
                        {"texto": "Estoy aquí.", "hablante": "Narrador"},
                    ]
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            text, segments_json, preview = app.import_external_manga_script(str(path))
        self.assertEqual(text, "Hola.\nEstoy aquí.")
        self.assertIn("Ana", preview)
        self.assertIn("Narrador", preview)
        parsed = app.parse_segments_json(segments_json, text)
        self.assertEqual([item["speaker"] for item in parsed], ["Ana", "Narrador"])

    def test_sleep_proxy_helper_handles_success_and_failure(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def read(self): return b'{"status":"asleep","backend_running":false}'

        opener = MagicMock()
        opener.open.return_value = Response()
        with patch.object(app.urllib.request, "build_opener", return_value=opener):
            slept, status = app._sleep_qwen_proxy(wait=True)

        self.assertTrue(slept)
        self.assertEqual(status, "asleep")

    def test_qwen_handoff_helpers_require_unloaded_and_reloaded_states(self):
        class Response:
            def __init__(self, payload):
                self.payload = payload
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def read(self): return json.dumps(self.payload).encode("utf-8")

        opener = MagicMock()
        opener.open.side_effect = [
            Response({
                "status": "asleep",
                "backend_running": False,
                "resource_handoff": True,
            }),
            Response({
                "status": "awake",
                "backend_running": True,
                "resource_handoff": False,
            }),
        ]
        with patch.object(app.urllib.request, "build_opener", return_value=opener):
            handed_off, handoff_status = app._handoff_qwen_proxy()
            resumed, resume_status = app._resume_qwen_proxy(timeout=2)

        self.assertTrue(handed_off)
        self.assertEqual(handoff_status, "asleep")
        self.assertTrue(resumed)
        self.assertEqual(resume_status, "awake")
        self.assertIn("/_handoff?wait=1", opener.open.call_args_list[0].args[0].full_url)
        self.assertIn("/_resume", opener.open.call_args_list[1].args[0].full_url)

    def test_auto_device_after_director_sleeps_proxy_and_uses_cuda_when_vram_frees(self):
        model = DummyTTS()
        app._DIRECTOR_WAS_USED.set()
        try:
            preferred = app._preferred_device("Auto (recomendado)", True)
            self.assertIsNone(preferred)
            mem_calls = iter([
                (app.GPU_LOAD_MIN_FREE_BYTES // 2, 6 * 1024**3),
                (app.GPU_LOAD_MIN_FREE_BYTES + 1024**2, 6 * 1024**3),
            ])
            with patch.object(app.torch.cuda, "is_available", return_value=True), patch.object(
                app.torch.cuda, "mem_get_info", side_effect=lambda: next(mem_calls)
            ), patch.object(app.torch.cuda, "empty_cache"), patch.object(
                app.torch.cuda, "get_device_name", return_value="RTX 2060"
            ), patch.object(
                app, "_sleep_qwen_proxy", return_value=(True, "asleep")
            ) as sleep_proxy, patch.object(
                app, "_load_latam_model", return_value=model
            ) as load_model, patch.object(app._GPU_LEASE, "acquire"), patch.object(
                app, "_MODEL", None
            ), patch.object(app, "_MODEL_DEVICE", None):
                loaded, device, reason = app._get_model(
                    preferred_device=preferred,
                    avoid_gpu_overlap=True,
                )
            sleep_proxy.assert_called_once_with(wait=True)
            load_model.assert_called_once_with("cuda")
            self.assertIs(loaded, model)
            self.assertEqual(device, "cuda")
            self.assertIn("Proxy Qwen detenido", reason)
        finally:
            app._DIRECTOR_WAS_USED.clear()

    def test_cuda_load_falls_back_to_cpu_when_shared_gpu_is_reserved(self):
        model = DummyTTS()
        with patch.object(app, "_device_choice", return_value=("cuda", "GPU lista")), patch.object(
            app._GPU_LEASE, "acquire", side_effect=app.ResourceBusy("GPU reservada por Qwen.")
        ), patch.object(app, "_load_latam_model", return_value=model) as load_model, patch.object(
            app, "_MODEL", None
        ), patch.object(app, "_MODEL_DEVICE", None):
            loaded, device, reason = app._get_model()

        load_model.assert_called_once_with("cpu")
        self.assertIs(loaded, model)
        self.assertEqual(device, "cpu")
        self.assertIn("GPU reservada por Qwen", reason)

    def test_browser_lifecycle_does_not_stop_on_tab_visibility_change(self):
        self.assertNotIn("visibilitychange", app.BROWSER_LIFECYCLE_HEAD)
        self.assertNotIn("document.hidden", app.BROWSER_LIFECYCLE_HEAD)
        self.assertIn("event.persisted", app.BROWSER_LIFECYCLE_HEAD)

    def test_comparison_respects_forced_cpu_device(self):
        model = DummyTTS()
        seen = {}

        def fake_get_model(progress=None, preferred_device=None, avoid_gpu_overlap=False):
            seen["preferred_device"] = preferred_device
            return model, "cpu", "CPU simulado"

        with patch.object(app, "_get_model", side_effect=fake_get_model), patch.object(
            app,
            "_render_narration_segments",
            return_value=(__import__("numpy").zeros(16, dtype="float32"), False, 1),
        ), patch.object(app, "_save_audio", side_effect=lambda *args, **kwargs: "salida.wav"):
            results = app.generate_comparison(
                "Misma frase.", "Voz integrada", 0.65, 2.0, 0.05, 1.0,
                "Corta", 0.1, "123", "CPU",
            )

        self.assertEqual(seen["preferred_device"], "cpu")
        self.assertIn("4/4", results[4])

    def test_restore_recommended_profiles_returns_defaults_and_saves(self):
        original_preferences = dict(app.PREFERENCES)
        try:
            with patch.object(app, "save_preferences") as save:
                values = app.restore_recommended_profiles("Feliz")

            self.assertEqual(
                len(values),
                len(app.PROFILE_DEFAULTS) * len(app.PROFILE_CONTROL_SPECS) + 5,
            )
            self.assertEqual(values[0], app.PROFILE_DEFAULTS["Neutral"]["speed"])
            self.assertIn("restaurados", values[48])
            self.assertEqual(values[49], app.PROFILE_DEFAULTS["Feliz"]["speed"])
            self.assertEqual(values[50], app.PROFILE_DEFAULTS["Feliz"]["exaggeration"])
            self.assertEqual(values[51], app.PROFILE_DEFAULTS["Feliz"]["cfg_weight"])
            self.assertEqual(values[52], app.PROFILE_DEFAULTS["Feliz"]["temperature"])
            saved = save.call_args.args[1]
            self.assertEqual(
                saved["profiles"]["Feliz"]["speed"],
                app.PROFILE_DEFAULTS["Feliz"]["speed"],
            )
        finally:
            app.PREFERENCES.clear()
            app.PREFERENCES.update(original_preferences)

    def test_generation_preferences_do_not_overwrite_profiles(self):
        original_preferences = dict(app.PREFERENCES)
        custom_profiles = {
            name: dict(values) for name, values in app.PROFILE_DEFAULTS.items()
        }
        custom_profiles["Feliz"]["speed"] = 1.19
        try:
            app.PREFERENCES["profiles"] = custom_profiles
            with patch.object(app, "save_preferences") as save:
                settings = app._persist_ui_preferences(
                    "Voz integrada", "CPU", "Neutral", 0.65, "Libre",
                    1.0, 0.5, 0.5, 0.8, 2.0, 0.05, 1.0, "",
                    "Normal", 0.22, False,
                    "http://127.0.0.1:8080/v1/chat/completions", "qwen4", True, True,
                )

            saved = save.call_args.args[1]
            self.assertEqual(saved["profiles"]["Feliz"]["speed"], 1.19)
            self.assertEqual(settings["profiles"]["Feliz"]["speed"], 1.19)
        finally:
            app.PREFERENCES.clear()
            app.PREFERENCES.update(original_preferences)

    def test_deleted_voice_is_moved_to_local_trash(self):
        with tempfile.TemporaryDirectory() as directory:
            voices = Path(directory)
            trash = voices / ".papelera"
            source = voices / "prueba.wav"
            source.write_bytes(b"RIFF")

            with patch.object(app, "VOICES_DIR", voices), patch.object(
                app, "VOICE_TRASH_DIR", trash
            ):
                _audio, status, _tts, _manager = app.delete_voice(
                    "prueba", "Voz integrada"
                )

            self.assertFalse(source.exists())
            self.assertEqual(len(list(trash.glob("prueba_*.wav"))), 1)
            self.assertIn("papelera", status)


if __name__ == "__main__":
    unittest.main()
