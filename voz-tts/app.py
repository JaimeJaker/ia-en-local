"""Interfaz local en español para Chatterbox Multilingual LatAm.

Variables de entorno opcionales:

- ``VOZ_SOLO_UI=1``  Modo vista previa de la interfaz: no importa ni carga el
  modelo, no usa la GPU y abre en el puerto 7861. Los botones de generar,
  guardar, renombrar y borrar no ejecutan nada en ese modo.
- ``VOZ_TAB=voces``  Abre la interfaz directamente en la pestaña «Mis voces».
"""
from __future__ import annotations

import gc
from html import escape as html_escape
import json
import logging
import os
import re
import threading
import time
import unicodedata
import uuid
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from voz_config import load_config
from tts_engine import is_cuda_oom
from voice_store import move_voice_to_trash, slugify_voice_name, voice_choices
from narration import (
    EMOTIONS,
    PAUSE_MODES,
    PROFILE_DEFAULTS,
    analyze_with_director,
    apply_lexicon,
    default_segments,
    load_preferences,
    parse_json_mapping,
    parse_segments_json,
    save_preferences,
    segments_to_json,
    split_text_exact,
    validate_local_endpoint,
)

# Configuración central compartida con lanzadores e instaladores.
CONFIG = load_config()
CACHE_DIR = Path(CONFIG["cache_dir"])
os.environ["HF_HOME"] = str(CACHE_DIR)
os.environ["TORCH_HOME"] = str(CACHE_DIR)
os.environ["PIP_CACHE_DIR"] = str(CACHE_DIR)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

# Modo vista previa de la interfaz: solo frontend, sin Chatterbox ni GPU.
SOLO_UI = os.environ.get("VOZ_SOLO_UI", "").strip().lower() in {"1", "true", "yes", "si"}
STOP_ON_BROWSER_CLOSE = os.environ.get("VOZ_STOP_ON_BROWSER_CLOSE", "").strip().lower() in {"1", "true", "yes", "si"}
OPEN_BROWSER = os.environ.get("VOZ_OPEN_BROWSER", "").strip().lower() in {"1", "true", "yes", "si"}
if STOP_ON_BROWSER_CLOSE:
    from fastapi import HTTPException, Request
# Abrir directamente la pestaña «Mis voces» cuando VOZ_TAB=voces.
OPEN_VOCES_TAB = os.environ.get("VOZ_TAB", "").strip().lower() == "voces"

import gradio as gr
from audio_output import enforce_output_retention, export_audio, normalize_lufs

if not SOLO_UI:
    import librosa
    import numpy as np
    import soundfile as sf
    import torch
    from safetensors.torch import load_file as load_safetensors

    from chatterbox.mtl_tts import ChatterboxMultilingualTTS, Conditionals
    from chatterbox.models.s3gen import S3Gen
    from chatterbox.models.t3 import T3
    from chatterbox.models.t3.modules.t3_config import T3Config
    from chatterbox.models.tokenizers import MTLTokenizer
    from chatterbox.models.voice_encoder import VoiceEncoder

MODEL_DIR = Path(CONFIG["model_dir"])
PROJECT_DIR = Path(CONFIG["project_dir"])
VOICES_DIR = PROJECT_DIR / "voces"
VOICE_TRASH_DIR = VOICES_DIR / ".papelera"
OUTPUT_DIR = PROJECT_DIR / "salidas"
PREFERENCES_PATH = PROJECT_DIR / "preferencias.json"
PREFERENCES = load_preferences(PREFERENCES_PATH)
SAMPLE_RATE = 24_000
DEFAULT_VOICE = "Voz integrada"
T3_TEXT_VOCAB_SIZE = 2454
T3_FILENAME = "t3_es_mx_latam.safetensors"
S3GEN_FILENAME = "s3gen_v3.pt"
TOKENIZER_FILENAME = "grapheme_mtl_merged_expanded_v1.json"
MAX_CHUNK_CHARS = 300
SILENCE_BETWEEN_CHUNKS_SECONDS = 0.18
GPU_LOAD_MIN_FREE_BYTES = int(float(CONFIG["gpu_load_min_gib"]) * 1024**3)
GPU_KEEP_MIN_FREE_BYTES = int(float(CONFIG["gpu_keep_min_gib"]) * 1024**3)

_MODEL: ChatterboxMultilingualTTS | None = None
_MODEL_DEVICE: str | None = None
_MODEL_LOCK = threading.RLock()
_VOICE_LOCK = threading.RLock()
_CANCEL_REQUESTED = threading.Event()
_GENERATION_ACTIVE = threading.Event()
_GENERATION_QUEUED = threading.Event()
_GENERATION_PROGRESS_LOCK = threading.RLock()
_GENERATION_PROGRESS = {
    "fraction": 0.0,
    "description": "",
    "visible": False,
}
_DIRECTOR_WAS_USED = threading.Event()
_BROWSER_CLIENTS_LOCK = threading.RLock()
_BROWSER_CLIENTS: dict[str, float] = {}
_BROWSER_CLIENTS_CLOSED: set[str] = set()
_BROWSER_LIFECYCLE_STARTED = time.monotonic()
_BROWSER_HEARTBEAT_SECONDS = 20
_BROWSER_STALE_SECONDS = 600
_BROWSER_CLOSE_GRACE_SECONDS = 8
_BROWSER_STARTUP_GRACE_SECONDS = 180

VOICES_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

