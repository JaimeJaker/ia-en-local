#!/usr/bin/env python3
"""Local audiovisual video MCP for OpenCode; audio transcription is optional and offline."""
from __future__ import annotations

import base64
import contextlib
import contextvars
import hashlib
import importlib.util
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from compartido.coordinator import ResourceLease
from compartido.ocr import find_tesseract, ocr_image

SERVER_NAME = "opencode-video-vision-local"
SERVER_VERSION = "0.4.0"
VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mpeg", ".mpg", ".wmv", ".flv",
    ".ts", ".mts", ".m2ts", ".3gp", ".3g2", ".ogv", ".vob", ".mxf", ".asf", ".f4v",
}
AUDIO_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".aif", ".aiff",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
# Códecs de subtítulo de texto que FFmpeg puede convertir a SRT sin OCR.
TEXT_SUBTITLE_CODECS = {
    "subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text", "microdvd",
    "subviewer", "subviewer1", "jacosub", "sami", "realtext", "stl", "vplayer",
    "eia_608",
}
DEFAULT_CONFIG = {
    "authorized_roots": [],
    "ffmpeg": "",
    "ffprobe": "",
    "llama_server_url": "http://127.0.0.1:8082",
    "llama_backend_url": "",
    "fps": 0.2,
    "resolution": 640,
    "max_frames": 8,
    "token_budget": 8000,
    "max_duration_seconds": 1800,
    "max_file_bytes": 2147483648,
    "scene_threshold": 0.32,
    "cache_days": 14,
    "audio_enabled": False,
    "audio_stream_index": 0,
    "whisper_model_path": "",
    "whisper_device": "cpu",
    "whisper_compute_type": "int8",
    "whisper_cpu_threads": 4,
    "audio_chunk_seconds": 300,
    "silence_threshold_db": -35,
    "silence_min_seconds": 0.6,
    "ocr_language": "spa",
    "auto_continue_analysis": True,
}
EXPORT_FORMATS = {"srt", "vtt", "both"}
HOME = Path.home()
CONFIG_PATH = Path(os.environ.get("VIDEO_VISION_CONFIG", HOME / ".config" / "opencode-video-vision" / "config.json"))
CACHE_DIR = Path(os.environ.get("VIDEO_VISION_CACHE", HOME / ".cache" / "opencode-video-vision"))
# Caché en memoria por proceso: evita repetir la extracción de subtítulos
# incrustados en llamadas sucesivas al mismo vídeo.
_EMBEDDED_SUBTITLE_CACHE: dict[tuple[str, int, int, int], list[dict[str, Any]]] = {}
_SEND_LOCK = threading.Lock()
_ACTIVE_LOCK = threading.Lock()
_TOOL_LOCK = threading.Lock()
_ACTIVE_TASKS: dict[Any, threading.Event] = {}
_CANCEL_VAR: contextvars.ContextVar[threading.Event | None] = contextvars.ContextVar("video_cancel", default=None)
_PROGRESS_VAR: contextvars.ContextVar[tuple[Any, Any] | None] = contextvars.ContextVar("video_progress", default=None)
_VIDEO_HASH_LOCK = threading.Lock()
_VIDEO_HASH_CACHE: dict[tuple[str, int, int], str] = {}


def _raise_if_cancelled() -> None:
    token = _CANCEL_VAR.get()
    if token is not None and token.is_set():
        raise RuntimeError("Operación cancelada por el cliente.")


def _progress(value: int, total: int, message: str) -> None:
    context = _PROGRESS_VAR.get()
    if context is None:
        return
    _, progress_token = context
    send({
        "jsonrpc": "2.0",
        "method": "notifications/progress",
        "params": {
            "progressToken": progress_token,
            "progress": value,
            "total": total,
            "message": message,
        },
    })


def _start_progress_heartbeat(value: int, total: int, message: str) -> tuple[threading.Event, threading.Thread] | None:
    context = _PROGRESS_VAR.get()
    if context is None:
        return None
    stopped = threading.Event()

    def report() -> None:
        marker = _PROGRESS_VAR.set(context)
        try:
            while not stopped.wait(5):
                _progress(value, total, message)
        finally:
            _PROGRESS_VAR.reset(marker)

    worker = threading.Thread(target=report, daemon=True)
    worker.start()
    return stopped, worker


@contextlib.contextmanager
def _progress_heartbeat(value: int, total: int, message: str):
    """Mantiene vivo el avance mientras una operación externa no reporta por sí sola."""
    heartbeat = _start_progress_heartbeat(value, total, message)
    try:
        yield heartbeat
    finally:
        _stop_progress_heartbeat(heartbeat)


def _stop_progress_heartbeat(heartbeat: tuple[threading.Event, threading.Thread] | None) -> None:
    if heartbeat is not None:
        stopped, worker = heartbeat
        stopped.set()
        worker.join()


def load_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.is_file():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update(saved)
        except (OSError, json.JSONDecodeError):
            pass
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = CONFIG_PATH.with_suffix(".json.tmp")
    temp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(CONFIG_PATH)


def tool_result(text: str, images: list[tuple[str, bytes]] | None = None, is_error: bool = False) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    for timestamp, data in images or []:
        content.append({"type": "text", "text": f"Fotograma en {timestamp} (tiempo del vídeo):"})
        content.append({"type": "image", "data": base64.b64encode(data).decode("ascii"), "mimeType": "image/jpeg"})
    return {"content": content, "isError": is_error}


def mcp_error(message: str) -> dict[str, Any]:
    return tool_result(f"Error: {message}", is_error=True)


def executable(name: str, cfg: dict[str, Any]) -> str | None:
    env_name = "VIDEO_FFMPEG" if name == "ffmpeg" else "VIDEO_FFPROBE" if name == "ffprobe" else ""
    configured = cfg.get(name, "") or (os.environ.get(env_name, "") if env_name else "")
    if configured:
        p = Path(str(configured)).expanduser()
        return str(p) if p.is_file() else None
    found = shutil.which(name)
    if found:
        return found
    if name == "ffmpeg":
        # imageio-ffmpeg is a useful local fallback for the encoder; ffprobe is still needed for metadata.
        try:
            import imageio_ffmpeg
            bundled = Path(imageio_ffmpeg.get_ffmpeg_exe())
            if bundled.is_file():
                return str(bundled)
        except Exception:
            pass
    return None


def _authorized_roots(cfg: dict[str, Any]) -> list[Path]:
    roots = list(cfg.get("authorized_roots", []))
    # The current workspace and the user's Videos folder are safe, useful defaults.
    roots.extend([str(Path.cwd()), str(HOME / "Videos")])
    normalized: list[Path] = []
    for root in roots:
        try:
            rp = Path(str(root)).expanduser().resolve(strict=False)
            if rp not in normalized:
                normalized.append(rp)
        except (OSError, RuntimeError):
            continue
    return normalized


def _check_authorized(path: Path, cfg: dict[str, Any]) -> None:
    normalized = _authorized_roots(cfg)
    if not any(path == root or root in path.parents for root in normalized):
        allowed = ", ".join(str(r) for r in normalized) or "(ninguna)"
        raise ValueError(
            "Ruta fuera de los directorios autorizados. "
            f"Añade la carpeta mediante video_configure. Autorizados: {allowed}"
        )
    stat = path.stat()
    if stat.st_size > int(cfg["max_file_bytes"]):
        raise ValueError(
            "El archivo supera el límite configurado de "
            f"{int(cfg['max_file_bytes']) // (1024 * 1024)} MiB."
        )


def _resolve_path(path_value: str, cfg: dict[str, Any], extensions: set[str], message: str) -> Path:
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValueError("Indica la ruta local del archivo.")
    raw = Path(path_value.strip().strip('"')).expanduser()
    if not raw.is_absolute():
        raw = Path.cwd() / raw
    try:
        path = raw.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"No se puede acceder a la ruta indicada: {raw}") from exc
    if not path.is_file() or path.suffix.lower() not in extensions:
        raise ValueError(message)
    _check_authorized(path, cfg)
    return path


def resolve_video(path_value: str, cfg: dict[str, Any], allow_audio: bool = False) -> Path:
    allowed_extensions = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS if allow_audio else VIDEO_EXTENSIONS
    if allow_audio:
        message = "La ruta debe apuntar a un archivo local de vídeo (MP4, MOV, MKV, WebM…) o audio (WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF)."
    else:
        message = "La ruta debe apuntar a un archivo de vídeo local soportado (MP4, MOV, M4V, MKV, WebM, AVI, MPEG, WMV, FLV, TS, M2TS, 3GP, OGV, VOB, MXF, ASF o F4V)."
    return _resolve_path(path_value, cfg, allowed_extensions, message)


def resolve_image(path_value: str, cfg: dict[str, Any]) -> Path:
    return _resolve_path(
        path_value,
        cfg,
        IMAGE_EXTENSIONS,
        "La ruta debe apuntar a una imagen local (PNG, JPG, JPEG, BMP, TIF, TIFF o WEBP).",
    )


def run_command(args: list[str], timeout: int = 120, output_limit: int = 8 * 1024 * 1024,
                check: bool = True, status: tuple[int, int, str] | None = None) -> subprocess.CompletedProcess[bytes]:
    """Run an argument vector directly and cap captured output while draining pipes."""
    _raise_if_cancelled()
    if output_limit < 1:
        raise ValueError("output_limit debe ser positivo.")
    try:
        process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   shell=False)
    except FileNotFoundError as exc:
        raise RuntimeError(f"No se encuentra el ejecutable requerido: {args[0]}") from exc

    outputs = [bytearray(), bytearray()]
    over_limit = threading.Event()

    def drain(pipe: Any, output: bytearray) -> None:
        while True:
            chunk = pipe.read(64 * 1024)
            if not chunk:
                return
            remaining = output_limit - len(output)
            if remaining > 0:
                output.extend(chunk[:remaining])
            if len(chunk) > remaining:
                over_limit.set()

    readers = [
        threading.Thread(target=drain, args=(process.stdout, outputs[0]), daemon=True),
        threading.Thread(target=drain, args=(process.stderr, outputs[1]), daemon=True),
    ]
    for reader in readers:
        reader.start()
    deadline = time.monotonic() + timeout
    next_status = time.monotonic() + 5
    timed_out = False
    cancelled = False

    def terminate() -> None:
        try:
            process.terminate()
        except OSError:
            pass

    while process.poll() is None:
        cancel_token = _CANCEL_VAR.get()
        if cancel_token is not None and cancel_token.is_set():
            cancelled = True
            terminate()
            break
        if over_limit.is_set():
            terminate()
            break
        if status is not None and time.monotonic() >= next_status:
            _progress(*status)
            next_status = time.monotonic() + 5
        remaining_time = deadline - time.monotonic()
        if remaining_time <= 0:
            timed_out = True
            terminate()
            break
        try:
            process.wait(timeout=min(0.05, remaining_time))
        except subprocess.TimeoutExpired:
            pass
    if process.poll() is None:
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except OSError:
                pass
    process.wait()
    for reader in readers:
        reader.join()
    process.stdout.close()
    process.stderr.close()
    result = subprocess.CompletedProcess(args, process.returncode, bytes(outputs[0]), bytes(outputs[1]))
    if cancelled:
        raise RuntimeError("Operación cancelada por el cliente.")
    if timed_out:
        raise RuntimeError(f"FFmpeg/FFprobe excedió el límite de {timeout} segundos.")
    if over_limit.is_set():
        raise RuntimeError("La salida de FFmpeg excedió el límite de seguridad.")
    _raise_if_cancelled()
    if check and result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[-1200:]
        raise RuntimeError(f"FFmpeg/FFprobe terminó con código {result.returncode}: {detail}")
    return result


