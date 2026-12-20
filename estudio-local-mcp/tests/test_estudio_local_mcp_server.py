from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from compartido.workflow import add_artifact, create_manifest, save_manifest

SERVER_PATH = ROOT / "estudio_local_mcp_server.py"
SPEC = importlib.util.spec_from_file_location("estudio_local_mcp_server", SERVER_PATH)
server = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = server
SPEC.loader.exec_module(server)


def _json_payload(result: dict) -> dict:
    return json.loads(result["content"][0]["text"])


class McpProtocolTests(unittest.TestCase):
    def test_initialize_and_tool_catalog(self):
        request = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        ]
        proc = subprocess.run(
            [sys.executable, str(SERVER_PATH)],
            input="\n".join(json.dumps(item) for item in request) + "\n",
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=15,
            check=True,
        )
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(responses), 2)
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], server.SERVER_NAME)
        tools = {item["name"] for item in responses[1]["result"]["tools"]}
        self.assertEqual(tools, {"diagnose", "validate", "status", "qa", "ocr"})
        qa_tool = next(item for item in responses[1]["result"]["tools"] if item["name"] == "qa")
        self.assertIn("width", qa_tool["inputSchema"]["properties"])
        self.assertIn("revision_visual", qa_tool["inputSchema"]["properties"])
        self.assertNotIn("run", tools)

    def test_tools_call_returns_structured_error_for_missing_manifest(self):
        request = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "validate", "arguments": {"path": "Z:\\no-existe\\proyecto.local.json"}},
            },
        ]
        proc = subprocess.run(
            [sys.executable, str(SERVER_PATH)],
            input="\n".join(json.dumps(item) for item in request) + "\n",
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=15,
            check=True,
        )
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        call = next(item for item in responses if item.get("id") == 2)
        self.assertTrue(call["result"]["isError"])
        self.assertIn("Error:", call["result"]["content"][0]["text"])

    def test_malformed_line_does_not_reuse_a_previous_request_id(self):
        lines = [
            json.dumps({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26"},
            }),
            "{linea rota",
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
        ]
        proc = subprocess.run(
            [sys.executable, str(SERVER_PATH)],
            input="\n".join(lines) + "\n",
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=15,
            check=True,
        )
        responses = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([item.get("id") for item in responses], [1, 2])
        self.assertTrue(all("error" not in item for item in responses))

    def test_unknown_method_returns_jsonrpc_error(self):
        request = {"jsonrpc": "2.0", "id": 7, "method": "resources/list"}
        proc = subprocess.run(
            [sys.executable, str(SERVER_PATH)],
            input=json.dumps(request) + "\n",
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=15,
            check=True,
        )
        response = json.loads(proc.stdout.splitlines()[0])
        self.assertEqual(response["id"], 7)
        self.assertEqual(response["error"]["code"], -32601)