GENERATION_LOG_PATH = CACHE_DIR / "voz-tts.log"
GENERATION_LOGGER = logging.getLogger("voz-tts")
GENERATION_LOGGER.setLevel(logging.INFO)
if not GENERATION_LOGGER.handlers:
    file_handler = logging.FileHandler(GENERATION_LOG_PATH, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    GENERATION_LOGGER.addHandler(file_handler)


def _required_model_files() -> tuple[Path, ...]:
    return (
        MODEL_DIR / "ve.pt",
        MODEL_DIR / T3_FILENAME,
        MODEL_DIR / S3GEN_FILENAME,
        MODEL_DIR / TOKENIZER_FILENAME,
        MODEL_DIR / "conds.pt",
    )


def _load_latam_model(device: str) -> ChatterboxMultilingualTTS:
    """Carga local basada en el cargador específico de la Space LatAm.

    El from_local genérico del paquete apunta al T3 V2 y a s3gen.pt; aquí se
    usan explícitamente el checkpoint español y S3Gen V3 de la Space/model card.
    """
    missing = [str(path) for path in _required_model_files() if not path.is_file()]
    if missing:
        raise FileNotFoundError("Faltan archivos del modelo: " + ", ".join(missing))

    # Leer pesos en CPU evita deserializar checkpoints directamente en la VRAM.
    ve = VoiceEncoder()
    ve.load_state_dict(
        torch.load(MODEL_DIR / "ve.pt", map_location="cpu", weights_only=True)
    )
    ve.to(device).eval()

    t3_config = T3Config.multilingual()
    t3_config.text_tokens_dict_size = T3_TEXT_VOCAB_SIZE
    t3 = T3(t3_config)
    t3_state = load_safetensors(MODEL_DIR / T3_FILENAME, device="cpu")
    if "model" in t3_state:
        t3_state = t3_state["model"][0]
    t3.load_state_dict(t3_state)
    t3.to(device).eval()

    s3gen = S3Gen()
    s3gen_state = torch.load(
        MODEL_DIR / S3GEN_FILENAME, map_location="cpu", weights_only=True
    )
    # La Space LatAm usa strict=False para el checkpoint s3gen_v3.pt.
    s3gen.load_state_dict(s3gen_state, strict=False)
    s3gen.to(device).eval()

    tokenizer = MTLTokenizer(str(MODEL_DIR / TOKENIZER_FILENAME))
    conds = Conditionals.load(MODEL_DIR / "conds.pt", map_location="cpu").to(device)
    return ChatterboxMultilingualTTS(
        t3=t3,
        s3gen=s3gen,
        ve=ve,
        tokenizer=tokenizer,
        device=device,
        conds=conds,
    )


def _release_model() -> None:
    global _MODEL, _MODEL_DEVICE
    _MODEL = None
    _MODEL_DEVICE = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def unload_model() -> str:
    """Libera el modelo sin cerrar la interfaz; no compite con una generación."""
    if not _MODEL_LOCK.acquire(blocking=False):
        return "Hay una carga o generación en curso. Cancélala o espera a que termine antes de liberar el modelo."
    try:
        if _GENERATION_ACTIVE.is_set():
            return "Hay una generación activa. Pulsa Cancelar y espera a que termine la frase actual."
        if _MODEL is None:
            return "El modelo ya está descargado; la interfaz sigue activa."
        previous_device = _MODEL_DEVICE or "memoria"
        _release_model()
        return f"Modelo liberado de {previous_device.upper()}; la interfaz sigue activa y lo cargará al generar otra vez."
    finally:
        _MODEL_LOCK.release()


def _device_choice() -> tuple[str, str]:
    """Elige dispositivo según VRAM utilizable, incluida la memoria ya ocupada."""
    if not torch.cuda.is_available():
        return "cpu", "CUDA no está disponible; usaré CPU."

    try:
        free_bytes, total_bytes = torch.cuda.mem_get_info()
    except Exception as exc:
        return "cpu", f"No pude consultar la VRAM ({exc}); usaré CPU."

    free_gib = free_bytes / 1024**3
    total_gib = total_bytes / 1024**3
    if _MODEL is not None and _MODEL_DEVICE == "cuda":
        if free_bytes >= GPU_KEEP_MIN_FREE_BYTES:
            return "cuda", f"GPU con {free_gib:.1f}/{total_gib:.1f} GiB libres."
        return "cpu", (
            f"Quedan {free_gib:.1f} GiB libres en GPU, insuficientes para inferencia segura; "
            "liberaré el modelo de VRAM y usaré CPU."
        )

    if free_bytes >= GPU_LOAD_MIN_FREE_BYTES:
        try:
            gpu_name = torch.cuda.get_device_name(0)
        except Exception:
            gpu_name = "GPU CUDA"
        return "cuda", f"{gpu_name}: {free_gib:.1f}/{total_gib:.1f} GiB libres."
    return "cpu", (
        f"Solo hay {free_gib:.1f}/{total_gib:.1f} GiB libres en GPU "
        f"(mínimo configurado: {GPU_LOAD_MIN_FREE_BYTES / 1024**3:.1f} GiB); usaré CPU."
    )


def _preferred_device(device_choice: str, avoid_gpu_overlap: bool) -> str | None:
    """Traduce la opción visible de la UI a una preferencia para _get_model."""
    if device_choice == "GPU (si hay VRAM)":
        return "cuda" if torch.cuda.is_available() else None
    if device_choice == "CPU":
        return "cpu"
    # Auto: si el director corrió antes, _get_model intentará dormir el proxy y comprobará la VRAM real.
    return None


def _sleep_qwen_proxy(wait: bool = True, timeout: float = 30.0) -> tuple[bool, str]:
    """Pide al proxy local que descargue llama-server antes de usar la GPU."""
    url = "http://127.0.0.1:8082/_sleep?wait=1" if wait else "http://127.0.0.1:8082/_sleep"
    request = urllib.request.Request(
        url,
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
            status = str(payload.get("status", "sleep"))
            if payload.get("backend_running"):
                return False, "Hay un backend llama-server externo aún activo."
            return True, status
    except urllib.error.URLError as exc:
        return False, f"El proxy Qwen no respondió: {exc.reason}"
    except (OSError, TimeoutError, json.JSONDecodeError) as exc:
        return False, str(exc)


def _get_model(
    progress: gr.Progress | None = None,
    preferred_device: str | None = None,
    avoid_gpu_overlap: bool = False,
) -> tuple[ChatterboxMultilingualTTS, str, str]:
    global _MODEL, _MODEL_DEVICE
    if preferred_device == "cpu":
        target_device = "cpu"
        reason = "CPU seleccionado para la generación."
    elif avoid_gpu_overlap and torch.cuda.is_available():
        try:
            free_bytes, _ = torch.cuda.mem_get_info()
        except Exception:
            free_bytes = 0
        if free_bytes < GPU_LOAD_MIN_FREE_BYTES:
            slept, sleep_status = _sleep_qwen_proxy(wait=True)
            if slept:
                reason_sleep = "Proxy Qwen detenido para liberar VRAM."
                try:
                    torch.cuda.empty_cache()
                    gc.collect()
                except Exception:
                    pass
            else:
                reason_sleep = f"No pude liberar VRAM del proxy: {sleep_status}"
            target_device, reason = _device_choice()
            reason = reason_sleep + " " + reason
        else:
            target_device, reason = _device_choice()
    else:
        target_device, reason = _device_choice()

    if _MODEL is not None and _MODEL_DEVICE != target_device:
        _release_model()

    if _MODEL is None:
        if progress:
            progress(0, desc=f"Cargando el modelo local en {target_device.upper()}…")
        try:
            _MODEL = _load_latam_model(target_device)
            _MODEL_DEVICE = target_device
        except (torch.cuda.OutOfMemoryError, RuntimeError) as exc:
            if target_device != "cuda" or not _is_cuda_oom(exc):
                raise
            _release_model()
            target_device = "cpu"
            reason = "La GPU agotó memoria al cargar el modelo; lo cargaré en CPU."
            _MODEL = _load_latam_model(target_device)
            _MODEL_DEVICE = target_device

    return _MODEL, target_device, reason


def _is_cuda_oom(exc: BaseException) -> bool:
    return is_cuda_oom(exc)


def split_text_into_chunks(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Agrupa por frases; divide por palabras solo cuando una frase es muy larga."""
    text = " ".join((text or "").split())
    if not text:
        return []

    sentences = [
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?…])\s+", text)
        if sentence.strip()
    ]
    chunks: list[str] = []
    current = ""

    def flush() -> None:
        nonlocal current
        if current:
            chunks.append(current)
            current = ""

    for sentence in sentences:
        pieces: list[str]
        if len(sentence) <= max_chars:
            pieces = [sentence]
        else:
            pieces = []
            piece = ""
            for word in sentence.split():
                if len(word) > max_chars:
                    if piece:
                        pieces.append(piece)
                        piece = ""
                    while len(word) > max_chars:
                        pieces.append(word[:max_chars])
                        word = word[max_chars:]
                if not word:
                    continue
                candidate = f"{piece} {word}".strip()
                if len(candidate) > max_chars:
                    pieces.append(piece)
                    piece = word
                else:
                    piece = candidate
            if piece:
                pieces.append(piece)

        for piece in pieces:
            candidate = f"{current} {piece}".strip()
            if current and len(candidate) > max_chars:
                flush()
                current = piece
            else:
                current = candidate
    flush()
    return chunks


def _voice_path(selection: str | None) -> Path | None:
    if not selection or selection == DEFAULT_VOICE:
        return None
    # Solo se permite seleccionar un nombre que corresponda a un WAV guardado.
    path = (VOICES_DIR / f"{selection}.wav").resolve()
    if path.parent != VOICES_DIR.resolve() or not path.is_file():
        raise gr.Error("La voz seleccionada no existe. Actualiza la lista de voces.")
    return path


def _render_chunks(
    model: ChatterboxMultilingualTTS,
    chunks: list[str],
    prompt_path: Path | None,
    exaggeration: float,
    cfg_weight: float,
    progress: gr.Progress | None,
) -> tuple[np.ndarray | None, bool, int]:
    generated: list[np.ndarray] = []
    silence = np.zeros(int(model.sr * SILENCE_BETWEEN_CHUNKS_SECONDS), dtype=np.float32)
    cancelled = False

    for index, chunk in enumerate(chunks, start=1):
        if _CANCEL_REQUESTED.is_set():
            cancelled = True
            break
        if progress:
            progress(
                (index - 1) / max(len(chunks), 1),
                desc=f"Generando frase {index} de {len(chunks)}…",
            )
        kwargs = {
            "language_id": "es",
            "exaggeration": float(exaggeration),
            "cfg_weight": float(cfg_weight),
        }
        if prompt_path is not None:
            kwargs["audio_prompt_path"] = str(prompt_path)
        wav = model.generate(chunk, **kwargs)
        generated.append(wav.detach().cpu().squeeze(0).numpy().astype(np.float32))
        if _CANCEL_REQUESTED.is_set():
            cancelled = True
            break

    if not generated:
        return None, cancelled or _CANCEL_REQUESTED.is_set(), 0

    parts: list[np.ndarray] = []
    for index, audio in enumerate(generated):
        if index:
            parts.append(silence)
        parts.append(audio)
    if progress:
        progress(1, desc="Guardando WAV parcial…" if cancelled else "Guardando WAV…")
    return np.concatenate(parts), cancelled, len(generated)


def request_cancel() -> str:
    if _GENERATION_QUEUED.is_set():
        _CANCEL_REQUESTED.set()
        _GENERATION_QUEUED.clear()
        _set_generation_progress(0, "Generación cancelada antes de iniciar")
        return "Generación en cola cancelada antes de iniciar."
    if not _GENERATION_ACTIVE.is_set():
        return "No hay una generación activa que cancelar."
    _CANCEL_REQUESTED.set()
    return "Cancelación solicitada. Se detendrá al terminar la frase TTS o la petición Qwen en curso."


def _set_generation_progress(
    fraction: float,
    description: str,
    *,
    visible: bool = True,
) -> None:
    fraction = max(0.0, min(1.0, float(fraction)))
    with _GENERATION_PROGRESS_LOCK:
        _GENERATION_PROGRESS.update(
            fraction=fraction,
            description=description,
            visible=visible,
        )


def _report_generation_progress(
    progress: gr.Progress | None,
    fraction: float,
    description: str,
) -> None:
    percentage = round(max(0.0, min(1.0, float(fraction))) * 100)
    if f"{percentage}%" not in description:
        description = f"{description} · {percentage}%"
    if progress is not None:
        progress(fraction, desc=description)
    _set_generation_progress(fraction, description)


def generation_progress_html() -> str:
    with _GENERATION_PROGRESS_LOCK:
        state = dict(_GENERATION_PROGRESS)
    if not state["visible"]:
        return ""
    percentage = round(state["fraction"] * 100)
    description = html_escape(state["description"])
    return (
        '<div class="generation-progress-content" aria-live="polite">'
        f'<div class="generation-progress-label"><span>{description}</span>'
        f"<strong>{percentage}%</strong></div>"
        f'<div class="generation-progress-track" role="progressbar" '
        f'aria-valuemin="0" aria-valuemax="100" aria-valuenow="{percentage}">'
        f'<span style="width: {percentage}%"></span></div></div>'
    )


def _finish_generation_progress() -> None:
    with _GENERATION_PROGRESS_LOCK:
        fraction = _GENERATION_PROGRESS["fraction"]
        if _GENERATION_PROGRESS["visible"] and fraction < 1:
            percentage = round(fraction * 100)
            _GENERATION_PROGRESS["description"] = f"Generación detenida · {percentage}%"


def prepare_generation_request() -> str:
    if not _GENERATION_ACTIVE.is_set():
        _CANCEL_REQUESTED.clear()
    _GENERATION_QUEUED.set()
    _set_generation_progress(0, "Esperando turno para generar audio")
    return ""


def prepare_comparison_request() -> str:
    if not _GENERATION_ACTIVE.is_set():
        _CANCEL_REQUESTED.clear()
    _GENERATION_QUEUED.set()
    _set_generation_progress(0, "", visible=False)
    return ""


def generate_speech(
    text: str,
    voice_name: str,
    exaggeration: float,
    cfg_weight: float,
    progress: gr.Progress = gr.Progress(track_tqdm=False),
):
    global _MODEL, _MODEL_DEVICE
    chunks = split_text_into_chunks(text)
    if not chunks:
        raise gr.Error("Escribe un texto para sintetizar.")

    prompt_path = _voice_path(voice_name)
    status_parts = [
        f"Texto dividido en {len(chunks)} segmento(s).",
        "Voz integrada" if prompt_path is None else f"Clonación con «{voice_name}».",
    ]

    with _MODEL_LOCK, _VOICE_LOCK:
        _CANCEL_REQUESTED.clear()
        _GENERATION_ACTIVE.set()
        try:
            model, device, device_reason = _get_model(progress)
            status_parts.append(device_reason)
            try:
                audio, cancelled, completed = _render_chunks(
                    model, chunks, prompt_path, exaggeration, cfg_weight, progress
                )
            except (torch.cuda.OutOfMemoryError, RuntimeError) as exc:
                if device != "cuda" or not _is_cuda_oom(exc):
                    raise
                if _CANCEL_REQUESTED.is_set():
                    return None, None, "Cancelada; no se guardó ningún audio."
                model = None
                _release_model()
                status_parts.append("La GPU se quedó sin memoria durante la generación; reintenté en CPU.")
                model = _load_latam_model("cpu")
                _MODEL = model
                _MODEL_DEVICE = "cpu"
                device = "cpu"
                audio, cancelled, completed = _render_chunks(
                    model, chunks, prompt_path, exaggeration, cfg_weight, progress
                )

            if audio is None:
                return None, None, "Cancelada antes de completar una frase; no se guardó ningún audio."

            output_path = _save_audio(audio, model.sr, "voz")

            if cancelled:
                status_parts.append(
                    f"Cancelada tras {completed} de {len(chunks)} frases. "
                    f"Guardé el audio parcial en `salidas/{output_path.name}`."
                )
            else:
                status_parts.append(
                    f"Terminado en {device.upper()}. Audio guardado en `salidas/{output_path.name}`."
                )
            return str(output_path), str(output_path), "\n\n".join(status_parts)
        finally:
            _GENERATION_ACTIVE.clear()
            _CANCEL_REQUESTED.clear()


def _pause_seconds(mode: str, custom: float) -> float:
    if mode == "Personalizada":
        return max(0.0, min(2.0, float(custom)))
    return PAUSE_MODES.get(mode, PAUSE_MODES["Normal"])


def _profile_values(profiles: dict, emotion: str) -> dict[str, float]:
    fallback = PROFILE_DEFAULTS.get(emotion, PROFILE_DEFAULTS["Neutral"])
    values = profiles.get(emotion, fallback) if isinstance(profiles, dict) else fallback
    clean = {}
    for key, (low, high) in {
        "exaggeration": (0.25, 2.0), "cfg_weight": (0.2, 1.0),
        "temperature": (0.2, 1.5), "speed": (0.8, 1.25),
    }.items():
        try:
            clean[key] = max(low, min(high, float(values.get(key, fallback[key]))))
        except (AttributeError, TypeError, ValueError):
            clean[key] = fallback[key]
    return clean


PROFILE_CONTROL_SPECS = (
    ("speed", "Velocidad (preserva tono)", 0.8, 1.25, 0.01),
    ("exaggeration", "Exaggeration / intensidad expresiva", 0.25, 2.0, 0.01),
    ("cfg_weight", "CFG Weight / ritmo", 0.2, 1.0, 0.01),
    ("temperature", "Temperature", 0.2, 1.5, 0.01),
)


def _profiles_from_controls(values: tuple[float, ...] | list[float]) -> dict[str, dict[str, float]]:
    expected = len(PROFILE_DEFAULTS) * len(PROFILE_CONTROL_SPECS)
    if len(values) != expected:
        raise ValueError(f"Se esperaban {expected} valores de perfil y se recibieron {len(values)}.")

    profiles = {}
    offset = 0
    for emotion in PROFILE_DEFAULTS:
        controls = {
            key: values[offset + index]
            for index, (key, _, _, _, _) in enumerate(PROFILE_CONTROL_SPECS)
        }
        profiles[emotion] = _profile_values({emotion: controls}, emotion)
        offset += len(PROFILE_CONTROL_SPECS)
    return profiles


def _fade_audio(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Rampas cortas para reducir clics en los bordes de cada frase."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1).copy()
    fade_len = min(int(sample_rate * 0.012), len(audio) // 2)
    if fade_len > 1:
        ramp = np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
        audio[:fade_len] *= ramp
        audio[-fade_len:] *= ramp[::-1]
    return audio


def _render_narration_segments(
    model: ChatterboxMultilingualTTS,
    segments: list[dict],
    prompt_path: Path | None,
    pause_mode: str,
    custom_pause: float,
    seed_value: int | None,
    progress: gr.Progress | None = None,
    repetition_penalty: float = 2.0,
    min_p: float = 0.05,
    top_p: float = 1.0,
    speaker_voice_map: dict[str, str] | None = None,
    streaming_prefix: str | None = None,
) -> tuple[np.ndarray | None, bool, int]:
    rendered: list[np.ndarray] = []
    segment_rendered: list[np.ndarray] = []
    done = 0
    cancelled = False
    total_parts = sum(max(1, len(split_text_exact(item.get("text", "")))) for item in segments)
    speaker_voice_map = speaker_voice_map or {}
    prompt_ready = False
    for segment_index, segment in enumerate(segments, start=1):
        raw_text = segment.get("text", "")
        if not isinstance(raw_text, str) or not raw_text.strip():
            continue
        emotion = segment.get("emotion", "Neutral")
        intensity = max(0.0, min(1.0, float(segment.get("intensity", 0.65))))
        exaggeration = max(0.25, min(2.0, 0.5 + (float(segment.get("exaggeration", 0.5)) - 0.5) * intensity))
        cfg_weight = max(0.2, min(1.0, float(segment.get("cfg_weight", 0.5))))
        temperature = max(0.2, min(1.5, float(segment.get("temperature", 0.8))))
        speed = max(0.8, min(1.25, float(segment.get("speed", 1.0))))
        text_parts = split_text_exact(raw_text)
        for part_index, part in enumerate(text_parts, start=1):
            if _CANCEL_REQUESTED.is_set():
                cancelled = True
                break
            if progress:
                fraction = done / max(total_parts, 1)
                percentage = round(fraction * 100)
                progress(
                    fraction,
                    desc=(
                        f"Segmento {segment_index}/{len(segments)} · {emotion} · "
                        f"frase {part_index}/{len(text_parts)} · {percentage}%"
                    ),
                )
            kwargs = {
                "language_id": "es",
                "exaggeration": exaggeration,
                "cfg_weight": cfg_weight,
                "temperature": temperature,
                "repetition_penalty": max(1.0, min(5.0, float(repetition_penalty))),
                "min_p": max(0.0, min(1.0, float(min_p))),
                "top_p": max(0.05, min(1.0, float(top_p))),
            }
            speaker = str(segment.get("speaker", "Narrador"))
            segment_prompt = _voice_path(speaker_voice_map.get(speaker)) if speaker_voice_map.get(speaker) else prompt_path
            if segment_prompt is not None and (speaker_voice_map.get(speaker) or not prompt_ready):
                kwargs["audio_prompt_path"] = str(segment_prompt)
                if not speaker_voice_map.get(speaker):
                    prompt_ready = True
            if seed_value is None:
                with torch.inference_mode():
                    wav = model.generate(part, **kwargs)
            else:
                # El modelo no acepta seed en generate(); aislamos RNG de Torch por llamada.
                with torch.random.fork_rng(devices=[torch.cuda.current_device()] if model.device == "cuda" else []):
                    torch.manual_seed(seed_value + done)
                    if model.device == "cuda":
                        torch.cuda.manual_seed_all(seed_value + done)
                    with torch.inference_mode():
                        wav = model.generate(part, **kwargs)
            audio = wav.detach().cpu().squeeze(0).numpy().astype(np.float32)
            if abs(speed - 1.0) > 0.005:
                audio = librosa.effects.time_stretch(y=audio, rate=speed).astype(np.float32)
            faded = _fade_audio(audio, model.sr)
            rendered.append(faded)
            segment_rendered.append(faded)
            done += 1
            if part_index < len(text_parts):
                rendered.append(np.zeros(int(model.sr * 0.08), dtype=np.float32))
            if _CANCEL_REQUESTED.is_set():
                cancelled = True
                break
        if segment_rendered:
            if streaming_prefix:
                _save_audio(
                    np.concatenate(segment_rendered),
                    model.sr,
                    f"{streaming_prefix}_segmento_{segment_index:03d}",
                )
            segment_rendered.clear()
        if cancelled:
            break
        is_last = segment_index == len(segments)
        if not is_last:
            # La pausa elegida por la persona controla todos los límites de segmento;
            # las sugerencias del director no pueden ignorar la preferencia de audio.
            pause = _pause_seconds(pause_mode, custom_pause)
            if pause:
                rendered.append(np.zeros(int(model.sr * pause), dtype=np.float32))

    if not rendered or done == 0:
        return None, cancelled or _CANCEL_REQUESTED.is_set(), done
    if progress:
        desc = "Uniendo audio parcial" if cancelled else "Uniendo segmentos"
        progress(0.95, desc=f"{desc} · 95%")
    return np.concatenate(rendered), cancelled, done


def _persist_ui_preferences(
    voice: str, device_choice: str, profile: str, intensity: float, narration_style: str,
    speed: float, exaggeration: float, cfg_weight: float, temperature: float,
    repetition_penalty: float, min_p: float, top_p: float,
    seed: str, pause_mode: str, custom_pause: float, director_enabled: bool,
    endpoint: str, model_name: str, release_before: bool, avoid_gpu_overlap: bool,
) -> dict:
    # Los perfiles editables solo se guardan con «Guardar perfiles»; generar audio
    # no debe sobrescribirlos con el estado accidental de los deslizadores.
    profiles = PREFERENCES.get("profiles", PROFILE_DEFAULTS)
    try:
        endpoint = validate_local_endpoint(endpoint)
    except ValueError as exc:
        if director_enabled:
            raise gr.Error(str(exc)) from exc
        # Si el director está apagado, no se persiste un endpoint inseguro/externo.
        endpoint = PREFERENCES.get("director_endpoint", "http://127.0.0.1:8080/v1/chat/completions")
    try:
        parsed_seed = int(seed) if str(seed or "").strip() else None
    except (TypeError, ValueError) as exc:
        raise gr.Error("La semilla debe ser un entero o dejarse vacía.") from exc
    current = {
        "voice": voice or DEFAULT_VOICE, "device": device_choice,
        "profile": profile, "intensity": float(intensity),
        "narration_style": narration_style, "speed": float(speed),
        "exaggeration": float(exaggeration), "cfg_weight": float(cfg_weight),
        "temperature": float(temperature), "repetition_penalty": float(repetition_penalty),
        "min_p": float(min_p), "top_p": float(top_p), "seed": parsed_seed,
        "output_format": PREFERENCES.get("output_format", "wav"),
        "normalize_output": bool(PREFERENCES.get("normalize_output", True)),
        "streaming_output": bool(PREFERENCES.get("streaming_output", False)),
        "speaker_voice_map": dict(PREFERENCES.get("speaker_voice_map", {})),
        "lexicon": dict(PREFERENCES.get("lexicon", {})),
        "pause_mode": pause_mode, "custom_pause": float(custom_pause),
        "director_enabled": bool(director_enabled), "director_endpoint": endpoint,
        "director_model": model_name, "release_tts_before_director": bool(release_before),
        "avoid_gpu_overlap": bool(avoid_gpu_overlap), "profiles": profiles,
    }
    save_preferences(PREFERENCES_PATH, current)
    PREFERENCES.clear()
    PREFERENCES.update(current)
    return current


def _safe_output_name(name: str) -> str:
    value = unicodedata.normalize("NFKC", (name or "").strip())
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", value)
    value = re.sub(r"\s+", "_", value).strip(" ._")
    if value.lower().endswith((".wav", ".mp3")):
        value = value.rsplit(".", 1)[0].rstrip(" ._")
    if not value:
        raise gr.Error("Escribe un nombre para el audio antes de generar.")
    if value.split(".", 1)[0].upper() in {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        value = f"audio_{value}"
    return value[:80].rstrip(" ._")


def _save_audio(audio: np.ndarray, sample_rate: int, prefix: str = "voz") -> str:
    """Normaliza, exporta y aplica retencion local al archivo generado."""
    if PREFERENCES.get("normalize_output", True):
        audio = normalize_lufs(audio, sample_rate, float(CONFIG["lufs_target"]))

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_format = PREFERENCES.get("output_format", "wav")
    if output_format not in {"wav", "mp3"}:
        output_format = "wav"
    output_path = OUTPUT_DIR / f"{prefix}_{timestamp}_{uuid.uuid4().hex[:8]}.{output_format}"

    try:
        export_audio(audio, sample_rate, output_path, output_format)
    except RuntimeError as exc:
        raise gr.Error(str(exc)) from exc

    _enforce_output_retention()
    GENERATION_LOGGER.info(
        "audio_saved file=%s format=%s normalized=%s",
        output_path.name,
        output_format,
        bool(PREFERENCES.get("normalize_output", True)),
    )
    return str(output_path)


def _enforce_output_retention(limit: int | None = None) -> None:
    if limit is None:
        limit = int(CONFIG["output_retention_count"])
    removed = enforce_output_retention(OUTPUT_DIR, limit)
    for path in removed:
        GENERATION_LOGGER.info("retention_deleted file=%s", path.name)


def analyze_text_for_ui(
    text: str, endpoint: str, model_name: str,
    release_before: bool = True, avoid_gpu_overlap: bool = True,
):
    if SOLO_UI:
        return "", _solo_preview_message("Analizar con el director")
    if not text or not text.strip():
        raise gr.Error("Escribe un texto para analizar.")
    try:
        endpoint = validate_local_endpoint(endpoint)
    except ValueError as exc:
        raise gr.Error(str(exc)) from exc
    current = dict(PREFERENCES)
    current["director_endpoint"] = endpoint
    current["director_model"] = model_name
    current["release_tts_before_director"] = bool(release_before)
    current["avoid_gpu_overlap"] = bool(avoid_gpu_overlap)
    save_preferences(PREFERENCES_PATH, current)
    PREFERENCES.update(current)
    # Serializa con cualquier generación y libera nuestra instancia antes de la llamada.
    with _MODEL_LOCK:
        if _GENERATION_ACTIVE.is_set():
            raise gr.Error("Espera a que termine la generación antes de analizar.")
        if release_before or avoid_gpu_overlap:
            _release_model()
        _CANCEL_REQUESTED.clear()
        _GENERATION_ACTIVE.set()
        try:
            _DIRECTOR_WAS_USED.set()
            segments = analyze_with_director(
                text, endpoint, model_name, cancel_check=_CANCEL_REQUESTED.is_set
            )
            if _CANCEL_REQUESTED.is_set():
                return "", "Análisis cancelado al terminar la solicitud Qwen actual."
            _DIRECTOR_WAS_USED.set()
        except InterruptedError as exc:
            return "", str(exc)
        except (RuntimeError, ValueError) as exc:
            raise gr.Error(str(exc)) from exc
        finally:
            _GENERATION_ACTIVE.clear()
            _CANCEL_REQUESTED.clear()
    return segments_to_json(segments), f"Análisis listo: {len(segments)} segmentos. El texto se validó carácter por carácter."


def export_segmented_json(
    text: str, profile: str, intensity: float, speed: float,
) -> str:
    if not text or not text.strip():
        raise gr.Error("Escribe texto antes de exportar segmentos.")
    segments = default_segments(
        text,
        profile if profile in EMOTIONS else "Neutral",
        float(intensity),
        PREFERENCES.get("profiles", PROFILE_DEFAULTS),
        float(speed),
    )
    lexicon = PREFERENCES.get("lexicon", {})
    for item in segments:
        item["text"] = apply_lexicon(item["text"], lexicon)
    return segments_to_json(segments)


def import_segmented_json(raw: str, original_text: str) -> tuple[str, str]:
    try:
        segments = parse_segments_json(raw, original_text)
    except (ValueError, TypeError) as exc:
        raise gr.Error(str(exc)) from exc
    return segments_to_json(segments), f"JSON importado: {len(segments)} segmentos válidos."


def import_external_manga_script(filepath: str | None) -> tuple[str, str, str]:
    if not filepath:
        raise gr.Error("Selecciona un guion JSON.")
    path = Path(filepath)
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise gr.Error(f"No pude leer el guion: {exc}") from exc

    if not isinstance(payload, dict):
        raise gr.Error("El guion debe ser un objeto JSON.")
    raw_segments = payload.get("segments")
    if isinstance(raw_segments, list):
        text = "".join(str(item.get("text", "")) for item in raw_segments)
        segments = raw_segments
    else:
        lines = payload.get("lineas") or payload.get("lines") or payload.get("guion")
        if not isinstance(lines, list):
            raise gr.Error("El JSON debe contener segments o lineas/lines/guion.")
        text_parts = []
        segments = []
        for index, line in enumerate(lines, start=1):
            if isinstance(line, str):
                line_text = line
                speaker = "Narrador"
            else:
                line_text = str(line.get("texto") or line.get("text") or "").strip()
                speaker = str(line.get("speaker") or line.get("hablante") or "Narrador")
            if line_text:
                text_parts.append(line_text)
                segments.append({
                    "text": line_text,
                    "speaker": speaker,
                    "emotion": "Neutral",
                    "intensity": 0.65,
                })
        text = "\n".join(text_parts)

    if not text.strip():
        raise gr.Error("El guion no contiene texto.")
    speakers = sorted({str(item.get("speaker") or "Narrador") for item in segments})
    preview = "\n".join(
        f"{speaker}: {item.get('text', '')}"
        for item in segments
        for speaker in [str(item.get("speaker") or "Narrador")]
    )
    return text, segments_to_json([
        item if "text" in item else {"text": str(item)}
        for item in segments
    ]), preview


def _segments_for_generation(
    text: str, manual_json: str, auto_director: bool, endpoint: str,
    model_name: str, release_before: bool, profile: str, intensity: float,
    speed: float, exaggeration: float, cfg_weight: float, temperature: float,
    pause_mode: str, custom_pause: float,
) -> tuple[list[dict], bool]:
    lexicon = PREFERENCES.get("lexicon", {})
    def _apply_segment_rules(items: list[dict]) -> list[dict]:
        for item in items:
            item["text"] = apply_lexicon(str(item.get("text", "")), lexicon)
        return items

    if auto_director:
        _DIRECTOR_WAS_USED.set()
        segments = analyze_with_director(
            text, endpoint, model_name, cancel_check=_CANCEL_REQUESTED.is_set
        )
        # La IA decide emoción/intención; los perfiles locales aportan parámetros reales,
        # no valores imaginados por el LLM. El perfil general resuelve segmentos neutrales.
        for item in segments:
            emotion = item.get("emotion", "Neutral")
            if emotion == "Neutral" and profile != "Neutral":
                emotion = profile
                item["emotion"] = emotion
            values = _profile_values(PREFERENCES.get("profiles", PROFILE_DEFAULTS), emotion)
            item["exaggeration"] = values["exaggeration"]
            item["cfg_weight"] = values["cfg_weight"]
            item["temperature"] = values["temperature"]
            item["speed"] = values["speed"]
            item["intensity"] = max(0.0, min(1.0, float(item.get("intensity", 0.65)) * float(intensity)))
        return _apply_segment_rules(segments), True
    if manual_json and manual_json.strip():
        return _apply_segment_rules(parse_segments_json(manual_json, text)), False
    segments = default_segments(
        text, profile, intensity, PREFERENCES.get("profiles", PROFILE_DEFAULTS), speed
    )
    for item in segments:
        item.update({"exaggeration": float(exaggeration), "cfg_weight": float(cfg_weight), "temperature": float(temperature)})
        item["pause_after"] = _pause_seconds(pause_mode, custom_pause)
    return _apply_segment_rules(segments), False


def generate_advanced_speech(
    text: str, output_name: str, voice_name: str, profile: str, intensity: float, narration_style: str,
    device_choice: str, speed: float, exaggeration: float, cfg_weight: float, temperature: float,
    repetition_penalty: float, min_p: float, top_p: float,
    seed: str, pause_mode: str, custom_pause: float, auto_director: bool,
    endpoint: str, director_model: str, release_before: bool, avoid_gpu_overlap: bool,
    manual_json: str, progress: gr.Progress = gr.Progress(track_tqdm=False),
    # Se mantiene por compatibilidad con la UI y las pruebas; no se persiste aquí.
    *profile_values: float,
):
    global _MODEL, _MODEL_DEVICE
    if SOLO_UI:
        return None, _solo_preview_message("Generar narración")
    _DIRECTOR_WAS_USED.clear()
    if not text or not text.strip():
        _GENERATION_QUEUED.clear()
        _set_generation_progress(0, "", visible=False)
        raise gr.Error("Escribe un texto para sintetizar.")
    try:
        output_prefix = _safe_output_name(output_name)
        settings = _persist_ui_preferences(
            voice_name, device_choice, profile, intensity, narration_style, speed, exaggeration,
            cfg_weight, temperature, repetition_penalty, min_p, top_p, seed,
            pause_mode, custom_pause, auto_director,
            endpoint, director_model, release_before, avoid_gpu_overlap,
        )
    except gr.Error:
        _GENERATION_QUEUED.clear()
        _set_generation_progress(0, "", visible=False)
        raise
    try:
        seed_value = settings["seed"]
        segments = None
        used_director = False
        with _MODEL_LOCK, _VOICE_LOCK:
            if _CANCEL_REQUESTED.is_set():
                _GENERATION_QUEUED.clear()
                _CANCEL_REQUESTED.clear()
                _set_generation_progress(0, "Generación cancelada antes de iniciar")
                return None, "Generación cancelada antes de iniciar; no se cargó Chatterbox."
            _GENERATION_QUEUED.clear()
            _GENERATION_ACTIVE.set()
            try:
                selected_profile = narration_style if narration_style in EMOTIONS and narration_style != "Libre" else profile
                if auto_director:
                    if release_before or avoid_gpu_overlap:
                        # Libera Chatterbox antes del endpoint Qwen; el TTS se carga solo después.
                        _release_model()
                    segments, used_director = _segments_for_generation(
                        text, "", True, endpoint, director_model, release_before,
                        selected_profile, intensity, speed, exaggeration, cfg_weight,
                        temperature, pause_mode, custom_pause,
                    )
                    _DIRECTOR_WAS_USED.set()
                else:
                    segments, used_director = _segments_for_generation(
                        text, manual_json, False, endpoint, director_model,
                        release_before, selected_profile, intensity, speed, exaggeration,
                        cfg_weight, temperature, pause_mode, custom_pause,
                    )
                if not segments:
                    raise gr.Error("No hay segmentos para generar.")
                if _CANCEL_REQUESTED.is_set():
                    _set_generation_progress(0, "Generación cancelada después del análisis")
                    return None, "Cancelada al terminar el análisis; no se cargó Chatterbox."
                prompt_path = _voice_path(voice_name)
                preferred_device = _preferred_device(device_choice, avoid_gpu_overlap)
                _report_generation_progress(progress, 0, "Preparando generación")

                def loading_progress(fraction: float, desc: str) -> None:
                    _report_generation_progress(progress, fraction, desc)

                model, device, reason = _get_model(
                    loading_progress,
                    preferred_device=preferred_device,
                    avoid_gpu_overlap=avoid_gpu_overlap,
                )
                try:
                    audio, cancelled, completed = _render_narration_segments(
                        model, segments, prompt_path, pause_mode, custom_pause,
                        seed_value, loading_progress, repetition_penalty, min_p, top_p,
                        PREFERENCES.get("speaker_voice_map", {}),
                        output_prefix if PREFERENCES.get("streaming_output", False) else None,
                    )
                except (torch.cuda.OutOfMemoryError, RuntimeError) as exc:
                    if device != "cuda" or not _is_cuda_oom(exc):
                        raise
                    if _CANCEL_REQUESTED.is_set():
                        _set_generation_progress(0, "Generación cancelada")
                        return None, "Cancelada; no se guardó audio."
                    model = None
                    _release_model()
                    reason += " La GPU agotó memoria; reintento completo en CPU."
                    _report_generation_progress(progress, 0, "Reiniciando generación en CPU")
                    model = _load_latam_model("cpu")
                    _MODEL, _MODEL_DEVICE = model, "cpu"
                    device = "cpu"
                    audio, cancelled, completed = _render_narration_segments(
                        model, segments, prompt_path, pause_mode, custom_pause,
                        seed_value, loading_progress, repetition_penalty, min_p, top_p,
                        PREFERENCES.get("speaker_voice_map", {}),
                        output_prefix if PREFERENCES.get("streaming_output", False) else None,
                    )
                if audio is None:
                    _set_generation_progress(0, "Generación cancelada antes de completar una frase")
                    return None, "Cancelada antes de completar una frase; no se guardó audio."
                _report_generation_progress(progress, 0.98, "Guardando WAV")
                output_path = _save_audio(audio, model.sr, output_prefix)
                _report_generation_progress(progress, 1, "Generación completada")
                state = "Audio parcial guardado" if cancelled else f"Terminado en {device.upper()}"
                director_note = " Interpretación de Qwen validada." if used_director else ""
                status = (
                    f"{state}: {completed} fragmentos de {len(segments)} segmentos. "
                    f"{reason}{director_note}\n\nArchivo: `salidas/{Path(output_path).name}`"
                )
                return output_path, status
            finally:
                _finish_generation_progress()
                _GENERATION_ACTIVE.clear()
                _CANCEL_REQUESTED.clear()
                _GENERATION_QUEUED.clear()
    except gr.Error:
        raise
    except InterruptedError as exc:
        return None, str(exc)
    except (ValueError, RuntimeError) as exc:
        raise gr.Error(str(exc)) from exc


def generate_comparison(
    text: str, voice_name: str, intensity: float,
    repetition_penalty: float, min_p: float, top_p: float,
    pause_mode: str, custom_pause: float, seed: str,
    device_choice: str, avoid_gpu_overlap: bool = False,
    progress: gr.Progress = gr.Progress(track_tqdm=False),
):
    global _MODEL, _MODEL_DEVICE
    if SOLO_UI:
        message = _solo_preview_message("Comparar perfiles")
        return None, None, None, None, message
    _DIRECTOR_WAS_USED.clear()
    if not text or not text.strip():
        _GENERATION_QUEUED.clear()
        raise gr.Error("Escribe un texto para comparar.")
    try:
        seed_value = int(seed) if str(seed or "").strip() else None
    except (TypeError, ValueError) as exc:
        _GENERATION_QUEUED.clear()
        raise gr.Error("La semilla debe ser un entero o dejarse vacia.") from exc
    profile_names = ("Neutral", "Feliz", "Triste", "Dramático")
    outputs = []
    with _MODEL_LOCK, _VOICE_LOCK:
        if _CANCEL_REQUESTED.is_set():
            _GENERATION_QUEUED.clear()
            _CANCEL_REQUESTED.clear()
            return None, None, None, None, "Comparación cancelada antes de iniciar."
        _GENERATION_QUEUED.clear()
        _GENERATION_ACTIVE.set()
        try:
            prompt_path = _voice_path(voice_name)
            preferred_device = _preferred_device(device_choice, avoid_gpu_overlap)
            model, device, reason = _get_model(
                progress,
                preferred_device=preferred_device,
                avoid_gpu_overlap=avoid_gpu_overlap,
            )
            for index, name in enumerate(profile_names):
                if _CANCEL_REQUESTED.is_set():
                    break
                profile = _profile_values(PREFERENCES.get("profiles", PROFILE_DEFAULTS), name)
                segments = default_segments(text, name, intensity, PREFERENCES.get("profiles", PROFILE_DEFAULTS), profile["speed"])
                for item in segments:
                    item.update({"exaggeration": profile["exaggeration"], "cfg_weight": profile["cfg_weight"], "temperature": profile["temperature"], "pause_after": _pause_seconds(pause_mode, custom_pause)})
                try:
                    audio, cancelled, _ = _render_narration_segments(
                        model, segments, prompt_path, pause_mode, custom_pause,
                        seed_value, progress, repetition_penalty, min_p, top_p,
                    )
                except (torch.cuda.OutOfMemoryError, RuntimeError) as exc:
                    if device != "cuda" or not _is_cuda_oom(exc):
                        raise
                    _release_model()
                    model = _load_latam_model("cpu")
                    _MODEL, _MODEL_DEVICE, device = model, "cpu", "cpu"
                    reason += " La GPU agotó memoria; continúo en CPU."
                    audio, cancelled, _ = _render_narration_segments(
                        model, segments, prompt_path, pause_mode, custom_pause,
                        seed_value, progress, repetition_penalty, min_p, top_p,
                    )
                if audio is not None:
                    outputs.append(_save_audio(audio, model.sr, f"comparacion_{name.casefold().replace(' ', '_')}"))
                if cancelled:
                    break
            padded = outputs + [None] * (4 - len(outputs))
            status = f"Comparación secuencial en {device.upper()} ({len(outputs)}/4 perfiles). {reason}"
            if _CANCEL_REQUESTED.is_set():
                status = "Comparación cancelada después del perfil/frase actual. " + status
            return (*padded[:4], status)
        finally:
            _GENERATION_ACTIVE.clear()
            _CANCEL_REQUESTED.clear()
            _GENERATION_QUEUED.clear()


def _generation_history(limit: int = 20) -> list[tuple[str, str]]:
    files = sorted(
        OUTPUT_DIR.glob("*.wav"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )[:limit]
    return [(path.name, str(path)) for path in files]


def _refresh_generation_history():
    choices = _generation_history()
    selected = choices[0][1] if choices else None
    return gr.Dropdown(choices=choices, value=selected), selected


def _voice_choices() -> list[str]:
    saved = sorted(
        path.stem
        for path in VOICES_DIR.glob("*.wav")
        if path.is_file() and not path.name.startswith(".")
    )
    return [DEFAULT_VOICE, *saved]


def _voice_dropdown_updates(
    choices: list[str], tts_value: str | None, manager_value: str | None
) -> tuple[gr.Dropdown, gr.Dropdown]:
    if tts_value not in choices:
        tts_value = choices[0]
    if manager_value not in choices:
        manager_value = choices[0]
    return (
        gr.Dropdown(
            choices=choices,
            value=tts_value,
            label="Voz",
            info="Voz integrada o una muestra guardada en «Mis voces».",
            allow_custom_value=False,
        ),
        gr.Dropdown(
            choices=choices,
            value=manager_value,
            label="Mis voces guardadas",
            allow_custom_value=False,
        ),
    )


def _slugify_voice_name(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", (name or "").strip())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    slug = re.sub(r"[^\w-]+", "_", normalized, flags=re.UNICODE).strip("._-")[:60]
    if not slug:
        raise gr.Error("Escribe un nombre válido para la voz.")
    if slug.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        slug = f"voz_{slug}"
    return slug


def save_voice(audio_path: str | None, name: str):
    if not audio_path or not Path(audio_path).is_file():
        raise gr.Error("Sube o graba primero una muestra de voz.")
    slug = _slugify_voice_name(name)
    destination = VOICES_DIR / f"{slug}.wav"

    with _VOICE_LOCK:
        if destination.exists():
            raise gr.Error("Ya existe una voz con ese nombre. Elige otro o borra la anterior.")
        try:
            audio, sample_rate = librosa.load(audio_path, sr=None, mono=True)
        except Exception as exc:
            raise gr.Error(f"No pude leer la muestra de audio: {exc}") from exc

        duration = len(audio) / float(sample_rate)
        if not 10 <= duration <= 30:
            raise gr.Error(f"La muestra dura {duration:.1f} s; debe durar entre 10 y 30 segundos.")

        audio = librosa.resample(
            audio.astype(np.float32), orig_sr=sample_rate, target_sr=SAMPLE_RATE
        )
        temporary = VOICES_DIR / f".{slug}_{uuid.uuid4().hex}.tmp.wav"
        try:
            sf.write(temporary, audio, SAMPLE_RATE, subtype="PCM_16")
            os.replace(temporary, destination)
        finally:
            if temporary.exists():
                temporary.unlink()

    choices = _voice_choices()
    status = f"Voz «{slug}» guardada ({duration:.1f} s, WAV mono a {SAMPLE_RATE} Hz)."
    tts_dropdown, manager_dropdown = _voice_dropdown_updates(choices, slug, slug)
    return str(destination), status, tts_dropdown, manager_dropdown


def preview_voice(voice_name: str | None):
    if not voice_name or voice_name == DEFAULT_VOICE:
        return None, "Selecciona una voz guardada para escucharla."
    path = (VOICES_DIR / f"{voice_name}.wav").resolve()
    if not path.is_file() or path.parent != VOICES_DIR.resolve():
        return None, "No encontré ese archivo de voz. Actualiza la lista."
    return str(path), f"Reproduciendo «{voice_name}»."


def rename_voice(voice_name: str | None, new_name: str, selected_tts_voice: str | None):
    if not voice_name or voice_name == DEFAULT_VOICE:
        raise gr.Error("Selecciona una voz guardada; la voz integrada no se puede renombrar.")

    old_path = (VOICES_DIR / f"{voice_name}.wav").resolve()
    if old_path.parent != VOICES_DIR.resolve() or not old_path.is_file():
        raise gr.Error("No encontré esa voz en la carpeta voces.")

    new_slug = _slugify_voice_name(new_name)
    new_path = (VOICES_DIR / f"{new_slug}.wav").resolve()
    if new_path.parent != VOICES_DIR.resolve():
        raise gr.Error("El nombre de la voz no es válido para un archivo local.")

    with _VOICE_LOCK:
        if old_path.name.casefold() == new_path.name.casefold():
            new_path = old_path
            actual_name = voice_name
            status = f"El nombre de la voz sigue siendo «{voice_name}»."
        else:
            if new_path.exists():
                raise gr.Error("Ya existe una voz con ese nombre. Elige otro nombre.")
            old_path.rename(new_path)
            actual_name = new_slug
            status = f"Voz renombrada de «{voice_name}» a «{actual_name}»."

    choices = _voice_choices()
    tts_value = actual_name if selected_tts_voice == voice_name else selected_tts_voice
    tts_dropdown, manager_dropdown = _voice_dropdown_updates(choices, tts_value, actual_name)
    return str(new_path), status, tts_dropdown, manager_dropdown


def delete_voice(voice_name: str | None, selected_tts_voice: str | None):
    if not voice_name or voice_name == DEFAULT_VOICE:
        raise gr.Error("Selecciona una voz guardada; la voz integrada no se puede borrar.")
    path = (VOICES_DIR / f"{voice_name}.wav").resolve()
    if path.parent != VOICES_DIR.resolve():
        raise gr.Error("La ruta de la voz no es válida.")

    trashed: Path | None = None
    with _VOICE_LOCK:
        try:
            VOICE_TRASH_DIR.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            destination = (
                VOICE_TRASH_DIR
                / f"{path.stem}_{timestamp}_{uuid.uuid4().hex[:6]}{path.suffix}"
            )
            path.replace(destination)
            trashed = destination
        except FileNotFoundError:
            # Una lista del navegador puede estar desactualizada; no lo tratamos como error.
            pass
        except OSError as exc:
            raise gr.Error(f"No pude mover la voz a la papelera local: {exc}") from exc

    choices = _voice_choices()
    tts_value = selected_tts_voice if selected_tts_voice in choices else DEFAULT_VOICE
    tts_dropdown, manager_dropdown = _voice_dropdown_updates(choices, tts_value, DEFAULT_VOICE)
    status = (
        f"Voz «{voice_name}» movida a la papelera local como `voces/.papelera/{trashed.name}`. "
        "Puedes recuperarla desde el Explorador de Windows."
        if trashed
        else f"La voz «{voice_name}» ya no estaba en disco; actualicé la lista."
    )
    return None, status, tts_dropdown, manager_dropdown


# ---------------------------------------------------------------------------
# Estética «Estudio»: solo presentación, sin efecto en la lógica.
# ---------------------------------------------------------------------------
STUDIO_CSS = """
/* Variables de color y tema */
:root {
    --studio-bg: #0b0d12;
    --studio-panel: #151820;
    --studio-panel-strong: #1b1f29;
    --studio-border: #293040;
    --studio-border-soft: #202635;
    --studio-text: #f1f4f8;
    --studio-dim: #9da7b8;
    --studio-accent: #74a9ff;
    --studio-accent-hover: #91bbff;
    --studio-accent-ink: #091426;
    --studio-danger-border: #c04a4a;
    --studio-danger-text: #ff6b6b;
    --studio-input-bg: #18181c;
}

/* Fondo y tipografía general */
body,
.gradio-container,
.gradio-container .app,
.gradio-container .main.fillable {
    background: var(--studio-bg) !important;
    font-family: "Segoe UI", "Segoe UI Variable Text", system-ui, sans-serif !important;
    color: var(--studio-text) !important;
}

/* Container flexible sin ancho fijo */
.gradio-container .fillable,
.gradio-container .app {
    max-width: none !important;
    width: 100% !important;
    margin: 0 !important;
    padding: 0 !important;
}

/* Variables del tema Gradio 6 */
.gradio-container {
    --body-text-color: var(--studio-text) !important;
    --body-text-color-subdued: var(--studio-dim) !important;
    --block-background-fill: var(--studio-panel) !important;
    --block-border-color: var(--studio-border) !important;
    --block-border-width: 1px !important;
    --block-radius: 12px !important;
    --block-shadow: none !important;
    --block-padding: 20px !important;
    --block-label-text-color: var(--studio-dim) !important;
    --block-title-text-color: var(--studio-dim) !important;
    --background-fill-primary: var(--studio-panel) !important;
    --background-fill-secondary: var(--studio-input-bg) !important;
    --border-color-primary: var(--studio-border) !important;
    --border-color-accent: var(--studio-accent) !important;
    --color-accent: var(--studio-accent) !important;
    --color-accent-fg: var(--studio-accent-ink) !important;
    --input-background-fill: var(--studio-input-bg) !important;
    --input-border-color: var(--studio-border) !important;
    --input-border-width: 1px !important;
    --input-placeholder-color: #8a8a8a !important;
    --input-shadow: none !important;
    --input-shadow-active: none !important;
    --button-primary-background-fill: var(--studio-accent) !important;
    --button-primary-background-fill-hover: var(--studio-accent-hover) !important;
    --button-primary-border-color: var(--studio-accent) !important;
    --button-primary-border-color-hover: var(--studio-accent-hover) !important;
    --button-primary-text-color: var(--studio-accent-ink) !important;
    --button-primary-text-color-hover: var(--studio-accent-ink) !important;
    --button-secondary-background-fill: transparent !important;
    --button-secondary-background-fill-hover: rgba(74, 144, 217, 0.15) !important;
    --button-secondary-border-color: var(--studio-border) !important;
    --button-secondary-border-color-hover: var(--studio-accent) !important;
    --button-secondary-text-color: var(--studio-text) !important;
    --button-secondary-text-color-hover: var(--studio-accent) !important;
    --button-cancel-background-fill: transparent !important;
    --button-cancel-background-fill-hover: rgba(192, 74, 74, 0.15) !important;
    --button-cancel-border-color: var(--studio-danger-border) !important;
    --button-cancel-border-color-hover: var(--studio-danger-border) !important;
    --button-cancel-text-color: var(--studio-danger-text) !important;
    --button-cancel-text-color-hover: var(--studio-danger-text) !important;
    --font-sans: "Segoe UI", system-ui, sans-serif !important;
    --font-mono: "Cascadia Code", "Consolas", monospace !important;
    --slider-color: var(--studio-accent) !important;
    --neutral-200: #3a3a40 !important;
}

/* Cabecera con título */
#app-shell {
    position: relative;
    width: 100%;
    max-width: 1800px;
    margin: 0 auto !important;
    padding: 0 28px 28px 28px;
    box-sizing: border-box;
    gap: 0 !important;
}

#title-block {
    position: absolute;
    top: 24px;
    left: 28px;
    z-index: 5;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    padding: 0 !important;
    margin: 0 !important;
}

.app-title {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 22px;
    font-weight: 700;
    letter-spacing: 0.1px;
    color: var(--studio-text);
    line-height: 1;
    margin: 0;
}

.app-dot {
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: var(--studio-accent);
    box-shadow: 0 0 10px rgba(74, 144, 217, 0.5);
    flex: none;
    animation: pulse 2s infinite;
}

@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.6; }
}

