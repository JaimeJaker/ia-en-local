# -*- coding: utf-8 -*-
"""Comprobaciones objetivas de renders MP4 con FFprobe."""
from __future__ import annotations

import json
import math
import subprocess
import wave
from pathlib import Path
from typing import Any

from .media import resolve_ffprobe
from .workflow import inspect_artifacts, validate_timeline


def probe_video(path: str | Path) -> dict[str, Any]:
    route = Path(path)
    if not route.is_file():
        raise ValueError(f"No existe el vídeo: {route}")
    ffprobe = resolve_ffprobe()
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(route)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("FFprobe excedió el tiempo máximo de 60 segundos.") from exc
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-1200:] or "ffprobe terminó con error")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("ffprobe no devolvió JSON válido") from exc
    if not isinstance(data, dict):
        raise RuntimeError("ffprobe devolvió una estructura JSON inesperada.")
    streams = data.get("streams", [])
    if not isinstance(streams, list):
        raise RuntimeError("ffprobe devolvió una lista de pistas inválida.")
    if any(not isinstance(item, dict) for item in streams):
        raise RuntimeError("ffprobe devolvió una pista con formato inválido.")
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if not video:
        raise ValueError("El archivo no contiene pista de vídeo.")
    rate = video.get("avg_frame_rate") or "0/1"
    try:
        numerator, denominator = str(rate).split("/", 1)
        fps = float(numerator) / float(denominator) if float(denominator) else 0.0
    except (TypeError, ValueError, ZeroDivisionError):
        fps = 0.0
    if not math.isfinite(fps) or fps <= 0:
        fps = 0.0
    fmt = data.get("format", {})
    if not isinstance(fmt, dict):
        fmt = {}
    duration = 0.0
    for candidate in (fmt.get("duration"), video.get("duration")):
        try:
            parsed_duration = float(candidate)
        except (TypeError, ValueError):
            continue
        if math.isfinite(parsed_duration) and parsed_duration > 0:
            duration = parsed_duration
            break
    if not math.isfinite(duration) or duration <= 0:
        duration = 0.0
    try:
        width = int(video.get("width") or 0)
        height = int(video.get("height") or 0)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("ffprobe devolvió dimensiones de vídeo inválidas.") from exc
    return {
        "path": str(route),
        "duration": duration,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "has_audio": audio is not None,
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name") if audio else None,
        "file_size": route.stat().st_size,
    }


def check_video(
    path: str | Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: float = 30.0,
    require_audio: bool = True,
    expected_duration: float | None = None,
    duration_tolerance: float | None = None,
) -> tuple[dict[str, Any], list[str]]:
    if isinstance(width, bool) or not isinstance(width, int) or width <= 0:
        raise ValueError("width debe ser un entero positivo.")
    if isinstance(height, bool) or not isinstance(height, int) or height <= 0:
        raise ValueError("height debe ser un entero positivo.")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) or fps <= 0:
        raise ValueError("fps debe ser finito y positivo.")
    metadata = probe_video(path)
    findings: list[str] = []
    if metadata["width"] != width or metadata["height"] != height:
        findings.append(
            f"Resolución {metadata['width']}x{metadata['height']} (esperada {width}x{height})."
        )
    if (not math.isfinite(metadata["fps"]) or metadata["fps"] <= 0
            or abs(metadata["fps"] - fps) > 0.2):
        findings.append(f"FPS {metadata['fps']:.3f} (esperado {fps:.3f}).")
    if not math.isfinite(metadata["duration"]) or metadata["duration"] <= 0:
        findings.append("No se pudo comprobar una duración válida.")
    if expected_duration is not None:
        if (isinstance(expected_duration, bool)
                or not isinstance(expected_duration, (int, float))
                or not math.isfinite(expected_duration) or expected_duration <= 0):
            raise ValueError("La duración esperada debe ser finita y positiva.")
        tolerance = duration_tolerance if duration_tolerance is not None else 1 / fps
        if (isinstance(tolerance, bool) or not isinstance(tolerance, (int, float))
                or not math.isfinite(tolerance) or tolerance < 0):
            raise ValueError("La tolerancia de duración debe ser finita y no negativa.")
        if (math.isfinite(metadata["duration"])
                and abs(metadata["duration"] - expected_duration) > tolerance):
            findings.append(
                f"Duración {metadata['duration']:.3f}s (esperada {expected_duration:.3f}s ± {tolerance:.3f}s)."
            )
    if require_audio and not metadata["has_audio"]:
        findings.append("No existe pista de audio.")
    return metadata, findings


def check_project(
    manifest_path: str | Path,
    manifest: dict[str, Any],
    *,
    width: int = 1920,
    height: int = 1080,
    fps: float = 30.0,
    require_audio: bool = True,
) -> dict[str, Any]:
    artifacts = inspect_artifacts(manifest_path, manifest)
    findings: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []

    if manifest.get("status") == "failed":
        findings.append("El manifiesto indica que el proyecto terminó con fallo.")
    for name, artifact_status in artifacts.items():
        state = artifact_status["status"]
        if state in {"missing", "changed"}:
            findings.append(f"Artefacto '{name}' está {state}: {artifact_status['path']}")
        elif state == "unverified":
            warnings.append(f"Artefacto '{name}' no tiene fingerprint verificable.")

        if state == "missing" or state == "changed":
            continue
        route = Path(artifact_status["path"])
        kind = artifact_status["kind"].lower()
        try:
            if kind == "video":
                metadata, video_findings = check_video(
                    route,
                    width=width,
                    height=height,
                    fps=fps,
                    require_audio=require_audio,
                )
                checks.append({"artifact": name, "kind": kind, "metadata": metadata})
                findings.extend(f"{name}: {item}" for item in video_findings)
            elif kind == "timeline":
                timeline = json.loads(route.read_text(encoding="utf-8-sig"))
                timeline_findings = validate_timeline(timeline)
                checks.append({"artifact": name, "kind": kind, "valid": not timeline_findings})
                findings.extend(f"{name}: {item}" for item in timeline_findings)
            elif kind == "audio" and route.suffix.lower() == ".wav":
                with wave.open(str(route), "rb") as audio_file:
                    audio_info = {
                        "frames": audio_file.getnframes(),
                        "sample_rate": audio_file.getframerate(),
                        "channels": audio_file.getnchannels(),
                    }
                valid_audio = all(value > 0 for value in audio_info.values())
                checks.append({"artifact": name, "kind": kind, **audio_info, "valid": valid_audio})
                if not valid_audio:
                    findings.append(f"{name}: el WAV debe tener frames, frecuencia y canales positivos.")
            elif kind == "subtitle":
                content = route.read_text(encoding="utf-8-sig", errors="replace")
                valid_subtitle = bool(content.strip())
                checks.append({"artifact": name, "kind": kind, "valid": valid_subtitle})
                if not valid_subtitle:
                    findings.append(f"{name}: el archivo de subtítulos está vacío.")
        except (OSError, ValueError, RuntimeError, json.JSONDecodeError, wave.Error) as exc:
            checks.append({"artifact": name, "kind": kind, "valid": False, "error": str(exc)})
            findings.append(f"{name}: no se pudo validar ({exc}).")

    if not checks:
        warnings.append("El manifiesto no contiene artefactos con validación especializada.")
    return {
        "manifest": str(manifest_path),
        "project_status": manifest.get("status"),
        "passed": not findings,
        "findings": findings,
        "warnings": warnings,
        "artifacts": artifacts,
        "checks": checks,
    }