class ToolDispatchTests(unittest.TestCase):
    def test_diagnose_returns_json_and_rejects_arguments(self):
        with patch.object(server, "diagnose", return_value={"ffmpeg": {"available": True}}):
            result = server.dispatch("diagnose", {})
        self.assertFalse(result["isError"])
        self.assertEqual(_json_payload(result), {"ffmpeg": {"available": True}})
        rejected = server.dispatch("diagnose", {"extra": 1})
        self.assertTrue(rejected["isError"])
        self.assertIn("no admite argumentos", rejected["content"][0]["text"])

    def test_unknown_tool_is_reported(self):
        result = server.dispatch("run", {"path": "x"})
        self.assertTrue(result["isError"])
        self.assertIn("desconocida", result["content"][0]["text"])

    def test_validate_accepts_folder_and_manifest_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = create_manifest("video", str(root), title="Demo", output_dir=str(root))
            saved = save_manifest(root, manifest)
            for target in (str(root), str(saved)):
                result = server.dispatch("validate", {"path": target})
                payload = _json_payload(result)
                self.assertFalse(result["isError"])
                self.assertTrue(payload["valid"])
                self.assertEqual(payload["manifest"]["title"], "Demo")
                self.assertEqual(payload["path"], str(saved.resolve()))
            missing = server.dispatch("validate", {})
            self.assertTrue(missing["isError"])
            self.assertIn("'path'", missing["content"][0]["text"])

    def test_status_reports_artifact_state_and_ok_flag(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "clip.mp4"
            video.write_bytes(b"fake-video")
            manifest = create_manifest("video", str(root), output_dir=str(root))
            add_artifact(manifest, "final", video, kind="video")
            saved = save_manifest(root, manifest)
            result = server.dispatch("status", {"path": str(root)})
            payload = _json_payload(result)
            self.assertFalse(result["isError"])
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["artifacts"]["final"]["status"], "current")
            self.assertEqual(payload["manifest"], str(saved.resolve()))

            video.unlink()
            result = server.dispatch("status", {"path": str(root)})
            payload = _json_payload(result)
            self.assertFalse(result["isError"])
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["artifacts"]["final"]["status"], "missing")

    def test_qa_reports_findings_without_marking_tool_error(self):
        metadata = {
            "width": 1280,
            "height": 720,
            "fps": 25.0,
            "duration": 2.0,
            "has_audio": True,
            "quality": {"warnings": ["Volumen integrado bajo (-40.0 LUFS)."]},
        }
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "clip.mp4"
            video.write_bytes(b"fake-video")
            with patch.object(
                server, "check_video", return_value=(metadata, ["FPS 30.000 (esperado 25.000)."])
            ) as check:
                result = server.dispatch(
                    "qa", {"path": str(video), "width": 1280, "height": 720, "fps": 25}
                )
        self.assertFalse(result["isError"])
        payload = _json_payload(result)
        self.assertFalse(payload["passed"])
        self.assertEqual(payload["findings"], ["FPS 30.000 (esperado 25.000)."])
        self.assertEqual(payload["warnings"], ["Volumen integrado bajo (-40.0 LUFS)."])
        self.assertIsNone(payload["revision_visual"])
        check.assert_called_once_with(
            video.resolve(),
            width=1280,
            height=720,
            fps=25.0,
            require_audio=True,
            deep=False,
            black_min=server.DEFAULT_BLACK_MIN,
            freeze_min=server.DEFAULT_FREEZE_MIN,
            silence_min=server.DEFAULT_SILENCE_MIN,
        )

    def test_qa_passes_optional_flags_and_revision_summary(self):
        metadata = {"width": 1920, "height": 1080, "fps": 30.0, "duration": 4.0, "has_audio": False}
        informe = {
            "estado": "revisado",
            "informe": "clip_revision_visual.json",
            "tramos": [
                {
                    "id": "T01",
                    "start": 0.0,
                    "end": 1.0,
                    "motivos": ["pantalla_negra"],
                    "origen": "ffmpeg",
                    "fotogramas": 3,
                    "hoja_contacto": "hoja_contacto.jpg",
                    "imagenes": ["frame_01.jpg"],
                    "analisis": "texto interno",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "clip.mp4"
            video.write_bytes(b"fake-video")
            with (
                patch.object(server, "check_video", return_value=(metadata, [])) as check,
                patch.object(server, "revisar_visual", return_value=informe) as revisar,
            ):
                result = server.dispatch(
                    "qa",
                    {
                        "path": str(video),
                        "no_audio": True,
                        "deep": True,
                        "revision_visual": True,
                        "sin_mcp": True,
                        "black_min": 0.8,
                    },
                )
        payload = _json_payload(result)
        self.assertTrue(payload["passed"])
        self.assertEqual(
            payload["revision_visual"],
            {
                "estado": "revisado",
                "informe": "clip_revision_visual.json",
                "tramos": [
                    {
                        "id": "T01",
                        "start": 0.0,
                        "end": 1.0,
                        "motivos": ["pantalla_negra"],
                        "origen": "ffmpeg",
                        "fotogramas": 3,
                        "hoja_contacto": "hoja_contacto.jpg",
                    }
                ],
            },
        )
        self.assertEqual(check.call_args.kwargs["require_audio"], False)
        self.assertEqual(check.call_args.kwargs["deep"], True)
        self.assertEqual(check.call_args.kwargs["black_min"], 0.8)
        revisar.assert_called_once_with(
            video.resolve(),
            quality=None,
            metadata=metadata,
            usar_mcp=False,
        )

    def test_qa_revision_failure_keeps_qa_result(self):
        metadata = {"width": 1920, "height": 1080, "fps": 30.0, "duration": 1.0, "has_audio": True}
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "clip.mp4"
            video.write_bytes(b"fake-video")
            with (
                patch.object(server, "check_video", return_value=(metadata, ["Fallo real."])),
                patch.object(server, "revisar_visual", side_effect=RuntimeError("disco lleno")),
            ):
                result = server.dispatch("qa", {"path": str(video), "revision_visual": True})
        self.assertFalse(result["isError"])
        payload = _json_payload(result)
        self.assertFalse(payload["passed"])
        self.assertEqual(payload["findings"], ["Fallo real."])
        self.assertEqual(payload["revision_visual"], {"estado": "error", "error": "disco lleno"})

    def test_qa_rejects_invalid_arguments_before_probing(self):
        with tempfile.TemporaryDirectory() as temporary:
            video = Path(temporary) / "clip.mp4"
            video.write_bytes(b"fake-video")
            with patch.object(server, "check_video") as check:
                for arguments in (
                    {"path": str(video), "width": True},
                    {"path": str(video), "height": 0},
                    {"path": str(video), "fps": "30"},
                    {"path": str(video), "fps": float("nan")},
                    {"path": str(video), "deep": "si"},
                    {"path": str(Path(temporary) / "no-existe.mp4")},
                    {},
                ):
                    with self.subTest(arguments=arguments):
                        result = server.dispatch("qa", arguments)
                        self.assertTrue(result["isError"])
            check.assert_not_called()

    def test_ocr_returns_structured_text(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "panel.png"
            image.write_bytes(b"fake-image")
            with patch.object(server, "ocr_image", return_value="HOLA MUNDO") as ocr:
                result = server.dispatch("ocr", {"path": str(image), "language": "spa+eng"})
        self.assertFalse(result["isError"])
        payload = _json_payload(result)
        self.assertEqual(payload["text"], "HOLA MUNDO")
        self.assertEqual(payload["language"], "spa+eng")
        self.assertEqual(payload["path"], str(image.resolve()))
        ocr.assert_called_once_with(image.resolve(), language="spa+eng")

    def test_ocr_rejects_invalid_inputs_and_reports_tesseract_errors(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "panel.png"
            image.write_bytes(b"fake-image")
            text_file = Path(temporary) / "nota.txt"
            text_file.write_text("hola", encoding="utf-8")
            with patch.object(server, "ocr_image") as ocr:
                for arguments in (
                    {},
                    {"path": str(Path(temporary) / "no-existe.png")},
                    {"path": str(text_file)},
                    {"path": str(image), "language": 3},
                    {"path": str(image), "language": "  "},
                ):
                    with self.subTest(arguments=arguments):
                        self.assertTrue(server.dispatch("ocr", arguments)["isError"])
            ocr.assert_not_called()
            with patch.object(server, "ocr_image", side_effect=RuntimeError("Falta Tesseract.")):
                result = server.dispatch("ocr", {"path": str(image)})
        self.assertTrue(result["isError"])
        self.assertIn("Tesseract", result["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