/* Pestañas tipo píldora */
#main-tabs [role="tablist"] {
    display: flex !important;
    justify-content: flex-end !important;
    gap: 8px !important;
    border: none !important;
    border-bottom: none !important;
    background: transparent !important;
    min-height: 68px;
    align-items: center;
    padding: 18px 0 0 0 !important;
    margin-bottom: 16px !important;
    border-bottom: 1px solid var(--studio-border-soft) !important;
}

#main-tabs [role="tab"] {
    border-radius: 999px !important;
    border: 1px solid var(--studio-border) !important;
    background: transparent !important;
    color: var(--studio-dim) !important;
    font-weight: 600 !important;
    font-size: 14px !important;
    padding: 8px 20px !important;
    box-shadow: none !important;
    transition: background 0.2s ease, color 0.2s ease, border-color 0.2s ease !important;
}

#main-tabs [role="tab"]:hover {
    color: var(--studio-text) !important;
    border-color: var(--studio-accent) !important;
}

#main-tabs [role="tab"][aria-selected="true"] {
    background: var(--studio-accent) !important;
    border-color: var(--studio-accent) !important;
    color: var(--studio-accent-ink) !important;
}

/* Tab wrapper */
#main-tabs .tab-wrapper {
    height: auto !important;
    padding-bottom: 0 !important;
}