def get_metadata(path: Path, cfg: dict[str, Any], allow_audio: bool = False) -> dict[str, Any]:
    ffprobe = executable("ffprobe", cfg)
    if not ffprobe:
        raise RuntimeError("No se encuentra ffprobe. Instala FFmpeg y configúralo en PATH o usa video_configure para indicar su ruta.")
    result = run_command([ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)], timeout=45)
    try:
        probe = json.loads(result.stdout.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("FFprobe no devolvió metadatos de vídeo válidos.") from exc
    streams = probe.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video and not (allow_audio and audio):
        raise ValueError("El archivo no contiene una pista de vídeo.")
    fmt = probe.get("format", {})
    try:
        duration = float(
            fmt.get("duration")
            or (video.get("duration") if video else None)
            or (audio.get("duration") if audio else None)
            or 0
        )
    except (TypeError, ValueError):
        duration = 0.0
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("FFprobe no pudo determinar una duración válida del archivo.")
    if duration > int(cfg["max_duration_seconds"]):
        raise ValueError(f"El archivo dura {duration:.1f} s y supera el límite configurado de {cfg['max_duration_seconds']} s.")
    fps = _parse_rate((video or {}).get("avg_frame_rate") or (video or {}).get("r_frame_rate") or "0/1")
    width = int((video or {}).get("width") or 0)
    height = int((video or {}).get("height") or 0)
    return {
        "path": str(path), "media_type": "video" if video else "audio",
        "duration_seconds": round(duration, 3), "duration": format_time(duration),
        "width": width, "height": height,
        "resolution": f"{width}x{height}",
        "fps": round(fps, 3), "video_codec": (video or {}).get("codec_name", "none"),
        "pixel_format": (video or {}).get("pix_fmt"), "container": fmt.get("format_name", "unknown"),
        "file_size_bytes": path.stat().st_size, "has_audio": audio is not None,
        "audio_codec": audio.get("codec_name") if audio else None,
        "audio_channels": audio.get("channels") if audio else None,
        "audio_sample_rate": audio.get("sample_rate") if audio else None,
    }


def _local_whisper_model(cfg: dict[str, Any]) -> Path:
    raw = str(cfg.get("whisper_model_path", "")).strip()
    if not raw:
        raise RuntimeError("Whisper local no está configurado. Indica con video_configure la ruta local de un modelo faster-whisper (por ejemplo, base o small descargado previamente). No se descargan modelos automáticamente.")
    model_path = Path(raw).expanduser().resolve(strict=False)
    if not model_path.is_dir():
        raise RuntimeError(f"No existe el directorio local del modelo Whisper: {model_path}")
    return model_path


def _audio_map(cfg: dict[str, Any]) -> str:
    """Stream specifier de la pista de audio elegida (por defecto la primera)."""
    try:
        index = int(cfg.get("audio_stream_index", 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("audio_stream_index debe ser un entero entre 0 y 32.") from exc
    if not 0 <= index <= 32:
        raise ValueError("audio_stream_index debe estar entre 0 y 32.")
    return f"0:a:{index}"


def _silence_intervals(path: Path, cfg: dict[str, Any], duration: float) -> list[dict[str, float]]:
    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg:
        raise RuntimeError("No se encuentra ffmpeg para analizar el audio.")
    threshold = float(cfg.get("silence_threshold_db", -35))
    minimum = float(cfg.get("silence_min_seconds", 0.6))
    if not -90 <= threshold <= 0 or not 0.1 <= minimum <= 30:
        raise ValueError("silence_threshold_db debe estar entre -90 y 0 y silence_min_seconds entre 0.1 y 30.")
    result = run_command([ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-map", _audio_map(cfg), "-vn", "-af",
                          f"silencedetect=noise={threshold:g}dB:d={minimum:g}", "-f", "null", "-"],
                         timeout=max(120, int(duration * 2)), output_limit=16 * 1024 * 1024)
    logs = result.stderr.decode("utf-8", errors="replace")
    intervals: list[dict[str, float]] = []
    silence_start: float | None = None
    for line in logs.splitlines():
        start_match = re.search(r"silence_start:\s*(-?\d+(?:\.\d+)?)", line)
        end_match = re.search(r"silence_end:\s*(-?\d+(?:\.\d+)?)", line)
        if start_match:
            silence_start = max(0.0, float(start_match.group(1)))
        if end_match and silence_start is not None:
            end = min(duration, max(silence_start, float(end_match.group(1))))
            if end > silence_start:
                intervals.append({"start": round(silence_start, 3), "end": round(end, 3)})
            silence_start = None
    if silence_start is not None and duration > silence_start:
        intervals.append({"start": round(silence_start, 3), "end": round(duration, 3)})
    return intervals


def transcribe_audio(path: Path, cfg: dict[str, Any], duration: float, video_hash: str | None = None) -> dict[str, Any]:
    if str(cfg.get("whisper_device", "cpu")).lower() == "cuda":
        with ResourceLease("video-vision-whisper"):
            return _transcribe_audio_impl(path, cfg, duration, video_hash)
    return _transcribe_audio_impl(path, cfg, duration, video_hash)


def _transcribe_audio_impl(path: Path, cfg: dict[str, Any], duration: float, video_hash: str | None = None) -> dict[str, Any]:
    """Transcribe local audio in bounded, overlapping chunks; never downloads a model."""
    model_path = _local_whisper_model(cfg)
    model_key = hashlib.sha256((str(model_path) + str(model_path.stat().st_mtime_ns)).encode()).hexdigest()[:16]
    audio_key = f"audio|{model_key}|{_audio_map(cfg)}|{cfg.get('whisper_device')}|{cfg.get('whisper_compute_type')}|{cfg.get('whisper_cpu_threads')}|{cfg.get('audio_chunk_seconds')}|{cfg.get('silence_threshold_db')}|{cfg.get('silence_min_seconds')}"
    if video_hash:
        cache = cache_path(video_hash, audio_key)
        if cache.is_file():
            try:
                saved = json.loads(cache.read_text(encoding="utf-8"))
                if saved.get("video_hash") == video_hash and saved.get("audio_key") == audio_key:
                    return saved
            except (OSError, json.JSONDecodeError):
                pass
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("No está instalado faster-whisper en el Python del servidor MCP. Instálalo localmente; no se contacta ningún servicio externo.") from exc

    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg:
        raise RuntimeError("No se encuentra ffmpeg para extraer el audio.")
    chunk_seconds = int(cfg.get("audio_chunk_seconds", 300))
    if not 30 <= chunk_seconds <= 900:
        raise ValueError("audio_chunk_seconds debe estar entre 30 y 900.")
    device = str(cfg.get("whisper_device", "cpu")).lower()
    compute_type = str(cfg.get("whisper_compute_type", "int8"))
    cpu_threads = int(cfg.get("whisper_cpu_threads", 4))
    if device not in {"cpu", "cuda"} or not 1 <= cpu_threads <= 32:
        raise ValueError("whisper_device debe ser cpu o cuda y whisper_cpu_threads debe estar entre 1 y 32.")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    segments: list[dict[str, Any]] = []
    model = None
    try:
        # One Whisper instance per call and one disk-backed chunk at a time. Qwen is only
        # invoked by OpenCode after this MCP call has completed.
        model = WhisperModel(str(model_path), device=device, compute_type=compute_type,
                             cpu_threads=cpu_threads, num_workers=1, local_files_only=True)
        with tempfile.TemporaryDirectory(prefix="audio-chunk-", dir=CACHE_DIR) as temporary:
            work = Path(temporary)
            total_chunks = max(1, math.ceil(duration / chunk_seconds))
            for chunk_number, core_start in enumerate(range(0, max(1, math.ceil(duration)), chunk_seconds), 1):
                _raise_if_cancelled()
                core_end = min(duration, core_start + chunk_seconds)
                if core_start >= duration:
                    break
                _progress(chunk_number - 1, total_chunks, f"Preparando bloque {chunk_number} de {total_chunks}")
                extract_start = max(0.0, core_start - (1.0 if core_start else 0.0))
                extract_end = min(duration, core_end + 1.0)
                wav_path = work / f"chunk-{core_start:09d}.wav"
                run_command([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{extract_start:.3f}",
                             "-i", str(path), "-t", f"{extract_end-extract_start:.3f}", "-map", _audio_map(cfg),
                             "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-y", str(wav_path)],
                            timeout=max(120, int((extract_end - extract_start) * 4)), output_limit=1024 * 1024,
                            status=(chunk_number - 1, total_chunks, f"Extrayendo audio del bloque {chunk_number} de {total_chunks}"))
                detected, info = model.transcribe(str(wav_path), language=None, task="transcribe", beam_size=5,
                                                  vad_filter=True, condition_on_previous_text=False,
                                                  word_timestamps=False)
                language = getattr(info, "language", None)
                heartbeat = _start_progress_heartbeat(
                    chunk_number - 1, total_chunks, f"Whisper procesa el bloque {chunk_number} de {total_chunks}"
                )
                try:
                    for segment in detected:
                        _raise_if_cancelled()
                        text = str(getattr(segment, "text", "")).strip()
                        start = extract_start + float(segment.start)
                        end = extract_start + float(segment.end)
                        midpoint = (start + end) / 2
                        # The 1-second overlap provides context at chunk edges; midpoint ownership
                        # prevents duplicate text in the unified timeline.
                        if text and core_start <= midpoint < core_end + (0.001 if core_end >= duration else 0):
                            item: dict[str, Any] = {"start": round(max(0.0, start), 3), "end": round(min(duration, end), 3),
                                                     "text": text, "speaker": None}
                            if language:
                                item["language"] = language
                            avg_logprob = getattr(segment, "avg_logprob", None)
                            if isinstance(avg_logprob, (float, int)):
                                item["avg_logprob"] = round(float(avg_logprob), 3)
                            segments.append(item)
                finally:
                    _stop_progress_heartbeat(heartbeat)
                _progress(chunk_number, total_chunks, f"Bloque {chunk_number} de {total_chunks} completado")
                del detected
        segments.sort(key=lambda item: (item["start"], item["end"]))
        # Capture detected language without retaining model/iterator objects.
        language = next((item.get("language") for item in segments if item.get("language")), None)
        result = {"video_hash": video_hash, "audio_key": audio_key, "language": language,
                  "segments": segments, "silences": _silence_intervals(path, cfg, duration),
                  "sound_classification": {"available": False, "message": "No se ha configurado un clasificador acústico local; no se infieren música ni efectos a partir de la transcripción."},
                  "diarization": {"available": False, "speakers": [], "message": "No hay diarización de hablantes configurada; el campo speaker de cada segmento es null y no se atribuyen voces."},
                  "audio_events": {"available": False, "events": [], "message": "No hay clasificador local de eventos sonoros no verbales (música, golpes, ambiente); solo se detectan silencios con FFmpeg."},
                  "transcription_backend": "faster-whisper local", "model": model_path.name,
                  "device": device, "compute_type": compute_type}
    finally:
        if model is not None:
            del model
        try:
            import gc
            gc.collect()
        except Exception:
            pass
    if video_hash:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result


def _synchronized_context(audio: dict[str, Any], frames: list[tuple[str, bytes]]) -> str:
    frame_points = [(parse_time(stamp), stamp) for stamp, _ in frames]
    silences = audio.get("silences", [])
    lines = ["\nContexto audiovisual sincronizado (audio local + fotogramas enviados al modelo):"]
    for segment in audio.get("segments", []):
        start, end = float(segment["start"]), float(segment["end"])
        text = str(segment["text"]).replace("\n", " ")
        points_in_segment = [(point, stamp) for point, stamp in frame_points if start <= point < end]
        silent_points = [stamp for point, stamp in points_in_segment
                         if any(float(silence["start"]) <= point < float(silence["end"]) for silence in silences)]
        matches = [stamp for point, stamp in points_in_segment if stamp not in silent_points]
        if matches:
            visual_ref = ", ".join(matches)
            if silent_points:
                visual_ref += "; fotograma(s) en silencio no asignado(s): " + ", ".join(silent_points)
        elif points_in_segment:
            visual_ref = "no asignado: el fotograma cae en silencio detectado por FFmpeg"
        else:
            visual_ref = "sin fotograma muestreado dentro de este segmento"
        lines.append(f"- [{format_time(start)}–{format_time(end)}] Narración ({segment.get('language', audio.get('language') or 'idioma no detectado')}): {text} | Fotograma(s) dentro de la parte no silenciosa: {visual_ref}")
    if not audio.get("segments"):
        lines.append("- No se detectó transcripción hablada.")
    lines.append("Silencios (FFmpeg silencedetect; no implican ausencia de música/sonidos): " +
                 (", ".join(f"{format_time(x['start'])}–{format_time(x['end'])}" for x in audio.get("silences", [])) or "ninguno detectado"))
    lines.append("Diarización de hablantes: no disponible (todos los segmentos tienen speaker=null). Eventos de audio no verbales: no disponibles; solo se detectan silencios con FFmpeg.")
    lines.append("No se asignan imágenes fuera de sus marcas de tiempo ni se infieren voces o sonidos que el analizador no haya medido.")
    return "\n".join(lines)


def _append_audio_context(message: str, path: Path, cfg: dict[str, Any], meta: dict[str, Any],
                          frames: list[tuple[str, bytes]], video_hash: str | None) -> str:
    if not meta["has_audio"]:
        return message + "\n\nEl vídeo no contiene pista de audio."
    try:
        audio = transcribe_audio(path, cfg, meta["duration_seconds"], video_hash)
    except RuntimeError as exc:
        _raise_if_cancelled()
        # El análisis visual ya está hecho: no se pierde por no tener Whisper.
        return message + f"\n\nNo se pudo transcribir el audio: {exc}"
    return message + "\n" + _synchronized_context(audio, frames)


def _parse_rate(rate: str) -> float:
    try:
        numerator, denominator = rate.split("/", 1)
        den = float(denominator)
        value = float(numerator) / den if den else 0.0
        return value if math.isfinite(value) and value > 0 else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def format_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def parse_time(value: str | float | int) -> float:
    if isinstance(value, (float, int)):
        seconds = float(value)
    elif isinstance(value, str):
        value = value.strip()
        if re.fullmatch(r"\d+(?:\.\d+)?", value):
            seconds = float(value)
        else:
            parts = value.split(":")
            if len(parts) not in (2, 3) or any(not re.fullmatch(r"\d+(?:\.\d+)?", p) for p in parts):
                raise ValueError("Marca de tiempo inválida; usa segundos, MM:SS o HH:MM:SS.")
            nums = [float(p) for p in parts]
            if (len(nums) == 2 and nums[1] >= 60) or (len(nums) == 3 and (nums[1] >= 60 or nums[2] >= 60)):
                raise ValueError("Los minutos y segundos de una marca de tiempo deben ser inferiores a 60.")
            seconds = nums[-1] + nums[-2] * 60 + (nums[-3] * 3600 if len(nums) == 3 else 0)
    else:
        raise ValueError("La marca de tiempo debe ser texto o número.")
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("La marca de tiempo debe ser finita y no negativa.")
    return seconds


def hash_file(path: Path) -> str:
    stat = path.stat()
    signature = (str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    with _VIDEO_HASH_LOCK:
        cached = _VIDEO_HASH_CACHE.get(signature)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            _raise_if_cancelled()
            digest.update(chunk)
    current = path.stat()
    if (current.st_size, current.st_mtime_ns) != signature[1:]:
        raise RuntimeError("El vídeo cambió mientras se calculaba su hash; vuelve a intentarlo.")
    result = digest.hexdigest()
    with _VIDEO_HASH_LOCK:
        if len(_VIDEO_HASH_CACHE) >= 128:
            _VIDEO_HASH_CACHE.pop(next(iter(_VIDEO_HASH_CACHE)))
        _VIDEO_HASH_CACHE[signature] = result
    return result


def cache_path(video_hash: str, key: str) -> Path:
    safe_key = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return CACHE_DIR / video_hash / f"{safe_key}.json"


def _load_cached_analysis(cache: Path) -> tuple[list[tuple[str, bytes]], list[float]] | None:
    """Return (frames, scenes) from a cache file, or None if it is unusable.

    Una caché truncada o de una versión anterior no debe romper el análisis:
    se ignora y se vuelve a calcular.
    """
    try:
        saved = json.loads(cache.read_text(encoding="utf-8"))
        timestamps = saved.get("timestamps")
        frame_paths = saved.get("frame_paths")
        if not isinstance(timestamps, list) or not isinstance(frame_paths, list):
            return None
        if not timestamps or len(timestamps) != len(frame_paths):
            return None
        paths = [Path(str(item)) for item in frame_paths]
        if not all(item.is_file() for item in paths):
            return None
        frames = [(str(stamp), item.read_bytes()) for stamp, item in zip(timestamps, paths)]
        scenes = [float(value) for value in saved.get("scenes", []) if isinstance(value, (int, float))]
        return frames, scenes
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _save_cached_frames(cache: Path, identity: str, frames: list[tuple[str, bytes]],
                        scenes: list[float], **extra: Any) -> None:
    frame_dir = CACHE_DIR / identity / "frames" / cache.stem
    frame_dir.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for idx, (ts, data) in enumerate(frames):
        # El nombre incluye los milisegundos completos para no colisionar entre minutos.
        target = frame_dir / f"{int(round(parse_time(ts) * 1000)):09d}_{idx:02d}.jpg"
        target.write_bytes(data)
        paths.append(str(target))
    cache.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "timestamps": [stamp for stamp, _ in frames],
        "frame_paths": paths,
        "scenes": scenes,
        "created": time.time(),
        "identity": identity,
    }
    payload.update(extra)
    cache.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _scene_times(path: Path, cfg: dict[str, Any], start: float, end: float,
                 progress_status: tuple[int, int, str] | None = None) -> list[float]:
    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg:
        raise RuntimeError("No se encuentra ffmpeg. Instala FFmpeg y configúralo en PATH o usa video_configure para indicar su ruta.")
    threshold = max(0.05, min(0.95, float(cfg["scene_threshold"])))
    vf = f"select='gt(scene,{threshold})',showinfo"
    cmd = [ffmpeg, "-hide_banner", "-nostats", "-ss", f"{start:.3f}", "-i", str(path), "-t", f"{end-start:.3f}",
           "-vf", vf, "-an", "-sn", "-dn", "-f", "null", "-"]
    # El escaneo es más lento que tiempo real en equipos modestos; el límite
    # crece con el intervalo (mínimo 3 min, máximo 1 h) en vez de ser fijo.
    timeout = min(3600, max(180, int(max(1.0, end - start) * 4)))
    # Scene detection scans the compressed stream and keeps only timestamps in memory.
    proc = run_command(cmd, timeout=timeout, output_limit=16 * 1024 * 1024,
                       check=False, status=progress_status)
    logs = proc.stderr.decode("utf-8", errors="replace")
    _raise_if_cancelled()
    times: list[float] = []
    for match in re.finditer(r"pts_time:\s*(-?\d+(?:\.\d+)?)", logs):
        t = start + float(match.group(1))
        if start <= t < end:
            times.append(t)
    # Some FFmpeg builds report a decoder warning/nonzero exit while still producing a valid scan.
    if proc.returncode != 0 and not times:
        detail = logs[-1000:]
        raise RuntimeError(f"FFmpeg no pudo analizar las escenas (código {proc.returncode}): {detail}")
    return _dedupe_times(times, 0.2)


def _dedupe_times(values: list[float], separation: float) -> list[float]:
    out: list[float] = []
    for value in sorted(values):
        if not out or value - out[-1] >= separation:
            out.append(value)
    return out


def choose_timestamps(duration: float, scenes: list[float], start: float, end: float, fps: float, maximum: int) -> list[float]:
    span = end - start
    if maximum <= 1:
        return [start + span / 2]
    # Respect the requested cadence on short clips; for long clips split the hard cap
    # between broad temporal coverage and scene cuts rather than exploding the context.
    requested_uniform = max(1, min(maximum, math.ceil(span * fps)))
    uniform_slots = min(requested_uniform, max(1, maximum // 2))
    scene_slots = min(maximum - uniform_slots, len(scenes))
    uniform = [start + span * (i + 0.5) / uniform_slots for i in range(uniform_slots)]
    selected_scenes = scenes
    if len(selected_scenes) > scene_slots:
        selected_scenes = [selected_scenes[round(i * (len(selected_scenes) - 1) / max(1, scene_slots - 1))] for i in range(scene_slots)] if scene_slots > 1 else [selected_scenes[len(selected_scenes)//2]]
    elif scene_slots == 0:
        selected_scenes = []
    merged = sorted(set(round(max(start, min(end - 0.001, t)), 3) for t in uniform + selected_scenes))
    # Collapse adjacent near-duplicates, preferring a scene timestamp already present in the union.
    merged = _dedupe_times(merged, max(0.25, 0.35 / max(fps, 0.05)))
    if len(merged) > maximum:
        indices = [round(i * (len(merged) - 1) / (maximum - 1)) for i in range(maximum)]
        merged = [merged[i] for i in indices]
    return merged


def _perceptual_signature(data: bytes) -> tuple[int, bytes] | None:
    try:
        import io

        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(data)) as img:
            gray = ImageOps.grayscale(img)
            small = list(gray.resize((9, 8)).tobytes())
            thumbnail = gray.resize((16, 16)).tobytes()
        bits = 0
        for y in range(8):
            for x in range(8):
                bits = (bits << 1) | int(small[y * 9 + x] > small[y * 9 + x + 1])
        return bits, thumbnail
    except Exception:
        return None


def _near_duplicate(left: tuple[int, bytes], right: tuple[int, bytes]) -> bool:
    if (left[0] ^ right[0]).bit_count() > 3:
        return False
    mean_delta = sum(abs(a - b) for a, b in zip(left[1], right[1])) / max(1, len(left[1]))
    return mean_delta < 3.0


def _split_jpeg_frames(data: bytes) -> list[bytes]:
    frames: list[bytes] = []
    position = 0
    while True:
        start = data.find(b"\xff\xd8", position)
        if start < 0:
            break
        end = data.find(b"\xff\xd9", start + 2)
        if end < 0:
            break
        frames.append(data[start:end + 2])
        position = end + 2
    return frames


def extract_frames(path: Path, timestamps: list[float], cfg: dict[str, Any], resolution: int,
                   source_fps: float | None = None,
                   progress_status: tuple[int, int, str] | None = None) -> list[tuple[str, bytes]]:
    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg:
        raise RuntimeError("No se encuentra ffmpeg.")
    width = max(128, min(2048, int(resolution)))
    frames: list[tuple[str, bytes]] = []
    signatures: list[tuple[int, bytes]] = []
    _raise_if_cancelled()
    if len(timestamps) > 1 and source_fps is not None and math.isfinite(source_fps) and source_fps > 0:
        selected: dict[int, float] = {}
        for stamp in timestamps:
            selected.setdefault(max(0, round(stamp * source_fps)), stamp)
        indices = sorted(selected)
        expression = "+".join(f"eq(n\\,{index})" for index in indices)
        result = run_command(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(path),
             "-vf", f"select='{expression}',scale='min({width},iw)':-2",
             "-fps_mode", "passthrough", "-frames:v", str(len(indices)), "-q:v", "5",
             "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"],
            timeout=120, output_limit=min(128 * 1024 * 1024, 16 * 1024 * 1024 * max(1, len(indices))),
            status=progress_status,
        )
        for index, data in zip(indices, _split_jpeg_frames(result.stdout)):
            _raise_if_cancelled()
            signature = _perceptual_signature(data)
            if signature is not None and any(_near_duplicate(signature, prior) for prior in signatures):
                continue
            if signature is not None:
                signatures.append(signature)
            frames.append((format_time(selected[index]), data))
        return frames
    for stamp in timestamps:
        _raise_if_cancelled()
        result = run_command([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{stamp:.3f}", "-i", str(path),
                             "-frames:v", "1", "-vf", f"scale='min({width},iw)':-2", "-q:v", "5", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"], timeout=120, output_limit=16 * 1024 * 1024,
                            status=progress_status)
        data = result.stdout
        if not data:
            continue
        signature = _perceptual_signature(data)
        if signature is not None and any(_near_duplicate(signature, prior) for prior in signatures):
            continue
        if signature is not None:
            signatures.append(signature)
        frames.append((format_time(stamp), data))
    return frames


def estimate_tokens_per_frame(resolution: int) -> int:
    # Conservative planning heuristic only; actual visual tokens depend on the model/provider image processor.
    return max(256, math.ceil(resolution * resolution / 512))


def budget_max_frames(token_budget: int, resolution: int, max_frames: int) -> int:
    return max(1, min(max_frames, token_budget // estimate_tokens_per_frame(resolution)))


def _summary(meta: dict[str, Any], frame_times: list[str], scenes: list[float], video_hash: str,
             token_budget: int, resolution: int) -> str:
    timeline = "\n".join(f"- {format_time(t)}: cambio de escena detectado" for t in scenes[:100]) or "- No se detectaron cortes con el umbral actual."
    sampled = ", ".join(frame_times) if frame_times else "ninguno"
    estimated = len(frame_times) * estimate_tokens_per_frame(resolution)
    return ("Análisis visual por extracción de fotogramas (no es entrada nativa de vídeo al modelo).\n"
            f"Hash SHA-256: {video_hash}\nDuración: {meta['duration']} ({meta['duration_seconds']} s)\n"
            f"Resolución/FPS: {meta['resolution']} / {meta['fps']}\nEscenas/cortes detectados: {len(scenes)}\n"
            f"Marcas de tiempo de las imágenes adjuntas: {sampled}\nLínea temporal detectada:\n{timeline}\n"
            f"Presupuesto de imágenes solicitado: {token_budget} tokens; estimación heurística de fotogramas: {estimated} tokens (no es uso medido del modelo).\n"
            "Describe únicamente lo que se observe en las imágenes; no infieras audio, acciones fuera de los fotogramas ni detalles no visibles.")


def _subtitle_timestamp(seconds: float, separator: str) -> str:
    ms = max(0, int(round(float(seconds) * 1000)))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def _subtitle_text(item: dict[str, Any]) -> str:
    return " ".join(str(item.get("text", "")).split())


def format_srt(segments: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for item in segments:
        text = _subtitle_text(item)
        if not text:
            continue
        start = float(item.get("start", 0.0))
        end = max(start, float(item.get("end", start)))
        blocks.append(
            f"{len(blocks) + 1}\n"
            f"{_subtitle_timestamp(start, ',')} --> {_subtitle_timestamp(end, ',')}\n"
            f"{text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def format_vtt(segments: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for item in segments:
        text = _subtitle_text(item)
        if not text:
            continue
        start = float(item.get("start", 0.0))
        end = max(start, float(item.get("end", start)))
        blocks.append(
            f"{_subtitle_timestamp(start, '.')} --> {_subtitle_timestamp(end, '.')}\n"
            f"{text}"
        )
    return "WEBVTT\n\n" + "\n\n".join(blocks) + ("\n" if blocks else "")


def _safe_export_stem(path: Path) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", path.stem).strip("._") or "subtitulos"
    return stem[:60]


def export_subtitles(segments: list[dict[str, Any]], source: Path, video_hash: str,
                     export: str) -> list[dict[str, str]]:
    if export not in EXPORT_FORMATS:
        raise ValueError("export debe ser srt, vtt o both.")
    if not segments:
        return []
    formats = ["srt", "vtt"] if export == "both" else [export]
    directory = CACHE_DIR / "exports"
    directory.mkdir(parents=True, exist_ok=True)
    written: list[dict[str, str]] = []
    for kind in formats:
        content = format_srt(segments) if kind == "srt" else format_vtt(segments)
        if not content.strip():
            continue
        target = directory / f"{video_hash[:16]}-{_safe_export_stem(source)}.{kind}"
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(content, encoding="utf-8", newline="\n")
        temporary.replace(target)
        written.append({"format": kind, "path": str(target)})
    return written


def video_transcribe(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    _raise_if_cancelled()
    path = resolve_video(str(args.get("path", "")), cfg, allow_audio=True)
    export = args.get("export")
    if export is not None and export not in EXPORT_FORMATS:
        raise ValueError("export debe ser srt, vtt o both.")
    meta = get_metadata(path, cfg, allow_audio=True)
    _progress(1, 3, "metadatos le\u00eddos")
    if not meta["has_audio"]:
        subtitles = find_subtitles(path, cfg, meta["duration_seconds"])
        if subtitles:
            lines = ["El v\u00eddeo no contiene pista de audio; se muestran los subt\u00edtulos disponibles (laterales o incrustados)."]
            lines.extend(f"[{format_time(item['start'])}\u2013{format_time(item['end'])}] {item['text']}" for item in subtitles[:200])
            if export:
                written = export_subtitles(subtitles, path, hash_file(path), export)
                lines.extend(f"Subt\u00edtulos exportados ({item['format']}): {item['path']}" for item in written)
            _progress(3, 3, "subt\u00edtulos listos")
            return tool_result("\n".join(lines))
        _progress(3, 3, "sin audio")
        return tool_result("El v\u00eddeo no contiene una pista de audio.")
    video_hash = hash_file(path)
    try:
        audio = transcribe_audio(path, cfg, meta["duration_seconds"], video_hash)
    except RuntimeError as exc:
        _raise_if_cancelled()
        subtitles = find_subtitles(path, cfg, meta["duration_seconds"])
        if not subtitles:
            raise
        # Whisper es opcional: si no est\u00e1 instalado/configurado pero hay
        # subt\u00edtulos laterales o incrustados, se devuelven como fuente textual.
        lines = [f"Whisper no disponible ({exc}).",
                 "Subt\u00edtulos detectados (fuente textual local, no Whisper):"]
        lines.extend(f"[{format_time(item['start'])}\u2013{format_time(item['end'])}] {item['text']}" for item in subtitles[:200])
        if export:
            written = export_subtitles(subtitles, path, video_hash, export)
            lines.extend(f"Subt\u00edtulos exportados ({item['format']}): {item['path']}" for item in written)
        _progress(3, 3, "subt\u00edtulos listos")
        return tool_result("\n".join(lines))
    _progress(2, 3, "transcripci\u00f3n lista")
    lines = ["Transcripci\u00f3n local con marcas temporales; no es diarizaci\u00f3n de hablantes.",
             f"Idioma detectado: {audio.get('language') or 'no determinado'} | Motor: {audio['transcription_backend']} | Modelo local: {audio['model']}"]
    lines.extend(f"[{format_time(item['start'])}\u2013{format_time(item['end'])}] {item['text']}" for item in audio.get("segments", []))
    lines.append("\nSilencios detectados por FFmpeg (pueden coexistir con m\u00fasica o ambiente):")
    lines.extend(f"- {format_time(item['start'])}\u2013{format_time(item['end'])}" for item in audio.get("silences", []))
    lines.append("\nClasificaci\u00f3n de sonidos no verbales: no disponible (Whisper es reconocimiento de voz, no clasificador ac\u00fasticol).")
    lines.append("Diarizaci\u00f3n de hablantes: no disponible (speaker=null; no se atribuyen voces).")
    lines.append("Eventos de audio no verbales (m\u00fasica, golpes, ambiente): no disponibles; solo silencios FFmpeg.")
    if export:
        written = export_subtitles(audio.get("segments", []), path, video_hash, export)
        if written:
            lines.extend(f"Subt\u00edtulos exportados ({item['format']}): {item['path']}" for item in written)
        else:
            lines.append("No se exportaron subt\u00edtulos: la transcripci\u00f3n no contiene segmentos con texto.")
    _progress(3, 3, "transcripci\u00f3n completada")
    return tool_result("\n".join(lines))


def video_info(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
    return tool_result(json.dumps(meta, ensure_ascii=False, indent=2))


def _encode_continuation(tool: str, video_hash: str, key: str, group: int, size: int,
                         token_budget: int, resolution: int, extra: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {
        "tool": tool,
        "hash": video_hash,
        "key": key,
        "group": group,
        "size": size,
        "token_budget": token_budget,
        "resolution": resolution,
    }
    if extra:
        payload.update(extra)
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_continuation(token: Any, tool: str) -> dict[str, Any]:
    if not isinstance(token, str) or not token.strip():
        raise ValueError("continuation debe ser un token no vacío devuelto por video_analyze o video_detail.")
    text = token.strip()
    try:
        padded = text + "=" * (-len(text) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception as exc:
        raise ValueError("continuation no es un token válido.") from exc
    if not isinstance(payload, dict) or payload.get("tool") != tool:
        raise ValueError(f"continuation no corresponde a la herramienta {tool}.")
    if (not isinstance(payload.get("hash"), str) or not isinstance(payload.get("key"), str)
            or not isinstance(payload.get("group"), int) or isinstance(payload.get("group"), bool)
            or not isinstance(payload.get("size"), int) or isinstance(payload.get("size"), bool)):
        raise ValueError("continuation está incompleto o dañado.")
    if payload["group"] < 0 or payload["size"] < 1:
        raise ValueError("continuation contiene valores fuera de rango.")
    return payload


def _parse_group_size(args: dict[str, Any], cfg: dict[str, Any]) -> int | None:
    value = args.get("group_size")
    if value is None:
        # Con auto_continue_analysis activo, las respuestas grandes se dividen solas
        # en grupos de hasta 8 fotogramas y ofrecen el token para seguir.
        return 8 if cfg.get("auto_continue_analysis", True) else None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("group_size debe ser un entero entre 1 y 48.")
    if not 1 <= value <= 48:
        raise ValueError("group_size debe estar entre 1 y 48.")
    return value


def _continuation_slice(tool: str, frames: list[tuple[str, bytes]], video_hash: str,
                        payload: dict[str, Any]) -> tuple[list[tuple[str, bytes]], str]:
    size, index, total = payload["size"], payload["group"], len(frames)
    start = index * size
    if start >= total:
        raise ValueError("continuation apunta a un grupo sin fotogramas; el análisis ya estaba completo.")
    group = frames[start:start + size]
    count = math.ceil(total / size)
    lines = [f"Grupo de fotogramas {index + 1} de {count} (fotogramas {start + 1}–{start + len(group)} de {total})."]
    if start + len(group) < total:
        extra = {k: payload[k] for k in ("start", "end", "fps") if k in payload}
        token = _encode_continuation(
            tool, video_hash, payload["key"], index + 1, size,
            int(payload.get("token_budget", 8000)), int(payload.get("resolution", 640)), extra,
        )
        lines.append(
            f"Hay más fotogramas en el siguiente grupo; para continuar automáticamente vuelve a llamar a {tool} "
            f"con continuation=\"{token}\" (mismo path)."
        )
    else:
        lines.append("Último grupo de fotogramas: no hay continuación pendiente.")
    return group, "\n".join(lines)


def _group_current(frames: list[tuple[str, bytes]], tool: str, video_hash: str, key: str,
                   group_size: int | None, token_budget: int, resolution: int,
                   extra: dict[str, Any] | None = None) -> tuple[list[tuple[str, bytes]], str]:
    """Devuelve el primer grupo y la nota de continuación cuando group_size divide los fotogramas."""
    if group_size is None or len(frames) <= group_size:
        if group_size is not None:
            return frames, f"Grupo de fotogramas 1 de 1 (fotogramas 1–{len(frames)} de {len(frames)}). Último grupo: no hay continuación pendiente."
        return frames, ""
    group = frames[:group_size]
    count = math.ceil(len(frames) / group_size)
    next_token = _encode_continuation(tool, video_hash, key, 1, group_size, token_budget, resolution, extra)
    lines = [
        f"Grupo de fotogramas 1 de {count} (fotogramas 1–{len(group)} de {len(frames)}).",
        f"Hay más fotogramas en el siguiente grupo; para continuar automáticamente vuelve a llamar a {tool} "
        f"con continuation=\"{next_token}\" (mismo path).",
    ]
    return group, "\n".join(lines)


def video_analyze(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    _raise_if_cancelled()
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
    _progress(1, 4, "metadatos leídos")
    include_audio = args.get("include_audio", cfg.get("audio_enabled", False))
    if not isinstance(include_audio, bool):
        raise ValueError("include_audio debe ser booleano.")
    continuation = args.get("continuation")
    if continuation is not None:
        payload = _decode_continuation(continuation, "video_analyze")
        video_hash = hash_file(path)
        if payload["hash"] != video_hash:
            raise ValueError("continuation pertenece a otro vídeo; repite video_analyze sin continuation.")
        cached = _load_cached_analysis(cache_path(video_hash, payload["key"]))
        if cached is None:
            raise ValueError("La caché del análisis ya no está disponible; repite video_analyze sin continuation.")
        frames, scenes = cached
        group_frames, note = _continuation_slice("video_analyze", frames, video_hash, payload)
        _progress(3, 4, "fotogramas recuperados de la caché")
        resolution = int(payload.get("resolution", cfg["resolution"]))
        token_budget = int(payload.get("token_budget", cfg.get("token_budget", 8000)))
        message = _summary(meta, [t for t, _ in group_frames], scenes, video_hash, token_budget, resolution)
        message += "\n" + note
        if include_audio:
            message = _append_audio_context(message, path, cfg, meta, group_frames, video_hash)
        else:
            message += "\n\nTranscripción omitida (audio_enabled/include_audio está desactivado)."
        message = _append_subtitles(message, path, cfg, meta["duration_seconds"])
        _progress(4, 4, "grupo de continuación completado")
        return tool_result(message, group_frames)
    requested_fps = float(args.get("fps", cfg["fps"]))
    resolution = int(args.get("resolution", cfg["resolution"]))
    token_budget = int(args.get("token_budget", cfg.get("token_budget", 8000)))
    maximum = min(int(args.get("max_frames", cfg["max_frames"])), int(cfg["max_frames"]))
    group_size = _parse_group_size(args, cfg)
    if not 512 <= token_budget <= 65536:
        raise ValueError("token_budget debe estar entre 512 y 65536 tokens.")
    maximum = budget_max_frames(token_budget, resolution, maximum)
    if not math.isfinite(requested_fps) or requested_fps <= 0 or requested_fps > 30:
        raise ValueError("fps debe estar entre 0 y 30.")
    if not 1 <= maximum <= 48:
        raise ValueError("max_frames debe estar entre 1 y 48.")
    if not 128 <= resolution <= 2048:
        raise ValueError("resolution debe estar entre 128 y 2048 píxeles.")
    video_hash = hash_file(path)
    key = f"full|{requested_fps}|{resolution}|{maximum}|{token_budget}|{cfg['scene_threshold']}"
    cache = cache_path(video_hash, key)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = _load_cached_analysis(cache)
    if cached is not None:
        frames, scenes = cached
        _progress(3, 4, "fotogramas recuperados de la caché")
    else:
        with _progress_heartbeat(1, 4, "Detectando escenas con FFmpeg"):
            scenes = _scene_times(path, cfg, 0.0, meta["duration_seconds"],
                                  (1, 4, "Detectando escenas con FFmpeg"))
        _progress(2, 4, "escenas detectadas")
        stamps = choose_timestamps(meta["duration_seconds"], scenes, 0.0, meta["duration_seconds"], requested_fps, maximum)
        frames = extract_frames(path, stamps, cfg, resolution, meta["fps"],
                                (2, 4, "Extrayendo fotogramas con FFmpeg"))
        _progress(3, 4, "fotogramas extraídos")
        _save_cached_frames(cache, video_hash, frames, scenes, video_hash=video_hash)
    group_frames, note = _group_current(
        frames, "video_analyze", video_hash, key, group_size, token_budget, resolution
    )
    message = _summary(meta, [t for t, _ in group_frames], scenes, video_hash, token_budget, resolution)
    if note:
        message += "\n" + note
    if include_audio:
        message = _append_audio_context(message, path, cfg, meta, group_frames, video_hash)
    else:
        message += "\n\nTranscripción omitida (audio_enabled/include_audio está desactivado)."
    message = _append_subtitles(message, path, cfg, meta["duration_seconds"])
    _progress(4, 4, "análisis completado")
    return tool_result(message, group_frames)


def _parse_timestamp_seconds(value: str) -> float:
    text = value.strip().replace(",", ".")
    if ":" not in text:
        return float(text)
    parts = text.split(":")
    if len(parts) == 3:
        hours, minutes, seconds = parts
        return float(hours) * 3600 + float(minutes) * 60 + float(seconds)
    if len(parts) == 2:
        minutes, seconds = parts
        return float(minutes) * 60 + float(seconds)
    return float(text)


def parse_srt(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n").strip())
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        timing_index = 1 if len(lines) > 1 and re.match(r"^\d+\s*$", lines[0]) else 0
        if timing_index >= len(lines):
            continue
        match = re.match(r"(.+?)\s*-->\s*(.+)", lines[timing_index])
        if not match:
            continue
        try:
            start = _parse_timestamp_seconds(match.group(1).split()[0])
            end = _parse_timestamp_seconds(match.group(2).split()[0])
        except (ValueError, IndexError):
            continue
        caption = " ".join(line for line in lines[timing_index + 1:] if line)
        if caption:
            entries.append({"start": round(start, 3), "end": round(end, 3), "text": caption,
                            "source": "external_subtitle"})
    return entries


def parse_vtt(text: str) -> list[dict[str, Any]]:
    entries = []
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = re.sub(r"^WEBVTT.*\n+", "", cleaned, count=1, flags=re.I)
    for block in re.split(r"\n\s*\n", cleaned.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing = next((line for line in lines if "-->" in line), None)
        if not timing:
            continue
        match = re.match(r"(.+?)\s*-->\s*(.+)", timing)
        if not match:
            continue
        try:
            start = _parse_timestamp_seconds(match.group(1).split()[0])
            end = _parse_timestamp_seconds(match.group(2).split()[0])
        except (ValueError, IndexError):
            continue
        timing_index = lines.index(timing)
        caption = " ".join(lines[timing_index + 1:])
        if caption:
            entries.append({"start": round(start, 3), "end": round(end, 3), "text": caption,
                            "source": "external_subtitle"})
    return entries


def parse_ass(text: str) -> list[dict[str, Any]]:
    entries = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        try:
            start = _parse_timestamp_seconds(parts[1].strip())
            end = _parse_timestamp_seconds(parts[2].strip())
        except ValueError:
            continue
        caption = re.sub(r"\{[^}]*\}", "", parts[9]).strip()
        if caption:
            entries.append({"start": round(start, 3), "end": round(end, 3), "text": caption,
                            "source": "external_subtitle"})
    return entries


def find_external_subtitles(path: Path) -> list[dict[str, Any]]:
    """Busca subtítulos junto al vídeo: ``clip.srt`` y variantes ``clip.es.srt``."""
    for suffix, parser in ((".srt", parse_srt), (".vtt", parse_vtt), (".ass", parse_ass)):
        candidates = [path.with_suffix(suffix)]
        try:
            for item in sorted(path.parent.iterdir(), key=lambda p: p.name):
                name = item.name
                if name == path.stem + suffix:
                    continue
                if name.startswith(path.stem + ".") and name.endswith(suffix) and item.is_file():
                    candidates.append(item)
        except OSError:
            pass
        for candidate in candidates:
            if not candidate.is_file():
                continue
            try:
                entries = parser(candidate.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError):
                continue
            if entries:
                return entries
    return []


def _subtitle_streams(path: Path, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Pistas de subtítulo de texto del contenedor (sin OCR de subtítulos bitmap)."""
    ffprobe = executable("ffprobe", cfg)
    if not ffprobe:
        return []
    result = run_command(
        [ffprobe, "-v", "error", "-select_streams", "s", "-show_streams", "-of", "json", str(path)],
        timeout=45,
    )
    try:
        probe = json.loads(result.stdout.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return []
    streams = probe.get("streams", [])
    return [
        stream for stream in streams
        if stream.get("codec_type") == "subtitle"
        and str(stream.get("codec_name", "")) in TEXT_SUBTITLE_CODECS
        and isinstance(stream.get("index"), int)
    ]


def find_embedded_subtitles(path: Path, cfg: dict[str, Any], duration: float | None = None) -> list[dict[str, Any]]:
    """Extrae a SRT la primera pista de subtítulos de texto incrustada en el vídeo."""
    try:
        streams = _subtitle_streams(path, cfg)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        _raise_if_cancelled()
        return []
    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg or not streams:
        return []
    try:
        stat = path.stat()
    except OSError:
        return []
    span = float(duration) if duration and duration > 0 else 60.0
    timeout = int(min(900, max(120, span * 2)))
    for stream in streams:
        _raise_if_cancelled()
        index = int(stream["index"])
        key = (str(path), index, stat.st_size, stat.st_mtime_ns)
        if key in _EMBEDDED_SUBTITLE_CACHE:
            return _EMBEDDED_SUBTITLE_CACHE[key]
        try:
            result = run_command(
                [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(path),
                 "-map", f"0:{index}", "-c:s", "srt", "-f", "srt", "pipe:1"],
                timeout=timeout,
                output_limit=32 * 1024 * 1024,
            )
        except (OSError, RuntimeError, subprocess.SubprocessError):
            _raise_if_cancelled()
            continue
        entries = parse_srt(result.stdout.decode("utf-8", errors="replace"))
        if entries:
            for item in entries:
                item["source"] = "embedded_subtitle"
                item["stream"] = index
            _EMBEDDED_SUBTITLE_CACHE[key] = entries
            return entries
    return []


def find_subtitles(path: Path, cfg: dict[str, Any], duration: float | None = None) -> list[dict[str, Any]]:
    """Subtítulos laterales primero; si no hay, pista incrustada de texto."""
    entries = find_external_subtitles(path)
    if entries:
        return entries
    return find_embedded_subtitles(path, cfg, duration)


def _append_subtitles(message: str, path: Path, cfg: dict[str, Any], duration: float | None = None) -> str:
    subtitles = find_subtitles(path, cfg, duration)
    if not subtitles:
        return message
    message += "\n\nSubtítulos detectados (fuente textual local, no Whisper):"
    message += "\n" + "\n".join(
        f"- [{format_time(item['start'])}–{format_time(item['end'])}] {item['text']}"
        for item in subtitles[:200]
    )
    return message


def transcribe_interval(path: Path, cfg: dict[str, Any], start: float, end: float) -> dict[str, Any]:
    if str(cfg.get("whisper_device", "cpu")).lower() == "cuda":
        with ResourceLease("video-vision-whisper"):
            return _transcribe_interval_impl(path, cfg, start, end)
    return _transcribe_interval_impl(path, cfg, start, end)


def _transcribe_interval_impl(path: Path, cfg: dict[str, Any], start: float, end: float) -> dict[str, Any]:
    model_path = _local_whisper_model(cfg)
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("No está instalado faster-whisper en el Python del servidor MCP.") from exc
    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg:
        raise RuntimeError("No se encuentra ffmpeg para recortar el intervalo.")
    duration = max(0.0, end - start)
    segments: list[dict[str, Any]] = []
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="video-detail-audio-", dir=CACHE_DIR) as temporary:
        wav_path = Path(temporary) / "interval.wav"
        run_command(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", str(path),
             "-t", f"{duration:.3f}", "-map", _audio_map(cfg), "-vn", "-ac", "1", "-ar", "16000",
             "-c:a", "pcm_s16le", "-y", str(wav_path)],
            timeout=max(120, int(duration * 4)),
            output_limit=1024 * 1024,
        )
        model = WhisperModel(
            str(model_path),
            device=str(cfg.get("whisper_device", "cpu")),
            compute_type=str(cfg.get("whisper_compute_type", "int8")),
            cpu_threads=int(cfg.get("whisper_cpu_threads", 4)),
            num_workers=1,
            local_files_only=True,
        )
        detected, info = model.transcribe(str(wav_path), language=None, task="transcribe",
                                          beam_size=5, vad_filter=True,
                                          condition_on_previous_text=False, word_timestamps=False)
        language = getattr(info, "language", None)
        heartbeat = _start_progress_heartbeat(0, 1, "Whisper está transcribiendo el intervalo")
        try:
            for segment in detected:
                _raise_if_cancelled()
                text = str(getattr(segment, "text", "")).strip()
                if text:
                    item = {"start": round(start + float(segment.start), 3),
                            "end": round(start + float(segment.end), 3),
                            "text": text, "source": "whisper"}
                    if language:
                        item["language"] = language
                    segments.append(item)
        finally:
            _stop_progress_heartbeat(heartbeat)
        _raise_if_cancelled()
        _progress(1, 1, "transcripción del intervalo completada")
        del model
    segments.sort(key=lambda item: (item["start"], item["end"]))
    return {"segments": segments, "language": language,
            "transcription_backend": "faster-whisper local",
            "model": model_path.name}


def video_detail(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    _raise_if_cancelled()
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
    _progress(1, 3, "metadatos leídos")
    include_audio = args.get("include_audio", False)
    if not isinstance(include_audio, bool):
        raise ValueError("include_audio debe ser booleano.")
    continuation = args.get("continuation")
    if continuation is not None:
        payload = _decode_continuation(continuation, "video_detail")
        video_hash = hash_file(path)
        if payload["hash"] != video_hash:
            raise ValueError("continuation pertenece a otro vídeo; repite video_detail sin continuation.")
        cached = _load_cached_analysis(cache_path(video_hash, payload["key"]))
        if cached is None:
            raise ValueError("La caché del detalle ya no está disponible; repite video_detail sin continuation.")
        frames, scenes = cached
        group_frames, note = _continuation_slice("video_detail", frames, video_hash, payload)
        start = float(payload.get("start", 0.0))
        end = float(payload.get("end", meta["duration_seconds"]))
        resolution = int(payload.get("resolution", cfg["resolution"]))
        token_budget = int(payload.get("token_budget", cfg.get("token_budget", 8000)))
        estimated = len(group_frames) * estimate_tokens_per_frame(resolution)
        msg = (f"Continuación del detalle visual {format_time(start)}–{format_time(end)}; no es vídeo nativo.\n"
               f"Presupuesto solicitado: {token_budget}; estimación heurística de fotogramas: {estimated} tokens (no es uso medido del modelo).\n"
               f"Cortes de escena detectados: {', '.join(format_time(t) for t in scenes[:50]) or 'ninguno'}.\n"
               f"{note}\n"
               "Observa las imágenes adjuntas y distingue movimiento visible de lo que no se puede inferir entre muestras.")
        _progress(3, 3, "grupo de continuación completado")
        return tool_result(msg, group_frames)
    start = parse_time(args.get("start", 0))
    end = parse_time(args.get("end", meta["duration_seconds"]))
    if end <= start or end > meta["duration_seconds"] + 0.01:
        raise ValueError("El intervalo debe ser válido y estar dentro de la duración del vídeo.")
    if end - start > 300:
        raise ValueError("video_detail admite intervalos de hasta 5 minutos; divídelos en tramos más pequeños.")
    fps = float(args.get("fps", min(2.0, max(0.2, float(cfg["fps"]) * 5))))
    maximum = min(int(args.get("max_frames", 12)), int(cfg["max_frames"]), 32)
    resolution = int(args.get("resolution", cfg["resolution"]))
    token_budget = int(args.get("token_budget", cfg.get("token_budget", 8000)))
    group_size = _parse_group_size(args, cfg)
    if not 512 <= token_budget <= 65536:
        raise ValueError("token_budget debe estar entre 512 y 65536 tokens.")
    if not 0 < fps <= 15 or not 1 <= maximum <= 32 or not 128 <= resolution <= 2048:
        raise ValueError("fps debe ser 0–15, max_frames 1–32 y resolution 128–2048.")
    maximum = budget_max_frames(token_budget, resolution, maximum)
    video_hash = hash_file(path)
    key = f"detail-v2|{start:.3f}|{end:.3f}|{fps:g}|{resolution}|{maximum}|{token_budget}|{cfg['scene_threshold']}"
    cache = cache_path(video_hash, key)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached = _load_cached_analysis(cache)
    if cached is not None:
        frames, scenes = cached
    else:
        with _progress_heartbeat(1, 3, "Detectando escenas con FFmpeg"):
            scenes = _scene_times(path, cfg, start, end,
                                  (1, 3, "Detectando escenas con FFmpeg"))
        stamps = choose_timestamps(meta["duration_seconds"], scenes, start, end, fps, maximum)
        frames = extract_frames(path, stamps, cfg, resolution, meta["fps"],
                                (1, 3, "Extrayendo fotogramas con FFmpeg"))
        _save_cached_frames(cache, video_hash, frames, scenes,
                            interval=[start, end], fps=fps, resolution=resolution)
    group_frames, note = _group_current(
        frames, "video_detail", video_hash, key, group_size, token_budget, resolution,
        extra={"start": start, "end": end, "fps": fps},
    )
    _progress(2, 3, "fotogramas listos")
    estimated = len(group_frames) * estimate_tokens_per_frame(resolution)
    subtitle_entries = [
        item for item in find_subtitles(path, cfg, meta["duration_seconds"])
        if item["end"] >= start and item["start"] <= end
    ]
    interval_context = []
    if subtitle_entries:
        interval_context.append(
            "Subtítulos detectados en el intervalo (laterales o incrustados, fuente textual local):"
        )
        interval_context.extend(
            f"- [{format_time(item['start'])}–{format_time(item['end'])}] {item['text']}"
            for item in subtitle_entries
        )
    if include_audio and meta["has_audio"]:
        try:
            interval_audio = transcribe_interval(path, cfg, start, end)
            interval_context.append(
                f"Transcripción Whisper acotada al intervalo ({interval_audio['transcription_backend']}):"
            )
            interval_context.extend(
                f"- [{format_time(item['start'])}–{format_time(item['end'])}] {item['text']}"
                for item in interval_audio["segments"]
            )
        except RuntimeError as exc:
            _raise_if_cancelled()
            interval_context.append(f"No se pudo transcribir el intervalo: {exc}")
    elif include_audio:
        interval_context.append("El vídeo no contiene pista de audio.")
    msg = (f"Detalle visual del intervalo {format_time(start)}–{format_time(end)}. Se muestrearon {len(group_frames)} fotogramas a {fps:g} fps como máximo; no es vídeo nativo.\n"
           f"Presupuesto solicitado: {token_budget}; estimación heurística de fotogramas: {estimated} tokens (no es uso medido del modelo).\n"
           f"Cortes de escena detectados: {', '.join(format_time(t) for t in scenes[:50]) or 'ninguno'}.\n"
           "Observa las imágenes adjuntas y distingue movimiento visible de lo que no se puede inferir entre muestras.")
    if note:
        msg += "\n" + note
    if interval_context:
        msg += "\n\n" + "\n".join(interval_context)
    _progress(3, 3, "detalle completado")
    return tool_result(msg, group_frames)


def video_frame(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
    _progress(1, 2, "metadatos leídos")
    stamp = parse_time(args.get("time", 0))
    if stamp >= meta["duration_seconds"]:
        raise ValueError(f"La marca de tiempo debe ser inferior a {meta['duration_seconds']} s.")
    resolution = int(args.get("resolution", cfg["resolution"]))
    if not 128 <= resolution <= 2048:
        raise ValueError("resolution debe estar entre 128 y 2048 píxeles.")
    frames = extract_frames(path, [stamp], cfg, resolution, meta["fps"],
                            (1, 2, "Extrayendo fotograma con FFmpeg"))
    if not frames:
        raise RuntimeError("FFmpeg no pudo extraer un fotograma en esa marca de tiempo.")
    _progress(2, 2, "fotograma extraído")
    return tool_result(f"Fotograma puntual en {frames[0][0]}; es una imagen fija, no una secuencia temporal.", frames)


def video_ocr(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """OCR local opcional con Tesseract sobre una imagen o un fotograma de vídeo."""
    _raise_if_cancelled()
    raw = str(args.get("path", "")).strip()
    if not raw:
        raise ValueError("Indica la ruta local de una imagen o de un vídeo.")
    language = str(args.get("language", cfg.get("ocr_language", "spa"))).strip()
    if not find_tesseract():
        raise RuntimeError(
            "No se encontró Tesseract. Configura TESSERACT_CMD o añade tesseract.exe a PATH; "
            "no se contacta ningún servicio OCR externo."
        )
    _progress(1, 3, "preparando imagen para OCR")
    candidate = raw.strip('"')
    suffix = Path(candidate).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        image_path = resolve_image(raw, cfg)
        label = f"imagen {image_path.name}"
        with _progress_heartbeat(2, 3, "Tesseract procesa la imagen (OCR local)"):
            text = ocr_image(image_path, language=language)
        _progress(3, 3, "OCR completado")
    else:
        path = resolve_video(raw, cfg)
        meta = get_metadata(path, cfg)
        stamp = parse_time(args.get("time", 0))
        if stamp >= meta["duration_seconds"]:
            raise ValueError(f"La marca de tiempo debe ser inferior a {meta['duration_seconds']} s.")
        resolution = int(args.get("resolution", cfg["resolution"]))
        if not 128 <= resolution <= 2048:
            raise ValueError("resolution debe estar entre 128 y 2048 píxeles.")
        frames = extract_frames(path, [stamp], cfg, resolution, meta["fps"], (1, 3, "Extrayendo fotograma para OCR"))
        if not frames:
            raise RuntimeError("FFmpeg no pudo extraer un fotograma en esa marca de tiempo.")
        _raise_if_cancelled()
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="ocr-frame-", dir=CACHE_DIR) as temporary:
            image_path = Path(temporary) / "frame.jpg"
            image_path.write_bytes(frames[0][1])
            label = f"fotograma del vídeo en {frames[0][0]}"
            with _progress_heartbeat(2, 3, "Tesseract procesa el fotograma (OCR local)"):
                text = ocr_image(image_path, language=language)
        _progress(3, 3, "OCR completado")
    clean = text.strip()
    lines = [
        f"OCR local con Tesseract ({language}) sobre {label}; puede contener errores de reconocimiento.",
        "Fuente: imagen local; no se envió nada a servicios externos.",
    ]
    lines.append(clean if clean else "No se detectó texto legible en la imagen.")
    return tool_result("\n".join(lines))


def _is_loopback_url(value: Any) -> bool:
    try:
        parsed = urlsplit(str(value))
        return (parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
                and parsed.port is not None and parsed.username is None
                and parsed.password is None and parsed.path in ("", "/")
                and parsed.query == "" and parsed.fragment == "")
    except ValueError:
        return False


def video_configure(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    allowed = {"fps", "resolution", "max_frames", "token_budget", "max_duration_seconds", "max_file_bytes", "scene_threshold",
               "cache_days", "audio_enabled", "audio_stream_index", "ffmpeg", "ffprobe", "llama_server_url",
               "llama_backend_url", "whisper_model_path",
               "whisper_device", "whisper_compute_type", "whisper_cpu_threads", "audio_chunk_seconds",
               "silence_threshold_db", "silence_min_seconds", "ocr_language", "auto_continue_analysis"}
    updates = {k: v for k, v in args.items() if k in allowed}
    roots = args.get("authorized_roots")
    if roots is not None:
        if not isinstance(roots, list) or not all(isinstance(x, str) and x.strip() for x in roots):
            raise ValueError("authorized_roots debe ser una lista de rutas de directorio.")
        expanded: list[str] = []
        for item in roots:
            rp = Path(item).expanduser().resolve(strict=False)
            if not rp.exists() or not rp.is_dir():
                raise ValueError(f"No existe el directorio que intentas autorizar: {rp}")
            expanded.append(str(rp))
        cfg["authorized_roots"] = list(dict.fromkeys(expanded))
    if "fps" in updates and not 0.01 <= float(updates["fps"]) <= 15:
        raise ValueError("fps debe estar entre 0.01 y 15.")
    if "resolution" in updates and not 128 <= int(updates["resolution"]) <= 2048:
        raise ValueError("resolution debe estar entre 128 y 2048.")
    if "max_frames" in updates and not 1 <= int(updates["max_frames"]) <= 48:
        raise ValueError("max_frames debe estar entre 1 y 48.")
    if "token_budget" in updates and not 512 <= int(updates["token_budget"]) <= 65536:
        raise ValueError("token_budget debe estar entre 512 y 65536.")
    if "max_duration_seconds" in updates and not 1 <= int(updates["max_duration_seconds"]) <= 86400:
        raise ValueError("max_duration_seconds debe estar entre 1 s y 24 h.")
    if "max_file_bytes" in updates and not 1_000_000 <= int(updates["max_file_bytes"]) <= 20_000_000_000:
        raise ValueError("max_file_bytes debe estar entre 1 MB y 20 GB.")
    if "scene_threshold" in updates and not 0.05 <= float(updates["scene_threshold"]) <= 0.95:
        raise ValueError("scene_threshold debe estar entre 0.05 y 0.95.")
    if "cache_days" in updates and not 1 <= int(updates["cache_days"]) <= 365:
        raise ValueError("cache_days debe estar entre 1 y 365 días.")
    if "audio_enabled" in updates and not isinstance(updates["audio_enabled"], bool):
        raise ValueError("audio_enabled debe ser booleano.")
    if "whisper_model_path" in updates:
        model_value = str(updates["whisper_model_path"]).strip()
        if model_value:
            model_path = Path(model_value).expanduser().resolve(strict=False)
            if not model_path.is_dir():
                raise ValueError(f"whisper_model_path debe ser un directorio de modelo local existente: {model_path}")
            updates["whisper_model_path"] = str(model_path)
    if "ocr_language" in updates:
        value = str(updates["ocr_language"]).strip()
        if not re.fullmatch(r"[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*", value):
            raise ValueError("ocr_language debe contener códigos Tesseract separados por '+' (ejemplo: spa o spa+eng).")
        updates["ocr_language"] = value
    if "auto_continue_analysis" in updates and not isinstance(updates["auto_continue_analysis"], bool):
        raise ValueError("auto_continue_analysis debe ser booleano.")
    if "whisper_device" in updates and str(updates["whisper_device"]).lower() not in {"cpu", "cuda"}:
        raise ValueError("whisper_device debe ser cpu o cuda.")
    if "whisper_compute_type" in updates and str(updates["whisper_compute_type"]) not in {"int8", "int8_float16", "float16", "float32"}:
        raise ValueError("whisper_compute_type debe ser int8, int8_float16, float16 o float32.")
    if "whisper_cpu_threads" in updates and not 1 <= int(updates["whisper_cpu_threads"]) <= 32:
        raise ValueError("whisper_cpu_threads debe estar entre 1 y 32.")
    if "audio_chunk_seconds" in updates and not 30 <= int(updates["audio_chunk_seconds"]) <= 900:
        raise ValueError("audio_chunk_seconds debe estar entre 30 y 900.")
    if "silence_threshold_db" in updates and not -90 <= float(updates["silence_threshold_db"]) <= 0:
        raise ValueError("silence_threshold_db debe estar entre -90 y 0.")
    if "silence_min_seconds" in updates and not 0.1 <= float(updates["silence_min_seconds"]) <= 30:
        raise ValueError("silence_min_seconds debe estar entre 0.1 y 30.")
    if "audio_stream_index" in updates and not 0 <= int(updates["audio_stream_index"]) <= 32:
        raise ValueError("audio_stream_index debe estar entre 0 y 32.")
    for name in ("llama_server_url", "llama_backend_url"):
        if name not in updates:
            continue
        value = str(updates[name]).strip()
        if not value:
            if name == "llama_backend_url":
                updates[name] = ""
                continue
        if not _is_loopback_url(value):
            raise ValueError(f"Por seguridad, {name} debe ser HTTP en 127.0.0.1 con un puerto, sin credenciales ni ruta adicional.")
        updates[name] = value.rstrip("/")
    cfg.update(updates)
    save_config(cfg)
    return tool_result("Configuración guardada localmente:\n" + json.dumps(cfg, ensure_ascii=False, indent=2))


def video_setup(cfg: dict[str, Any]) -> dict[str, Any]:
    checks: dict[str, Any] = {"config_path": str(CONFIG_PATH), "cache_path": str(CACHE_DIR), "authorized_roots": cfg.get("authorized_roots", []),
                              "native_video": "No se usa ni se ha probado mediante OpenCode; el flujo de esta herramienta es extracción FFmpeg + imágenes."}
    for name in ("ffmpeg", "ffprobe"):
        path = executable(name, cfg)
        if not path:
            checks[name] = {"ok": False, "message": "No encontrado en PATH ni configurado."}
        else:
            try:
                out = subprocess.run([path, "-version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     timeout=10, check=False, shell=False)
                first = out.stdout.decode("utf-8", errors="replace").splitlines()
                checks[name] = {"ok": out.returncode == 0, "path": path, "version": first[0] if first else "desconocida"}
            except Exception as exc:
                checks[name] = {"ok": False, "path": path, "message": str(exc)}
    base = str(cfg.get("llama_server_url", "http://127.0.0.1:8082")).rstrip("/")
    checks["llama_proxy"] = _http_check(base + "/health")
    configured_backend = str(cfg.get("llama_backend_url", "")).strip().rstrip("/")
    backend = configured_backend or base
    checks["llama_backend_url"] = configured_backend or None
    checks["llama_props_url"] = backend + "/props"
    raw_props = _http_check(backend + "/props")
    checks["llama_v1_models"] = _http_check(base + "/v1/models")
    props_data: dict[str, Any] = {}
    if raw_props.get("ok"):
        try:
            props_data = json.loads(raw_props.get("body", "{}"))
            checks["llama_props"] = {"ok": True, "status": raw_props.get("status"),
                                      "model_alias": props_data.get("model_alias"),
                                      "model_path": props_data.get("model_path"),
                                      "model_ftype": props_data.get("model_ftype"),
                                      "context_tokens": props_data.get("default_generation_settings", {}).get("n_ctx"),
                                      "modalities": props_data.get("modalities", {})}
        except (json.JSONDecodeError, AttributeError):
            checks["llama_props"] = {"ok": False, "message": "El endpoint respondió, pero no devolvió props JSON legibles."}
    else:
        checks["llama_props"] = raw_props
        if not configured_backend:
            checks["llama_props"]["configuration_hint"] = (
                "Si /props no está expuesto en el proxy, configura llama_backend_url con la URL loopback directa del backend."
            )
    modalities = props_data.get("modalities", {}) if props_data else {}
    checks["model_loaded"] = bool(raw_props.get("ok") and props_data)
    checks["vision_ready"] = modalities.get("vision") if modalities else None
    checks["native_video_advertised"] = modalities.get("video") if modalities else None
    checks["pillow_perceptual_dedup"] = _pillow_check()
    try:
        tesseract_path = find_tesseract()
        checks["ocr"] = {
            "ok": bool(tesseract_path),
            "path": tesseract_path,
            "language": cfg.get("ocr_language", "spa"),
            "message": "OCR local opcional con Tesseract; no se ejecuta durante video_setup." if tesseract_path
            else "Tesseract no encontrado; video_ocr no estará disponible hasta configurarlo.",
        }
    except RuntimeError as exc:
        checks["ocr"] = {"ok": False, "message": str(exc)}
    whisper_installed = importlib.util.find_spec("faster_whisper") is not None
    model_value = str(cfg.get("whisper_model_path", "")).strip()
    model_path = Path(model_value).expanduser() if model_value else None
    checks["audio"] = {
        "enabled": bool(cfg.get("audio_enabled", False)),
        "faster_whisper_installed": whisper_installed,
        "model_path_configured": bool(model_path and model_path.is_dir()),
        "model_path": str(model_path) if model_path else None,
        "stream_index": int(cfg.get("audio_stream_index", 0)),
        "device": cfg.get("whisper_device", "cpu"),
        "compute_type": cfg.get("whisper_compute_type", "int8"),
        "chunk_seconds": cfg.get("audio_chunk_seconds", 300),
        "silence_detection": "FFmpeg silencedetect",
        "non_speech_sound_classification": "not configured",
        "ready": bool(whisper_installed and model_path and model_path.is_dir()),
        "note": "Whisper se ejecuta localmente y nunca descarga modelos; Whisper y Qwen se procesan secuencialmente.",
    }
    if str(cfg.get("whisper_device", "cpu")).lower() == "cuda" and checks["model_loaded"]:
        checks["audio"]["warning"] = (
            "Whisper en CUDA comparte la GPU con Qwen y puede agotar la VRAM; "
            "en GPUs pequeñas usa cpu/int8 o libera Qwen antes de transcribir."
        )
    tools_ok = bool(checks["ffmpeg"].get("ok") and checks["ffprobe"].get("ok"))
    proxy_ok = bool(checks["llama_proxy"].get("ok"))
    checks["proxy_reachable"] = proxy_ok
    checks["status"] = "needs_setup" if not tools_ok else ("ready" if proxy_ok else "ready_offline")
    return tool_result(json.dumps(checks, ensure_ascii=False, indent=2))


def _http_check(url: str) -> dict[str, Any]:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=3) as response:
            body = response.read(64 * 1024).decode("utf-8", errors="replace")
            return {"ok": response.status < 400, "status": response.status, "body": body}
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        return {"ok": False, "message": f"No accesible ahora (servidor bajo demanda/inactivo posible): {exc}"}


def _pillow_check() -> dict[str, Any]:
    try:
        from PIL import Image  # noqa: F401
        return {"ok": True}
    except ImportError:
        return {"ok": False, "message": "Pillow no está instalado; se omite la deduplicación perceptual."}


def clean_cache(cfg: dict[str, Any]) -> int:
    """Remove only expired video entries under the dedicated cache directory.

    El modelo de Whisper se guarda por defecto dentro de la misma caché
    (``models/faster-whisper-base``); no se debe borrar por antigüedad porque el
    servidor no vuelve a descargarlo. Se protege ese subdirectorio y la ruta
    configurada en ``whisper_model_path``.
    """
    cutoff = time.time() - int(cfg.get("cache_days", 14)) * 86400
    removed = 0
    if not CACHE_DIR.exists():
        return 0
    protected: list[Path] = [CACHE_DIR / "models"]
    model_value = str(cfg.get("whisper_model_path", "")).strip()
    if model_value:
        protected.append(Path(model_value).expanduser().resolve(strict=False))
    for child in CACHE_DIR.iterdir():
        try:
            if child.is_symlink():
                continue
            resolved = child.resolve(strict=False)
            # Protege el modelo aunque esté dentro de la caché o en una subcarpeta.
            if any(resolved == item or item in resolved.parents or resolved in item.parents
                   for item in protected):
                continue
            if child.stat().st_mtime < cutoff:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
                removed += 1
        except OSError:
            continue
    return removed


TOOL_DEFINITIONS = [
    {"name": "video_info", "description": "Obtiene metadatos locales del vídeo sin enviar imágenes al modelo.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "description": "Ruta absoluta a un vídeo local autorizado."}}, "required": ["path"]}},
    {"name": "video_transcribe", "description": "Extrae el audio con FFmpeg y transcribe localmente con faster-whisper un vídeo o un audio suelto (WAV, MP3, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF); devuelve segmentos fechados y silencios detectados. Opcionalmente exporta subtítulos SRT/VTT a la caché local. Si Whisper no está disponible, devuelve subtítulos laterales o incrustados. Requiere un modelo Whisper local configurado. No hay diarización ni clasificador de sonidos no verbales.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "description": "Ruta absoluta a un vídeo o audio local autorizado."}, "export": {"type": "string", "enum": ["srt", "vtt", "both"], "description": "Exporta la transcripción como subtítulos en la caché local (no sobrescribe archivos junto al vídeo)."}}, "required": ["path"]}},
    {"name": "video_analyze", "description": "Detecta cortes, devuelve fotogramas fechados y, si include_audio/audio_enabled está activado, sincroniza la transcripción local de Whisper con los fotogramas que caen dentro de cada intervalo hablado. Añade subtítulos laterales o incrustados cuando existen. Con group_size devuelve los fotogramas en grupos y ofrece un token continuation para seguir automáticamente.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "fps": {"type": "number", "description": "Cadencia objetivo de cobertura temporal (por defecto 0.2)."}, "resolution": {"type": "integer"}, "max_frames": {"type": "integer", "description": "Hasta el máximo configurado (predeterminado 8)."}, "token_budget": {"type": "integer", "description": "Presupuesto aproximado de tokens visuales (1 imagen como mínimo)."}, "include_audio": {"type": "boolean", "description": "Incluye transcripción y silencios; requiere faster-whisper y modelo local."}, "group_size": {"type": "integer", "description": "Fotogramas por grupo (1–48) para dividir la respuesta; sin él se devuelven todos."}, "continuation": {"type": "string", "description": "Token devuelto por una llamada anterior para obtener el siguiente grupo de fotogramas."}}, "required": ["path"]}},
    {"name": "video_detail", "description": "Muestrea un intervalo corto a más detalle; usa marcas HH:MM:SS o segundos. Admite group_size y continuation para continuar por grupos de fotogramas.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "start": {"type": ["string", "number"]}, "end": {"type": ["string", "number"]}, "include_audio": {"type": "boolean", "description": "Transcribe solo el intervalo local con faster-whisper."}, "fps": {"type": "number"}, "resolution": {"type": "integer"}, "max_frames": {"type": "integer"}, "token_budget": {"type": "integer"}, "group_size": {"type": "integer", "description": "Fotogramas por grupo (1–48)."}, "continuation": {"type": "string", "description": "Token para obtener el siguiente grupo del mismo intervalo."}}, "required": ["path", "start", "end"]}},
    {"name": "video_frame", "description": "Extrae un fotograma fijo de una marca temporal y lo devuelve como imagen al modelo.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "time": {"type": ["string", "number"]}, "resolution": {"type": "integer"}}, "required": ["path", "time"]}},
    {"name": "video_ocr", "description": "OCR local opcional con Tesseract sobre una imagen autorizada o un fotograma de vídeo en la marca indicada. No usa servicios externos; devuelve el texto tal cual con aviso de posibles errores.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "description": "Ruta local de una imagen (PNG/JPG/BMP/TIFF/WEBP) o de un vídeo."}, "time": {"type": ["string", "number"], "description": "Marca temporal del fotograma si path es un vídeo (por defecto 0)."}, "language": {"type": "string", "description": "Idioma Tesseract, por ejemplo spa o spa+eng (por defecto ocr_language)."}, "resolution": {"type": "integer", "description": "Resolución del fotograma extraído si es vídeo."}}, "required": ["path"]}},
    {"name": "video_configure", "description": "Actualiza configuración local: rutas autorizadas, FFmpeg, límites visuales, Whisper local (modelo/dispositivo/chunks), pista de audio, subtítulos, audio, OCR local y endpoints de comprobación.", "inputSchema": {"type": "object", "properties": {"authorized_roots": {"type": "array", "items": {"type": "string"}}, "ffmpeg": {"type": "string"}, "ffprobe": {"type": "string"}, "fps": {"type": "number"}, "resolution": {"type": "integer"}, "max_frames": {"type": "integer"}, "token_budget": {"type": "integer"}, "max_duration_seconds": {"type": "integer"}, "max_file_bytes": {"type": "integer"}, "scene_threshold": {"type": "number"}, "cache_days": {"type": "integer"}, "audio_enabled": {"type": "boolean"}, "audio_stream_index": {"type": "integer"}, "whisper_model_path": {"type": "string", "description": "Directorio local predescargado del modelo faster-whisper; no acepta descarga automática."}, "whisper_device": {"type": "string", "enum": ["cpu", "cuda"]}, "whisper_compute_type": {"type": "string", "enum": ["int8", "int8_float16", "float16", "float32"]}, "whisper_cpu_threads": {"type": "integer"}, "audio_chunk_seconds": {"type": "integer"}, "silence_threshold_db": {"type": "number"}, "silence_min_seconds": {"type": "number"}, "ocr_language": {"type": "string", "description": "Idioma Tesseract por defecto, por ejemplo spa o spa+eng."}, "auto_continue_analysis": {"type": "boolean", "description": "Permite sugerir la continuación por grupos cuando se solicita group_size."}, "llama_server_url": {"type": "string"}, "llama_backend_url": {"type": "string"}}}},
    {"name": "video_setup", "description": "Comprueba FFmpeg/FFprobe, endpoints locales, Pillow, Tesseract y disponibilidad de faster-whisper/modelo local sin cargar inferencia.", "inputSchema": {"type": "object", "properties": {}}},
]


def dispatch(name: str, args: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
    _raise_if_cancelled()
    try:
        if name == "video_info":
            return video_info(args, cfg)
        if name == "video_transcribe":
            return video_transcribe(args, cfg)
        if name == "video_analyze":
            return video_analyze(args, cfg)
        if name == "video_detail":
            return video_detail(args, cfg)
        if name == "video_frame":
            return video_frame(args, cfg)
        if name == "video_ocr":
            return video_ocr(args, cfg)
        if name == "video_configure":
            return video_configure(args, cfg)
        if name == "video_setup":
            clean_cache(cfg)
            return video_setup(cfg)
        return mcp_error(f"Herramienta desconocida: {name}")
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        return mcp_error(str(exc))


def send(message: dict[str, Any]) -> None:
    with _SEND_LOCK:
        sys.stdout.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
        sys.stdout.flush()


def _handle_tool_call(request_id: Any, name: str, arguments: dict[str, Any], progress_token: Any) -> None:
    """Ejecuta una herramienta en segundo plano para poder recibir cancelaciones."""
    token = threading.Event()
    with _ACTIVE_LOCK:
        _ACTIVE_TASKS[request_id] = token
    _CANCEL_VAR.set(token)
    _PROGRESS_VAR.set((request_id, progress_token) if progress_token is not None else None)
    try:
        # Las herramientas pesadas (FFmpeg/Whisper) se serializan para no competir
        # por CPU/disco ni pisar la misma caché; la cancelación se atiende igualmente.
        with _TOOL_LOCK:
            _raise_if_cancelled()
            result = dispatch(name, arguments)
        send({"jsonrpc": "2.0", "id": request_id, "result": result})
    except Exception as exc:
        send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32603, "message": str(exc)}})
    finally:
        _CANCEL_VAR.set(None)
        _PROGRESS_VAR.set(None)
        with _ACTIVE_LOCK:
            _ACTIVE_TASKS.pop(request_id, None)


def main() -> None:
    # Never write logs/debug text to stdout; stdout is the MCP transport.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    workers: list[threading.Thread] = []
    for line in sys.stdin:
        if not line.strip():
            continue
        # Se reinicia en cada línea: una línea malformada no debe responder con
        # el id de una petición anterior.
        request_id = None
        try:
            request = json.loads(line)
            method = request.get("method")
            request_id = request.get("id")
            if method == "notifications/initialized":
                continue
            if method == "notifications/cancelled":
                params = request.get("params")
                cancelled_id = params.get("requestId") if isinstance(params, dict) else None
                with _ACTIVE_LOCK:
                    token = _ACTIVE_TASKS.get(cancelled_id)
                if token is not None:
                    token.set()
                continue
            if method == "initialize":
                requested = request.get("params", {}).get("protocolVersion", "2025-03-26")
                protocol = requested if requested in {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"} else "2025-03-26"
                send({"jsonrpc": "2.0", "id": request_id, "result": {"protocolVersion": protocol,
                      "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                      "instructions": "Análisis local audiovisual. FFmpeg extrae fotogramas/audio con tiempos; faster-whisper es opcional, local y chunked; Tesseract ofrece OCR local opcional. La transcripción solo se asocia a fotogramas con marcas temporales dentro del segmento. Sin servicios externos; Qwen recibe las imágenes por OpenCode, no vídeo nativo. No hay diarización ni clasificador de sonidos no verbales."}})
            elif method == "ping":
                send({"jsonrpc": "2.0", "id": request_id, "result": {}})
            elif method == "tools/list":
                send({"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOL_DEFINITIONS}})
            elif method == "tools/call":
                params = request.get("params")
                if not isinstance(params, dict):
                    params = {}
                arguments = params.get("arguments")
                if not isinstance(arguments, dict):
                    arguments = {}
                progress_token = None
                meta = params.get("_meta")
                if isinstance(meta, dict):
                    progress_token = meta.get("progressToken")
                worker = threading.Thread(
                    target=_handle_tool_call,
                    args=(request_id, str(params.get("name", "")), arguments, progress_token),
                    daemon=True,
                )
                workers.append(worker)
                worker.start()
            elif request_id is not None:
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"Método no soportado: {method}"}})
        except Exception as exc:
            if 'request_id' in locals() and request_id is not None:
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32603, "message": str(exc)}})
            request_id = None
    # EOF: espera a que terminen las herramientas en curso antes de cerrar.
    for worker in workers:
        worker.join()


if __name__ == "__main__":
    main()
