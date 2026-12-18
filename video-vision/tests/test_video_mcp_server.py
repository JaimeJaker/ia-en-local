import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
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
    def test_cuda_transcription_takes_shared_gpu_lease(self):
        cfg = {"whisper_device": "cuda"}
        with patch.object(video, "ResourceLease") as lease_type, patch.object(
            video, "_transcribe_audio_impl", return_value={"segments": []}
        ) as transcribe:
            result = video.transcribe_audio(Path("clip.mp4"), cfg, 1.0)
        lease_type.assert_called_once_with("video-vision-whisper")
        lease_type.return_value.__enter__.assert_called_once()
        lease_type.return_value.__exit__.assert_called_once()
        transcribe.assert_called_once()
        self.assertEqual(result, {"segments": []})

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
        self.assertFalse(result["diarization"]["available"])
        self.assertFalse(result["audio_events"]["available"])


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

    def test_example_uses_workspace_default_without_personal_roots(self):
        example = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
        self.assertEqual(example["authorized_roots"], [])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            clip = root / "sample.mp4"
            clip.write_bytes(b"synthetic")
            with patch.object(video.Path, "cwd", return_value=root):
                self.assertEqual(video.resolve_video(str(clip), example), clip.resolve())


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

    def test_run_command_enforces_output_limit_while_streaming(self):
        args = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'x' * (8 * 1024 * 1024))"]
        with self.assertRaisesRegex(RuntimeError, "límite de seguridad"):
            video.run_command(args, timeout=5, output_limit=1024)

    def test_run_command_terminates_a_cancelled_process(self):
        token = threading.Event()
        timer = threading.Timer(0.1, token.set)
        video._CANCEL_VAR.set(token)
        timer.start()
        started = time.monotonic()
        try:
            with self.assertRaisesRegex(RuntimeError, "cancelada"):
                video.run_command([sys.executable, "-c", "import time; time.sleep(10)"], timeout=5)
        finally:
            timer.cancel()
            video._CANCEL_VAR.set(None)
        self.assertLess(time.monotonic() - started, 3)

    def test_external_endpoint_is_rejected_even_with_loopback_prefix(self):
        cfg = dict(video.DEFAULT_CONFIG)
        with patch.object(video, "save_config"):
            with self.assertRaisesRegex(ValueError, "solo puede apuntar|Por seguridad"):
                video.video_configure({"llama_server_url": "http://127.0.0.1:8082@evil.example"}, cfg)


class EmbeddedSubtitleTests(unittest.TestCase):
    def test_embedded_text_stream_is_extracted_and_cached(self):
        with tempfile.TemporaryDirectory() as temp:
            clip = Path(temp) / "clip.mkv"
            clip.write_bytes(b"fake")
            cfg = dict(video.DEFAULT_CONFIG)
            probe = json.dumps({"streams": [
                {"index": 2, "codec_type": "subtitle", "codec_name": "subrip"},
            ]}).encode("utf-8")
            srt = "1\n00:00:01,000 --> 00:00:02,000\nIncrustado\n".encode("utf-8")
            ffmpeg_calls = []

            def fake_run(args, **kwargs):
                if any("ffprobe" in str(arg) for arg in args):
                    return subprocess.CompletedProcess(args, 0, stdout=probe, stderr=b"")
                ffmpeg_calls.append(args)
                return subprocess.CompletedProcess(args, 0, stdout=srt, stderr=b"")

            with (
                patch.object(video, "executable", side_effect=lambda name, _cfg: name),
                patch.object(video, "run_command", side_effect=fake_run),
                patch.dict(video._EMBEDDED_SUBTITLE_CACHE, {}, clear=True),
            ):
                entries = video.find_embedded_subtitles(clip, cfg, 10)
                again = video.find_embedded_subtitles(clip, cfg, 10)
        self.assertEqual(entries[0]["text"], "Incrustado")
        self.assertEqual(entries[0]["source"], "embedded_subtitle")
        self.assertEqual(entries[0]["stream"], 2)
        self.assertEqual(entries, again)
        self.assertEqual(len(ffmpeg_calls), 1)
        self.assertIn("0:2", ffmpeg_calls[0])

    def test_bitmap_subtitles_are_not_sent_to_ocr(self):
        with tempfile.TemporaryDirectory() as temp:
            clip = Path(temp) / "clip.mkv"
            clip.write_bytes(b"fake")
            probe = json.dumps({"streams": [
                {"index": 3, "codec_type": "subtitle", "codec_name": "hdmv_pgs_subtitle"},
            ]}).encode("utf-8")
            calls = []

            def fake_run(args, **kwargs):
                calls.append(args)
                return subprocess.CompletedProcess(args, 0, stdout=probe, stderr=b"")

            with (
                patch.object(video, "executable", side_effect=lambda name, _cfg: name),
                patch.object(video, "run_command", side_effect=fake_run),
                patch.dict(video._EMBEDDED_SUBTITLE_CACHE, {}, clear=True),
            ):
                entries = video.find_embedded_subtitles(clip, dict(video.DEFAULT_CONFIG), 10)
        self.assertEqual(entries, [])
        self.assertEqual(len(calls), 1)  # solo ffprobe: no hay pista de texto