#main-tabs .tab-container {
    height: auto !important;
    overflow: visible !important;
}

#main-tabs .tab-container:after {
    display: none !important;
}

/* Paneles de columnas */
#tts-row,
#voces-row {
    display: flex !important;
    flex-direction: row !important;
    align-items: stretch !important;
    gap: 18px !important;
    width: 100% !important;
}

#tts-main-panel,
#tts-side,
#voces-main-panel,
#voces-side {
    background: linear-gradient(145deg, var(--studio-panel), #12151c) !important;
    border: 1px solid var(--studio-border) !important;
    border-radius: 16px !important;
    padding: 18px !important;
    gap: 14px !important;
    box-shadow: 0 16px 36px rgba(0, 0, 0, 0.16) !important;
}

#tts-main-panel,
#voces-main-panel {
    flex: 1 1 auto !important;
    min-width: 0 !important;
}

#tts-side,
#voces-side {
    flex: 0 0 350px !important;
    width: 350px !important;
    max-width: 350px !important;
}

/* Texto del guion */
#script-input textarea {
    font-size: 17px !important;
    line-height: 1.6 !important;
    min-height: 320px !important;
    resize: vertical !important;
}

#script-input {
    overflow: hidden;
    border: 1px solid var(--studio-border) !important;
    border-radius: 14px !important;
    background: var(--studio-input-bg) !important;
}

