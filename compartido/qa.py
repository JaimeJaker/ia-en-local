# -*- coding: utf-8 -*-
"""Comprobaciones objetivas de renders MP4 con FFprobe."""
from __future__ import annotations

import json
import math
import re
import subprocess
import wave
from pathlib import Path
from typing import Any

from .media import resolve_ffmpeg, resolve_ffprobe
from .workflow import inspect_artifacts, validate_timeline

DEFAULT_BLACK_MIN = 0.5
DEFAULT_FREEZE_MIN = 3.0
DEFAULT_SILENCE_MIN = 2.0
DEFAULT_SILENCE_DB = -50.0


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


def _validate_threshold(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} debe ser un número finito y positivo.")
    return float(value)


def scan_video_quality(
    path: str | Path,
    *,
    has_audio: bool = True,
    duration: float | None = None,
    black_min: float = DEFAULT_BLACK_MIN,
    freeze_min: float = DEFAULT_FREEZE_MIN,
    silence_min: float = DEFAULT_SILENCE_MIN,
    silence_db: float = DEFAULT_SILENCE_DB,
    timeout: float | None = None,
) -> dict[str, Any]:
    """Ejecuta blackdetect/freezedetect/silencedetect/ebur128 con FFmpeg."""
    black_min = _validate_threshold("black_min", black_min)
    freeze_min = _validate_threshold("freeze_min", freeze_min)
    silence_min = _validate_threshold("silence_min", silence_min)
    if (isinstance(silence_db, bool) or not isinstance(silence_db, (int, float))
            or not math.isfinite(silence_db)):
        raise ValueError("silence_db debe ser un número finito.")
    route = Path(path)
    if not route.is_file():
        raise ValueError(f"No existe el vídeo: {route}")
    if timeout is None:
        timeout = max(120.0, min(3600.0, (duration or 0.0) * 2 + 60))
    filters = [
        "-vf",
        f"blackdetect=d={black_min:.3f}:pix_th=0.10,freezedetect=n=0.003:d={freeze_min:.3f}",
    ]
    if has_audio:
        filters += [
            "-af",
            f"silencedetect=noise={silence_db:g}dB:d={silence_min:.3f},ebur128=peak=true",
        ]
    command = [
        resolve_ffmpeg(),
        "-hide_banner",
        "-nostats",
        "-i",
        str(route),
        *filters,
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("FFmpeg excedió el tiempo máximo durante el QA profundo.") from exc
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-1200:] or "ffmpeg terminó con error en el QA profundo")
    stderr = result.stderr or ""
    black: list[dict[str, float]] = []
    for match in re.finditer(
        r"black_start:\s*([0-9.]+)\s+black_end:\s*([0-9.]+)\s+black_duration:\s*([0-9.]+)",
        stderr,
    ):
        start, end, length = (float(value) for value in match.groups())
        black.append({"start": start, "end": end, "duration": length})

    freeze: list[dict[str, float]] = []
    freeze_start: float | None = None
    for line in stderr.splitlines():
        start_match = re.search(r"freeze_start:\s*([0-9.]+)", line)
        if start_match:
            freeze_start = float(start_match.group(1))
            continue
        if freeze_start is None:
            continue
        duration_match = re.search(r"freeze_duration:\s*([0-9.]+)", line)
        if duration_match:
            length = float(duration_match.group(1))
            freeze.append({
                "start": freeze_start,
                "end": round(freeze_start + length, 3),
                "duration": length,
            })
            freeze_start = None
            continue
        end_match = re.search(r"freeze_end:\s*([0-9.]+)", line)
        if end_match:
            end = float(end_match.group(1))
            freeze.append({
                "start": freeze_start,
                "end": end,
                "duration": round(end - freeze_start, 3),
            })
            freeze_start = None
    if freeze_start is not None and duration is not None and duration > freeze_start:
        freeze.append({
            "start": freeze_start,
            "end": duration,
            "duration": round(duration - freeze_start, 3),
        })

    silence: list[dict[str, float]] = []
    silence_start: float | None = None
    for line in stderr.splitlines():
        start_match = re.search(r"silence_start:\s*([0-9.]+)", line)
        if start_match:
            silence_start = float(start_match.group(1))
            continue
        end_match = re.search(r"silence_end:\s*([0-9.]+)", line)
        if end_match and silence_start is not None:
            end = float(end_match.group(1))
            length_match = re.search(r"silence_duration:\s*([0-9.]+)", line)
            length = float(length_match.group(1)) if length_match else max(0.0, end - silence_start)
            silence.append({"start": silence_start, "end": end, "duration": length})
            silence_start = None
    if silence_start is not None and duration is not None and duration > silence_start:
        silence.append({
            "start": silence_start,
            "end": duration,
            "duration": round(duration - silence_start, 3),
        })

    loudness = None
    loudness_values = re.findall(r"\bI:\s+(-?[0-9.]+)\s+LUFS", stderr)
    if loudness_values:
        loudness = float(loudness_values[-1])
    true_peak = None
    peak_values = re.findall(r"\bPeak:\s+(-?[0-9.]+)\s+dBFS", stderr)
    if peak_values:
        true_peak = float(peak_values[-1])
    loudness_range = None
    lra_values = re.findall(r"\bLRA:\s+([0-9.]+)\s+LU\b", stderr)
    if lra_values:
        loudness_range = float(lra_values[-1])
    return {
        "black": black,
        "freeze": freeze,
        "silence": silence,
        "loudness_lufs": loudness,
        "true_peak_db": true_peak,
        "loudness_range_lu": loudness_range,
    }


