#!/usr/bin/env python3
"""On-demand OpenAI-compatible proxy for the local llama-server."""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import subprocess
import threading
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HOP_BY_HOP_HEADERS = {
    "connection",
    "content-length",
    "host",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}


DEFAULT_CHAT_MAX_TOKENS = 16384


def normalize_chat_request_body(path: str, body: bytes | None) -> bytes | None:
    if body is None or urlsplit(path).path.rstrip("/") != "/v1/chat/completions":
        return body
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return body
    if not isinstance(payload, dict):
        return body

    has_token_limit = False
    for field in ("max_tokens", "max_completion_tokens"):
        value = payload.get(field)
        if isinstance(value, int) and not isinstance(value, bool):
            has_token_limit = True
            if value > DEFAULT_CHAT_MAX_TOKENS:
                payload[field] = DEFAULT_CHAT_MAX_TOKENS
    if not has_token_limit:
        payload["max_tokens"] = DEFAULT_CHAT_MAX_TOKENS

    existing_template_kwargs = payload.get("chat_template_kwargs")
    if not isinstance(existing_template_kwargs, dict):
        existing_template_kwargs = {}
    if "reasoning_effort" not in payload:
        payload["reasoning_effort"] = "high"
    reasoning_effort = payload.get("reasoning_effort")
    template_kwargs = dict(existing_template_kwargs)
    if "reasoning_effort" not in template_kwargs:
        template_kwargs["reasoning_effort"] = reasoning_effort
    if "preserve_thinking" not in template_kwargs:
        template_kwargs["preserve_thinking"] = True
    if "enable_thinking" not in template_kwargs:
        template_kwargs["enable_thinking"] = reasoning_effort != "off"
    payload["chat_template_kwargs"] = template_kwargs
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def chat_request_needs_vision(body: bytes | None) -> bool:
    if body is None:
        return False
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    if not isinstance(payload, dict):
        return False

    def contains_image(value: object) -> bool:
        if isinstance(value, dict):
            if "image_url" in value:
                return True
            return any(contains_image(item) for item in value.values())
        if isinstance(value, list):
            return any(contains_image(item) for item in value)
        return False

    return contains_image(payload)