#script-input textarea {
    border: none !important;
    background: transparent !important;
    padding: 22px 24px !important;
}

#script-input label,
#script-input .block-title {
    padding: 12px 16px 0 16px !important;
    color: var(--studio-dim) !important;
}

/* Reproductor de audio */
#tts-player-row {
    display: grid !important;
    grid-template-columns: minmax(0, 1fr) !important;
    gap: 16px !important;
    align-items: center !important;
    border-top: 1px solid var(--studio-border) !important;
    margin-top: 14px !important;
    padding-top: 18px !important;
}

#audio-output {
    min-width: 0 !important;
    width: 100% !important;
}

/* Sin tarjeta propia en paneles */
#tts-main-panel .block,
#tts-side .block,
#voces-main-panel .block,
#voces-side .block {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    padding: 0 !important;
}

#tts-side > .block,
#voces-side > .block {
    min-width: 0 !important;
    overflow: hidden !important;
}

/* Contenedor de formulario transparente */
#tts-main-panel .form,
#tts-side .form,
#voces-main-panel .form,
#voces-side .form {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
}

#tts-side .block:has(> button.label-wrap),
#voces-side .block:has(> button.label-wrap) {
    width: 100% !important;
    margin: 0 0 8px 0 !important;
    border: 1px solid var(--studio-border-soft) !important;
    border-radius: 12px !important;
    background: rgba(255, 255, 255, 0.018) !important;
    overflow: hidden !important;
}

#tts-side .block > button.label-wrap,
#voces-side .block > button.label-wrap {
    width: 100% !important;
    min-width: 0 !important;
    min-height: 46px;
    padding: 10px 13px !important;
    border: none !important;
    background: transparent !important;
    color: var(--studio-text) !important;
    font-weight: 700 !important;
    text-align: left !important;
    white-space: normal !important;
    overflow-wrap: anywhere;
}

#tts-side .block > button.label-wrap:hover,
#voces-side .block > button.label-wrap:hover {
    background: rgba(116, 169, 255, 0.055) !important;
}

#tts-side .block:has(> button.label-wrap) > div,
#voces-side .block:has(> button.label-wrap) > div {
    padding: 4px 13px 13px 13px !important;
}

/* Sin footer de Gradio */
footer {
    display: none !important;
}

/* Estado y texto */
#generation-status .prose,
#voice-status .prose,
.gradio-container .prose {
    color: var(--studio-dim) !important;
    font-size: 13px !important;
    line-height: 1.4 !important;
}

#generation-status {
    min-height: 42px;
    margin: 2px 0 10px 0 !important;
    padding: 10px 12px;
    border: 1px solid var(--studio-border-soft) !important;
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.018) !important;
}

#generation-status code {
    white-space: pre-wrap !important;
    overflow-wrap: anywhere !important;
}

#output-folder-path {
    margin: -4px 0 12px 0 !important;
}

#output-folder-path .prose {
    overflow-wrap: anywhere !important;
    font-size: 12px !important;
}

#generation-progress {
    margin: 0 0 12px 0 !important;
}

#generation-progress .generation-progress-content {
    padding: 10px 12px;
    border: 1px solid var(--studio-border-soft);
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.018);
}

#generation-progress .generation-progress-label {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 8px;
    color: var(--studio-text);
    font-size: 13px;
}

#generation-progress .generation-progress-label strong {
    color: var(--studio-accent);
    font-variant-numeric: tabular-nums;
}

#generation-progress .generation-progress-track {
    height: 9px;
    overflow: hidden;
    border: 1px solid var(--studio-border);
    border-radius: 999px;
    background: var(--studio-input-bg);
}

#generation-progress .generation-progress-track span {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: linear-gradient(90deg, #568de5, #82b4ff);
    transition: width 0.25s ease;
}

/* Botones principales */
#btn-generate,
#btn-save {
    background: var(--studio-accent) !important;
    border: 1px solid var(--studio-accent) !important;
    color: var(--studio-accent-ink) !important;
    font-size: 16px !important;
    font-weight: 600 !important;
    letter-spacing: 0.5px !important;
    border-radius: 12px !important;
    padding: 15px 22px !important;
    transition: all 0.2s ease !important;
    cursor: pointer !important;
}

