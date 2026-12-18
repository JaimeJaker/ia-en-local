#!/usr/bin/env python3
from __future__ import annotations

import json
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import opencode_proxy


class FakeBackendHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        body = b'{"status":"ok"}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if b'"stream": true' in body:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n')
            self.wfile.flush()
            time.sleep(0.3)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ProxyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.backend = ThreadingHTTPServer(("127.0.0.1", 0), FakeBackendHandler)
        self.backend_thread = threading.Thread(target=self.backend.serve_forever, daemon=True)
        self.backend_thread.start()
        backend_url = "http://127.0.0.1:%s" % self.backend.server_port
        self.manager = opencode_proxy.BackendManager(
            backend_url=backend_url,
            server_script=Path("unused-run-server.ps1"),
            server_exe=Path("unused-llama-server.exe"),
            profile="long",
            idle_seconds=300,
            startup_timeout=5,
        )
        handler = type(
            "TestProxyHandler",
            (opencode_proxy.ProxyHandler,),
            {"manager": self.manager},
        )
        self.proxy = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.proxy_thread = threading.Thread(target=self.proxy.serve_forever, daemon=True)
        self.proxy_thread.start()
        self.proxy_url = "http://127.0.0.1:%s" % self.proxy.server_port

    def tearDown(self) -> None:
        self.proxy.shutdown()
        self.proxy.server_close()
        self.backend.shutdown()
        self.backend.server_close()

    def test_owned_backend_start_acquires_gpu_lease(self):
        with patch.object(self.manager._gpu_lease, "acquire") as acquire, patch.object(
            opencode_proxy.subprocess, "Popen"
        ) as popen:
            process = self.manager._start_process()
        acquire.assert_called_once_with()
        popen.assert_called_once()
        self.assertIs(process, popen.return_value)
        self.proxy_thread.join(timeout=2)
        self.backend_thread.join(timeout=2)

    def test_health_and_model_discovery_do_not_start_backend(self) -> None:
        with (
            patch.object(self.manager, "_health", side_effect=AssertionError("health probe blocked")),
            patch.object(self.manager, "_start_process") as start_process,
        ):
            with urllib.request.urlopen(self.proxy_url + "/health", timeout=2) as response:
                status = json.loads(response.read())
            with urllib.request.urlopen(self.proxy_url + "/v1/models", timeout=2) as response:
                models = json.loads(response.read())

        self.assertEqual(status["proxy"], "ok")
        self.assertEqual(models["data"][0]["id"], "qwen4")
        start_process.assert_not_called()

    def test_chat_request_sets_high_reasoning_and_caps_total_output(self) -> None:
        normalized = opencode_proxy.normalize_chat_request_body(
            "/v1/chat/completions",
            json.dumps(
                {
                    "model": "qwen4",
                    "messages": [],
                    "max_tokens": 16384,
                    "chat_template_kwargs": {"enable_thinking": True},
                }
            ).encode(),
        )
        payload = json.loads(normalized)
        self.assertEqual(payload["max_tokens"], 16384)
        self.assertEqual(payload["reasoning_effort"], "high")
        self.assertTrue(payload["chat_template_kwargs"]["enable_thinking"])
        self.assertTrue(payload["chat_template_kwargs"]["preserve_thinking"])

    def test_chat_request_adds_default_output_limit_and_preserves_smaller_limit(self) -> None:
        defaulted = json.loads(
            opencode_proxy.normalize_chat_request_body(
                "/v1/chat/completions",
                json.dumps({"messages": []}).encode(),
            )
        )
        smaller = json.loads(
            opencode_proxy.normalize_chat_request_body(
                "/v1/chat/completions",
                json.dumps({"messages": [], "max_completion_tokens": 500}).encode(),
            )
        )
        self.assertEqual(defaulted["max_tokens"], 16384)
        self.assertEqual(smaller["max_completion_tokens"], 500)

    def test_chat_request_respects_explicit_reasoning_off_override(self) -> None:
        normalized = opencode_proxy.normalize_chat_request_body(
            "/v1/chat/completions",
            json.dumps({
                "messages": [],
                "reasoning_effort": "off",
                "chat_template_kwargs": {"enable_thinking": False},
            }).encode(),
        )
        payload = json.loads(normalized)
        self.assertEqual(payload["reasoning_effort"], "off")
        self.assertFalse(payload["chat_template_kwargs"]["enable_thinking"])

    def test_chat_request_detects_image_url_blocks(self) -> None:
        with_image = json.dumps({
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": "Describe"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,x"}},
            ]}],
        }).encode()
        without_image = json.dumps({"messages": [{"role": "user", "content": "Hola"}]}).encode()
        self.assertTrue(opencode_proxy.chat_request_needs_vision(with_image))
        self.assertFalse(opencode_proxy.chat_request_needs_vision(without_image))

    def test_auto_vision_prepare_restarts_owned_backend_only_for_images(self) -> None:
        process = MagicMock()
        process.poll.return_value = None
        with self.manager._condition:
            self.manager._process = process
            self.manager._vision_enabled = False

        image_body = json.dumps({
            "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}]
        }).encode()
        with patch.object(self.manager, "_stop_owned_backend") as stop:
            self.manager.prepare_backend_for_request(image_body)

        stop.assert_called_once()
        self.assertTrue(self.manager._vision_enabled)

    def test_chat_request_ignores_image_url_outside_messages(self) -> None:
        body = json.dumps({
            "messages": [{"role": "user", "content": "Hola"}],
            "tools": [{"type": "function", "function": {"parameters": {"image_url": {"type": "string"}}}}],
        }).encode()
        self.assertFalse(opencode_proxy.chat_request_needs_vision(body))

    def test_prepare_does_not_wait_when_vision_mode_already_matches(self) -> None:
        body = json.dumps({"messages": [{"role": "user", "content": "Hola"}]}).encode()
        with self.manager._condition:
            self.manager._vision_enabled = False
            self.manager._active_requests = 1
        started = time.monotonic()
        self.manager.prepare_backend_for_request(body)
        self.assertLess(time.monotonic() - started, 1.0)
        with self.manager._condition:
            self.manager._active_requests = 0

    def test_vision_switch_waits_for_active_request_to_finish(self) -> None:
        process = MagicMock()
        process.poll.return_value = None
        image_body = json.dumps({
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "x"}}
            ]}]
        }).encode()
        with self.manager._condition:
            self.manager._process = process
            self.manager._vision_enabled = False
            self.manager._active_requests = 1
        finished: list[bool] = []
        with patch.object(self.manager, "_stop_owned_backend") as stop:
            thread = threading.Thread(
                target=lambda: (self.manager.prepare_backend_for_request(image_body), finished.append(True))
            )
            thread.start()
            time.sleep(0.15)
            stop.assert_not_called()
            self.manager.end_request()
            thread.join(timeout=3)
        self.assertEqual(finished, [True])
        stop.assert_called_once()
        self.assertTrue(self.manager._vision_enabled)

    def test_chat_request_is_forwarded_to_local_server(self) -> None:
        payload = json.dumps({"model": "qwen4", "messages": []}).encode()
        request = urllib.request.Request(
            self.proxy_url + "/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            forwarded = json.loads(response.read())

        self.assertEqual(forwarded["model"], "qwen4")
        self.assertIsNone(self.manager._process)

    def test_sleep_endpoint_is_safe_when_already_asleep(self) -> None:
        request = urllib.request.Request(
            self.proxy_url + "/_sleep",
            data=b"",
            method="POST",
        )
        with patch.object(self.manager, "_health", return_value=False):
            with urllib.request.urlopen(request, timeout=2) as response:
                payload = json.loads(response.read())

        self.assertEqual(response.status, 200)
        self.assertEqual(payload["status"], "already asleep")
        self.assertFalse(payload["backend_running"])

    def test_sleep_endpoint_reports_external_backend_running(self) -> None:
        request = urllib.request.Request(
            self.proxy_url + "/_sleep",
            data=b"",
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            payload = json.loads(response.read())

        self.assertEqual(response.status, 200)
        self.assertEqual(payload["status"], "already asleep")
        self.assertTrue(payload["backend_running"])

    def test_sleep_endpoint_rejects_active_request_unless_wait_requested(self) -> None:
        with self.manager._condition:
            self.manager._active_requests = 1

        request = urllib.request.Request(
            self.proxy_url + "/_sleep",
            data=b"",
            method="POST",
        )
        with patch.object(self.manager, "_stop_owned_backend") as stop:
            try:
                urllib.request.urlopen(request, timeout=2)
            except urllib.error.HTTPError as error:
                self.assertEqual(error.code, 409)
                payload = json.loads(error.read())

        self.assertEqual(payload["status"], "busy")
        stop.assert_not_called()
        with self.manager._condition:
            self.manager._active_requests = 0

    def test_sleep_endpoint_waits_for_active_request_and_stops_backend(self) -> None:
        process = MagicMock()
        process.poll.return_value = None
        with self.manager._condition:
            self.manager._active_requests = 1
            self.manager._process = process

        def finish_request() -> None:
            time.sleep(0.15)
            self.manager.end_request()

        threading.Thread(target=finish_request, daemon=True).start()
        request = urllib.request.Request(
            self.proxy_url + "/_sleep?wait=1",
            data=b"",
            method="POST",
        )
        with (
            patch.object(self.manager, "_stop_owned_backend") as stop,
            patch.object(self.manager, "_health", return_value=False),
        ):
            with urllib.request.urlopen(request, timeout=3) as response:
                payload = json.loads(response.read())

        self.assertEqual(response.status, 200)
        self.assertEqual(payload["status"], "asleep")
        stop.assert_called_once()

    def test_handoff_endpoint_stops_backend_and_blocks_new_chat_requests(self) -> None:
        process = MagicMock()
        process.poll.return_value = None
        self.manager._process = process
        self.manager._owned_server_pid = 1234
        handoff_request = urllib.request.Request(
            self.proxy_url + "/_handoff?wait=1",
            data=b"{}",
            method="POST",
        )
        with (
            patch.object(self.manager, "_stop_owned_backend") as stop,
            patch.object(self.manager, "_health", return_value=False),
        ):
            with urllib.request.urlopen(handoff_request, timeout=2) as response:
                payload = json.loads(response.read())

        self.assertEqual(response.status, 200)
        self.assertFalse(payload["backend_running"])
        self.assertTrue(payload["resource_handoff"])
        stop.assert_called_once()
        with self.assertRaises(opencode_proxy.ResourceHandoffActive):
            self.manager.begin_request()

        chat_request = urllib.request.Request(
            self.proxy_url + "/v1/chat/completions",
            data=json.dumps({"model": "qwen4", "messages": []}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as raised:
            urllib.request.urlopen(chat_request, timeout=2)
        self.assertEqual(raised.exception.code, 503)
        self.assertEqual(self.manager._active_requests, 0)

    def test_handoff_refuses_to_overlap_an_unmanaged_backend(self) -> None:
        request = urllib.request.Request(
            self.proxy_url + "/_handoff?wait=1",
            data=b"{}",
            method="POST",
        )
        with patch.object(self.manager, "_health", return_value=True):
            with self.assertRaises(urllib.error.HTTPError) as raised:
                urllib.request.urlopen(request, timeout=2)
            payload = json.loads(raised.exception.read())

        self.assertEqual(raised.exception.code, 409)
        self.assertTrue(payload["backend_running"])
        self.assertFalse(self.manager._resource_handoff)

    def test_release_endpoint_clears_handoff_and_unblocks_chat(self) -> None:
        with self.manager._condition:
            self.manager._resource_handoff = True
            self.manager._resource_handoff_deadline = time.monotonic() + 60

        request = urllib.request.Request(
            self.proxy_url + "/_release",
            data=b"{}",
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            payload = json.loads(response.read())
        self.assertEqual(response.status, 200)
        self.assertEqual(payload["status"], "released")
        self.assertFalse(self.manager._resource_handoff)

        # La liberacion no recarga el backend: la siguiente peticion lo arranca
        # o reutiliza el que ya haya.
        chat_request = urllib.request.Request(
            self.proxy_url + "/v1/chat/completions",
            data=json.dumps({"model": "qwen4", "messages": []}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(chat_request, timeout=2) as response:
            self.assertEqual(response.status, 200)
            response.read()
        deadline = time.monotonic() + 2
        while self.manager._active_requests and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(self.manager._active_requests, 0)

        # Es idempotente y acepta tambien el alias /_handoff/release.
        again = urllib.request.Request(
            self.proxy_url + "/_handoff/release",
            data=b"{}",
            method="POST",
        )
        with urllib.request.urlopen(again, timeout=2) as response:
            payload = json.loads(response.read())
        self.assertEqual(payload["status"], "no_handoff")

    def test_resume_endpoint_reloads_backend_before_releasing_handoff(self) -> None:
        process = MagicMock()
        process.poll.return_value = None
        self.manager._resource_handoff = True
        self.manager._resource_handoff_deadline = time.monotonic() + 60
        request = urllib.request.Request(
            self.proxy_url + "/_resume",
            data=b"{}",
            method="POST",
        )
        with (
            patch.object(self.manager, "_health", side_effect=[False, True, True]),
            patch.object(self.manager, "_start_process", return_value=process) as start_process,
            patch.object(self.manager, "_wait_until_ready"),
            patch.object(self.manager, "_server_pid_on_backend_port", return_value=1234),
            patch.object(self.manager, "_server_pid_in_process_tree", return_value=1234),
        ):
            with urllib.request.urlopen(request, timeout=2) as response:
                payload = json.loads(response.read())

        self.assertEqual(response.status, 200)
        self.assertEqual(payload["status"], "awake")
        self.assertTrue(payload["backend_running"])
        self.assertFalse(self.manager._resource_handoff)
        self.assertEqual(self.manager._active_requests, 0)
        start_process.assert_called_once()

    def test_chat_request_restarts_backend_after_sleep(self) -> None:
        process = MagicMock()
        process.poll.return_value = None
        with (
            patch.object(self.manager, "_health", side_effect=[False, True, True]),
            patch.object(self.manager, "_start_process", return_value=process) as start_process,
            patch.object(self.manager, "_wait_until_ready"),
            patch.object(self.manager, "_server_pid_on_backend_port", return_value=1234),
            patch.object(self.manager, "_server_pid_in_process_tree", return_value=1234),
        ):
            self.manager.begin_request()

        start_process.assert_called_once()
        self.assertEqual(self.manager._active_requests, 1)
        self.manager.end_request()

    def test_server_uses_selected_profile_and_starts_no_vision_by_default(self) -> None:
        with patch.object(self.manager._gpu_lease, "acquire") as acquire, patch(
            "opencode_proxy.subprocess.Popen"
        ) as start_process:
            self.manager.profile = "work"
            self.manager._start_process()

        acquire.assert_called_once_with()
        args = start_process.call_args.args[0]
        self.assertIn("-Profile", args)
        self.assertEqual(args[args.index("-Profile") + 1], "work")
        self.assertIn("-NoVision", args)
        self.assertNotIn("-Vision", args)
        self.assertNotIn("-Ctk", args)
        self.assertNotIn("-Ctv", args)

    def test_streaming_response_is_forwarded_before_completion(self) -> None:
        payload = json.dumps({"model": "qwen4", "stream": True}).encode()
        request = urllib.request.Request(
            self.proxy_url + "/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            first_event = response.readline()
            remaining = response.read()

        self.assertIn(b'"content":"ok"', first_event)
        self.assertIn(b"[DONE]", remaining)

    def test_begin_request_waits_while_backend_is_stopping(self) -> None:
        with self.manager._condition:
            self.manager._stopping = True

        finished = threading.Event()

        def call_begin() -> None:
            self.manager.begin_request()
            finished.set()

        thread = threading.Thread(target=call_begin, daemon=True)
        thread.start()
        time.sleep(0.2)
        self.assertFalse(finished.is_set())

        with self.manager._condition:
            self.manager._stopping = False
            self.manager._condition.notify_all()

        self.assertTrue(finished.wait(2))
        thread.join(timeout=2)
        self.manager.end_request()

    def test_first_request_starts_backend_and_idle_timer_stops_it(self) -> None:
        process = MagicMock()
        process.poll.return_value = None
        with (
            patch.object(self.manager, "_health", side_effect=[False, True, True]),
            patch.object(self.manager, "_start_process", return_value=process) as start_process,
            patch.object(self.manager, "_wait_until_ready"),
            patch.object(self.manager, "_server_pid_on_backend_port", return_value=1234),
            patch.object(self.manager, "_server_pid_in_process_tree", return_value=1234),
        ):
            self.manager.begin_request()

        start_process.assert_called_once()
        self.assertEqual(self.manager._active_requests, 1)
        self.manager.end_request()
        self.manager.idle_seconds = 1
        with self.manager._condition:
            self.manager._last_activity = time.monotonic() - 2

        stopped = threading.Event()

        def stop_backend() -> None:
            stopped.set()
            self.manager._shutdown.set()

        with patch.object(self.manager, "_stop_owned_backend", side_effect=stop_backend) as stop:
            watcher = threading.Thread(
                target=self.manager.watch_idle,
                args=(self.proxy, None),
                daemon=True,
            )
            watcher.start()
            watcher.join(timeout=3)

        self.assertFalse(watcher.is_alive())
        self.assertTrue(stopped.is_set())
        stop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
