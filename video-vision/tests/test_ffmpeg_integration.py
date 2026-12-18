"""Synthetic end-to-end video fixtures. No downloaded media or model is used."""
import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("video_mcp_server_integration", ROOT / "video_mcp_server.py")
video = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = video
SPEC.loader.exec_module(video)


class FfmpegIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = video.load_config()
        cls.ffmpeg = video.executable("ffmpeg", cls.cfg)
        cls.ffprobe = video.executable("ffprobe", cls.cfg)
        if not cls.ffmpeg or not cls.ffprobe:
            raise unittest.SkipTest("ffmpeg/ffprobe no disponibles")
        cls.temp = tempfile.TemporaryDirectory(prefix="video-vision-test-", dir=ROOT / "tests")
        cls.work = Path(cls.temp.name)
        cls.files = {}
        cls._make("short10.mp4", ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=10:duration=10", "-an"])
        cls._make("fast-motion.mp4", ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30:duration=4", "-an"])
        cls._make("silent.mp4", ["-f", "lavfi", "-i", "color=c=navy:size=320x240:rate=5:duration=10", "-an"])
        cls._make("long180.mp4", ["-f", "lavfi", "-i", "color=c=gray:size=320x240:rate=2:duration=180", "-an"])
        cls._make("scenes30.mp4", [
            "-f", "lavfi", "-i", "color=c=black:size=320x240:rate=10:duration=10",
            "-f", "lavfi", "-i", "color=c=white:size=320x240:rate=10:duration=10",
            "-f", "lavfi", "-i", "color=c=black:size=320x240:rate=10:duration=10",
            "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0,format=yuv420p[outv]", "-map", "[outv]", "-an"])
        font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf"
        font_filter = font.as_posix().replace(":", r"\:")
        cls._make("screen-text.mp4", ["-f", "lavfi", "-i", "color=c=black:size=640x360:rate=10:duration=10",
                                      "-vf", f"drawtext=fontfile='{font_filter}':text='ERROR 500':fontcolor=white:fontsize=48:x=30:y=30", "-an"])
        srt = cls.work / "embedded.srt"
        srt.write_text("1\n00:00:01,000 --> 00:00:02,500\nSubtítulo incrustado de prueba\n", encoding="utf-8")
        cls._make("subs.mp4", ["-f", "lavfi", "-i", "color=c=navy:size=320x240:rate=10:duration=4",
                               "-i", str(srt), "-map", "0:v", "-map", "1:s", "-c:s", "mov_text", "-t", "4"])
        cls._make("two-audio.mkv", ["-f", "lavfi", "-i", "color=c=black:size=160x120:rate=5:duration=4",
                                    "-f", "lavfi", "-i", "anullsrc=channel_layout=mono:sample_rate=16000",
                                    "-f", "lavfi", "-i", "sine=frequency=880:duration=4",
                                    "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:a", "aac", "-shortest"])
        cfg = dict(cls.cfg)
        cfg["audio_enabled"] = False
        cfg["authorized_roots"] = list(cfg.get("authorized_roots", [])) + [str(cls.work)]
        cfg["max_duration_seconds"] = 240
        cfg["max_frames"] = 8
        cfg["resolution"] = 512
        cls.cfg = cfg

    @classmethod
    def _make(cls, filename, inputs):
        target = cls.work / filename
        args = [cls.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs,
                "-c:v", "mpeg4", "-q:v", "8", "-threads", "1", str(target)]
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=120, check=False, shell=False)
        if result.returncode:
            raise RuntimeError(f"Fixture {filename} failed: {result.stderr.decode(errors='replace')}")
        cls.files[filename] = target

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "temp"):
            cls.temp.cleanup()

    def _images(self, result):
        return [base64.b64decode(item["data"], validate=True) for item in result["content"] if item["type"] == "image"]

    def test_10_second_video_metadata_and_visual_frames(self):
        info = video.video_info({"path": str(self.files["short10.mp4"])}, self.cfg)
        meta = json.loads(info["content"][0]["text"])
        self.assertAlmostEqual(meta["duration_seconds"], 10, delta=0.15)
        self.assertEqual(meta["has_audio"], False)
        with patch.object(video, "CACHE_DIR", self.work / "cache"):
            result = video.video_analyze({"path": str(self.files["short10.mp4"]), "max_frames": 4}, self.cfg)
        images = self._images(result)
        self.assertTrue(images)
        self.assertLessEqual(len(images), 4)
        self.assertTrue(all(data.startswith(b"\xff\xd8") for data in images))

    def test_30_second_multi_scene_video_has_timestamped_cuts(self):
        start = time.perf_counter()
        scenes = video._scene_times(self.files["scenes30.mp4"], self.cfg, 0, 30)
        elapsed = time.perf_counter() - start
        self.assertGreaterEqual(len(scenes), 2)
        self.assertTrue(all(0 <= t < 30 for t in scenes))
        cropped_scenes = video._scene_times(self.files["scenes30.mp4"], self.cfg, 8, 22)
        self.assertTrue(cropped_scenes)
        self.assertTrue(all(8 <= t < 22 for t in cropped_scenes))
        self.assertLess(elapsed, 60)

    def test_multi_minute_video_respects_fixed_frame_budget(self):
        meta = video.get_metadata(self.files["long180.mp4"], self.cfg)
        self.assertEqual(meta["duration"], "00:03:00.000")
        started = time.perf_counter()
        with patch.object(video, "CACHE_DIR", self.work / "cache-long"):
            result = video.video_analyze({"path": str(self.files["long180.mp4"]), "max_frames": 8}, self.cfg)
        elapsed = time.perf_counter() - started
        images = self._images(result)
        self.assertTrue(images)
        self.assertLessEqual(len(images), 8)
        self.assertLess(elapsed, 90)
        stamps = video.choose_timestamps(meta["duration_seconds"], [], 0, meta["duration_seconds"], 0.2, 8)
        self.assertLessEqual(len(stamps), 8)
        self.assertEqual(stamps, sorted(stamps))

    def test_fast_motion_detail_uses_more_than_one_sample(self):
        started = time.perf_counter()
        args = {"path": str(self.files["fast-motion.mp4"]), "start": 0, "end": 4, "fps": 4, "max_frames": 8}
        with patch.object(video, "CACHE_DIR", self.work / "cache-detail"), \
             patch.object(video, "_scene_times", wraps=video._scene_times) as scene_times, \
             patch.object(video, "extract_frames", wraps=video.extract_frames) as extract_frames:
            result = video.video_detail(args, self.cfg)
            cached_result = video.video_detail(args, self.cfg)
        elapsed = time.perf_counter() - started
        self.assertGreaterEqual(len(self._images(result)), 4)
        self.assertLessEqual(len(self._images(result)), 8)
        self.assertEqual(len(self._images(cached_result)), len(self._images(result)))
        self.assertEqual(scene_times.call_count, 1)
        self.assertEqual(extract_frames.call_count, 1)
        self.assertLess(elapsed, 90)

    def test_screen_recording_text_fixture_extracts_image(self):
        result = video.video_frame({"path": str(self.files["screen-text.mp4"]), "time": 5, "resolution": 640}, self.cfg)
        images = self._images(result)
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0].startswith(b"\xff\xd8"))
        # OCR is deliberately not claimed; the model sees the actual screenshot image.

    def test_embedded_text_subtitles_are_extracted_from_mp4(self):
        entries = video.find_embedded_subtitles(self.files["subs.mp4"], self.cfg, 4)
        self.assertTrue(entries)
        self.assertIn("incrustado", entries[0]["text"].lower())
        self.assertEqual(entries[0]["source"], "embedded_subtitle")

    def test_transcribe_without_audio_returns_embedded_subtitles(self):
        result = video.video_transcribe({"path": str(self.files["subs.mp4"])}, self.cfg)
        text = result["content"][0]["text"]
        self.assertIn("incrustado", text.lower())

    def test_audio_stream_index_selects_the_requested_track(self):
        path = self.files["two-audio.mkv"]
        first = dict(self.cfg)
        first["audio_stream_index"] = 0
        second = dict(self.cfg)
        second["audio_stream_index"] = 1
        self.assertTrue(video._silence_intervals(path, first, 4))
        self.assertFalse(video._silence_intervals(path, second, 4))

    def test_silent_video_is_supported_without_audio(self):
        meta = json.loads(video.video_info({"path": str(self.files["silent.mp4"])}, self.cfg)["content"][0]["text"])
        self.assertFalse(meta["has_audio"])
        self.assertEqual(self.cfg["audio_enabled"], False)
        result = video.video_frame({"path": str(self.files["silent.mp4"]), "time": 4}, self.cfg)
        self.assertEqual(len(self._images(result)), 1)

    def test_full_mcp_tool_call_returns_valid_image_content(self):
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "video_analyze", "arguments": {"path": str(self.files["short10.mp4"]), "max_frames": 4}}},
        ]
        env = os.environ.copy()
        env["VIDEO_VISION_CACHE"] = str(self.work / "mcp-cache")
        p = subprocess.run([sys.executable, str(ROOT / "video_mcp_server.py")], input="\n".join(json.dumps(r) for r in reqs) + "\n",
                           text=True, capture_output=True, timeout=120, check=True, env=env, cwd=ROOT.parent)
        output = [json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual(len(output), 2)
        call = output[-1]["result"]
        self.assertFalse(call.get("isError", False), call["content"][0]["text"])
        images = [item for item in call["content"] if item["type"] == "image"]
        self.assertTrue(images)
        self.assertTrue(base64.b64decode(images[0]["data"], validate=True).startswith(b"\xff\xd8"))
        self.assertIn("marcas de tiempo", output[-1]["result"]["content"][0]["text"].lower())


if __name__ == "__main__":
    unittest.main()
