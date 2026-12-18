# -*- coding: utf-8 -*-
"""Diagnóstico y coordinación básica de recursos locales."""
from __future__ import annotations

import csv
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .media import resolve_ffmpeg, resolve_ffprobe
from .ocr import find_tesseract


class ResourceBusy(RuntimeError):
    pass


class ResourceLease:
    """Cooperative cross-process lease for the local GPU."""

    def __init__(self, owner: str, state_dir: str | Path | None = None):
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError("owner no puede estar vacío.")
        default_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "IA-local" / "resources"
        self.state_dir = Path(state_dir or os.environ.get("IA_RESOURCE_STATE_DIR") or default_dir)
        self.owner = owner
        self._handle = None

    def acquire(self, timeout: float = 0.0) -> None:
        if self._handle is not None:
            return
        if timeout < 0:
            raise ValueError("timeout no puede ser negativo.")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        lock_path = self.state_dir / "gpu.lock"
        handle = lock_path.open("a+b")
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        deadline = time.monotonic() + timeout
        while True:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                if time.monotonic() >= deadline:
                    handle.close()
                    state = resource_status(self.state_dir)
                    raise ResourceBusy(
                        "GPU reservada por %s." % (state.get("owner") or "otro proceso")
                    ) from exc
                time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))
                continue
            self._handle = handle
            try:
                self._write_status()
            except OSError:
                self.release()
                raise
            return

    def _write_status(self) -> None:
        status_path = self.state_dir / "gpu.json"
        payload = {
            "owner": self.owner,
            "pid": os.getpid(),
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.state_dir, delete=False, suffix=".tmp"
            ) as handle:
                temporary = Path(handle.name)
                json.dump(payload, handle)
            os.replace(temporary, status_path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    def release(self) -> None:
        handle = self._handle
        if handle is None:
            return
        try:
            status_path = self.state_dir / "gpu.json"
            if status_path.is_file():
                status = json.loads(status_path.read_text(encoding="utf-8"))
                if status.get("pid") == os.getpid() and status.get("owner") == self.owner:
                    status_path.unlink()
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()
            self._handle = None

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.release()


def resource_status(state_dir: str | Path | None = None) -> dict[str, Any]:
    default_dir = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "IA-local" / "resources"
    root = Path(state_dir or os.environ.get("IA_RESOURCE_STATE_DIR") or default_dir)
    status_path = root / "gpu.json"
    if not status_path.is_file():
        return {"status": "available", "owner": None}
    try:
        status = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"status": "unknown", "owner": None}
    if not isinstance(status, dict):
        return {"status": "unknown", "owner": None}
    lock_path = root / "gpu.lock"
    with lock_path.open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            return {"status": "available", "owner": None}
        except OSError:
            return {"status": "busy", "owner": status.get("owner"), "pid": status.get("pid")}


def _which(name: str) -> str | None:
    return shutil.which(name)


