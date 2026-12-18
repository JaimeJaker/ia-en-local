"""Pruebas offline de los componentes puros del director y los perfiles."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from narration import (
    EMOTIONS,
    PAUSE_MODES,
    PROFILE_DEFAULTS,
    analyze_with_director,
    apply_lexicon,
    default_segments,
    load_preferences,
    parse_segments_json,
    save_preferences,
    split_text_exact,
    validate_local_endpoint,
)


class TextSegmentationTests(unittest.TestCase):
    def test_apply_lexicon_uses_literal_replacements(self):
        self.assertEqual(
            apply_lexicon("IA en México", {"IA": "I A", "México": "Méjico"}),
            "I A en Méjico",
        )

    def test_split_preserves_every_character_and_order(self):
        samples = [
            "María abrió la puerta.\nNo podía creerlo.\n\nSu hermano había regresado después de diez años.",
            "¿Qué pasó? —preguntó.\n¡No lo sé!…",
            "Una palabra extraordinariamente larga " * 30,
            "\n\n\t   ",
            "Primera frase. Segunda frase sin final",
        ]
        for original in samples:
            parts = split_text_exact(original, max_chars=35)
            self.assertEqual("".join(parts), original)
            self.assertTrue(all(parts))

    def test_director_splitting_keeps_sentences_as_distinct_segments(self):
        original = "Primera frase. Segunda frase. Tercera frase."
        segments = split_text_exact(original, merge_phrases=False)
        self.assertEqual(segments, ["Primera frase. ", "Segunda frase. ", "Tercera frase."])
        self.assertEqual("".join(segments), original)

    def test_default_segments_are_ordered_and_conservative(self):
        text = "Inicio. Cambio inesperado. Final triste."
        segments = default_segments(text, "Dramático")
        self.assertEqual("".join(item["text"] for item in segments), text)
        self.assertTrue(all(item["emotion"] == "Dramático" for item in segments))
        self.assertTrue(all(item["speed"] > 0 for item in segments))


class DirectorValidationTests(unittest.TestCase):
    def test_rejects_rewritten_or_missing_text(self):
        original = "María abrió la puerta."
        with self.assertRaisesRegex(ValueError, "cambió"):
            parse_segments_json(json.dumps({"segments": [{"text": "María abrió la puerta", "emotion": "Sorprendido"}]}), original)

    def test_rejects_unknown_emotion_and_invalid_json(self):
        with self.assertRaisesRegex(ValueError, "Emoción no admitida"):
            parse_segments_json(json.dumps({"segments": [{"text": "Hola.", "emotion": "Furiosa"}]}), "Hola.")
        with self.assertRaisesRegex(ValueError, "JSON"):
            parse_segments_json("{", "texto")

    def test_accepts_exact_content_and_clamps_parameters(self):
        original = "María abrió la puerta.\nSorpresa."
        payload = {"segments": [
            {"text": "María abrió la puerta.\n", "emotion": "Neutral", "speed": 5},
            {"text": "Sorpresa.", "emotion": "Sorprendido", "temperature": -1},
        ]}
        parsed = parse_segments_json(json.dumps(payload, ensure_ascii=False), original)
        self.assertEqual("".join(item["text"] for item in parsed), original)
        self.assertEqual(parsed[0]["speed"], 1.25)
        self.assertEqual(parsed[1]["temperature"], 0.2)

    def test_openai_compatible_director_request_is_structured_and_validated(self):
        original = "María abrió la puerta."
        content = json.dumps({"segments": [{
            "index": 0, "emotion": "Sorprendido", "speaker": "Narrador",
            "intensity": 0.65, "pause_after": 0.22,
        }]}, ensure_ascii=False)

        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return False
            def read(self):
                return json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

        with patch("narration.urllib.request.urlopen", return_value=Response()) as urlopen:
            segments = analyze_with_director(original, "http://127.0.0.1:1234/v1/chat/completions", "qwen4")
        self.assertEqual("".join(item["text"] for item in segments), original)
        request = urlopen.call_args.args[0]
        request_body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request_body["model"], "qwen4")
        response_format = request_body["response_format"]
        self.assertEqual(response_format["type"], "json_schema")
        self.assertEqual(
            response_format["json_schema"]["schema"]["properties"]
            ["segments"]["items"]["properties"]["emotion"]["enum"],
            list(EMOTIONS),
        )
        self.assertIn('"text": "María abrió la puerta."', request_body["messages"][1]["content"])
        self.assertEqual(request_body["max_tokens"], 8192)
        self.assertEqual(request_body["reasoning_effort"], "off")
        self.assertFalse(request_body["chat_template_kwargs"]["enable_thinking"])
        self.assertNotIn("Authorization", request.header_items())

    def test_incomplete_director_json_reports_an_actionable_error(self):
        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return False
            def read(self):
                return json.dumps({
                    "choices": [{"message": {"content": '{"segments":[{"index":0}'}}]
                }).encode("utf-8")

        with patch("narration.urllib.request.urlopen", return_value=Response()):
            with self.assertRaisesRegex(RuntimeError, "JSON incompleto o inválido"):
                analyze_with_director(
                    "Hola.", "http://127.0.0.1:1234/v1/chat/completions", "qwen4"
                )

    def test_director_labels_map_to_exact_long_text_segments(self):
        original = "María " + "observó " * 80 + "la puerta."
        content = json.dumps({"segments": [
            {"index": index, "emotion": "Neutral", "speaker": "Narrador", "intensity": 0.6, "pause_after": 0.2}
            for index in range(3)
        ]}, ensure_ascii=False)

        class Response:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return False
            def read(self):
                return json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

        with patch("narration.urllib.request.urlopen", return_value=Response()):
            segments = analyze_with_director(
                original, "http://127.0.0.1:1234/v1/chat/completions", "qwen4"
            )

        self.assertEqual(len(segments), 3)
        self.assertEqual("".join(item["text"] for item in segments), original)

    def test_long_text_is_analyzed_sequentially_in_conserved_chunks(self):
        original = "Una frase con contexto. " * 400
        seen = []

        def fake_chunk(source, endpoint, model, timeout=180):
            seen.append("".join(source))
            return [{"text": segment, "emotion": "Neutral"} for segment in source]

        with patch("narration._analyze_director_chunk", side_effect=fake_chunk):
            segments = analyze_with_director(original, "http://127.0.0.1:8080/v1/chat/completions", "qwen4")
        self.assertGreater(len(seen), 1)
        self.assertTrue(all(len(chunk) <= 1200 for chunk in seen))
        self.assertEqual("".join(item["text"] for item in segments), original)

    def test_long_analysis_can_cancel_between_endpoint_requests(self):
        original = "Una frase. " * 900
        seen = []

        def fake_chunk(source, endpoint, model, timeout=180):
            seen.append(source)
            return [{"text": segment, "emotion": "Neutral"} for segment in source]

        with patch("narration._analyze_director_chunk", side_effect=fake_chunk):
            with self.assertRaisesRegex(InterruptedError, "cancelado"):
                analyze_with_director(original, "http://127.0.0.1:8080/v1/chat/completions", "qwen4", cancel_check=lambda: len(seen) > 0)
        self.assertEqual(len(seen), 1)

    def test_director_endpoint_is_loopback_only_and_rejects_embedded_secrets(self):
        self.assertEqual(validate_local_endpoint("http://127.0.0.1:8080/v1/chat/completions"), "http://127.0.0.1:8080/v1/chat/completions")
        for endpoint in (
            "https://example.com/v1/chat/completions",
            "http://user:password@localhost:8080/v1/chat/completions",
            "http://localhost:8080/v1/chat/completions?token=secret",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                validate_local_endpoint(endpoint)

    def test_profiles_cover_requested_styles(self):
        self.assertEqual(len(EMOTIONS), 12)
        self.assertEqual(set(PROFILE_DEFAULTS["Neutral"]), {"exaggeration", "cfg_weight", "temperature", "speed"})
        self.assertTrue(all(values["speed"] >= 1.0 for values in PROFILE_DEFAULTS.values()))
        self.assertGreater(PROFILE_DEFAULTS["Feliz"]["speed"], PROFILE_DEFAULTS["Triste"]["speed"])
        self.assertGreater(PROFILE_DEFAULTS["Feliz"]["exaggeration"], PROFILE_DEFAULTS["Neutral"]["exaggeration"])

    def test_narration_pause_modes_have_tighter_normal_rhythm(self):
        self.assertLess(PAUSE_MODES["Corta"], PAUSE_MODES["Normal"])
        self.assertLess(PAUSE_MODES["Normal"], PAUSE_MODES["Dramática"])
        self.assertLessEqual(PAUSE_MODES["Normal"], 0.10)


class PreferenceTests(unittest.TestCase):
    def test_saved_profile_speeds_are_clamped_to_at_least_one(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preferencias.json"
            path.write_text(
                json.dumps({"profiles": {"Triste": {"speed": 0.8}}}),
                encoding="utf-8",
            )

            preferences = load_preferences(path)

        self.assertEqual(preferences["profiles"]["Triste"]["speed"], 1.0)

    def test_preferences_roundtrip_and_do_not_keep_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preferencias.json"
            values = load_preferences(path)
            values.update({
                "voice": "voz_prueba",
                "output_format": "mp3",
                "normalize_output": False,
                "director_endpoint": "http://127.0.0.1:1234/v1/chat/completions",
                "api_key": "no persistir",
                "director_api_key": "tampoco",
            })
            save_preferences(path, values)
            restored = load_preferences(path)
            self.assertEqual(restored["voice"], "voz_prueba")
            self.assertEqual(restored["output_format"], "mp3")
            self.assertFalse(restored["normalize_output"])
            self.assertNotIn("api_key", json.loads(path.read_text(encoding="utf-8")))
            self.assertNotIn("director_api_key", json.loads(path.read_text(encoding="utf-8")))
            self.assertIn("Feliz", restored["profiles"])

    def test_invalid_or_missing_preferences_fall_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.json"
            self.assertEqual(load_preferences(path)["profile"], "Neutral")
            path.write_text("no json", encoding="utf-8")
            self.assertEqual(load_preferences(path)["director_model"], "qwen4")

    def test_automatic_profile_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "preferencias.json"
            path.write_text(json.dumps({"profile": "Automático"}), encoding="utf-8")
            self.assertEqual(load_preferences(path)["profile"], "Automático")


if __name__ == "__main__":
    unittest.main()