class ConfigureTests(unittest.TestCase):
    def test_loopback_backend_and_audio_stream_are_saved(self):
        cfg = dict(video.DEFAULT_CONFIG)
        with patch.object(video, "save_config"):
            video.video_configure(
                {"llama_backend_url": "http://127.0.0.1:8081/", "audio_stream_index": 2},
                cfg,
            )
        self.assertEqual(cfg["llama_backend_url"], "http://127.0.0.1:8081")
        self.assertEqual(cfg["audio_stream_index"], 2)
        self.assertEqual(video._audio_map(cfg), "0:a:2")

    def test_non_loopback_backend_and_bad_stream_are_rejected(self):
        cfg = dict(video.DEFAULT_CONFIG)
        with patch.object(video, "save_config"):
            with self.assertRaisesRegex(ValueError, "llama_backend_url"):
                video.video_configure({"llama_backend_url": "http://evil.example:8080"}, cfg)
            with self.assertRaisesRegex(ValueError, "audio_stream_index"):
                video.video_configure({"audio_stream_index": 99}, cfg)

    def test_empty_backend_url_is_allowed(self):
        cfg = dict(video.DEFAULT_CONFIG)
        with patch.object(video, "save_config"):
            video.video_configure({"llama_backend_url": ""}, cfg)
        self.assertEqual(cfg["llama_backend_url"], "")


