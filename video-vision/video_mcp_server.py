#!/usr/bin/env python3
"""Local audiovisual video MCP for OpenCode; audio transcription is optional and offline."""
from __future__ import annotations

import base64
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
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

SERVER_NAME = "opencode-video-vision-local"
SERVER_VERSION = "0.2.0"
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mpeg", ".mpg", ".wmv", ".flv"}
DEFAULT_CONFIG = {
    "authorized_roots": [],
    "ffmpeg": "",
    "ffprobe": "",
    "llama_server_url": "http://127.0.0.1:8082",
    "fps": 0.2,
    "resolution": 640,
    "max_frames": 8,
    "token_budget": 8000,
    "max_duration_seconds": 1800,
    "max_file_bytes": 2147483648,
    "scene_threshold": 0.32,
    "cache_days": 14,
    "audio_enabled": False,
    "whisper_model_path": "",
    "whisper_device": "cpu",
    "whisper_compute_type": "int8",
    "whisper_cpu_threads": 4,
    "audio_chunk_seconds": 300,
    "silence_threshold_db": -35,
    "silence_min_seconds": 0.6,
}
HOME = Path.home()
CONFIG_PATH = Path(os.environ.get("VIDEO_VISION_CONFIG", HOME / ".config" / "opencode-video-vision" / "config.json"))
CACHE_DIR = Path(os.environ.get("VIDEO_VISION_CACHE", HOME / ".cache" / "opencode-video-vision"))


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


def resolve_video(path_value: str, cfg: dict[str, Any]) -> Path:
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValueError("Indica la ruta local del vídeo.")
    raw = Path(path_value.strip().strip('"')).expanduser()
    if not raw.is_absolute():
        raw = Path.cwd() / raw
    try:
        path = raw.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"No se puede acceder a la ruta indicada: {raw}") from exc
    if not path.is_file() or path.suffix.lower() not in VIDEO_EXTENSIONS:
        raise ValueError("La ruta debe apuntar a un archivo de vídeo local soportado (MP4, MOV, M4V, MKV, WebM, AVI, MPEG, WMV o FLV).")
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
    if not any(path == root or root in path.parents for root in normalized):
        allowed = ", ".join(str(r) for r in normalized) or "(ninguna)"
        raise ValueError(f"Ruta fuera de los directorios autorizados. Añade la carpeta mediante video_configure. Autorizados: {allowed}")
    stat = path.stat()
    if stat.st_size > int(cfg["max_file_bytes"]):
        raise ValueError(f"El archivo supera el límite configurado de {int(cfg['max_file_bytes']) // (1024 * 1024)} MiB.")
    return path


