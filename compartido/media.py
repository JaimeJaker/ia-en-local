"""Utilidades compartidas de FFmpeg y verificación audiovisual."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def load_paths() -> dict[str, Any]:
    for name in ("paths.local.json", "paths.example.json"):
        path = ROOT / name
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except (OSError, json.JSONDecodeError):
                pass
    return {}


def resolve_ffmpeg() -> str:
    cfg = load_paths()
    configured = os.environ.get("VIDEO_FFMPEG") or cfg.get("ffmpeg_exe")
    if configured and Path(str(configured)).is_file():
        return str(configured)
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError("No se encontró FFmpeg local.") from exc


def resolve_ffprobe() -> str:
    cfg = load_paths()
    configured = os.environ.get("VIDEO_FFPROBE") or cfg.get("ffprobe_exe")
    if configured and Path(str(configured)).is_file():
        return str(configured)
    found = shutil.which("ffprobe")
    if found:
        return found
    raise RuntimeError("No se encontró FFprobe local.")


def analizar_mp4(ruta: str) -> dict[str, Any]:
    result = subprocess.run(
        [resolve_ffmpeg(), "-hide_banner", "-i", ruta],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
    )
    texto = result.stderr + result.stdout
    data: dict[str, Any] = {}
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", texto)
    if match:
        hours, minutes, seconds = match.groups()
        data["duracion"] = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    for line in texto.splitlines():
        if "Video:" in line:
            resolution = re.search(r"(\d{2,5})x(\d{2,5})", line)
            if resolution:
                data["ancho"] = int(resolution.group(1))
                data["alto"] = int(resolution.group(2))
            fps = re.search(r"([\d.]+)\s*fps", line)
            if fps:
                data["fps"] = float(fps.group(1))
            codec = re.search(r"Video:\s*([a-zA-Z0-9_]+)", line)
            if codec:
                data["codec_video"] = codec.group(1)
        if "Audio:" in line:
            codec = re.search(r"Audio:\s*([a-zA-Z0-9_]+)", line)
            data["codec_audio"] = codec.group(1) if codec else "si"
    return data


def verificar_mp4(ruta: str, ancho: int = 1920, alto: int = 1080,
                  fps: float = 30.0, sin_audio: bool = False) -> int:
    if not os.path.isfile(ruta):
        print(f"FALLO: no existe {ruta}")
        return 1
    data = analizar_mp4(ruta)
    fallos = []
    if data.get("ancho") != ancho or data.get("alto") != alto:
        fallos.append(f"resolucion {data.get('ancho')}x{data.get('alto')} (esperado {ancho}x{alto})")
    else:
        print(f"OK   resolucion: {data['ancho']}x{data['alto']}")
    if abs(data.get("fps", 0) - fps) > 0.2:
        fallos.append(f"fps {data.get('fps')} (esperado {fps})")
    else:
        print(f"OK   fps: {data['fps']:g}")
    if "duracion" not in data:
        fallos.append("no se pudo leer la duracion")
    else:
        print(f"OK   duracion: {data['duracion']:.2f} s")
    if sin_audio:
        print("OK   audio: omitido a proposito")
    elif "codec_audio" not in data:
        fallos.append("no hay pista de audio")
    else:
        print(f"OK   audio: {data['codec_audio']}")
    if fallos:
        print("\nFALLOS:")
        for error in fallos:
            print("  - " + error)
        return 1
    print("\nRESULTADO: el video cumple lo esperado.")
    return 0