def nvidia_status() -> dict[str, Any]:
    executable = _which("nvidia-smi")
    if not executable:
        return {"available": False, "reason": "nvidia-smi no está disponible"}
    try:
        result = subprocess.run(
            [executable, "--query-gpu=name,memory.used,memory.total,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            return {"available": False, "reason": result.stderr.strip()[:500]}
        gpus = []
        for row in csv.reader(result.stdout.splitlines()):
            if len(row) != 4:
                raise ValueError(f"Salida nvidia-smi inesperada: {','.join(row)[:200]}")
            name, used, total, utilization = (part.strip() for part in row)
            if not name:
                raise ValueError("nvidia-smi no devolvió el nombre de una GPU.")

            def metric(value: str) -> int | None:
                if value.upper() in {"N/A", "[NOT SUPPORTED]"}:
                    return None
                return int(value)

            gpus.append({
                "name": name,
                "memory_used_mib": metric(used),
                "memory_total_mib": metric(total),
                "utilization_percent": metric(utilization),
            })
        if not gpus:
            return {"available": False, "reason": "nvidia-smi no reportó GPU alguna"}
        return {"available": True, "gpus": gpus}
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "reason": str(exc)}


def _process_snapshot() -> list[dict[str, str]]:
    if os.name == "nt":
        executable = _which("powershell") or _which("pwsh")
        if not executable:
            raise RuntimeError("PowerShell no está disponible para consultar procesos.")
        command = (
            "Get-CimInstance Win32_Process | "
            "Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress"
        )
        result = subprocess.run(
            [executable, "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
            shell=False,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip()[:500] or "No se pudieron consultar procesos.")
        try:
            parsed = json.loads(result.stdout) if result.stdout.strip() else []
        except json.JSONDecodeError as exc:
            raise RuntimeError("PowerShell devolvió JSON de procesos inválido.") from exc
        if isinstance(parsed, dict):
            parsed = [parsed]
        if not isinstance(parsed, list) or any(not isinstance(item, dict) for item in parsed):
            raise RuntimeError("PowerShell devolvió una lista de procesos inválida.")
        return [
            {
                "pid": str(item.get("ProcessId") or ""),
                "name": str(item.get("Name") or ""),
                "command_line": str(item.get("CommandLine") or ""),
            }
            for item in parsed
        ]

    executable = _which("ps")
    if not executable:
        raise RuntimeError("No hay una herramienta compatible para consultar procesos.")
    result = subprocess.run(
        [executable, "-eo", "pid=,comm=,args="],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
        shell=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip()[:500] or "No se pudieron consultar procesos.")
    processes = []
    for line in result.stdout.splitlines():
        parts = line.strip().split(maxsplit=2)
        if len(parts) >= 2:
            processes.append({
                "pid": parts[0],
                "name": parts[1],
                "command_line": parts[2] if len(parts) == 3 else parts[1],
            })
    return processes


def _is_python_process(process: dict[str, str]) -> bool:
    name = process.get("name", "").replace("\\", "/").rsplit("/", 1)[-1].lower()
    if name.startswith(("python", "pythonw")):
        return True
    command = process.get("command_line", "").strip()
    if command.startswith('"'):
        executable = command[1:].split('"', 1)[0]
    else:
        executable = command.split(maxsplit=1)[0] if command else ""
    basename = executable.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return basename.startswith(("python", "pythonw"))


def process_status() -> dict[str, dict[str, Any]]:
    try:
        processes = _process_snapshot()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        return {
            model: {"status": "unknown", "processes": [], "reason": str(exc)}
            for model in ("qwen", "whisper", "tts")
        }

    searchable = [
        {
            "pid": process.get("pid", ""),
            "name": process["name"],
            "command_line": process["command_line"],
            "text": (process["name"] + " " + process["command_line"]).lower(),
        }
        for process in processes
        if process.get("pid") != str(os.getpid())
    ]
    rules = {
        "whisper": ("faster-whisper", "faster_whisper", "whisper_model"),
        "tts": ("batch_tts.py", "voz-tts\\app.py", "voz-tts/app.py", "generadordevoz"),
    }
    has_python = any(
        _is_python_process(process) for process in searchable
    )
    status: dict[str, dict[str, Any]] = {}
    qwen_runtimes = ("llama-server", "ollama", "lm studio")
    qwen_matches = [
        {"name": process["name"], "command_line": process["command_line"][:300]}
        for process in searchable
        if "qwen" in process["text"]
        and any(marker in process["text"] for marker in qwen_runtimes)
    ]
    if qwen_matches:
        status["qwen"] = {"status": "active", "processes": qwen_matches}
    elif any(any(marker in process["text"] for marker in qwen_runtimes)
             for process in searchable):
        status["qwen"] = {
            "status": "unknown",
            "processes": [],
            "reason": "Hay un servidor de modelos, pero no se identifica si carga Qwen.",
        }
    elif has_python and any("qwen" in process["text"] for process in searchable):
        status["qwen"] = {
            "status": "unknown",
            "processes": [],
            "reason": "Un proceso Python menciona Qwen, pero no se identifica el servidor.",
        }
    else:
        status["qwen"] = {"status": "inactive", "processes": []}

    for model, active_markers in rules.items():
        matches = [
            {"name": process["name"], "command_line": process["command_line"][:300]}
            for process in searchable
            if (
                (model == "tts" and "chatterbox" in process["name"].lower())
                or (
                    _is_python_process(process)
                    and any(marker in process["text"] for marker in active_markers)
                )
            )
        ]
        if matches:
            status[model] = {"status": "active", "processes": matches}
            continue
        if model in {"whisper", "tts"} and has_python:
            status[model] = {
                "status": "unknown",
                "processes": [],
                "reason": "Hay un runtime compatible, pero no se identifica el modelo con certeza.",
            }
        else:
            status[model] = {"status": "inactive", "processes": []}
    return status


DEFAULT_RUNTIME_PORTS = {
    "llama_server": 8080,
    "proxy": 8082,
    "voz": 7860,
    "voz_preview": 7861,
}

_LEASE_SIDES = {
    "qwen": ("qwen-llama", "llama-server", "qwen"),
    "tts": ("voz-tts", "chatterbox", "tts"),
    "whisper": ("video-vision-whisper", "whisper"),
}


def _lease_owner_side(owner: str) -> str | None:
    text = (owner or "").strip().lower()
    for side, markers in _LEASE_SIDES.items():
        if any(marker in text for marker in markers):
            return side
    return None


def model_switch_check(
    target: str,
    *,
    processes: dict[str, Any] | None = None,
    resources: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Comprueba si es seguro arrancar un modelo local concreto.

    Politica: Qwen y Chatterbox no pueden ejecutarse a la vez. Se bloquea el
    arranque cuando el modelo contrario figura como ``active`` o cuando la
    reserva GPU pertenece a otro consumidor. Un estado ``unknown`` solo genera
    un aviso para no impedir el trabajo por procesos Python ajenos.
    """
    if target not in {"qwen", "tts", "whisper"}:
        raise ValueError("target debe ser qwen, tts o whisper.")
    opposite = {"qwen": "tts", "tts": "qwen", "whisper": None}[target]
    runtime = processes if processes is not None else process_status()
    lease = resources if resources is not None else resource_status()
    blockers: list[str] = []
    warnings: list[str] = []

    if opposite:
        state = runtime.get(opposite, {})
        status = state.get("status")
        if status == "active":
            names = ", ".join(
                dict.fromkeys(
                    item.get("name", "") for item in state.get("processes", [])
                    if item.get("name")
                )
            )
            detail = f" ({names})" if names else ""
            blockers.append(f"{opposite} esta activo{detail}; cierralo antes de arrancar {target}.")
        elif status == "unknown":
            warnings.append(
                f"No se pudo confirmar el estado de {opposite}: "
                + str(state.get("reason") or "proceso no identificado.")
            )

    if isinstance(lease, dict) and lease.get("status") == "busy":
        owner = str(lease.get("owner") or "")
        side = _lease_owner_side(owner)
        if side != target:
            label = owner or "otro proceso"
            blockers.append(f"La GPU esta reservada por {label}; no se arranca {target}.")
    elif isinstance(lease, dict) and lease.get("status") == "unknown":
        warnings.append("El estado de la reserva GPU es desconocido.")

    return {
        "target": target,
        "allowed": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "processes": runtime,
        "resources": lease,
    }


def _port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def runtime_status(*, ports: dict[str, int] | None = None) -> dict[str, Any]:
    """Estado de puertos, procesos, VRAM y seguridad de cambio de modelo."""
    selected = dict(DEFAULT_RUNTIME_PORTS)
    if ports:
        selected.update(ports)
    listening = {
        name: {"port": int(port), "listening": _port_open(int(port))}
        for name, port in selected.items()
    }
    processes = process_status()
    lease = resource_status()
    gpu = nvidia_status()
    qwen_active = processes.get("qwen", {}).get("status") == "active"
    tts_active = processes.get("tts", {}).get("status") == "active"
    if qwen_active and tts_active:
        conflict = "conflict"
        recommendation = (
            "Conflicto: Qwen y Chatterbox aparecen activos a la vez. "
            "Cierra uno de los dos de inmediato para evitar carga y temperatura extremas."
        )
    elif qwen_active:
        conflict = "none"
        recommendation = (
            "Qwen activo: no arranques voz-tts/Chatterbox. "
            "Cierra Qwen antes de generar audio."
        )
    elif tts_active:
        conflict = "none"
        recommendation = (
            "Chatterbox activo: no arranques Qwen. "
            "Cierra la aplicacion de voz antes de cargar el modelo."
        )
    else:
        conflict = "none"
        recommendation = "Sin modelos de lenguaje/voz activos detectados."
    return {
        "ports": listening,
        "processes": processes,
        "resources": {"gpu": lease},
        "gpu": gpu,
        "safety": {
            "conflict": conflict,
            "qwen_active": qwen_active,
            "tts_active": tts_active,
            "can_start_qwen": model_switch_check(
                "qwen", processes=processes, resources=lease
            )["allowed"],
            "can_start_tts": model_switch_check(
                "tts", processes=processes, resources=lease
            )["allowed"],
        },
        "recommendation": recommendation,
    }


def _tool_status(resolver) -> dict[str, Any]:
    try:
        return {"available": True, "path": resolver()}
    except (OSError, RuntimeError) as exc:
        return {"available": False, "reason": str(exc)}


def diagnose() -> dict[str, Any]:
    anchor = Path.cwd().anchor or str(Path.home())
    try:
        free_gib = round(shutil.disk_usage(anchor).free / 1024**3, 2)
        disk = {"available": True, "free_gib": free_gib}
    except OSError as exc:
        free_gib = None
        disk = {"available": False, "reason": str(exc)}
    try:
        tesseract = find_tesseract()
        ocr = {"available": bool(tesseract), "path": tesseract}
    except RuntimeError as exc:
        ocr = {"available": False, "reason": str(exc)}
    return {
        "gpu": nvidia_status(),
        "ffmpeg": _tool_status(resolve_ffmpeg),
        "ffprobe": _tool_status(resolve_ffprobe),
        "powershell": _which("powershell") or _which("pwsh"),
        "tesseract": ocr,
        "disk": disk,
        "disk_free_gib": free_gib,
        "python": _which("python") or _which("py"),
        "processes": process_status(),
        "resources": {"gpu": resource_status()},
    }