class CancellationTests(unittest.TestCase):
    def test_cancel_token_raises_before_work(self):
        token = threading.Event()
        token.set()
        video._CANCEL_VAR.set(token)
        try:
            with self.assertRaisesRegex(RuntimeError, "cancelada"):
                video._raise_if_cancelled()
        finally:
            video._CANCEL_VAR.set(None)

    def test_worker_is_aborted_by_cancel_notification(self):
        started = threading.Event()

        def fake_dispatch(name, arguments):
            started.set()
            for _ in range(200):
                video._raise_if_cancelled()
                time.sleep(0.01)
            return video.tool_result("no cancelado")

        sent = []
        with (
            patch.object(video, "dispatch", side_effect=fake_dispatch),
            patch.object(video, "send", side_effect=sent.append),
        ):
            worker = threading.Thread(target=video._handle_tool_call, args=(99, "x", {}, None))
            worker.start()
            self.assertTrue(started.wait(2))
            with video._ACTIVE_LOCK:
                video._ACTIVE_TASKS[99].set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(sent[0]["id"], 99)
        self.assertIn("cancelada", sent[0]["error"]["message"])

    def test_progress_notification_uses_the_client_token(self):
        sent = []
        video._PROGRESS_VAR.set((1, "token-abc"))
        try:
            with patch.object(video, "send", side_effect=sent.append):
                video._progress(2, 4, "mitad")
        finally:
            video._PROGRESS_VAR.set(None)
        self.assertEqual(sent[0]["method"], "notifications/progress")
        self.assertEqual(sent[0]["params"]["progressToken"], "token-abc")
        self.assertEqual(sent[0]["params"]["progress"], 2)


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

    def test_setup_reports_ready_offline_and_configured_backend(self):
        cfg = dict(video.DEFAULT_CONFIG)
        cfg["llama_backend_url"] = "http://127.0.0.1:8090"
        seen = []

        def http(url):
            seen.append(url)
            return {"ok": False, "message": "servidor apagado"}

        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, stdout=b"test version\n", stderr=b"")

        with (
            patch.object(video, "executable", side_effect=lambda name, _cfg: name),
            patch.object(video, "_http_check", side_effect=http),
            patch.object(video.subprocess, "run", side_effect=run),
        ):
            result = json.loads(video.video_setup(cfg)["content"][0]["text"])
        self.assertEqual(result["status"], "ready_offline")
        self.assertFalse(result["proxy_reachable"])
        self.assertEqual(result["llama_backend_url"], "http://127.0.0.1:8090")
        self.assertTrue(any(":8090/props" in url for url in seen))

    def test_setup_does_not_guess_a_backend_port(self):
        cfg = dict(video.DEFAULT_CONFIG)
        seen = []

        def http(url):
            seen.append(url)
            return {"ok": False, "message": "offline"}

        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, stdout=b"test version\n", stderr=b"")

        with (
            patch.object(video, "executable", side_effect=lambda name, _cfg: name),
            patch.object(video, "_http_check", side_effect=http),
            patch.object(video.subprocess, "run", side_effect=run),
        ):
            result = json.loads(video.video_setup(cfg)["content"][0]["text"])
        self.assertIsNone(result["llama_backend_url"])
        self.assertEqual(result["llama_props_url"], "http://127.0.0.1:8082/props")
        self.assertNotIn("http://127.0.0.1:8080/props", seen)

    def test_cuda_audio_warns_about_vram(self):
        cfg = dict(video.DEFAULT_CONFIG)
        cfg["whisper_device"] = "cuda"

        def http(url):
            body = {"model_alias": "qwen4"} if url.endswith("/props") else {}
            return {"ok": True, "status": 200, "body": json.dumps(body)}

        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, stdout=b"test version\n", stderr=b"")

        with (
            patch.object(video, "executable", side_effect=lambda name, _cfg: name),
            patch.object(video, "_http_check", side_effect=http),
            patch.object(video.subprocess, "run", side_effect=run),
        ):
            result = json.loads(video.video_setup(cfg)["content"][0]["text"])
        self.assertIn("warning", result["audio"])
        self.assertIn("VRAM", result["audio"]["warning"])

    def test_cuda_audio_does_not_warn_when_qwen_is_not_loaded(self):
        cfg = dict(video.DEFAULT_CONFIG)
        cfg["whisper_device"] = "cuda"

        def http(url):
            return {"ok": False, "message": "offline"}

        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, stdout=b"test version\n", stderr=b"")

        with (
            patch.object(video, "executable", side_effect=lambda name, _cfg: name),
            patch.object(video, "_http_check", side_effect=http),
            patch.object(video.subprocess, "run", side_effect=run),
        ):
            result = json.loads(video.video_setup(cfg)["content"][0]["text"])
        self.assertNotIn("warning", result["audio"])


