import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("video_mcp_server", ROOT / "video_mcp_server.py")
video = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = video
SPEC.loader.exec_module(video)


class TimeTests(unittest.TestCase):
    def test_parse_timestamp_formats(self):
        self.assertEqual(video.parse_time("45"), 45)
        self.assertEqual(video.parse_time("01:20"), 80)
        self.assertEqual(video.parse_time("01:02:03.5"), 3723.5)

    def test_invalid_times_rejected(self):
        for value in ("1:80", "-1", "wat", float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                video.parse_time(value)

    def test_format_time(self):
        self.assertEqual(video.format_time(45.25), "00:00:45.250")
        self.assertEqual(video.format_time(3723.5), "01:02:03.500")


class AudioTests(unittest.TestCase):
    def test_srt_parser_marks_external_subtitles(self):
        text = """1
00:00:01,000 --> 00:00:03,500
Hola desde el subtitulo

2
00:00:05.000 --> 00:00:06.000
Segunda linea
"""
        entries = video.parse_srt(text)
        self.assertEqual(entries[0]["start"], 1.0)
        self.assertEqual(entries[0]["end"], 3.5)
        self.assertEqual(entries[0]["source"], "external_subtitle")
        self.assertIn("Hola", entries[0]["text"])

    def test_interval_transcription_adjusts_absolute_timestamps(self):
        seen = {}

        class FakeSegment:
            start = 0.5
            end = 1.25
            text = " frase"

        class FakeInfo:
            language = "es"

        class FakeWhisper:
            def __init__(self, *args, **kwargs):
                pass
            def transcribe(self, *args, **kwargs):
                return iter([FakeSegment()]), FakeInfo()

        class FakeWhisperModule:
            WhisperModel = FakeWhisper

        def fake_run(args, **kwargs):
            seen["args"] = args
            return subprocess.CompletedProcess(args, 0, stdout=b"", stderr=b"")

        cfg = dict(video.DEFAULT_CONFIG)
        cfg.update({
            "whisper_model_path": tempfile.mkdtemp(),
            "whisper_device": "cpu",
            "whisper_compute_type": "int8",
            "whisper_cpu_threads": 4,
        })
        with (
            patch.object(video, "executable", return_value="ffmpeg"),
            patch.object(video, "run_command", side_effect=fake_run),
            patch.dict(sys.modules, {"faster_whisper": FakeWhisperModule}),
        ):
            result = video.transcribe_interval(Path("clip.mp4"), cfg, 10.0, 12.0)

        self.assertIn("-ss", seen["args"])
        self.assertIn("10.000", seen["args"])
        self.assertEqual(result["segments"][0]["start"], 10.5)
        self.assertEqual(result["segments"][0]["end"], 11.25)
        self.assertEqual(result["segments"][0]["source"], "whisper")

    def test_homonymous_srt_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            video_path = Path(temp) / "clip.mp4"
            video_path.write_bytes(b"fake")
            (Path(temp) / "clip.srt").write_text(
                "1\n00:00:01,000 --> 00:00:02,000\nTexto externo\n",
                encoding="utf-8",
            )
            entries = video.find_external_subtitles(video_path)
        self.assertEqual(entries[0]["text"], "Texto externo")
        self.assertEqual(entries[0]["source"], "external_subtitle")

    def test_synchronization_only_links_frames_inside_each_speech_interval(self):
        audio = {"language": "es", "segments": [
            {"start": 0.0, "end": 5.0, "text": "primera frase", "language": "es"},
            {"start": 5.0, "end": 8.0, "text": "segunda frase", "language": "es"},
            {"start": 10.0, "end": 12.0, "text": "tercera frase", "language": "es"},
        ], "silences": []}
        frames = [("00:00:02.500", b"a"), ("00:00:05.000", b"b"), ("00:00:09.000", b"c")]
        text = video._synchronized_context(audio, frames)
        first, second = text.split("segunda frase")
        self.assertIn("00:00:02.500", first)
        self.assertIn("00:00:05.000", second)
        third = next(line for line in text.splitlines() if "tercera frase" in line)
        self.assertIn("sin fotograma muestreado", third)

    def test_frames_in_detected_silence_are_not_assigned_to_narration(self):
        audio = {"language": "es", "segments": [
            {"start": 6.18, "end": 14.38, "text": "anunció que habían aparecido doce personas", "language": "es"},
        ], "silences": [{"start": 12.866, "end": 14.210}]}
        frames = [("00:00:08.000", b"speech"), ("00:00:14.067", b"subtitle ahead")]
        text = video._synchronized_context(audio, frames)
        speech_line = next(line for line in text.splitlines() if "doce personas" in line)
        self.assertIn("00:00:08.000", speech_line)
        self.assertIn("fotograma(s) en silencio no asignado(s): 00:00:14.067", speech_line)

    def test_transcription_is_local_chunked_and_keeps_absolute_timestamps(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        class FakeModel:
            def __init__(self, path, **kwargs):
                self.kwargs = kwargs
                self.calls = 0

            def transcribe(self, wav, **kwargs):
                self.calls += 1
                segment = SimpleNamespace(start=2.0, end=3.0, text=f"frase {self.calls}", avg_logprob=-0.2)
                return iter([segment]), SimpleNamespace(language="es")

        class FakeWhisperModule:
            WhisperModel = FakeModel

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model_path = root / "model"
            model_path.mkdir()
            cache = root / "cache"
            cfg = dict(video.DEFAULT_CONFIG)
            cfg.update({"whisper_model_path": str(model_path), "audio_chunk_seconds": 30,
                        "whisper_device": "cpu", "whisper_compute_type": "int8"})
            def fake_run(args, **kwargs):
                stderr = b"[silencedetect] silence_start: 10" + bytes([10]) + b"[silencedetect] silence_end: 12 | silence_duration: 2" + bytes([10])
                if not any("silencedetect" in str(arg) for arg in args):
                    stderr = b""
                return subprocess.CompletedProcess(args, 0, stdout=b"", stderr=stderr)
            with patch.object(video, "CACHE_DIR", cache), patch.object(video, "executable", return_value="ffmpeg"), patch.object(video, "run_command", side_effect=fake_run), patch.dict(sys.modules, {"faster_whisper": FakeWhisperModule}):
                result = video.transcribe_audio(root / "clip.mp4", cfg, 35, "video-hash")
        self.assertEqual(len(result["segments"]), 2)
        self.assertEqual(result["segments"][0]["start"], 2.0)
        self.assertEqual(result["segments"][1]["start"], 31.0)
        self.assertEqual(result["language"], "es")
        self.assertEqual(result["silences"], [{"start": 10.0, "end": 12.0}])
        self.assertEqual(result["device"], "cpu")
        self.assertFalse(result["sound_classification"]["available"])


class SamplingTests(unittest.TestCase):
    def test_hard_frame_cap_and_time_order(self):
        stamps = video.choose_timestamps(600, [float(i) for i in range(10, 590, 10)], 0, 600, 0.2, 8)
        self.assertLessEqual(len(stamps), 8)
        self.assertEqual(stamps, sorted(stamps))
        self.assertTrue(all(0 <= s < 600 for s in stamps))

    def test_short_clip_respects_low_fps_without_duplicate_overflow(self):
        stamps = video.choose_timestamps(10, [], 0, 10, 0.2, 8)
        self.assertEqual(len(stamps), 2)
        self.assertEqual(stamps, [2.5, 7.5])

    def test_token_budget_caps_frame_count_by_resolution(self):
        self.assertEqual(video.estimate_tokens_per_frame(640), 800)
        self.assertEqual(video.budget_max_frames(1600, 640, 8), 2)
        self.assertEqual(video.budget_max_frames(16000, 640, 8), 8)

    def test_scene_and_uniform_samples_are_mixed(self):
        stamps = video.choose_timestamps(60, [5, 10, 15, 20, 25, 30, 35, 40, 45, 50], 0, 60, 1, 8)
        self.assertLessEqual(len(stamps), 8)
        self.assertTrue(any(t in stamps for t in (5, 10, 15, 20, 25, 30, 35, 40, 45, 50)))

    def test_nearby_scene_times_deduplicate(self):
        self.assertEqual(video._dedupe_times([1.0, 1.1, 1.3, 2.0], 0.25), [1.0, 1.3, 2.0])


class IntegrationCommandTests(unittest.TestCase):
    def test_review_render_command_exists_and_uses_local_tools(self):
        command = ROOT.parent / ".opencode" / "commands" / "revisar-render.md"
        self.assertTrue(command.is_file())
        source = command.read_text(encoding="utf-8")
        self.assertIn("video_info", source)
        self.assertIn("video_analyze", source)
        self.assertIn("video_detail", source)
        self.assertIn("include_audio=true", source)

    def test_example_authorizes_local_project_root(self):
        example = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        self.assertIn("F:\\IA en local", example["authorized_roots"])


class SecurityTests(unittest.TestCase):
    def test_unapproved_directory_is_denied(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            outside = root / "elsewhere"
            outside.mkdir()
            clip = outside / "sample.mp4"
            clip.write_bytes(b"not a real video")
            cfg = dict(video.DEFAULT_CONFIG)
            cfg["authorized_roots"] = [str(root / "approved")]
            with patch.object(video.Path, "cwd", return_value=root / "approved"):
                with self.assertRaisesRegex(ValueError, "fuera de los directorios autorizados"):
                    video.resolve_video(str(clip), cfg)

    def test_extension_and_regular_file_required(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            clip = root / "notes.txt"
            clip.write_text("text")
            cfg = dict(video.DEFAULT_CONFIG)
            cfg["authorized_roots"] = [str(root)]
            with self.assertRaisesRegex(ValueError, "archivo de vídeo"):
                video.resolve_video(str(clip), cfg)

    def test_hash_streams_and_is_stable(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "clip.mp4"
            path.write_bytes(b"a" * 1024 * 1024 + b"b")
            self.assertEqual(video.hash_file(path), video.hash_file(path))
            self.assertEqual(len(video.hash_file(path)), 64)

    def test_shell_metacharacters_are_not_interpreted(self):
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / "marker.txt"
            # The input is an argument to a fake executable, not shell code.
            args = [sys.executable, "-c", "import sys; print(sys.argv[1])", f"x & type nul > {marker}"]
            result = video.run_command(args, timeout=5)
            self.assertIn(b"& type nul", result.stdout)
            self.assertFalse(marker.exists())

    def test_external_endpoint_is_rejected_even_with_loopback_prefix(self):
        cfg = dict(video.DEFAULT_CONFIG)
        with patch.object(video, "save_config"):
            with self.assertRaisesRegex(ValueError, "solo puede apuntar|Por seguridad"):
                video.video_configure({"llama_server_url": "http://127.0.0.1:8082@evil.example"}, cfg)


class SetupTests(unittest.TestCase):
    def test_setup_surfaces_loaded_model_capabilities_without_prompting(self):
        cfg = dict(video.DEFAULT_CONFIG)
        props = {"model_alias": "qwen4", "model_path": "local.gguf", "model_ftype": "IQ2_XS",
                 "default_generation_settings": {"n_ctx": 131072},
                 "modalities": {"vision": True, "video": True, "audio": False}}
        def http(url):
            if url.endswith("/props"):
                return {"ok": True, "status": 200, "body": json.dumps(props)}
            return {"ok": True, "status": 200, "body": "{}"}
        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, stdout=b"test version\n", stderr=b"")
        with patch.object(video, "executable", side_effect=lambda name, _cfg: name), \
             patch.object(video, "_http_check", side_effect=http), \
             patch.object(video.subprocess, "run", side_effect=run):
            result = json.loads(video.video_setup(cfg)["content"][0]["text"])
        self.assertEqual(result["status"], "ready")
        self.assertTrue(result["model_loaded"])
        self.assertTrue(result["vision_ready"])
        self.assertTrue(result["native_video_advertised"])


class McpProtocolTests(unittest.TestCase):
    def test_initialize_and_tool_catalog(self):
        request = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        ]
        proc = subprocess.run([sys.executable, str(ROOT / "video_mcp_server.py")], input="\n".join(json.dumps(x) for x in request) + "\n",
                              text=True, capture_output=True, timeout=10, check=True)
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(responses), 2)
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], video.SERVER_NAME)
        tools = {item["name"] for item in responses[1]["result"]["tools"]}
        self.assertEqual(tools, {"video_info", "video_transcribe", "video_analyze", "video_detail", "video_frame", "video_configure", "video_setup"})
        analyze = next(item for item in responses[1]["result"]["tools"] if item["name"] == "video_analyze")
        self.assertIn("token_budget", analyze["inputSchema"]["properties"])

    def test_tool_error_is_human_readable(self):
        result = video.dispatch("video_info", {"path": "Z:\\forbidden.mp4"})
        self.assertTrue(result["isError"])
        self.assertIn("Error:", result["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