class BackendManager:
    def __init__(
        self,
        backend_url: str,
        server_script: Path,
        server_exe: Path,
        profile: str,
        idle_seconds: int,
        startup_timeout: int,
        vision_mode: str = "auto",
    ) -> None:
        self.backend_url = backend_url.rstrip("/")
        self.server_script = server_script
        self.server_exe = server_exe
        self.profile = profile
        self.idle_seconds = idle_seconds
        self.startup_timeout = startup_timeout
        if vision_mode not in {"auto", "on", "off"}:
            raise ValueError("vision_mode debe ser auto, on u off")
        self.vision_mode = vision_mode
        self._vision_enabled: bool | None = None
        self._condition = threading.Condition()
        self._starting = False
        self._stopping = False
        self._active_requests = 0
        self._last_activity: float | None = None
        self._process: subprocess.Popen | None = None
        self._owned_server_pid: int | None = None
        self._shutdown = threading.Event()

    def _health(self) -> bool:
        request = urllib.request.Request(self.backend_url + "/health")
        try:
            with urllib.request.build_opener(
                urllib.request.ProxyHandler({})
            ).open(request, timeout=2) as response:
                body = response.read(256).decode("utf-8", errors="replace")
                return response.status == 200 and '"ok"' in body
        except (OSError, urllib.error.URLError, TimeoutError):
            return False

    def _start_process(self, vision: bool | None = None) -> subprocess.Popen:
        if vision is None:
            if self.vision_mode == "on":
                vision = True
            elif self.vision_mode == "off":
                vision = False
            else:
                vision = bool(self._vision_enabled)
        self._vision_enabled = vision
        args = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(self.server_script),
            "-Profile",
            self.profile,
            "-Port",
            str(self._backend_port()),
        ]
        args.append("-Vision" if vision else "-NoVision")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.Popen(
            args,
            cwd=str(self.server_script.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )

    def _backend_port(self) -> int:
        return urlsplit(self.backend_url).port or 80

    def _server_pid_on_backend_port(self) -> int | None:
        command = (
            "$c = Get-NetTCPConnection -LocalPort {port} -State Listen "
            "-ErrorAction SilentlyContinue | Select-Object -First 1; "
            "if ($c) {{ $p = Get-CimInstance Win32_Process "
            "-Filter ('ProcessId=' + $c.OwningProcess); "
            "if ($p -and $p.Name -eq 'llama-server.exe' -and "
            "$p.ExecutablePath -ieq '{exe}') {{ $p.ProcessId }} }}; exit 0"
        ).format(port=self._backend_port(), exe=str(self.server_exe).replace("'", "''"))
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            logging.warning("No se pudo identificar el proceso llama-server: %s", result.stderr.strip())
            return None
        try:
            return int(result.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return None

    def _server_pid_in_process_tree(self, parent_pid: int) -> int | None:
        command = (
            "$parents = @({parent}); "
            "for ($i = 0; $i -lt 5; $i++) {{ "
            "$children = @(Get-CimInstance Win32_Process | "
            "Where-Object {{ $parents -contains $_.ParentProcessId }}); "
            "if (-not $children) {{ break }}; "
            "$parents = @($children | ForEach-Object ProcessId) "
            "}}; "
            "$p = Get-CimInstance Win32_Process | Where-Object {{ "
            "$parents -contains $_.ProcessId -and $_.Name -eq 'llama-server.exe' "
            "-and $_.ExecutablePath -ieq '{exe}' }} | Select-Object -First 1; "
            "if ($p) {{ $p.ProcessId }}"
        ).format(parent=parent_pid, exe=str(self.server_exe).replace("'", "''"))
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            logging.warning("No se pudo consultar el árbol del servidor: %s", result.stderr.strip())
            return None
        try:
            return int(result.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return None

    def _wait_until_ready(self, process: subprocess.Popen) -> None:
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self._health():
                return
            if process.poll() is not None:
                raise RuntimeError(
                    "run_server.ps1 terminó durante el arranque "
                    "(código %s); revisa los logs del servidor" % process.returncode
                )
            time.sleep(1.5)
        raise TimeoutError(
            "llama-server no estuvo listo en %s segundos" % self.startup_timeout
        )

    def prepare_backend_for_request(self, body: bytes | None) -> None:
        if self.vision_mode == "on":
            desired_vision = True
        elif self.vision_mode == "off":
            desired_vision = False
        else:
            desired_vision = chat_request_needs_vision(body)

        deadline = time.monotonic() + 30
        while True:
            with self._condition:
                if self._active_requests == 0:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("No se pudo cambiar el modo de visión: hay peticiones activas.")
                self._condition.wait(timeout=min(1.0, remaining))

        with self._condition:
            if self._vision_enabled == desired_vision:
                return
            should_stop = self._process is not None
            if should_stop:
                self._stopping = True

        if should_stop:
            try:
                self._stop_owned_backend()
            finally:
                with self._condition:
                    self._stopping = False
                    self._vision_enabled = desired_vision
                    self._condition.notify_all()
        else:
            with self._condition:
                self._vision_enabled = desired_vision
                self._condition.notify_all()

    def begin_request(self, body: bytes | None = None) -> None:
        if body is not None:
            self.prepare_backend_for_request(body)
        while True:
            with self._condition:
                while self._starting or self._stopping:
                    self._condition.wait()
                if self._health():
                    if self._process is None:
                        logging.info("Usando llama-server ya activo; no es propiedad del proxy.")
                    self._active_requests += 1
                    self._last_activity = time.monotonic()
                    return

                self._starting = True
                process = self._process
                if process is not None and process.poll() is not None:
                    self._process = None
                    self._owned_server_pid = None
                    process = None

            try:
                if process is None:
                    logging.info("Iniciando llama-server (perfil %s).", self.profile)
                    process = self._start_process(self._vision_enabled)
                    with self._condition:
                        self._process = process
                self._wait_until_ready(process)
                owned_pid = self._server_pid_on_backend_port()
                tree_pid = self._server_pid_in_process_tree(process.pid)
                if owned_pid is None or owned_pid != tree_pid:
                    raise RuntimeError(
                        "El servidor está listo, pero no se pudo verificar que pertenezca "
                        "a este lanzador para apagarlo de forma segura."
                    )
                with self._condition:
                    self._owned_server_pid = owned_pid
                logging.info("llama-server listo (PID %s).", owned_pid)
            except Exception:
                self._stop_owned_backend()
                raise
            finally:
                with self._condition:
                    self._starting = False
                    self._condition.notify_all()

    def end_request(self) -> None:
        with self._condition:
            self._active_requests = max(0, self._active_requests - 1)
            self._last_activity = time.monotonic()
            self._condition.notify_all()

    def sleep_backend(self, wait: bool = False, timeout_seconds: float = 30.0) -> tuple[int, dict]:
        """Detiene el backend propiedad del proxy y mantiene el proxy escuchando."""
        deadline = time.monotonic() + max(0.0, timeout_seconds)
        with self._condition:
            if self._active_requests > 0 and not wait:
                return 409, {
                    "status": "busy",
                    "active_requests": self._active_requests,
                    "hint": "Reintenta con ?wait=1.",
                }

            while self._active_requests > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return 409, {
                        "status": "busy",
                        "active_requests": self._active_requests,
                        "hint": "La petición en curso no terminó antes del límite.",
                    }
                self._condition.wait(timeout=min(1.0, remaining))

            if self._starting or self._stopping:
                return 409, {
                    "status": "busy",
                    "starting": self._starting,
                    "stopping": self._stopping,
                    "hint": "Espera a que termine el cambio de estado.",
                }

            if self._process is None:
                self._last_activity = time.monotonic()
                return 200, {"status": "already asleep", "backend_running": bool(self._health())}

            if self._process.poll() is not None:
                self._process = None
                self._owned_server_pid = None
                self._last_activity = time.monotonic()
                return 200, {"status": "already asleep", "backend_running": bool(self._health())}

            self._stopping = True

        try:
            self._stop_owned_backend()
        finally:
            with self._condition:
                self._stopping = False
                self._last_activity = time.monotonic()
                self._condition.notify_all()

        return 200, {
            "status": "asleep",
            "backend_running": bool(self._health()),
        }

    def status(self) -> dict:
        with self._condition:
            return {
                "proxy": "ok",
                "active_requests": self._active_requests,
                "idle_shutdown_seconds": self.idle_seconds,
                "stopping_backend": self._stopping,
                "vision_mode": self.vision_mode,
                "vision_enabled": self._vision_enabled,
            }

    def _stop_owned_backend(self) -> None:
        with self._condition:
            pid = self._owned_server_pid
            process = self._process
            self._owned_server_pid = None
            self._process = None

        if pid is None and process is not None and process.poll() is None:
            pid = self._server_pid_in_process_tree(process.pid)

        if pid is not None:
            command = (
                "$p = Get-CimInstance Win32_Process -Filter 'ProcessId={pid}'; "
                "if (-not $p -or $p.Name -ne 'llama-server.exe' -or "
                "$p.ExecutablePath -ine '{exe}') {{ exit 2 }}; "
                "Stop-Process -Id {pid} -Force"
            ).format(pid=pid, exe=str(self.server_exe).replace("'", "''"))
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if result.returncode == 0:
                logging.info("Servidor local detenido (PID %s).", pid)
            else:
                logging.error(
                    "No se pudo detener llama-server (PID %s): %s",
                    pid,
                    result.stderr.strip() or result.stdout.strip(),
                )

        if process is not None:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()

    def watch_idle(self, server: ThreadingHTTPServer, owner_pid: int | None) -> None:
        while not self._shutdown.wait(1):
            if owner_pid is not None and not _process_is_alive(owner_pid):
                logging.info("El lanzador de OpenCode terminó; cerrando proxy.")
                self._shutdown.set()
                break

            should_stop = False
            with self._condition:
                idle = (
                    self._process is not None
                    and self._owned_server_pid is not None
                    and self._active_requests == 0
                    and self._last_activity is not None
                    and time.monotonic() - self._last_activity >= self.idle_seconds
                )
                if idle and not self._starting and not self._stopping:
                    # Marca el apagado antes de soltar el lock para que ninguna
                    # peticion nueva se cuele mientras se detiene el backend.
                    self._stopping = True
                    should_stop = True

            if should_stop:
                minutes, seconds = divmod(self.idle_seconds, 60)
                label = ("%d minutos" % minutes) if seconds == 0 else ("%d s" % self.idle_seconds)
                logging.info("%s sin peticiones; apagando llama-server.", label)
                try:
                    self._stop_owned_backend()
                finally:
                    with self._condition:
                        self._stopping = False
                        self._condition.notify_all()

        threading.Thread(target=server.shutdown, daemon=True).start()

    def close(self) -> None:
        self._shutdown.set()
        self._stop_owned_backend()


def _process_is_alive(pid: int) -> bool:
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    process = kernel32.OpenProcess(0x00100000, False, pid)
    if not process:
        return False
    try:
        return kernel32.WaitForSingleObject(process, 0) == 0x00000102
    finally:
        kernel32.CloseHandle(process)


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    manager: BackendManager

    def log_message(self, fmt: str, *args: object) -> None:
        logging.info("%s - %s", self.address_string(), fmt % args)

    def _respond(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            body = json.dumps(self.manager.status()).encode("utf-8")
            self._respond(200, body)
            return
        if self.path.rstrip("/") == "/v1/models":
            body = json.dumps(
                {
                    "object": "list",
                    "data": [{"id": "qwen4", "object": "model", "owned_by": "local"}],
                }
            ).encode("utf-8")
            self._respond(200, body)
            return
        self._proxy_request()

    def do_HEAD(self) -> None:
        if self.path == "/health":
            body = json.dumps(self.manager.status()).encode("utf-8")
            self._respond(200, body)
            return
        self._proxy_request()

    def do_POST(self) -> None:
        if self.path == "/_shutdown":
            self._respond(202, b'{"status":"shutting down"}')
            self.manager._shutdown.set()
            return
        parsed = urlsplit(self.path)
        if parsed.path.rstrip("/") in {"/_sleep", "/_unload"}:
            wait = ("wait=1" in (parsed.query or "").lower())
            status, payload = self.manager.sleep_backend(wait=wait)
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._respond(status, body)
            return
        self._proxy_request()

    def do_PUT(self) -> None:
        self._proxy_request()

    def do_PATCH(self) -> None:
        self._proxy_request()

    def do_DELETE(self) -> None:
        self._proxy_request()

    def do_OPTIONS(self) -> None:
        self._proxy_request()

    def _proxy_request(self) -> None:
        request_started = False
        response_started = False
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length else None
            body = normalize_chat_request_body(self.path, body)
            self.manager.begin_request(body)
            request_started = True
            headers = {
                key: value
                for key, value in self.headers.items()
                if key.lower() not in HOP_BY_HOP_HEADERS
                and key.lower() != "accept-encoding"
            }
            headers["Accept-Encoding"] = "identity"
            request = urllib.request.Request(
                self.manager.backend_url + self.path,
                data=body,
                headers=headers,
                method=self.command,
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                response = opener.open(request, timeout=1800)
            except urllib.error.HTTPError as error:
                response = error

            with response:
                self.send_response(response.status)
                for key, value in response.headers.items():
                    if key.lower() not in HOP_BY_HOP_HEADERS:
                        self.send_header(key, value)
                self.send_header("Connection", "close")
                self.end_headers()
                response_started = True
                if self.command != "HEAD":
                    while True:
                        chunk = response.readline()
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
        except ConnectionError:
            logging.info("El cliente cerró la conexión durante la respuesta.")
        except Exception as error:
            logging.exception("Error reenviando petición a llama-server.")
            if not response_started and not self.wfile.closed:
                try:
                    self._respond(
                        502,
                        json.dumps(
                            {"error": {"message": str(error), "type": "proxy_error"}}
                        ).encode("utf-8"),
                    )
                except (BrokenPipeError, ConnectionResetError):
                    pass
        finally:
            if request_started:
                self.manager.end_request()


def main() -> None:
    parser = argparse.ArgumentParser(description="Proxy local con carga bajo demanda para llama-server")
    parser.add_argument("--listen-port", type=int, default=8082)
    parser.add_argument("--backend-port", type=int, default=8080)
    parser.add_argument("--idle-seconds", type=int, default=300)
    parser.add_argument("--startup-timeout", type=int, default=900)
    parser.add_argument("--profile", choices=["fast", "work", "long"], default="work")
    parser.add_argument("--vision-mode", choices=["auto", "on", "off"], default="auto")
    parser.add_argument("--server-script", required=True, type=Path)
    parser.add_argument("--server-exe", required=True, type=Path)
    parser.add_argument("--owner-pid", type=int)
    args = parser.parse_args()
    if args.idle_seconds < 1:
        parser.error("--idle-seconds debe ser mayor que cero")

    log_dir = args.server_script.parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=log_dir / "opencode-proxy.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )

    manager = BackendManager(
        backend_url="http://127.0.0.1:%d" % args.backend_port,
        server_script=args.server_script.resolve(),
        server_exe=args.server_exe.resolve(),
        profile=args.profile,
        idle_seconds=args.idle_seconds,
        startup_timeout=args.startup_timeout,
        vision_mode=args.vision_mode,
    )
    handler = type(
        "ConfiguredProxyHandler",
        (ProxyHandler,),
        {"manager": manager},
    )
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.listen_port), handler)
    except OSError as error:
        logging.error("No se pudo escuchar en 127.0.0.1:%s: %s", args.listen_port, error)
        raise SystemExit(
            "No se pudo escuchar en 127.0.0.1:%s (%s). "
            "Cierra la instancia anterior del proxy/OpenCode." % (args.listen_port, error)
        )
    server.daemon_threads = True
    logging.info("Proxy listo en 127.0.0.1:%s.", args.listen_port)

    watcher = threading.Thread(
        target=manager.watch_idle,
        args=(server, args.owner_pid),
        daemon=True,
    )
    watcher.start()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
        manager.close()
        logging.info("Proxy cerrado.")


if __name__ == "__main__":
    main()