def run_command(args: list[str], timeout: int = 120, output_limit: int = 8 * 1024 * 1024) -> subprocess.CompletedProcess[bytes]:
    """Run an argument vector directly: never through a shell."""
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout, check=False, shell=False)
    except FileNotFoundError as exc:
        raise RuntimeError(f"No se encuentra el ejecutable requerido: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"FFmpeg/FFprobe excedió el límite de {timeout} segundos.") from exc
    if len(result.stdout) > output_limit or len(result.stderr) > output_limit:
        raise RuntimeError("La salida de FFmpeg excedió el límite de seguridad.")
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[-1200:]
        raise RuntimeError(f"FFmpeg/FFprobe terminó con código {result.returncode}: {detail}")
    return result


def get_metadata(path: Path, cfg: dict[str, Any]) -> dict[str, Any]:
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
    if not video:
        raise ValueError("El archivo no contiene una pista de vídeo.")
    fmt = probe.get("format", {})
    try:
        duration = float(fmt.get("duration") or video.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("FFprobe no pudo determinar una duración válida del vídeo.")
    if duration > int(cfg["max_duration_seconds"]):
        raise ValueError(f"El vídeo dura {duration:.1f} s y supera el límite configurado de {cfg['max_duration_seconds']} s.")
    fps = _parse_rate(video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1")
    return {
        "path": str(path), "duration_seconds": round(duration, 3), "duration": format_time(duration),
        "width": int(video.get("width") or 0), "height": int(video.get("height") or 0),
        "resolution": f"{int(video.get('width') or 0)}x{int(video.get('height') or 0)}",
        "fps": round(fps, 3), "video_codec": video.get("codec_name", "unknown"),
        "pixel_format": video.get("pix_fmt"), "container": fmt.get("format_name", "unknown"),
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


def _silence_intervals(path: Path, cfg: dict[str, Any], duration: float) -> list[dict[str, float]]:
    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg:
        raise RuntimeError("No se encuentra ffmpeg para analizar el audio.")
    threshold = float(cfg.get("silence_threshold_db", -35))
    minimum = float(cfg.get("silence_min_seconds", 0.6))
    if not -90 <= threshold <= 0 or not 0.1 <= minimum <= 30:
        raise ValueError("silence_threshold_db debe estar entre -90 y 0 y silence_min_seconds entre 0.1 y 30.")
    result = run_command([ffmpeg, "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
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
    """Transcribe local audio in bounded, overlapping chunks; never downloads a model."""
    model_path = _local_whisper_model(cfg)
    model_key = hashlib.sha256((str(model_path) + str(model_path.stat().st_mtime_ns)).encode()).hexdigest()[:16]
    audio_key = f"audio|{model_key}|{cfg.get('whisper_device')}|{cfg.get('whisper_compute_type')}|{cfg.get('whisper_cpu_threads')}|{cfg.get('audio_chunk_seconds')}|{cfg.get('silence_threshold_db')}|{cfg.get('silence_min_seconds')}"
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
            for core_start in range(0, max(1, math.ceil(duration)), chunk_seconds):
                core_end = min(duration, core_start + chunk_seconds)
                if core_start >= duration:
                    break
                extract_start = max(0.0, core_start - (1.0 if core_start else 0.0))
                extract_end = min(duration, core_end + 1.0)
                wav_path = work / f"chunk-{core_start:09d}.wav"
                run_command([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{extract_start:.3f}",
                             "-i", str(path), "-t", f"{extract_end-extract_start:.3f}", "-map", "0:a:0",
                             "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-y", str(wav_path)],
                            timeout=max(120, int((extract_end - extract_start) * 4)), output_limit=1024 * 1024)
                detected, info = model.transcribe(str(wav_path), language=None, task="transcribe", beam_size=5,
                                                  vad_filter=True, condition_on_previous_text=False,
                                                  word_timestamps=False)
                language = getattr(info, "language", None)
                for segment in detected:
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
                del detected
        segments.sort(key=lambda item: (item["start"], item["end"]))
        # Capture detected language without retaining model/iterator objects.
        language = next((item.get("language") for item in segments if item.get("language")), None)
        result = {"video_hash": video_hash, "audio_key": audio_key, "language": language,
                  "segments": segments, "silences": _silence_intervals(path, cfg, duration),
                  "sound_classification": {"available": False, "message": "No se ha configurado un clasificador acústico local; no se infieren música ni efectos a partir de la transcripción."},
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
    lines.append("No se asignan imágenes fuera de sus marcas de tiempo ni se identifica diarización de hablantes o clases de sonido no verbales.")
    return "\n".join(lines)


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
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cache_path(video_hash: str, key: str) -> Path:
    safe_key = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return CACHE_DIR / video_hash / f"{safe_key}.json"


def _scene_times(path: Path, cfg: dict[str, Any], start: float, end: float) -> list[float]:
    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg:
        raise RuntimeError("No se encuentra ffmpeg. Instala FFmpeg y configúralo en PATH o usa video_configure para indicar su ruta.")
    threshold = max(0.05, min(0.95, float(cfg["scene_threshold"])))
    vf = f"select='gt(scene,{threshold})',showinfo"
    cmd = [ffmpeg, "-hide_banner", "-nostats", "-ss", f"{start:.3f}", "-i", str(path), "-t", f"{end-start:.3f}",
           "-vf", vf, "-an", "-sn", "-dn", "-f", "null", "-"]
    # Scene detection scans the compressed stream and keeps only timestamps in memory.
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             timeout=600, check=False, shell=False)
    except FileNotFoundError as exc:
        raise RuntimeError("No se encuentra ffmpeg.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("La detección de escenas tardó más de 10 minutos.") from exc
    logs = proc.stderr.decode("utf-8", errors="replace")[-16 * 1024 * 1024:]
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
        from PIL import Image, ImageOps
        import io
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


def extract_frames(path: Path, timestamps: list[float], cfg: dict[str, Any], resolution: int) -> list[tuple[str, bytes]]:
    ffmpeg = executable("ffmpeg", cfg)
    if not ffmpeg:
        raise RuntimeError("No se encuentra ffmpeg.")
    width = max(128, min(2048, int(resolution)))
    frames: list[tuple[str, bytes]] = []
    signatures: list[tuple[int, bytes]] = []
    for stamp in timestamps:
        result = run_command([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{stamp:.3f}", "-i", str(path),
                             "-frames:v", "1", "-vf", f"scale='min({width},iw)':-2", "-q:v", "5", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"], timeout=120, output_limit=16 * 1024 * 1024)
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


def video_transcribe(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
    if not meta["has_audio"]:
        return tool_result("El vídeo no contiene una pista de audio.")
    audio = transcribe_audio(path, cfg, meta["duration_seconds"], hash_file(path))
    lines = ["Transcripción local con marcas temporales; no es diarización de hablantes.",
             f"Idioma detectado: {audio.get('language') or 'no determinado'} | Motor: {audio['transcription_backend']} | Modelo local: {audio['model']}"]
    lines.extend(f"[{format_time(item['start'])}–{format_time(item['end'])}] {item['text']}" for item in audio.get("segments", []))
    lines.append("\nSilencios detectados por FFmpeg (pueden coexistir con música o ambiente):")
    lines.extend(f"- {format_time(item['start'])}–{format_time(item['end'])}" for item in audio.get("silences", []))
    lines.append("\nClasificación de sonidos no verbales: no disponible (Whisper es reconocimiento de voz, no clasificador acústico).")
    return tool_result("\n".join(lines))


def video_info(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
    return tool_result(json.dumps(meta, ensure_ascii=False, indent=2))


def video_analyze(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
    requested_fps = float(args.get("fps", cfg["fps"]))
    resolution = int(args.get("resolution", cfg["resolution"]))
    token_budget = int(args.get("token_budget", cfg.get("token_budget", 8000)))
    maximum = min(int(args.get("max_frames", cfg["max_frames"])), int(cfg["max_frames"]))
    include_audio = args.get("include_audio", cfg.get("audio_enabled", False))
    if not isinstance(include_audio, bool):
        raise ValueError("include_audio debe ser booleano.")
    if not 512 <= token_budget <= 65536:
        raise ValueError("token_budget debe estar entre 512 y 65536 tokens.")
    maximum = budget_max_frames(token_budget, resolution, maximum)
    if requested_fps <= 0 or requested_fps > 30:
        raise ValueError("fps debe estar entre 0 y 30.")
    if not 1 <= maximum <= 48:
        raise ValueError("max_frames debe estar entre 1 y 48.")
    if not 128 <= resolution <= 2048:
        raise ValueError("resolution debe estar entre 128 y 2048 píxeles.")
    video_hash = hash_file(path)
    key = f"full|{requested_fps}|{resolution}|{maximum}|{token_budget}|{cfg['scene_threshold']}"
    cache = cache_path(video_hash, key)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if cache.is_file():
        saved = json.loads(cache.read_text(encoding="utf-8"))
        frame_paths = [Path(p) for p in saved.get("frame_paths", [])]
        if len(frame_paths) == len(saved.get("timestamps", [])) and all(p.is_file() for p in frame_paths):
            frames = [(ts, p.read_bytes()) for ts, p in zip(saved["timestamps"], frame_paths)]
            message = _summary(meta, [t for t, _ in frames], saved.get("scenes", []), video_hash, token_budget, resolution)
            if include_audio and meta["has_audio"]:
                audio = transcribe_audio(path, cfg, meta["duration_seconds"], video_hash)
                message += "\n" + _synchronized_context(audio, frames)
            elif include_audio:
                message += "\n\nEl vídeo no contiene pista de audio."
            else:
                message += "\n\nTranscripción omitida (audio_enabled/include_audio está desactivado)."
            external_subtitles = find_external_subtitles(path)
            if external_subtitles:
                message += "\n\nSubtítulos externos detectados (fuente textual local, no Whisper):"
                message += "\n" + "\n".join(
                    f"- [{format_time(item['start'])}–{format_time(item['end'])}] {item['text']}"
                    for item in external_subtitles[:200]
                )
            return tool_result(message, frames)
    scenes = _scene_times(path, cfg, 0.0, meta["duration_seconds"])
    stamps = choose_timestamps(meta["duration_seconds"], scenes, 0.0, meta["duration_seconds"], requested_fps, maximum)
    frames = extract_frames(path, stamps, cfg, resolution)
    frame_dir = CACHE_DIR / video_hash / "frames"
    frame_dir.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []
    for idx, (ts, data) in enumerate(frames):
        target = frame_dir / f"{int(round(float(ts.split(':')[-1])*1000))}_{idx:02d}.jpg"
        target.write_bytes(data)
        paths.append(str(target))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"timestamps": [t for t, _ in frames], "frame_paths": paths, "scenes": scenes,
                                 "created": time.time(), "video_hash": video_hash}, indent=2), encoding="utf-8")
    message = _summary(meta, [t for t, _ in frames], scenes, video_hash, token_budget, resolution)
    if include_audio and meta["has_audio"]:
        audio = transcribe_audio(path, cfg, meta["duration_seconds"], video_hash)
        message += "\n" + _synchronized_context(audio, frames)
    elif include_audio:
        message += "\n\nEl vídeo no contiene pista de audio."
    else:
        message += "\n\nTranscripción omitida (audio_enabled/include_audio está desactivado)."
    external_subtitles = find_external_subtitles(path)
    if external_subtitles:
        message += "\n\nSubtítulos externos detectados (fuente textual local, no Whisper):"
        message += "\n" + "\n".join(
            f"- [{format_time(item['start'])}–{format_time(item['end'])}] {item['text']}"
            for item in external_subtitles[:200]
        )
    return tool_result(message, frames)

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
    for suffix, parser in ((".srt", parse_srt), (".vtt", parse_vtt), (".ass", parse_ass)):
        candidate = path.with_suffix(suffix)
        if candidate.is_file():
            try:
                return parser(candidate.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError):
                continue
    return []


def transcribe_interval(path: Path, cfg: dict[str, Any], start: float, end: float) -> dict[str, Any]:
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
    with tempfile.TemporaryDirectory(prefix="video-detail-audio-", dir=CACHE_DIR) as temporary:
        wav_path = Path(temporary) / "interval.wav"
        run_command(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", str(path),
             "-t", f"{duration:.3f}", "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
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
        for segment in detected:
            text = str(getattr(segment, "text", "")).strip()
            if text:
                item = {"start": round(start + float(segment.start), 3),
                        "end": round(start + float(segment.end), 3),
                        "text": text, "source": "whisper"}
                if language:
                    item["language"] = language
                segments.append(item)
        del model
    segments.sort(key=lambda item: (item["start"], item["end"]))
    return {"segments": segments, "language": language,
            "transcription_backend": "faster-whisper local",
            "model": model_path.name}


def video_detail(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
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
    include_audio = args.get("include_audio", False)
    if not isinstance(include_audio, bool):
        raise ValueError("include_audio debe ser booleano.")
    if not 512 <= token_budget <= 65536:
        raise ValueError("token_budget debe estar entre 512 y 65536 tokens.")
    if not 0 < fps <= 15 or not 1 <= maximum <= 32 or not 128 <= resolution <= 2048:
        raise ValueError("fps debe ser 0–15, max_frames 1–32 y resolution 128–2048.")
    maximum = budget_max_frames(token_budget, resolution, maximum)
    scenes = _scene_times(path, cfg, start, end)
    stamps = choose_timestamps(meta["duration_seconds"], scenes, start, end, fps, maximum)
    frames = extract_frames(path, stamps, cfg, resolution)
    estimated = len(frames) * estimate_tokens_per_frame(resolution)
    subtitle_entries = [
        item for item in find_external_subtitles(path)
        if item["end"] >= start and item["start"] <= end
    ]
    interval_context = []
    if subtitle_entries:
        interval_context.append(
            "Subtítulos externos detectados (fuente textual local, no Whisper):"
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
            interval_context.append(f"No se pudo transcribir el intervalo: {exc}")
    elif include_audio:
        interval_context.append("El vídeo no contiene pista de audio.")
    msg = (f"Detalle visual del intervalo {format_time(start)}–{format_time(end)}. Se muestrearon {len(frames)} fotogramas a {fps:g} fps como máximo; no es vídeo nativo.\n"
           f"Presupuesto solicitado: {token_budget}; estimación heurística de fotogramas: {estimated} tokens (no es uso medido del modelo).\n"
           f"Cortes de escena detectados: {', '.join(format_time(t) for t in scenes[:50]) or 'ninguno'}.\n"
           "Observa las imágenes adjuntas y distingue movimiento visible de lo que no se puede inferir entre muestras.")
    if interval_context:
        msg += "\n\n" + "\n".join(interval_context)
    return tool_result(msg, frames)


def video_frame(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    path = resolve_video(str(args.get("path", "")), cfg)
    meta = get_metadata(path, cfg)
    stamp = parse_time(args.get("time", 0))
    if stamp >= meta["duration_seconds"]:
        raise ValueError(f"La marca de tiempo debe ser inferior a {meta['duration_seconds']} s.")
    resolution = int(args.get("resolution", cfg["resolution"]))
    if not 128 <= resolution <= 2048:
        raise ValueError("resolution debe estar entre 128 y 2048 píxeles.")
    frames = extract_frames(path, [stamp], cfg, resolution)
    if not frames:
        raise RuntimeError("FFmpeg no pudo extraer un fotograma en esa marca de tiempo.")
    return tool_result(f"Fotograma puntual en {frames[0][0]}; es una imagen fija, no una secuencia temporal.", frames)


def video_configure(args: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    allowed = {"fps", "resolution", "max_frames", "token_budget", "max_duration_seconds", "max_file_bytes", "scene_threshold",
               "cache_days", "audio_enabled", "ffmpeg", "ffprobe", "llama_server_url", "whisper_model_path",
               "whisper_device", "whisper_compute_type", "whisper_cpu_threads", "audio_chunk_seconds",
               "silence_threshold_db", "silence_min_seconds"}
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
    if "llama_server_url" in updates:
        try:
            parsed_url = urlsplit(str(updates["llama_server_url"]))
            safe_loopback = (parsed_url.scheme == "http" and parsed_url.hostname == "127.0.0.1"
                             and parsed_url.port is not None and parsed_url.username is None
                             and parsed_url.password is None and parsed_url.path in ("", "/")
                             and parsed_url.query == "" and parsed_url.fragment == "")
        except ValueError:
            safe_loopback = False
        if not safe_loopback:
            raise ValueError("Por seguridad, llama_server_url debe ser HTTP en 127.0.0.1 con un puerto, sin credenciales ni ruta adicional.")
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
    backend = base.replace(":8082", ":8080")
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
    modalities = props_data.get("modalities", {}) if props_data else {}
    checks["model_loaded"] = bool(raw_props.get("ok") and props_data)
    checks["vision_ready"] = modalities.get("vision") if modalities else None
    checks["native_video_advertised"] = modalities.get("video") if modalities else None
    checks["pillow_perceptual_dedup"] = _pillow_check()
    whisper_installed = importlib.util.find_spec("faster_whisper") is not None
    model_value = str(cfg.get("whisper_model_path", "")).strip()
    model_path = Path(model_value).expanduser() if model_value else None
    checks["audio"] = {
        "enabled": bool(cfg.get("audio_enabled", False)),
        "faster_whisper_installed": whisper_installed,
        "model_path_configured": bool(model_path and model_path.is_dir()),
        "model_path": str(model_path) if model_path else None,
        "device": cfg.get("whisper_device", "cpu"),
        "compute_type": cfg.get("whisper_compute_type", "int8"),
        "chunk_seconds": cfg.get("audio_chunk_seconds", 300),
        "silence_detection": "FFmpeg silencedetect",
        "non_speech_sound_classification": "not configured",
        "ready": bool(whisper_installed and model_path and model_path.is_dir()),
        "note": "Whisper se ejecuta localmente y nunca descarga modelos; Whisper y Qwen se procesan secuencialmente.",
    }
    checks["status"] = "ready" if checks["ffmpeg"].get("ok") and checks["ffprobe"].get("ok") and checks["llama_proxy"].get("ok") else "needs_setup"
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
    """Remove only expired child entries under the dedicated cache directory."""
    cutoff = time.time() - int(cfg.get("cache_days", 14)) * 86400
    removed = 0
    if not CACHE_DIR.exists():
        return 0
    for child in CACHE_DIR.iterdir():
        try:
            if child.is_symlink():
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
    {"name": "video_transcribe", "description": "Extrae el audio con FFmpeg y transcribe localmente con faster-whisper; devuelve segmentos fechados y silencios detectados. Requiere un modelo Whisper local configurado.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"name": "video_analyze", "description": "Detecta cortes, devuelve fotogramas fechados y, si include_audio/audio_enabled está activado, sincroniza la transcripción local de Whisper con los fotogramas que caen dentro de cada intervalo hablado.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "fps": {"type": "number", "description": "Cadencia objetivo de cobertura temporal (por defecto 0.2)."}, "resolution": {"type": "integer"}, "max_frames": {"type": "integer", "description": "Hasta el máximo configurado (predeterminado 8)."}, "token_budget": {"type": "integer", "description": "Presupuesto aproximado de tokens visuales (1 imagen como mínimo)."}, "include_audio": {"type": "boolean", "description": "Incluye transcripción y silencios; requiere faster-whisper y modelo local."}}, "required": ["path"]}},
    {"name": "video_detail", "description": "Muestrea un intervalo corto a más detalle; usa marcas HH:MM:SS o segundos.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "start": {"type": ["string", "number"]}, "end": {"type": ["string", "number"]}, "include_audio": {"type": "boolean", "description": "Transcribe solo el intervalo local con faster-whisper."}, "fps": {"type": "number"}, "resolution": {"type": "integer"}, "max_frames": {"type": "integer"}, "token_budget": {"type": "integer"}}, "required": ["path", "start", "end"]}},
    {"name": "video_frame", "description": "Extrae un fotograma fijo de una marca temporal y lo devuelve como imagen al modelo.", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "time": {"type": ["string", "number"]}, "resolution": {"type": "integer"}}, "required": ["path", "time"]}},
    {"name": "video_configure", "description": "Actualiza configuración local: rutas autorizadas, FFmpeg, límites visuales, Whisper local (modelo/dispositivo/chunks), audio y endpoint de comprobación.", "inputSchema": {"type": "object", "properties": {"authorized_roots": {"type": "array", "items": {"type": "string"}}, "ffmpeg": {"type": "string"}, "ffprobe": {"type": "string"}, "fps": {"type": "number"}, "resolution": {"type": "integer"}, "max_frames": {"type": "integer"}, "token_budget": {"type": "integer"}, "max_duration_seconds": {"type": "integer"}, "max_file_bytes": {"type": "integer"}, "scene_threshold": {"type": "number"}, "cache_days": {"type": "integer"}, "audio_enabled": {"type": "boolean"}, "whisper_model_path": {"type": "string", "description": "Directorio local predescargado del modelo faster-whisper; no acepta descarga automática."}, "whisper_device": {"type": "string", "enum": ["cpu", "cuda"]}, "whisper_compute_type": {"type": "string", "enum": ["int8", "int8_float16", "float16", "float32"]}, "whisper_cpu_threads": {"type": "integer"}, "audio_chunk_seconds": {"type": "integer"}, "silence_threshold_db": {"type": "number"}, "silence_min_seconds": {"type": "number"}, "llama_server_url": {"type": "string"}}}},
    {"name": "video_setup", "description": "Comprueba FFmpeg/FFprobe, endpoints locales, Pillow y disponibilidad de faster-whisper/modelo local sin cargar inferencia.", "inputSchema": {"type": "object", "properties": {}}},
]


def dispatch(name: str, args: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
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
        if name == "video_configure":
            return video_configure(args, cfg)
        if name == "video_setup":
            clean_cache(cfg)
            return video_setup(cfg)
        return mcp_error(f"Herramienta desconocida: {name}")
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        return mcp_error(str(exc))


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def main() -> None:
    # Never write logs/debug text to stdout; stdout is the MCP transport.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            method = request.get("method")
            request_id = request.get("id")
            if method == "notifications/initialized" or method == "notifications/cancelled":
                continue
            if method == "initialize":
                requested = request.get("params", {}).get("protocolVersion", "2025-03-26")
                protocol = requested if requested in {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"} else "2025-03-26"
                send({"jsonrpc": "2.0", "id": request_id, "result": {"protocolVersion": protocol,
                      "capabilities": {"tools": {"listChanged": False}}, "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                      "instructions": "Análisis local audiovisual. FFmpeg extrae fotogramas/audio con tiempos; faster-whisper es opcional, local y chunked. La transcripción solo se asocia a fotogramas con marcas temporales dentro del segmento. Sin servicios externos; Qwen recibe las imágenes por OpenCode, no vídeo nativo."}})
            elif method == "ping":
                send({"jsonrpc": "2.0", "id": request_id, "result": {}})
            elif method == "tools/list":
                send({"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOL_DEFINITIONS}})
            elif method == "tools/call":
                params = request.get("params", {})
                result = dispatch(str(params.get("name", "")), params.get("arguments") or {})
                send({"jsonrpc": "2.0", "id": request_id, "result": result})
            elif request_id is not None:
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"Método no soportado: {method}"}})
        except Exception as exc:
            if 'request_id' in locals() and request_id is not None:
                send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32603, "message": str(exc)}})
            request_id = None


if __name__ == "__main__":
    main()
