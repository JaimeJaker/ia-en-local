"""Utilidades compartidas de resolución y verificación audiovisual."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def load_paths() -> dict[str, Any]:
    """Carga configuración local; una configuración explícita inválida es un error."""
    for name in ("paths.local.json", "paths.example.json"):
        path = ROOT / name
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            if name == "paths.local.json":
                raise RuntimeError(f"No se pudo leer la configuración {path}: {exc}") from exc
            continue
        if not isinstance(data, dict):
            if name == "paths.local.json":
                raise RuntimeError(f"La configuración {path} debe ser un objeto JSON.")
            continue
        return data
    return {}


def _configured_executable(environment: str, key: str, config: dict[str, Any]) -> str | None:
    value = os.environ.get(environment)
    from_environment = value is not None and bool(value.strip())
    if not from_environment:
        value = config.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, (str, os.PathLike)):
        raise RuntimeError(f"{environment} / {key} debe contener una ruta.")

    route = Path(value).expanduser()
    if not from_environment and not route.is_absolute():
        route = ROOT / route
    if not route.is_file():
        origin = f"variable {environment}" if from_environment else f"configuración {key}"
        raise RuntimeError(f"La ruta configurada en {origin} no existe: {route}")
    return str(route.resolve())


def resolve_ffmpeg() -> str:
    config = load_paths()
    configured = _configured_executable("VIDEO_FFMPEG", "ffmpeg_exe", config)
    if configured:
        return configured
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise RuntimeError("No se encontró FFmpeg local ni está instalado imageio-ffmpeg.") from exc
    try:
        bundled = imageio_ffmpeg.get_ffmpeg_exe()
    except (OSError, RuntimeError) as exc:
        raise RuntimeError("No se pudo localizar el FFmpeg incluido en imageio-ffmpeg.") from exc
    if not Path(bundled).is_file():
        raise RuntimeError(f"El FFmpeg incluido no existe: {bundled}")
    return str(Path(bundled).resolve())


def resolve_ffprobe() -> str:
    config = load_paths()
    configured = _configured_executable("VIDEO_FFPROBE", "ffprobe_exe", config)
    if configured:
        return configured
    found = shutil.which("ffprobe")
    if found:
        return found
    ffmpeg_path = Path(resolve_ffmpeg())
    sibling = ffmpeg_path.with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
    if sibling.is_file():
        return str(sibling.resolve())
    raise RuntimeError(
        "No se encontró FFprobe. Instálalo en PATH, junto a FFmpeg o configura VIDEO_FFPROBE."
    )


def analizar_mp4(ruta: str) -> dict[str, Any]:
    """Devuelve metadatos estructurados de FFprobe con las claves históricas."""
    from .qa import probe_video

    metadata = probe_video(ruta)
    result = {
        "duracion": metadata["duration"],
        "ancho": metadata["width"],
        "alto": metadata["height"],
        "fps": metadata["fps"],
        "codec_video": metadata["video_codec"],
    }
    if metadata["audio_codec"]:
        result["codec_audio"] = metadata["audio_codec"]
    return result


def verificar_mp4(
    ruta: str,
    ancho: int = 1920,
    alto: int = 1080,
    fps: float = 30.0,
    sin_audio: bool = False,
) -> int:
    """Conserva el resultado CLI histórico usando la comprobación FFprobe común."""
    if not os.path.isfile(ruta):
        print(f"FALLO: no existe {ruta}")
        return 1
    from .qa import check_video

    metadata, fallos = check_video(
        ruta,
        width=ancho,
        height=alto,
        fps=fps,
        require_audio=not sin_audio,
    )
    if metadata["width"] == ancho and metadata["height"] == alto:
        print(f"OK   resolucion: {metadata['width']}x{metadata['height']}")
    if abs(metadata["fps"] - fps) <= 0.2:
        print(f"OK   fps: {metadata['fps']:g}")
    if metadata["duration"] > 0:
        print(f"OK   duracion: {metadata['duration']:.2f} s")
    if sin_audio:
        print("OK   audio: omitido a proposito")
    elif metadata["has_audio"]:
        print(f"OK   audio: {metadata['audio_codec'] or 'si'}")
    if fallos:
        print("\nFALLOS:")
        for error in fallos:
            print("  - " + error)
        return 1
    print("\nRESULTADO: el video cumple lo esperado.")
    return 0