#btn-generate:hover,
#btn-save:hover {
    background: var(--studio-accent-hover) !important;
    border-color: var(--studio-accent-hover) !important;
    transform: translateY(-1px) !important;
    box-shadow: 0 4px 12px rgba(74, 144, 217, 0.25) !important;
}

/* Botones secundarios */
.gradio-container button.secondary {
    background: transparent !important;
    border: 1px solid var(--studio-border) !important;
    color: var(--studio-text) !important;
    border-radius: 10px !important;
    transition: all 0.15s ease !important;
}

.gradio-container button.secondary:hover {
    border-color: var(--studio-accent) !important;
    color: var(--studio-accent) !important;
}

/* Botón cancelar */
.gradio-container button.stop {
    background: transparent !important;
    border: 1px solid var(--studio-danger-border) !important;
    color: var(--studio-danger-text) !important;
    border-radius: 10px !important;
    transition: background 0.15s ease !important;
}

.gradio-container button.stop:hover {
    background: rgba(192, 74, 74, 0.15) !important;
}

/* Etiquetas y títulos */
.gradio-container .block-title,
.gradio-container label {
    color: var(--studio-dim) !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    letter-spacing: 0.2px !important;
}

.gradio-container textarea,
.gradio-container input[type="text"],
.gradio-container select {
    background: var(--studio-input-bg) !important;
    color: var(--studio-text) !important;
    border: 1px solid var(--studio-border) !important;
    border-radius: 8px !important;
}

.gradio-container textarea:focus,
.gradio-container input[type="text"]:focus,
.gradio-container select:focus {
    border-color: var(--studio-accent) !important;
    box-shadow: none !important;
}

.gradio-container ul[role="listbox"] {
    background: var(--studio-input-bg) !important;
    color: var(--studio-text) !important;
    border: 1px solid var(--studio-border) !important;
    border-radius: 10px !important;
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.4) !important;
    padding: 5px !important;
}

.gradio-container ul[role="listbox"] > li[role="option"] {
    color: var(--studio-text) !important;
    border-radius: 6px !important;
    transition: background 0.12s ease !important;
}

.gradio-container ul[role="listbox"] > li[role="option"]:hover,
.gradio-container ul[role="listbox"] > li[role="option"].selected {
    background: rgba(116, 169, 255, 0.16) !important;
    color: var(--studio-text) !important;
}

.gradio-container textarea::placeholder,
.gradio-container input::placeholder {
    color: #7a7a7a !important;
}

.gradio-container input[type="range"] {
    accent-color: var(--studio-accent) !important;
}

/* Waveform de audio */
.gradio-container waveform,
.gradio-container audio-player,
.gradio-container gradio-audio {
    --waveform-base-color: #596176 !important;
    --waveform-progress-color: var(--studio-accent) !important;
    --range-track-color: #596176 !important;
    --range-track-fill-color: var(--studio-accent) !important;
    --border-color-accent: var(--studio-accent) !important;
}

#audio-output,
#tts-player-row audio-player,
#tts-player-row gradio-audio {
    min-height: 92px !important;
    width: 100% !important;
    opacity: 1 !important;
}

#tts-player-row audio-player {
    color-scheme: dark;
    --color-range-track: #3a3a40 !important;
    --color-range-track-fill: var(--studio-accent) !important;
}

/* Responsive: pantallas medianas y grandes */
@media (max-width: 1600px) {
    #tts-side,
    #voces-side {
        flex: 0 0 320px !important;
        width: 320px !important;
        max-width: 320px !important;
    }
}

@media (max-width: 1400px) {
    #tts-row,
    #voces-row {
        flex-direction: column !important;
    }

    #tts-side,
    #voces-side {
        flex: 1 1 auto !important;
        width: 100% !important;
        max-width: none !important;
    }
}

@media (max-width: 1100px) {
    #app-shell {
        padding: 20px 16px 20px 16px !important;
    }

    #title-block {
        position: static !important;
        margin: 0 0 16px 0 !important;
    }

    #main-tabs [role="tablist"] {
        padding-top: 0 !important;
        justify-content: flex-start !important;
    }
}