def assess_video_quality(
    metadata: dict[str, Any],
    quality: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Convierte las métricas del QA profundo en hallazgos y avisos."""
    findings: list[str] = []
    warnings: list[str] = []
    for item in quality.get("black", []):
        findings.append(
            f"Pantalla negra de {item['duration']:.2f}s entre {item['start']:.2f}s y {item['end']:.2f}s."
        )
    for item in quality.get("freeze", []):
        findings.append(
            f"Imagen congelada durante {item['duration']:.2f}s entre "
            f"{item['start']:.2f}s y {item['end']:.2f}s."
        )
    duration = float(metadata.get("duration") or 0.0)
    silences = quality.get("silence", [])
    total_silence = sum(float(item.get("duration", 0.0)) for item in silences)
    mostly_silent = (
        bool(metadata.get("has_audio"))
        and duration > 1.0
        and total_silence >= duration * 0.9
    )
    if mostly_silent:
        findings.append(
            f"La pista de audio es casi toda silencio ({total_silence:.2f}s de {duration:.2f}s)."
        )
    else:
        for item in silences:
            warnings.append(
                f"Silencio de {item['duration']:.2f}s entre {item['start']:.2f}s y {item['end']:.2f}s."
            )
    loudness = quality.get("loudness_lufs")
    if loudness is not None and not mostly_silent:
        if loudness <= -55.0:
            findings.append(f"Volumen integrado casi inaudible ({loudness:.1f} LUFS).")
        elif loudness < -35.0:
            warnings.append(f"Volumen integrado bajo ({loudness:.1f} LUFS).")
        elif loudness > -8.0:
            warnings.append(f"Volumen integrado alto ({loudness:.1f} LUFS).")
    peak = quality.get("true_peak_db")
    if peak is not None and peak > 0.0:
        warnings.append(f"Posible saturación: pico {peak:.1f} dBFS.")
    return findings, warnings


def check_video(
    path: str | Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: float = 30.0,
    require_audio: bool = True,
    expected_duration: float | None = None,
    duration_tolerance: float | None = None,
    deep: bool = False,
    black_min: float = DEFAULT_BLACK_MIN,
    freeze_min: float = DEFAULT_FREEZE_MIN,
    silence_min: float = DEFAULT_SILENCE_MIN,
) -> tuple[dict[str, Any], list[str]]:
    if isinstance(width, bool) or not isinstance(width, int) or width <= 0:
        raise ValueError("width debe ser un entero positivo.")
    if isinstance(height, bool) or not isinstance(height, int) or height <= 0:
        raise ValueError("height debe ser un entero positivo.")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) or fps <= 0:
        raise ValueError("fps debe ser finito y positivo.")
    black_min = _validate_threshold("black_min", black_min)
    freeze_min = _validate_threshold("freeze_min", freeze_min)
    silence_min = _validate_threshold("silence_min", silence_min)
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
    if deep:
        quality = scan_video_quality(
            path,
            has_audio=bool(metadata.get("has_audio")),
            duration=float(metadata.get("duration") or 0.0),
            black_min=black_min,
            freeze_min=freeze_min,
            silence_min=silence_min,
        )
        quality_findings, quality_warnings = assess_video_quality(metadata, quality)
        quality["findings"] = quality_findings
        quality["warnings"] = quality_warnings
        metadata["quality"] = quality
        findings.extend(quality_findings)
    return metadata, findings


def check_project(
    manifest_path: str | Path,
    manifest: dict[str, Any],
    *,
    width: int = 1920,
    height: int = 1080,
    fps: float = 30.0,
    require_audio: bool = True,
    deep: bool = False,
    black_min: float = DEFAULT_BLACK_MIN,
    freeze_min: float = DEFAULT_FREEZE_MIN,
    silence_min: float = DEFAULT_SILENCE_MIN,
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
                    deep=deep,
                    black_min=black_min,
                    freeze_min=freeze_min,
                    silence_min=silence_min,
                )
                checks.append({"artifact": name, "kind": kind, "metadata": metadata})
                findings.extend(f"{name}: {item}" for item in video_findings)
                quality = metadata.get("quality")
                if isinstance(quality, dict):
                    warnings.extend(
                        f"{name}: {item}" for item in quality.get("warnings", [])
                    )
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
