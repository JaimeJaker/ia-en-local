"""Exportación, normalización y retención de archivos de audio."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pyloudnorm as pyln
import soundfile as sf


def normalize_lufs(audio: np.ndarray, sample_rate: int, target_lufs: float = -16.0) -> np.ndarray:
    values = np.asarray(audio, dtype=np.float32).squeeze()
    if values.ndim == 2:
        values = np.mean(values, axis=0)
    if values.size == 0:
        return values
    try:
        meter = pyln.Meter(sample_rate)
        loudness = meter.integrated_loudness(values)
        return pyln.normalize.loudness(values, loudness, target_lufs).astype(np.float32)
    except (ValueError, RuntimeError, ZeroDivisionError):
        peak = float(np.max(np.abs(values)))
        if peak > 0:
            return (values * (0.89 / peak)).astype(np.float32)
        return values


def find_ffmpeg() -> str | None:
    executable = shutil.which("ffmpeg")
    if executable:
        return executable
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates = list((Path(local_app_data) / "Microsoft" / "WinGet" / "Packages").rglob("ffmpeg.exe"))
        if candidates:
            return str(candidates[0])
    return None


def export_audio(
    audio: np.ndarray,
    sample_rate: int,
    output_path: Path,
    output_format: str,
) -> Path:
    values = np.asarray(audio, dtype=np.float32).squeeze()
    if values.ndim == 2:
        values = np.mean(values, axis=0)
    if output_format == "wav":
        sf.write(output_path, values, sample_rate, subtype="PCM_16")
        return output_path

    wav_path = output_path.with_suffix(".wav")
    sf.write(wav_path, values, sample_rate, subtype="PCM_16")
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        wav_path.unlink(missing_ok=True)
        raise RuntimeError("No encontré FFmpeg para exportar MP3.")
    try:
        subprocess.run(
            [ffmpeg, "-nostdin", "-y", "-i", str(wav_path),
             "-codec:a", "libmp3lame", "-b:a", "192k", str(output_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=180,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        wav_path.unlink(missing_ok=True)
        raise RuntimeError(f"No pude exportar MP3: {exc}") from exc
    wav_path.unlink(missing_ok=True)
    return output_path


def enforce_output_retention(output_dir: Path, limit: int = 100) -> list[Path]:
    files = [
        path for path in output_dir.iterdir()
        if path.is_file() and path.suffix.lower() in {".wav", ".mp3"}
    ]
    removed: list[Path] = []
    if len(files) <= limit:
        return removed
    for path in sorted(files, key=lambda item: item.stat().st_mtime)[:len(files) - limit]:
        try:
            path.unlink()
            removed.append(path)
        except OSError:
            pass
    return removed