@media (max-width: 768px) {
    .app-title {
        font-size: 20px !important;
    }
    
    #main-tabs [role="tablist"] {
        padding: 28px 16px 0 16px !important;
        justify-content: center !important;
    }
    
    #main-tabs [role="tab"] {
        padding: 6px 16px !important;
        font-size: 13px !important;
    }
    
    #tts-side,
    #voces-side {
        width: 100% !important;
        max-width: none !important;
    }
    
    #tts-main-panel,
    #voces-main-panel {
        padding: 16px !important;
    }
}
"""


def profile_controls(profile: str):
    values = _profile_values(PREFERENCES.get("profiles", PROFILE_DEFAULTS), profile)
    return values["speed"], values["exaggeration"], values["cfg_weight"], values["temperature"]


def save_output_preferences(output_format: str, normalize_output: bool) -> str:
    current = dict(PREFERENCES)
    current["output_format"] = output_format if output_format in {"wav", "mp3"} else "wav"
    current["normalize_output"] = bool(normalize_output)
    save_preferences(PREFERENCES_PATH, current)
    PREFERENCES.clear()
    PREFERENCES.update(current)
    format_label = "MP3" if current["output_format"] == "mp3" else "WAV"
    loudness_label = "LUFS −16 normalizado" if current["normalize_output"] else "LUFS sin normalizar"
    GENERATION_LOGGER.info("output_preferences format=%s normalized=%s", format_label, current["normalize_output"])
    return f"Exportación: {format_label}. {loudness_label}."


def save_phase2_preferences(streaming_output: bool, lexicon_json: str, speaker_map_json: str) -> str:
    try:
        lexicon = parse_json_mapping(lexicon_json, "El léxico")
        speaker_map = parse_json_mapping(speaker_map_json, "Las voces por hablante")
    except ValueError as exc:
        raise gr.Error(str(exc)) from exc
    current = dict(PREFERENCES)
    current["streaming_output"] = bool(streaming_output)
    current["lexicon"] = lexicon
    current["speaker_voice_map"] = speaker_map
    save_preferences(PREFERENCES_PATH, current)
    PREFERENCES.clear()
    PREFERENCES.update(current)
    GENERATION_LOGGER.info(
        "phase2_preferences streaming=%s lexicon_entries=%d speaker_mappings=%d",
        bool(streaming_output), len(lexicon), len(speaker_map),
    )
    return f"Configuración segmentada guardada: {len(lexicon)} sustituciones y {len(speaker_map)} voces por hablante."


def save_chapter_queue(raw: str) -> str:
    chapters = [chapter.strip() for chapter in re.split(r"\n\s*\n", raw or "") if chapter.strip()]
    if not chapters:
        raise gr.Error("Escribe al menos un capítulo separado por una línea en blanco.")
    current = dict(PREFERENCES)
    current["chapter_queue"] = chapters[:100]
    save_preferences(PREFERENCES_PATH, current)
    PREFERENCES.clear()
    PREFERENCES.update(current)
    GENERATION_LOGGER.info("chapter_queue_saved chapters=%d", len(chapters))
    return f"Cola preparada con {len(chapters)} capítulos."


def generate_saved_chapter_queue(progress: gr.Progress = gr.Progress(track_tqdm=False)):
    if SOLO_UI:
        return _solo_preview_message("Procesar cola de capítulos")
    chapters = PREFERENCES.get("chapter_queue", [])
    if not chapters:
        raise gr.Error("Guarda primero una cola de capítulos.")
    voice_name = PREFERENCES.get("voice", DEFAULT_VOICE)
    prompt_path = _voice_path(voice_name)
    profile = PREFERENCES.get("profile", "Neutral")
    intensity = float(PREFERENCES.get("intensity", 0.65))
    outputs = []
    with _MODEL_LOCK, _VOICE_LOCK:
        _GENERATION_ACTIVE.set()
        try:
            preferred_device = _preferred_device(
                PREFERENCES.get("device", "Auto (recomendado)"),
                bool(PREFERENCES.get("avoid_gpu_overlap", False)),
            )
            model, device, reason = _get_model(
                progress,
                preferred_device=preferred_device,
                avoid_gpu_overlap=bool(PREFERENCES.get("avoid_gpu_overlap", False)),
            )
            for index, chapter in enumerate(chapters, start=1):
                if _CANCEL_REQUESTED.is_set():
                    break
                segments = default_segments(
                    apply_lexicon(chapter, PREFERENCES.get("lexicon", {})),
                    profile,
                    intensity,
                    PREFERENCES.get("profiles", PROFILE_DEFAULTS),
                    PREFERENCES.get("speed", 1.0),
                )
                for item in segments:
                    item["pause_after"] = _pause_seconds(
                        PREFERENCES.get("pause_mode", "Normal"),
                        float(PREFERENCES.get("custom_pause", 0.22)),
                    )
                audio, cancelled, _ = _render_narration_segments(
                    model, segments, prompt_path,
                    PREFERENCES.get("pause_mode", "Normal"),
                    float(PREFERENCES.get("custom_pause", 0.22)),
                    PREFERENCES.get("seed"),
                    progress,
                    float(PREFERENCES.get("repetition_penalty", 2.0)),
                    float(PREFERENCES.get("min_p", 0.05)),
                    float(PREFERENCES.get("top_p", 1.0)),
                    PREFERENCES.get("speaker_voice_map", {}),
                    f"capitulo_{index:03d}" if PREFERENCES.get("streaming_output", False) else None,
                )
                if audio is not None:
                    outputs.append(_save_audio(audio, model.sr, f"capitulo_{index:03d}"))
                if cancelled:
                    break
        finally:
            _GENERATION_ACTIVE.clear()
            _CANCEL_REQUESTED.clear()
    GENERATION_LOGGER.info("chapter_queue_completed chapters=%d", len(outputs))
    if not outputs:
        return "Cola cancelada; no se guardó ningún capítulo."
    return f"Cola completada: {len(outputs)} capítulos guardados en salidas/."


def save_profile_editor(*values: float) -> str:
    try:
        profiles = _profiles_from_controls(values)
        current = dict(PREFERENCES)
        current["profiles"] = profiles
        save_preferences(PREFERENCES_PATH, current)
        PREFERENCES.update(current)
        return "Perfiles guardados en preferencias.json."
    except ValueError as exc:
        raise gr.Error(f"Configuración de perfiles inválida: {exc}") from exc


def restore_recommended_profiles(selected_profile: str = "Neutral") -> tuple[float | str, ...]:
    """Restaura los 48 deslizadores y aplica el perfil seleccionado a los controles."""
    profiles = {name: dict(values) for name, values in PROFILE_DEFAULTS.items()}
    current = dict(PREFERENCES)
    current["profiles"] = profiles
    save_preferences(PREFERENCES_PATH, current)
    PREFERENCES.update(current)
    flat_values = [
        profiles[emotion][key]
        for emotion in PROFILE_DEFAULTS
        for key, _, _, _, _ in PROFILE_CONTROL_SPECS
    ]
    active_name = selected_profile if selected_profile in PROFILE_DEFAULTS else "Neutral"
    active = profiles[active_name]
    return (
        *flat_values,
        "Perfiles restaurados a los valores recomendados y guardados en preferencias.json.",
        active["speed"],
        active["exaggeration"],
        active["cfg_weight"],
        active["temperature"],
    )


BROWSER_LIFECYCLE_HEAD = """
<script>
(() => {
  const clientId = (window.crypto && crypto.randomUUID)
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}-${Math.random().toString(16).slice(2)}`;
  const base = "/_voz_lifecycle/";
  let timer = null;
  let active = false;
  let closed = false;
  const payload = () => JSON.stringify({client_id: clientId});
  function heartbeat() {
    if (!active || closed) return;
    fetch(base + "heartbeat", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: payload(), credentials: "same-origin", cache: "no-store"
    }).catch(() => {});
  }
  function start() {
    // Permite reactivar el latido al volver desde la caché de retroceso (bfcache).
    closed = false;
    if (active) {
      heartbeat();
      return;
    }
    active = true;
    heartbeat();
    timer = window.setInterval(heartbeat, 20000);
  }
  function stop() {
    if (closed) return;
    closed = true;
    if (active) {
      active = false;
      if (timer !== null) window.clearInterval(timer);
      timer = null;
      if (navigator.sendBeacon) {
        navigator.sendBeacon(base + "bye", new Blob([payload()], {type: "text/plain;charset=UTF-8"}));
      } else {
        fetch(base + "bye", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: payload(), credentials: "same-origin", keepalive: true
        }).catch(() => {});
      }
    }
  }
  // Solo cerramos cuando la página se abandona de verdad. Cambiar de pestaña,
  // minimizar o pasar a segundo plano no debe apagar el servidor.
  window.addEventListener("beforeunload", stop);
  window.addEventListener("unload", stop);
  window.addEventListener("pagehide", (event) => {
    // Si el navegador guarda la página en bfcache no enviamos "bye": al volver
    // se reanuda el latido con el mismo client_id.
    if (!event.persisted) stop();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) start();
  });
  start();
})();
</script>
"""


async def _browser_heartbeat(request: Request):
    origin = request.headers.get("origin")
    if origin and origin not in {"http://127.0.0.1:7860", "http://localhost:7860"}:
        raise HTTPException(status_code=403, detail="Origen local no autorizado.")
    try:
        payload = json.loads((await request.body()).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Se esperaba JSON con client_id.")
    client_id = str(payload.get("client_id", "")) if isinstance(payload, dict) else ""
    if not re.fullmatch(r"[A-Fa-f0-9-]{20,64}", client_id):
        raise HTTPException(status_code=400, detail="client_id inválido.")
    with _BROWSER_CLIENTS_LOCK:
        # Si el cliente estaba en el conjunto de "cerrados", lo removemos (vuelve a conectarse)
        _BROWSER_CLIENTS_CLOSED.discard(client_id)
        _BROWSER_CLIENTS[client_id] = time.monotonic()
    return {"ok": True}


async def _browser_bye(request: Request):
    origin = request.headers.get("origin")
    if origin and origin not in {"http://127.0.0.1:7860", "http://localhost:7860"}:
        raise HTTPException(status_code=403, detail="Origen local no autorizado.")
    try:
        payload = json.loads((await request.body()).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Se esperaba JSON con client_id.")
    client_id = str(payload.get("client_id", "")) if isinstance(payload, dict) else ""
    if not re.fullmatch(r"[A-Fa-f0-9-]{20,64}", client_id):
        raise HTTPException(status_code=400, detail="client_id inválido.")
    with _BROWSER_CLIENTS_LOCK:
        _BROWSER_CLIENTS.pop(client_id, None)
        _BROWSER_CLIENTS_CLOSED.add(client_id)
    return {"ok": True}


def _watch_browser_clients() -> None:
    empty_since: float | None = None
    while True:
        now = time.monotonic()
        with _BROWSER_CLIENTS_LOCK:
            stale = [client for client, last_seen in _BROWSER_CLIENTS.items() if now - last_seen > _BROWSER_STALE_SECONDS]
            for client in stale:
                _BROWSER_CLIENTS.pop(client, None)
                _BROWSER_CLIENTS_CLOSED.discard(client)
            has_active_clients = bool(_BROWSER_CLIENTS)
            total_known_clients = len(_BROWSER_CLIENTS) + len(_BROWSER_CLIENTS_CLOSED)
            has_seen_client = total_known_clients > 0
        # Si hay clientes activos o generación en curso, reiniciar contador
        if has_active_clients or _GENERATION_ACTIVE.is_set():
            empty_since = None
        elif has_seen_client and not has_active_clients:
            # Clientes fueron vistos pero el heartbeat se detuvo; esperar un poco por el bye explícito
            if empty_since is None:
                empty_since = now
            elif now - empty_since >= _BROWSER_CLOSE_GRACE_SECONDS:
                print("No quedan pestañas activas de Voz. Cerrando el servidor local.", flush=True)
                try:
                    demo.close(verbose=False)
                finally:
                    pid_file = CACHE_DIR / "voz-tts-server.pid"
                    try:
                        if pid_file.read_text(encoding="ascii").strip() == str(os.getpid()):
                            pid_file.unlink()
                    except OSError:
                        pass
                return
        elif not has_seen_client and now - _BROWSER_LIFECYCLE_STARTED >= _BROWSER_STARTUP_GRACE_SECONDS:
            # Nunca se vio un cliente activo después de startup; detener
            print("No se detectó ninguna pestaña activa de Voz. Cerrando el servidor local.", flush=True)
            try:
                demo.close(verbose=False)
            finally:
                pid_file = CACHE_DIR / "voz-tts-server.pid"
                try:
                    if pid_file.read_text(encoding="ascii").strip() == str(os.getpid()):
                        pid_file.unlink()
                except OSError:
                    pass
            return
        time.sleep(1)


def _solo_preview_message(what: str) -> str:
    return (
        f"Modo vista previa (VOZ_SOLO_UI=1): «{what}» no ejecuta nada. "
        "El modelo no está cargado y no se usará la GPU."
    )


def build_demo() -> gr.Blocks:
    initial_voices = _voice_choices()
    with gr.Blocks(
        title="Voz local — Chatterbox LatAm",
        fill_width=True,
    ) as demo:
        with gr.Column(elem_id="app-shell"):
            gr.Markdown(
                '<div class="app-title"><span class="app-dot"></span>Voz local</div>',
                elem_id="title-block",
            )
            with gr.Tabs(
                elem_id="main-tabs",
                selected="tab-voces" if OPEN_VOCES_TAB else None,
            ):
                with gr.Tab("Texto a voz", id="tab-tts"):
                    with gr.Row(elem_id="tts-row"):
                        with gr.Column(elem_id="tts-main-panel"):
                            script_input = gr.Textbox(
                                label="Guion",
                                elem_id="script-input",
                                placeholder="Escribe o pega aquí el texto que quieres escuchar…",
                                value="¡Hola! Esta voz genera español latinoamericano de forma local.",
                                lines=12,
                            )
                            output_name = gr.Textbox(
                                label="Nombre del audio WAV",
                                value="narracion",
                                placeholder="Ej.: cuento_de_terror",
                                max_lines=1,
                            )
                            gr.Markdown(
                                f"**Carpeta local de audios:** `{OUTPUT_DIR}`",
                                elem_id="output-folder-path",
                            )
                            with gr.Row(elem_id="tts-player-row"):
                                audio_output = gr.Audio(
                                    label="Escuchar audio generado",
                                    elem_id="audio-output",
                                    type="filepath",
                                    format="wav",
                                    interactive=False,
                                    editable=False,
                                    autoplay=False,
                                    buttons=["download"],
                                    value=next(
                                        (str(path) for path in sorted(
                                            OUTPUT_DIR.glob("*.wav"),
                                            key=lambda item: item.stat().st_mtime,
                                            reverse=True,
                                        )),
                                        None,
                                    ),
                                )
                            with gr.Accordion("Resultados de comparación", open=False):
                                with gr.Row():
                                    compare_neutral = gr.Audio(label="Neutral", type="filepath", format="wav", interactive=False, editable=False)
                                    compare_happy = gr.Audio(label="Feliz", type="filepath", format="wav", interactive=False, editable=False)
                                with gr.Row():
                                    compare_sad = gr.Audio(label="Triste", type="filepath", format="wav", interactive=False, editable=False)
                                    compare_dramatic = gr.Audio(label="Dramático", type="filepath", format="wav", interactive=False, editable=False)
                            with gr.Row():
                                history_button = gr.Button("Actualizar historial")
                            history_choices = _generation_history()
                            history_initial = history_choices[0][1] if history_choices else None
                            history_selector = gr.Dropdown(
                                choices=history_choices,
                                value=history_initial,
                                label="Generaciones recientes",
                                elem_id="history-selector",
                                interactive=True,
                                allow_custom_value=False,
                            )
                        with gr.Column(elem_id="tts-side"):
                            with gr.Accordion("Generación", open=True):
                                device_selector = gr.Dropdown(
                                    choices=["Auto (recomendado)", "GPU (si hay VRAM)", "CPU"],
                                    value=PREFERENCES.get("device", "Auto (recomendado)"),
                                    label="Dispositivo de generación",
                                    info=(
                                        "Auto usa GPU con al menos 4.5 GiB libres (o reutiliza el modelo "
                                        "cargado con 1.2 GiB); si no, usa CPU. Evitar compartir GPU con "
                                        "Qwen también puede hacer que use CPU."
                                    ),
                                    elem_id="generation-device-selector",
                                )
                                generation_status = gr.Markdown(
                                    "Auto selecciona GPU o CPU según la VRAM disponible.",
                                    elem_id="generation-status",
                                )
                                generation_progress = gr.HTML(
                                    value="",
                                    elem_id="generation-progress",
                                )
                                cancel_feedback = gr.Markdown(elem_id="cancel-feedback")
                                generate_button = gr.Button("Generar voz", variant="primary", elem_id="btn-generate")
                                compare_button = gr.Button("Comparar Neutral / Feliz / Triste / Dramático")
                                cancel_button = gr.Button("Cancelar", variant="stop", elem_id="btn-cancel")
                                unload_button = gr.Button("Liberar modelo / VRAM", elem_id="btn-unload")
                            with gr.Accordion("Voz", open=True):
                                voice_selector = gr.Dropdown(
                                    choices=initial_voices,
                                    value=PREFERENCES.get("voice") if PREFERENCES.get("voice") in initial_voices else initial_voices[0],
                                    label="Voz existente o clonada",
                                    info="Para crear, escuchar y administrar referencias, usa la pestaña «Mis voces».",
                                    allow_custom_value=False,
                                )
                            with gr.Accordion("Interpretación", open=True):
                                profile_selector = gr.Dropdown(
                                    choices=list(EMOTIONS), value=PREFERENCES.get("profile", "Neutral"),
                                    label="Perfil emocional / narrativo",
                                )
                                intensity = gr.Slider(0, 1, step=0.05, value=PREFERENCES.get("intensity", 0.65), label="Intensidad del perfil", info="Escala la fuerza de exaggeration; no asigna una emoción nativa.")
                                narration_style = gr.Dropdown(
                                    choices=["Libre", "Narrador de documentales", "Narrador de cuentos"],
                                    value=PREFERENCES.get("narration_style", "Libre"), label="Estilo de narración",
                                )
                            with gr.Accordion("Configuración de audio", open=False):
                                speed = gr.Slider(0.8, 1.25, step=0.05, value=PREFERENCES.get("speed", 1.0), label="Velocidad (preserva tono)")
                                exaggeration = gr.Slider(0.25, 2.0, step=0.05, value=PREFERENCES.get("exaggeration", 0.5), label="Exaggeration / intensidad expresiva")
                                cfg_weight = gr.Slider(0.2, 1.0, step=0.05, value=PREFERENCES.get("cfg_weight", 0.5), label="CFG Weight / ritmo")
                                temperature = gr.Slider(0.2, 1.5, step=0.05, value=PREFERENCES.get("temperature", 0.8), label="Temperature")
                                repetition_penalty = gr.Slider(1.0, 5.0, step=0.1, value=PREFERENCES.get("repetition_penalty", 2.0), label="Repetition penalty")
                                min_p = gr.Slider(0.0, 1.0, step=0.01, value=PREFERENCES.get("min_p", 0.05), label="Min P")
                                top_p = gr.Slider(0.05, 1.0, step=0.01, value=PREFERENCES.get("top_p", 1.0), label="Top P")
                                seed = gr.Textbox(value="" if PREFERENCES.get("seed") is None else str(PREFERENCES["seed"]), label="Semilla (opcional)", placeholder="Vacía = aleatoria")
                                pause_mode = gr.Dropdown(choices=[*PAUSE_MODES, "Personalizada"], value=PREFERENCES.get("pause_mode", "Normal"), label="Pausa entre segmentos")
                                custom_pause = gr.Slider(0, 2, step=0.05, value=PREFERENCES.get("custom_pause", 0.22), label="Pausa personalizada (segundos)")
                                output_format = gr.Dropdown(
                                    choices=["wav", "mp3"], value=PREFERENCES.get("output_format", "wav"),
                                    label="Formato de exportación",
                                )
                                normalize_output = gr.Checkbox(
                                    value=PREFERENCES.get("normalize_output", True),
                                    label="Normalizar volumen a LUFS −16",
                                )
                                output_preferences_status = gr.Markdown()
                                streaming_output = gr.Checkbox(
                                    value=PREFERENCES.get("streaming_output", False),
                                    label="Guardar también cada segmento como WAV/MP3",
                                )
                                lexicon_editor = gr.Textbox(
                                    value=json.dumps(PREFERENCES.get("lexicon", {}), ensure_ascii=False, indent=2),
                                    label="Léxico de pronunciación (JSON)",
                                    lines=4,
                                    placeholder='{"AI":"I A","Qwen":"Cuén"}',
                                )
                                speaker_voice_editor = gr.Textbox(
                                    value=json.dumps(PREFERENCES.get("speaker_voice_map", {}), ensure_ascii=False, indent=2),
                                    label="Voz por hablante (JSON)",
                                    lines=3,
                                    placeholder='{"Narrador":"voz_de_narrador","Ana":"mi_voz"}',
                                )
                                phase2_preferences_status = gr.Markdown()
                                save_phase2_button = gr.Button("Guardar configuración segmentada")
                                segmented_json_editor = gr.Textbox(
                                    value="", label="JSON segmentado",
                                    lines=8, placeholder='{"segments":[{"text":"Hola.","...}]}',
                                )
                                segmented_json_status = gr.Markdown()
                                with gr.Row():
                                    export_segments_button = gr.Button("Exportar JSON")
                                    import_segments_button = gr.Button("Importar JSON")
                                chapter_queue_editor = gr.Textbox(
                                    value="\n\n".join(PREFERENCES.get("chapter_queue", [])),
                                    label="Cola de capítulos (separa con una línea en blanco)",
                                    lines=6,
                                )
                                chapter_queue_status = gr.Markdown()
                                save_chapter_queue_button = gr.Button("Guardar cola de capítulos")
                                generate_chapter_queue_button = gr.Button("Procesar cola guardada", variant="primary")
                                external_script_file = gr.File(
                                    label="Cargar guion externo JSON",
                                    file_types=[".json"],
                                    type="filepath",
                                )
                                external_script_preview = gr.Textbox(
                                    label="Vista previa de hablantes",
                                    lines=6,
                                    interactive=False,
                                )
                                import_external_script_button = gr.Button("Importar guion multi-hablante")
                                gr.Markdown("**CFG, exaggeration, temperature, repetition penalty, min_p y top_p** son parámetros reales de esta variante. No hay control nativo de emoción ni de velocidad; la velocidad se ajusta después con estiramiento temporal y puede afectar la naturalidad.")
                            auto_director = gr.State(False)
                            director_endpoint = gr.State(
                                PREFERENCES.get(
                                    "director_endpoint",
                                    "http://127.0.0.1:8080/v1/chat/completions",
                                )
                            )
                            director_model = gr.State(PREFERENCES.get("director_model", "qwen4"))
                            release_before = gr.State(True)
                            avoid_gpu_overlap = gr.Checkbox(
                                value=PREFERENCES.get("avoid_gpu_overlap", False),
                                label="Evitar solapamiento GPU con Qwen",
                                info="Si queda poca VRAM, pide al proxy local que duerma llama-server.",
                            )
                            manual_segments = gr.State("")
                            with gr.Accordion("Perfiles editables", open=False):
                                profile_sliders = []
                                saved_profiles = PREFERENCES.get("profiles", PROFILE_DEFAULTS)
                                for emotion in PROFILE_DEFAULTS:
                                    values = _profile_values(saved_profiles, emotion)
                                    with gr.Accordion(emotion, open=False):
                                        for key, label, low, high, step in PROFILE_CONTROL_SPECS:
                                            profile_sliders.append(
                                                gr.Slider(
                                                    low,
                                                    high,
                                                    step=step,
                                                    value=values[key],
                                                    label=label,
                                                )
                                            )
                                save_profiles_button = gr.Button("Guardar perfiles")
                                restore_profiles_button = gr.Button("Restaurar recomendados")
                                profiles_status = gr.Markdown()

                    profile_selector.change(
                        fn=profile_controls,
                        inputs=[profile_selector],
                        outputs=[speed, exaggeration, cfg_weight, temperature],
                        queue=False,
                    )
                    output_format.change(
                        fn=save_output_preferences,
                        inputs=[output_format, normalize_output],
                        outputs=[output_preferences_status],
                        queue=False,
                    )
                    normalize_output.change(
                        fn=save_output_preferences,
                        inputs=[output_format, normalize_output],
                        outputs=[output_preferences_status],
                        queue=False,
                    )
                    history_button.click(
                        fn=_refresh_generation_history,
                        outputs=[history_selector, audio_output],
                        queue=False,
                    )
                    history_selector.change(
                        fn=lambda audio_path: audio_path,
                        inputs=[history_selector],
                        outputs=[audio_output],
                        queue=False,
                    )
                    if SOLO_UI:
                        generate_button.click(
                            fn=lambda: "",
                            outputs=[cancel_feedback],
                            queue=False,
                            show_progress="hidden",
                        )
                        compare_button.click(
                            fn=lambda: "",
                            outputs=[cancel_feedback],
                            queue=False,
                            show_progress="hidden",
                        )
                        generate_button.click(
                            fn=lambda: (None, _solo_preview_message("Generar narración")),
                            outputs=[audio_output, generation_status],
                            queue=False, show_progress="hidden",
                        )
                        compare_button.click(
                            fn=lambda: (None, None, None, None, _solo_preview_message("Comparar perfiles")),
                            outputs=[compare_neutral, compare_happy, compare_sad, compare_dramatic, generation_status],
                            queue=False, show_progress="hidden",
                        )
                        save_profiles_button.click(
                            fn=lambda *values: _solo_preview_message("Guardar perfiles"),
                            inputs=profile_sliders, outputs=[profiles_status], queue=False,
                        )
                        restore_profiles_button.click(
                            fn=lambda: (
                                *[gr.update() for _ in profile_sliders],
                                _solo_preview_message("Restaurar perfiles"),
                                gr.update(), gr.update(), gr.update(), gr.update(),
                            ),
                            outputs=[
                                *profile_sliders, profiles_status,
                                speed, exaggeration, cfg_weight, temperature,
                            ],
                            queue=False, show_progress="hidden",
                        )
                        cancel_button.click(fn=lambda: _solo_preview_message("Cancelar"), outputs=[generation_status], queue=False, show_progress="hidden")
                        unload_button.click(fn=lambda: _solo_preview_message("Liberar modelo / VRAM"), outputs=[generation_status], queue=False, show_progress="hidden")
                    else:
                        save_profiles_button.click(
                            fn=save_profile_editor,
                            inputs=profile_sliders, outputs=[profiles_status],
                            concurrency_limit=1,
                        )
                        restore_profiles_button.click(
                            fn=restore_recommended_profiles,
                            inputs=[profile_selector],
                            outputs=[
                                *profile_sliders, profiles_status,
                                speed, exaggeration, cfg_weight, temperature,
                            ],
                            concurrency_limit=1,
                        )
                        save_phase2_button.click(
                            fn=save_phase2_preferences,
                            inputs=[streaming_output, lexicon_editor, speaker_voice_editor],
                            outputs=[phase2_preferences_status],
                            concurrency_limit=1,
                        )
                        export_segments_button.click(
                            fn=export_segmented_json,
                            inputs=[script_input, profile_selector, intensity, speed],
                            outputs=[segmented_json_editor],
                            queue=False,
                        )
                        import_segments_button.click(
                            fn=import_segmented_json,
                            inputs=[segmented_json_editor, script_input],
                            outputs=[manual_segments, segmented_json_status],
                            queue=False,
                        )
                        import_external_script_button.click(
                            fn=import_external_manga_script,
                            inputs=[external_script_file],
                            outputs=[script_input, segmented_json_editor, external_script_preview],
                            queue=False,
                        )
                        save_chapter_queue_button.click(
                            fn=save_chapter_queue,
                            inputs=[chapter_queue_editor],
                            outputs=[chapter_queue_status],
                            queue=False,
                        )
                        generate_chapter_queue_button.click(
                            fn=generate_saved_chapter_queue,
                            outputs=[chapter_queue_status],
                            concurrency_limit=1,
                        )
                        generation_request = generate_button.click(
                            fn=prepare_generation_request,
                            outputs=[cancel_feedback],
                            queue=False,
                            show_progress="hidden",
                        )
                        generation_event = generation_request.then(
                            fn=generate_advanced_speech,
                            inputs=[
                                script_input, output_name, voice_selector, profile_selector, intensity, narration_style,
                                device_selector, speed, exaggeration, cfg_weight, temperature, repetition_penalty,
                                min_p, top_p, seed, pause_mode, custom_pause, auto_director,
                                director_endpoint, director_model, release_before, avoid_gpu_overlap, manual_segments,
                                *profile_sliders,
                            ],
                            outputs=[audio_output, generation_status],
                            concurrency_limit=1, show_progress="full",
                            show_progress_on=generation_status,
                        )
                        comparison_request = compare_button.click(
                            fn=prepare_comparison_request,
                            outputs=[cancel_feedback],
                            queue=False,
                            show_progress="hidden",
                        )
                        comparison_event = comparison_request.then(
                            fn=generate_comparison,
                            inputs=[script_input, voice_selector, intensity, repetition_penalty, min_p, top_p, pause_mode, custom_pause, seed, device_selector, avoid_gpu_overlap],
                            outputs=[compare_neutral, compare_happy, compare_sad, compare_dramatic, generation_status],
                            concurrency_limit=1, show_progress="full",
                            show_progress_on=generation_status,
                        )
                        cancel_button.click(
                            fn=request_cancel,
                            outputs=[cancel_feedback],
                            queue=False,
                            cancels=[generation_event, comparison_event],
                            show_progress="hidden",
                        )
                        unload_button.click(fn=unload_model, outputs=[generation_status], queue=False, show_progress="hidden")

                with gr.Tab("Mis voces", id="tab-voces"):
                    with gr.Row(elem_id="voces-row"):
                        with gr.Column(elem_id="voces-main-panel"):
                            gr.Markdown(
                                "Sube un audio o grábalo con el micrófono. La muestra debe durar entre "
                                "**10 y 30 segundos**. Se guarda como WAV mono dentro de `voces/` y no sale "
                                "de este equipo. Al borrar una voz se mueve a `voces/.papelera/` para "
                                "poder recuperarla desde el Explorador de Windows."
                            )
                            sample_input = gr.Audio(
                                sources=["upload", "microphone"],
                                type="filepath",
                                format="wav",
                                recording=True,
                                label="Muestra de voz (10–30 s)",
                            )
                            voice_name = gr.Textbox(
                                label="Nombre de la voz", placeholder="Ej.: Mi voz"
                            )
                            save_button = gr.Button(
                                "Guardar voz", variant="primary", elem_id="btn-save"
                            )
                            voice_status = gr.Markdown(elem_id="voice-status")
                        with gr.Column(elem_id="voces-side"):
                            managed_voice = gr.Dropdown(
                                choices=initial_voices,
                                value=initial_voices[0],
                                label="Mis voces guardadas",
                                allow_custom_value=False,
                            )
                            listen_button = gr.Button("Escuchar seleccionada")
                            delete_button = gr.Button(
                                "Borrar seleccionada", variant="stop"
                            )
                            new_voice_name = gr.Textbox(
                                label="Nuevo nombre",
                                placeholder="Escribe el nombre nuevo para la voz seleccionada",
                            )
                            rename_button = gr.Button("Renombrar seleccionada")
                            saved_voice_player = gr.Audio(
                                label="Muestra guardada",
                                type="filepath",
                                format="wav",
                                interactive=False,
                                editable=False,
                                buttons=["download"],
                            )

                    if SOLO_UI:
                        save_button.click(
                            fn=lambda: _solo_preview_message("Guardar voz"),
                            outputs=[voice_status],
                            queue=False,
                            show_progress="hidden",
                        )
                        rename_button.click(
                            fn=lambda: _solo_preview_message("Renombrar voz"),
                            outputs=[voice_status],
                            queue=False,
                            show_progress="hidden",
                        )
                        delete_button.click(
                            fn=lambda: _solo_preview_message("Borrar voz"),
                            outputs=[voice_status],
                            queue=False,
                            show_progress="hidden",
                        )
                        listen_button.click(
                            fn=preview_voice,
                            inputs=[managed_voice],
                            outputs=[saved_voice_player, voice_status],
                            concurrency_limit=1,
                        )
                    else:
                        save_button.click(
                            fn=save_voice,
                            inputs=[sample_input, voice_name],
                            outputs=[saved_voice_player, voice_status, voice_selector, managed_voice],
                            concurrency_limit=1,
                        )
                        listen_button.click(
                            fn=preview_voice,
                            inputs=[managed_voice],
                            outputs=[saved_voice_player, voice_status],
                            concurrency_limit=1,
                        )
                        rename_button.click(
                            fn=rename_voice,
                            inputs=[managed_voice, new_voice_name, voice_selector],
                            outputs=[saved_voice_player, voice_status, voice_selector, managed_voice],
                            concurrency_limit=1,
                        )
                        delete_button.click(
                            fn=delete_voice,
                            inputs=[managed_voice, voice_selector],
                            outputs=[saved_voice_player, voice_status, voice_selector, managed_voice],
                            concurrency_limit=1,
                        )
        demo.load(
            fn=generation_progress_html,
            outputs=[generation_progress],
            queue=False,
            show_progress="hidden",
            api_name="generation_progress_html",
            api_visibility="undocumented",
        )
        demo.load(
            fn=None,
            queue=False,
            show_progress="hidden",
            js=r"""() => {
                let inFlight = false;
                const pollProgress = async () => {
                    if (inFlight) return;
                    inFlight = true;
                    try {
                        const response = await fetch('/gradio_api/run/generation_progress_html', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ data: [] }),
                        });
                        if (!response.ok) {
                            throw new Error(`Progress request failed: ${response.status}`);
                        }
                        const result = await response.json();
                        const container = document.querySelector('#generation-progress .html-container');
                        if (container && result.data && result.data.length) {
                            container.innerHTML = result.data[0] || '';
                        }
                    } catch (error) {
                        console.error('No se pudo actualizar el progreso de generación.', error);
                    } finally {
                        inFlight = false;
                    }
                };
                pollProgress();
                window.setInterval(pollProgress, 500);
            }""",
        )
    return demo


demo = build_demo()


if __name__ == "__main__":
    demo.queue(default_concurrency_limit=1, max_size=8)
    demo.launch(
        server_name="127.0.0.1",
        server_port=int(CONFIG["preview_port"] if SOLO_UI else CONFIG["server_port"]),
        share=False,
        inbrowser=OPEN_BROWSER,
        allowed_paths=[str(VOICES_DIR), str(OUTPUT_DIR)],
        theme=gr.themes.Base(),
        css=STUDIO_CSS,
        head=BROWSER_LIFECYCLE_HEAD if STOP_ON_BROWSER_CLOSE else None,
        prevent_thread_lock=STOP_ON_BROWSER_CLOSE,
    )
    if STOP_ON_BROWSER_CLOSE:
        # launch() crea un App nuevo en Gradio 6; registra las rutas en esa instancia.
        for path, endpoint in (
            ("/_voz_lifecycle/heartbeat", _browser_heartbeat),
            ("/_voz_lifecycle/bye", _browser_bye),
        ):
            demo.app.add_api_route(path, endpoint, methods=["POST"], include_in_schema=False)
            lifecycle_route = demo.app.routes.pop()
            demo.app.routes.insert(0, lifecycle_route)
        threading.Thread(target=_watch_browser_clients, name="voz-browser-lifecycle", daemon=True).start()
        demo.block_thread()
