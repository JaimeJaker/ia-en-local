from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import compartido.coordinator as coordinator
import compartido.media as media
import compartido.ocr as ocr
import compartido.qa as qa
from compartido.workflow import (
    add_artifact,
    create_manifest,
    inspect_artifacts,
    save_manifest,
    update_stage,
    validate_manifest,
    validate_timeline,
)
from estudio_local import command_init


class SharedUtilitiesTests(unittest.TestCase):
    def test_gpu_resource_lease_reports_and_releases_owner(self):
        with tempfile.TemporaryDirectory() as temporary:
            lease = coordinator.ResourceLease("test-owner", temporary)
            lease.acquire()
            self.assertEqual(coordinator.resource_status(temporary)["status"], "busy")
            self.assertEqual(coordinator.resource_status(temporary)["owner"], "test-owner")
            lease.release()
            self.assertEqual(coordinator.resource_status(temporary)["status"], "available")

    def test_gpu_resource_lease_blocks_another_process(self):
        with tempfile.TemporaryDirectory() as temporary:
            script = (
                "import time; from compartido.coordinator import ResourceLease; "
                "lease = ResourceLease('child'); lease.acquire(); "
                "print('ready', flush=True); time.sleep(2); lease.release()"
            )
            env = dict(os.environ)
            env["IA_RESOURCE_STATE_DIR"] = temporary
            process = subprocess.Popen(
                [sys.executable, "-c", script],
                cwd=str(Path(__file__).resolve().parent),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                self.assertEqual(process.stdout.readline().strip(), "ready")
                contender = coordinator.ResourceLease("parent", temporary)
                with self.assertRaises(coordinator.ResourceBusy):
                    contender.acquire()
            finally:
                process.communicate(timeout=10)

    def test_init_with_file_source_uses_parent_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "proyecto.json"
            source.write_text('{"keep": true}', encoding="utf-8")
            args = argparse.Namespace(
                source=str(source), output=None, type="manga", title="Prueba"
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(command_init(args), 0)
            self.assertEqual(source.read_text(encoding="utf-8"), '{"keep": true}')
            manifest_path = root / "proyecto.local.json"
            self.assertTrue(manifest_path.is_file())
            self.assertEqual(json.loads(manifest_path.read_text(encoding="utf-8"))["source"],
                             str(source.resolve()))

    def test_init_with_directory_source_uses_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "project"
            source.mkdir()
            args = argparse.Namespace(
                source=str(source), output=None, type="analysis", title=""
            )
            with contextlib.redirect_stdout(io.StringIO()):
                command_init(args)
            self.assertTrue((source / "proyecto.local.json").is_file())

    def test_init_with_new_directory_source_uses_new_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
                source = Path(temporary) / "new-project"
                args = argparse.Namespace(
                    source=str(source), output=None, type="analysis", title=""
                )
                with contextlib.redirect_stdout(io.StringIO()):
                    command_init(args)
                self.assertTrue((source / "proyecto.local.json").is_file())

    def test_init_does_not_replace_source_named_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
                source = Path(temporary) / "proyecto.local.json"
                source.write_text("source payload", encoding="utf-8")
                args = argparse.Namespace(
                    source=str(source), output=None, type="analysis", title=""
                )
                with self.assertRaisesRegex(ValueError, "nombre reservado"):
                    command_init(args)
                self.assertEqual(source.read_text(encoding="utf-8"), "source payload")

    def test_init_rejects_file_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input.txt"
            destination = root / "not-a-directory"
            source.write_text("source", encoding="utf-8")
            destination.write_text("preserve", encoding="utf-8")
            args = argparse.Namespace(
                source=str(source), output=str(destination), type="video", title=""
            )
            with self.assertRaises(ValueError):
                command_init(args)
            self.assertEqual(destination.read_text(encoding="utf-8"), "preserve")

    def test_save_manifest_rejects_existing_file_and_uses_unique_atomic_temp(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.json"
            source.write_text("preserve", encoding="utf-8")
            with self.assertRaises(ValueError):
                save_manifest(source, create_manifest("manga", "source.json"))
            self.assertEqual(source.read_text(encoding="utf-8"), "preserve")

            manifest = create_manifest("manga", "source.json")
            previous_updated_at = manifest["updated_at"]
            destination = save_manifest(root / "project", manifest)
            self.assertEqual(destination.name, "proyecto.local.json")
            self.assertEqual(manifest["updated_at"], previous_updated_at)
            self.assertFalse(list((root / "project").glob("*.tmp")))

    def test_manifest_validation_checks_fields_and_mutators(self):
        manifest = create_manifest("manga", "source.cbz")
        self.assertEqual(validate_manifest(manifest), [])
        malformed = dict(manifest, status="mystery", created_at="yesterday")
        self.assertTrue(validate_manifest(malformed))
        with self.assertRaises(ValueError):
            update_stage(manifest, "render", "running", details="not a dict")
        update_stage(manifest, "render", "running", details={"attempt": 1})
        add_artifact(manifest, "final", "build/final.mp4", "video")
        self.assertEqual(validate_manifest(manifest), [])
        with self.assertRaises(ValueError):
            add_artifact(manifest, "", "somewhere")

    def test_artifact_sha256_detects_changed_content(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.txt"
            source.write_text("before", encoding="utf-8")
            manifest = create_manifest("analysis", str(source))
            add_artifact(manifest, "source", source, kind="source", hash_content=True)
            manifest_path = save_manifest(root / "project", manifest)
            self.assertEqual(inspect_artifacts(manifest_path, manifest)["source"]["status"], "current")

            source.write_text("after", encoding="utf-8")
            self.assertEqual(inspect_artifacts(manifest_path, manifest)["source"]["status"], "changed")

    def test_update_stage_updates_project_status(self):
        manifest = create_manifest("video", "clip.mp4")
        update_stage(manifest, "render", "running")
        self.assertEqual(manifest["status"], "running")
        self.assertIn("started_at", manifest["stages"]["render"])
        update_stage(manifest, "render", "done")
        self.assertEqual(manifest["status"], "completed")
        self.assertIn("finished_at", manifest["stages"]["render"])

    def test_project_qa_checks_timeline_and_nonempty_subtitles(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            timeline_path = root / "timeline.json"
            timeline_path.write_text(json.dumps({
                "schema": "local-timeline/v1",
                "total": 2,
                "cues": [{"id": "L01", "start": 0, "end": 1}],
            }), encoding="utf-8")
            subtitle_path = root / "final.srt"
            subtitle_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nHola\n", encoding="utf-8")
            manifest = create_manifest("manga", str(root))
            add_artifact(manifest, "timeline", timeline_path, kind="timeline")
            add_artifact(manifest, "subtitles", subtitle_path, kind="subtitle")
            manifest_path = save_manifest(root / "project", manifest)

            report = qa.check_project(manifest_path, manifest)
            self.assertTrue(report["passed"])
            self.assertEqual(len(report["checks"]), 2)

            subtitle_path.write_text("  \n", encoding="utf-8")
            add_artifact(manifest, "subtitles", subtitle_path, kind="subtitle")
            report = qa.check_project(manifest_path, manifest)
            self.assertFalse(report["passed"])
            self.assertTrue(any("vacío" in finding for finding in report["findings"]))

    def test_timeline_validation_rejects_empty_and_malformed_legacy_lines(self):
        self.assertTrue(validate_timeline({"total": 2, "cues": []}))
        malformed = {
            "total": 2,
            "lineas": [{"id": "L01", "inicio": 0, "fin": 1}, "invalid"],
        }
        errors = validate_timeline(malformed)
        self.assertTrue(any("lineas[1]" in error for error in errors))
        self.assertTrue(validate_timeline({
            "total": 3,
            "cues": [
                {"id": "L01", "start": 0, "end": 1},
                {"id": "L01", "start": 1, "end": 2},
            ],
        }))

    def test_timeline_validation_keeps_legacy_line_format(self):
        timeline = {
            "total": 2,
            "lineas": [{"id": "L01", "inicio": 0.25, "fin": 1.5}],
        }
        self.assertEqual(validate_timeline(timeline), [])

    def test_local_ffmpeg_override_must_exist(self):
        missing = str(Path(tempfile.gettempdir()) / "missing-ffmpeg.exe")
        with patch.object(media, "load_paths", return_value={}):
            with patch.object(media.shutil, "which", return_value="fallback-ffmpeg"):
                with patch.dict(os.environ, {"VIDEO_FFMPEG": missing}):
                    with self.assertRaisesRegex(RuntimeError, "VIDEO_FFMPEG"):
                        media.resolve_ffmpeg()

    def test_relative_paths_config_resolves_from_repository_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary = root / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
            binary.parent.mkdir()
            binary.write_bytes(b"binary")
            with patch.object(media, "ROOT", root):
                with patch.object(media, "load_paths", return_value={"ffmpeg_exe": str(binary.relative_to(root))}):
                    self.assertEqual(media.resolve_ffmpeg(), str(binary.resolve()))

    def test_invalid_local_paths_file_is_not_silently_ignored(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "paths.local.json").write_text("{invalid", encoding="utf-8")
            with patch.object(media, "ROOT", root):
                with self.assertRaisesRegex(RuntimeError, "No se pudo leer"):
                    media.load_paths()

    def test_local_paths_file_accepts_utf8_bom(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "paths.local.json").write_bytes(
                b"\xef\xbb\xbf" + b'{"ffmpeg_exe":""}'
            )
            with patch.object(media, "ROOT", root):
                self.assertEqual(media.load_paths(), {"ffmpeg_exe": ""})

    def test_invalid_ffprobe_override_fails_instead_of_using_path(self):
        missing = str(Path(tempfile.gettempdir()) / "missing-ffprobe.exe")
        with patch.object(media, "load_paths", return_value={}):
            with patch.object(media.shutil, "which", return_value="fallback-ffprobe"):
                with patch.dict(os.environ, {"VIDEO_FFPROBE": missing}):
                    with self.assertRaisesRegex(RuntimeError, "VIDEO_FFPROBE"):
                        media.resolve_ffprobe()

    def test_ffprobe_uses_sibling_of_resolved_ffmpeg(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ffmpeg = root / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
            ffprobe = root / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
            ffmpeg.write_bytes(b"ffmpeg")
            ffprobe.write_bytes(b"ffprobe")
            with patch.object(media, "load_paths", return_value={}):
                with patch.object(media.shutil, "which", return_value=None):
                    with patch.object(media, "resolve_ffmpeg", return_value=str(ffmpeg)):
                        self.assertEqual(media.resolve_ffprobe(), str(ffprobe.resolve()))

    def test_analyze_mp4_adapts_structured_probe_metadata(self):
        metadata = {
            "duration": 12.5, "width": 1280, "height": 720, "fps": 24.0,
            "video_codec": "h264", "audio_codec": "aac",
        }
        with patch.object(qa, "probe_video", return_value=metadata):
            self.assertEqual(media.analizar_mp4("sample.mp4"), {
                "duracion": 12.5, "ancho": 1280, "alto": 720, "fps": 24.0,
                "codec_video": "h264", "codec_audio": "aac",
            })

    def test_legacy_verifier_uses_common_qa_and_returns_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "sample.mp4"
            video.write_bytes(b"synthetic")
            metadata = {
                "width": 320, "height": 180, "fps": 12,
                "duration": 1.0, "has_audio": False, "audio_codec": None,
            }
            with patch.object(qa, "check_video", return_value=(metadata, ["No existe pista de audio."])):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(media.verificar_mp4(str(video), 320, 180, 12), 1)

    def test_quality_scan_parses_ffmpeg_filters_and_loudness(self):
        stderr = "\n".join([
            "[blackdetect @ 000] black_start:1 black_end:2.5 black_duration:1.5",
            "[freezedetect @ 000] lavfi.freezedetect.freeze_start: 4",
            "[freezedetect @ 000] lavfi.freezedetect.freeze_duration: 3.2",
            "[freezedetect @ 000] lavfi.freezedetect.freeze_end: 7.2",
            "[silencedetect @ 000] silence_start: 0.2",
            "[silencedetect @ 000] silence_end: 1.0 | silence_duration: 0.8",
            "[Parsed_ebur128_1 @ 000] Summary:",
            "[Parsed_ebur128_1 @ 000]   Integrated loudness:",
            "[Parsed_ebur128_1 @ 000]     I:         -18.4 LUFS",
            "[Parsed_ebur128_1 @ 000]   Loudness range:",
            "[Parsed_ebur128_1 @ 000]     LRA:         4.2 LU",
            "[Parsed_ebur128_1 @ 000]   True peak:",
            "[Parsed_ebur128_1 @ 000]     Peak:       -1.1 dBFS",
        ])
        completed = SimpleNamespace(returncode=0, stderr=stderr, stdout="")
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "sample.mp4"
            video.write_bytes(b"synthetic")
            with patch.object(qa, "resolve_ffmpeg", return_value="ffmpeg"), patch.object(
                qa.subprocess, "run", return_value=completed
            ) as run:
                quality = qa.scan_video_quality(video, has_audio=True, duration=10.0)
        self.assertEqual(quality["black"], [{"start": 1.0, "end": 2.5, "duration": 1.5}])
        self.assertEqual(quality["freeze"], [{"start": 4.0, "end": 7.2, "duration": 3.2}])
        self.assertEqual(quality["silence"], [{"start": 0.2, "end": 1.0, "duration": 0.8}])
        self.assertEqual(quality["loudness_lufs"], -18.4)
        self.assertEqual(quality["true_peak_db"], -1.1)
        self.assertEqual(quality["loudness_range_lu"], 4.2)
        command = run.call_args.args[0]
        self.assertIn("blackdetect", " ".join(command))
        self.assertIn("ebur128", " ".join(command))

    def test_quality_scan_without_audio_skips_audio_filters(self):
        completed = SimpleNamespace(returncode=0, stderr="", stdout="")
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "sample.mp4"
            video.write_bytes(b"synthetic")
            with patch.object(qa, "resolve_ffmpeg", return_value="ffmpeg"), patch.object(
                qa.subprocess, "run", return_value=completed
            ) as run:
                quality = qa.scan_video_quality(video, has_audio=False)
        command = run.call_args.args[0]
        self.assertNotIn("-af", command)
        self.assertNotIn("silencedetect", " ".join(command))
        self.assertEqual(quality["silence"], [])

    def test_deep_qa_is_opt_in_and_reports_quality_findings(self):
        metadata = {
            "width": 1920, "height": 1080, "fps": 30.0, "duration": 10.0,
            "has_audio": True,
        }
        quality = {
            "black": [{"start": 1.0, "end": 2.0, "duration": 1.0}],
            "freeze": [{"start": 4.0, "end": 7.0, "duration": 3.0}],
            "silence": [{"start": 8.0, "end": 9.5, "duration": 1.5}],
            "loudness_lufs": -18.0,
            "true_peak_db": -1.0,
            "loudness_range_lu": 3.0,
        }
        with patch.object(qa, "probe_video", return_value=metadata), patch.object(
            qa, "scan_video_quality", return_value=quality
        ) as scan:
            _, shallow_findings = qa.check_video("sample.mp4")
            scan.assert_not_called()
            self.assertEqual(shallow_findings, [])
            deep_metadata, deep_findings = qa.check_video("sample.mp4", deep=True)
        self.assertTrue(any("Pantalla negra" in item for item in deep_findings))
        self.assertTrue(any("Imagen congelada" in item for item in deep_findings))
        self.assertTrue(any("Silencio de 1.50s" in item for item in deep_metadata["quality"]["warnings"]))
        self.assertEqual(deep_metadata["quality"]["findings"], deep_findings)

    def test_deep_qa_marks_mostly_silent_audio_as_finding(self):
        metadata = {"width": 1920, "height": 1080, "fps": 30.0, "duration": 10.0, "has_audio": True}
        quality = {
            "black": [], "freeze": [],
            "silence": [{"start": 0.0, "end": 10.0, "duration": 10.0}],
            "loudness_lufs": -70.0, "true_peak_db": None, "loudness_range_lu": None,
        }
        findings, warnings = qa.assess_video_quality(metadata, quality)
        self.assertTrue(any("casi toda silencio" in item for item in findings))
        self.assertFalse(warnings)

    def test_qa_rejects_invalid_deep_thresholds(self):
        with patch.object(qa, "probe_video") as probe:
            with self.assertRaises(ValueError):
                qa.check_video("sample.mp4", deep=True, black_min=0)
            probe.assert_not_called()

    def test_qa_rejects_invalid_expected_fps_before_probing(self):
        with patch.object(qa, "probe_video") as probe:
            with self.assertRaises(ValueError):
                qa.check_video("sample.mp4", fps=float("nan"))
            probe.assert_not_called()

    def test_ffprobe_timeout_is_reported_as_runtime_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "sample.mp4"
            video.write_bytes(b"synthetic")
            with patch.object(qa, "resolve_ffprobe", return_value="ffprobe"):
                with patch.object(
                    qa.subprocess,
                    "run",
                    side_effect=subprocess.TimeoutExpired("ffprobe", 60),
                ):
                    with self.assertRaisesRegex(RuntimeError, "FFprobe excedió"):
                        qa.probe_video(video)

    def test_process_status_uses_unknown_for_generic_python_and_explicit_matches(self):
        with patch.object(coordinator, "_process_snapshot", return_value=[
            {"name": "python.exe", "command_line": "python.exe worker.py"},
        ]):
            status = coordinator.process_status()
            self.assertEqual(status["qwen"]["status"], "inactive")
            self.assertEqual(status["whisper"]["status"], "unknown")
            self.assertEqual(status["tts"]["status"], "unknown")

        with patch.object(coordinator, "_process_snapshot", return_value=[
            {"name": "llama-server.exe", "command_line": "llama-server --model qwen4.gguf"},
            {"name": "python.exe", "command_line": "python batch_tts.py"},
            {"name": "python.exe", "command_line": "python faster_whisper_worker.py"},
        ]):
            status = coordinator.process_status()
            self.assertEqual(status["qwen"]["status"], "active")
            self.assertEqual(status["whisper"]["status"], "active")
            self.assertEqual(status["tts"]["status"], "active")

    def test_process_status_ignores_its_own_python_process(self):
        with patch.object(coordinator, "_process_snapshot", return_value=[
            {
                "pid": str(os.getpid()),
                "name": "python.exe",
                "command_line": "python estudio_local.py diagnose",
            },
        ]):
            status = coordinator.process_status()
        self.assertEqual(status["whisper"]["status"], "inactive")
        self.assertEqual(status["tts"]["status"], "inactive")

    def test_process_status_does_not_mistake_git_paths_for_tts(self):
        with patch.object(coordinator, "_process_snapshot", return_value=[
            {
                "pid": "123",
                "name": "git.exe",
                "command_line": "git diff voz-tts/tts_engine.py",
            },
        ]):
            status = coordinator.process_status()
        self.assertEqual(status["tts"]["status"], "inactive")

    def test_process_status_reports_unknown_when_inspection_fails(self):
        with patch.object(coordinator, "_process_snapshot", side_effect=RuntimeError("denied")):
            status = coordinator.process_status()
        self.assertTrue(all(result["status"] == "unknown" for result in status.values()))

    def test_diagnose_includes_process_status_and_tool_errors(self):
        with patch.object(coordinator, "nvidia_status", return_value={"available": False}):
            with patch.object(coordinator, "process_status", return_value={"qwen": {"status": "unknown"}}):
                with patch.object(coordinator, "resolve_ffmpeg", side_effect=RuntimeError("bad override")):
                    with patch.object(coordinator, "resolve_ffprobe", return_value="ffprobe"):
                        with patch.object(coordinator, "find_tesseract", return_value=None):
                            report = coordinator.diagnose()
        self.assertEqual(report["processes"]["qwen"]["status"], "unknown")
        self.assertFalse(report["ffmpeg"]["available"])
        self.assertTrue(report["ffprobe"]["available"])
        self.assertFalse(report["tesseract"]["available"])

    def test_nvidia_parser_returns_diagnostic_for_malformed_values(self):
        result = SimpleNamespace(returncode=0, stdout="GPU,broken,6144,10\n", stderr="")
        with patch.object(coordinator, "_which", return_value="nvidia-smi"):
            with patch.object(coordinator.subprocess, "run", return_value=result):
                status = coordinator.nvidia_status()
        self.assertFalse(status["available"])
        self.assertIn("invalid literal", status["reason"])

    def test_nvidia_parser_preserves_gpu_when_a_metric_is_unavailable(self):
        result = SimpleNamespace(returncode=0, stdout="GPU,N/A,6144,N/A\n", stderr="")
        with patch.object(coordinator, "_which", return_value="nvidia-smi"):
            with patch.object(coordinator.subprocess, "run", return_value=result):
                status = coordinator.nvidia_status()
        self.assertTrue(status["available"])
        self.assertIsNone(status["gpus"][0]["memory_used_mib"])
        self.assertIsNone(status["gpus"][0]["utilization_percent"])

    def test_ocr_checks_installed_language_and_returns_text(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "page.png"
            image.write_bytes(b"synthetic")
            responses = [
                SimpleNamespace(returncode=0, stdout="List of available languages:\neng\nspa\n", stderr=""),
                SimpleNamespace(returncode=0, stdout="Texto reconocido\n", stderr=""),
            ]
            with patch.object(ocr, "find_tesseract", return_value="tesseract"):
                with patch.object(ocr.subprocess, "run", side_effect=responses) as run:
                    self.assertEqual(ocr.ocr_image(image, language="spa+eng"), "Texto reconocido")
            self.assertEqual(run.call_count, 2)

    def test_ocr_reports_missing_language_and_rejects_option_injection(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "page.png"
            image.write_bytes(b"synthetic")
            available = SimpleNamespace(returncode=0, stdout="eng\n", stderr="")
            with patch.object(ocr, "find_tesseract", return_value="tesseract"):
                with patch.object(ocr.subprocess, "run", return_value=available):
                    with self.assertRaisesRegex(RuntimeError, "Faltan datos de idioma"):
                        ocr.ocr_image(image, language="spa")
                with patch.object(ocr.subprocess, "run") as run:
                    with self.assertRaises(ValueError):
                        ocr.ocr_image(image, language="-l")
                    run.assert_not_called()

    def test_tesseract_override_must_exist(self):
        with patch.dict(os.environ, {"TESSERACT_CMD": str(Path(tempfile.gettempdir()) / "missing-tesseract.exe")}):
            with self.assertRaisesRegex(RuntimeError, "TESSERACT_CMD"):
                ocr.find_tesseract()


if __name__ == "__main__":
    unittest.main()