class CacheTests(unittest.TestCase):
    def test_clean_cache_never_deletes_the_whisper_model(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp) / "cache"
            expired = cache / ("a" * 64)
            expired.mkdir(parents=True)
            (expired / "frame.json").write_text("{}", encoding="utf-8")
            model = cache / "models" / "base"
            model.mkdir(parents=True)
            (model / "model.bin").write_bytes(b"model")
            configured = cache / "otro-modelo"
            configured.mkdir()
            cfg = dict(video.DEFAULT_CONFIG)
            cfg["cache_days"] = 14
            cfg["whisper_model_path"] = str(configured)
            old = time.time() - 30 * 86400
            for item in (expired, model, model / "model.bin", configured):
                os.utime(item, (old, old))
            with patch.object(video, "CACHE_DIR", cache):
                removed = video.clean_cache(cfg)
            self.assertEqual(removed, 1)
            self.assertFalse(expired.exists())
            self.assertTrue((model / "model.bin").is_file())
            self.assertTrue(configured.is_dir())

    def test_corrupt_or_incomplete_analysis_cache_is_ignored(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp) / "cache.json"
            cache.write_text("{truncado", encoding="utf-8")
            self.assertIsNone(video._load_cached_analysis(cache))
            cache.write_text(json.dumps({"timestamps": [], "frame_paths": []}), encoding="utf-8")
            self.assertIsNone(video._load_cached_analysis(cache))
            cache.write_text(json.dumps({"timestamps": ["00:00:01.000"]}), encoding="utf-8")
            self.assertIsNone(video._load_cached_analysis(cache))
            missing = Path(temp) / "no-existe.json"
            self.assertIsNone(video._load_cached_analysis(missing))

    def test_cached_analysis_returns_frames_and_scenes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            frame = root / "frame.jpg"
            frame.write_bytes(b"\xff\xd8fake")
            cache = root / "cache.json"
            cache.write_text(json.dumps({
                "timestamps": ["00:00:02.500"],
                "frame_paths": [str(frame)],
                "scenes": [1, "ignorado", 2.5],
            }), encoding="utf-8")
            loaded = video._load_cached_analysis(cache)
        self.assertIsNotNone(loaded)
        frames, scenes = loaded
        self.assertEqual(frames[0][0], "00:00:02.500")
        self.assertEqual(frames[0][1], b"\xff\xd8fake")
        self.assertEqual(scenes, [1.0, 2.5])

    def test_interval_transcription_creates_a_missing_cache_directory(self):
        class FakeSegment:
            start = 0.0
            end = 1.0
            text = " hola"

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
            return subprocess.CompletedProcess(args, 0, stdout=b"", stderr=b"")

        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp) / "cache-inexistente"
            cfg = dict(video.DEFAULT_CONFIG)
            cfg["whisper_model_path"] = temp
            with (
                patch.object(video, "CACHE_DIR", cache),
                patch.object(video, "executable", return_value="ffmpeg"),
                patch.object(video, "run_command", side_effect=fake_run),
                patch.dict(sys.modules, {"faster_whisper": FakeWhisperModule}),
            ):
                result = video.transcribe_interval(Path("clip.mp4"), cfg, 5.0, 6.0)
        self.assertEqual(result["segments"][0]["text"], "hola")
        self.assertEqual(result["segments"][0]["start"], 5.0)


class SubtitleVariantTests(unittest.TestCase):
    def test_language_suffixed_srt_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            clip = root / "clip.mp4"
            clip.write_bytes(b"fake")
            (root / "clip.es.srt").write_text(
                "1\n00:00:01,000 --> 00:00:02,000\nSubtitulo en espanol\n",
                encoding="utf-8",
            )
            entries = video.find_external_subtitles(clip)
        self.assertEqual(entries[0]["text"], "Subtitulo en espanol")

    def test_vtt_and_ass_parsers(self):
        vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\nHola VTT\n"
        ass = "[Events]\nDialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,Hola ASS\n"
        self.assertEqual(video.parse_vtt(vtt)[0]["text"], "Hola VTT")
        self.assertEqual(video.parse_ass(ass)[0]["text"], "Hola ASS")

    def test_transcribe_falls_back_to_external_subtitles(self):
        with tempfile.TemporaryDirectory() as temp:
            clip = Path(temp) / "clip.mp4"
            clip.write_bytes(b"fake")
            (Path(temp) / "clip.srt").write_text(
                "1\n00:00:01,000 --> 00:00:02,000\nHola subtitulo\n",
                encoding="utf-8",
            )
            cfg = dict(video.DEFAULT_CONFIG)
            with (
                patch.object(video, "resolve_video", return_value=clip),
                patch.object(video, "get_metadata",
                             return_value={"has_audio": True, "duration_seconds": 3}),
                patch.object(video, "transcribe_audio", side_effect=RuntimeError("sin modelo")),
            ):
                result = video.video_transcribe({"path": str(clip)}, cfg)
        text = result["content"][0]["text"]
        self.assertIn("Whisper no disponible", text)
        self.assertIn("Hola subtitulo", text)


class OcrAndExportTests(unittest.TestCase):
    def test_srt_and_vtt_format_with_timestamps(self):
        segments = [
            {"start": 1.5, "end": 2.25, "text": " Hola\n mundo "},
            {"start": 5, "end": 6, "text": "Segunda"},
        ]
        srt = video.format_srt(segments)
        self.assertTrue(srt.startswith("1\n"))
        self.assertIn("00:00:01,500 --> 00:00:02,250", srt)
        self.assertIn("Hola mundo", srt)
        vtt = video.format_vtt(segments)
        self.assertTrue(vtt.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:01.500 --> 00:00:02.250", vtt)
        self.assertIn("Segunda", vtt)
        self.assertEqual(video.format_srt([]), "")
        self.assertEqual(video.format_vtt([]), "WEBVTT\n\n")

    def test_export_subtitles_writes_into_cache_only(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp) / "cache"
            source = Path(temp) / "clip final.mp4"
            source.write_bytes(b"x")
            with patch.object(video, "CACHE_DIR", cache):
                written = video.export_subtitles(
                    [{"start": 0, "end": 1, "text": "Hola"}], source, "ab" * 32, "both"
                )
            self.assertEqual([item["format"] for item in written], ["srt", "vtt"])
            for item in written:
                path = Path(item["path"])
                self.assertTrue(path.is_file())
                self.assertEqual(cache / "exports", path.parent)
                self.assertNotEqual(path.parent, source.parent)
            self.assertIn("WEBVTT", Path(written[1]["path"]).read_text(encoding="utf-8"))

    def test_video_transcribe_exports_requested_subtitles(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cache = root / "cache"
            clip = root / "clip.mp4"
            clip.write_bytes(b"fake")
            cfg = dict(video.DEFAULT_CONFIG)
            audio = {
                "language": "es",
                "segments": [{"start": 0.0, "end": 0.5, "text": "hola"}],
                "silences": [],
                "transcription_backend": "faster-whisper local",
                "model": "base",
            }
            with (
                patch.object(video, "CACHE_DIR", cache),
                patch.object(video, "resolve_video", return_value=clip),
                patch.object(video, "get_metadata", return_value={"has_audio": True, "duration_seconds": 1}),
                patch.object(video, "transcribe_audio", return_value=audio),
            ):
                result = video.video_transcribe({"path": str(clip), "export": "srt"}, cfg)
            text = result["content"][0]["text"]
            self.assertIn("Subtítulos exportados (srt)", text)
            self.assertIn("speaker=null", text)
            exports = list((cache / "exports").glob("*.srt"))
            self.assertEqual(len(exports), 1)
            self.assertIn("hola", exports[0].read_text(encoding="utf-8"))

    def test_video_transcribe_rejects_unknown_export_format(self):
        cfg = dict(video.DEFAULT_CONFIG)
        with tempfile.TemporaryDirectory() as temp:
            clip = Path(temp) / "clip.mp4"
            clip.write_bytes(b"fake")
            with patch.object(video, "resolve_video", return_value=clip):
                with self.assertRaisesRegex(ValueError, "export"):
                    video.video_transcribe({"path": str(clip), "export": "docx"}, cfg)

    def test_video_ocr_on_image_uses_local_tesseract(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / "cartel.png"
            image.write_bytes(b"fake")
            cfg = dict(video.DEFAULT_CONFIG)
            cfg["authorized_roots"] = [temp]
            with (
                patch.object(video, "find_tesseract", return_value="tesseract"),
                patch.object(video, "ocr_image", return_value="ERROR 500") as ocr,
            ):
                result = video.video_ocr({"path": str(image)}, cfg)
        self.assertIn("ERROR 500", result["content"][0]["text"])
        self.assertIn("Tesseract", result["content"][0]["text"])
        ocr.assert_called_once()
        self.assertEqual(ocr.call_args.kwargs["language"], "spa")

    def test_video_ocr_reports_missing_tesseract(self):
        cfg = dict(video.DEFAULT_CONFIG)
        with patch.object(video, "find_tesseract", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Tesseract"):
                video.video_ocr({"path": "clip.mp4"}, cfg)

    def test_ocr_language_configuration_is_validated(self):
        cfg = dict(video.DEFAULT_CONFIG)
        with patch.object(video, "save_config"):
            video.video_configure({"ocr_language": "spa+eng", "auto_continue_analysis": False}, cfg)
            self.assertEqual(cfg["ocr_language"], "spa+eng")
            self.assertFalse(cfg["auto_continue_analysis"])
            with self.assertRaisesRegex(ValueError, "ocr_language"):
                video.video_configure({"ocr_language": "spa;calc"}, cfg)
            with self.assertRaisesRegex(ValueError, "auto_continue_analysis"):
                video.video_configure({"auto_continue_analysis": "sí"}, cfg)


class ContinuationTests(unittest.TestCase):
    def test_group_token_roundtrip_and_second_group(self):
        frames = [(f"00:00:0{i}.000", b"x") for i in range(5)]
        group, note = video._group_current(frames, "video_analyze", "hash", "key", 2, 8000, 640)
        self.assertEqual(len(group), 2)
        self.assertIn("Grupo de fotogramas 1 de 3", note)
        token = re.search(r'continuation="([^"]+)"', note).group(1)
        payload = video._decode_continuation(token, "video_analyze")
        self.assertEqual(payload["group"], 1)
        group2, note2 = video._continuation_slice("video_analyze", frames, "hash", payload)
        self.assertEqual([t for t, _ in group2], ["00:00:02.000", "00:00:03.000"])
        self.assertIn("Grupo de fotogramas 2 de 3", note2)
        token3 = re.search(r'continuation="([^"]+)"', note2).group(1)
        payload3 = video._decode_continuation(token3, "video_analyze")
        group3, note3 = video._continuation_slice("video_analyze", frames, "hash", payload3)
        self.assertEqual(len(group3), 1)
        self.assertIn("Último grupo", note3)

    def test_continuation_token_is_bound_to_tool(self):
        token = video._encode_continuation("video_analyze", "hash", "key", 1, 2, 8000, 640)
        with self.assertRaisesRegex(ValueError, "video_detail"):
            video._decode_continuation(token, "video_detail")
        with self.assertRaisesRegex(ValueError, "válido"):
            video._decode_continuation("no-es-un-token", "video_analyze")

    def test_auto_continue_analysis_default_groups_of_eight(self):
        cfg = dict(video.DEFAULT_CONFIG)
        self.assertEqual(video._parse_group_size({}, cfg), 8)
        self.assertIsNone(video._parse_group_size({}, {**cfg, "auto_continue_analysis": False}))
        self.assertEqual(video._parse_group_size({"group_size": 3}, cfg), 3)
        with self.assertRaises(ValueError):
            video._parse_group_size({"group_size": 0}, cfg)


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
        self.assertEqual(tools, {"video_info", "video_transcribe", "video_analyze", "video_detail", "video_frame", "video_ocr", "video_configure", "video_setup"})
        analyze = next(item for item in responses[1]["result"]["tools"] if item["name"] == "video_analyze")
        self.assertIn("token_budget", analyze["inputSchema"]["properties"])

    def test_tool_error_is_human_readable(self):
        result = video.dispatch("video_info", {"path": "Z:\\forbidden.mp4"})
        self.assertTrue(result["isError"])
        self.assertIn("Error:", result["content"][0]["text"])

    def test_malformed_line_does_not_reuse_a_previous_request_id(self):
        lines = [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                        "params": {"protocolVersion": "2025-03-26"}}),
            "{linea rota",
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
        ]
        proc = subprocess.run(
            [sys.executable, str(ROOT / "video_mcp_server.py")],
            input="\n".join(lines) + "\n", text=True, capture_output=True,
            timeout=10, check=True,
        )
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([item.get("id") for item in responses], [1, 2])
        self.assertTrue(all("error" not in item for item in responses))


if __name__ == "__main__":
    unittest.main()
