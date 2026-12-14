"""Utilidades de narración, perfiles y director OpenAI-compatible para Voz TTS."""
from __future__ import annotations

import ipaddress
import json
import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path
from typing import Any, Callable

PROFILE_DEFAULTS: dict[str, dict[str, float]] = {
    "Neutral": {"exaggeration": 0.50, "cfg_weight": 0.50, "temperature": 0.80, "speed": 1.00},
    "Feliz": {"exaggeration": 0.65, "cfg_weight": 0.35, "temperature": 0.90, "speed": 1.06},
    "Triste": {"exaggeration": 0.55, "cfg_weight": 0.55, "temperature": 0.72, "speed": 0.90},
    "Enfadado": {"exaggeration": 0.72, "cfg_weight": 0.30, "temperature": 0.92, "speed": 1.04},
    "Sorprendido": {"exaggeration": 0.68, "cfg_weight": 0.35, "temperature": 0.90, "speed": 1.04},
    "Asustado": {"exaggeration": 0.62, "cfg_weight": 0.45, "temperature": 0.86, "speed": 0.94},
    "Emocionado": {"exaggeration": 0.76, "cfg_weight": 0.30, "temperature": 0.94, "speed": 1.10},
    "Susurrante": {"exaggeration": 0.50, "cfg_weight": 0.50, "temperature": 0.76, "speed": 0.92},
    "Dramático": {"exaggeration": 0.72, "cfg_weight": 0.30, "temperature": 0.76, "speed": 0.88},
    "Humorístico": {"exaggeration": 0.66, "cfg_weight": 0.38, "temperature": 0.88, "speed": 1.02},
    "Narrador de documentales": {"exaggeration": 0.48, "cfg_weight": 0.52, "temperature": 0.76, "speed": 0.96},
    "Narrador de cuentos": {"exaggeration": 0.62, "cfg_weight": 0.42, "temperature": 0.82, "speed": 0.94},
}
EMOTIONS = tuple(PROFILE_DEFAULTS)
PAUSE_MODES = {"Corta": 0.10, "Normal": 0.22, "Dramática": 0.55}

DEFAULT_PREFERENCES: dict[str, Any] = {
    "voice": "Voz integrada",
    "profile": "Neutral",
    "intensity": 0.65,
    "narration_style": "Libre",
    "speed": 1.0,
    "exaggeration": 0.5,
    "cfg_weight": 0.5,
    "temperature": 0.8,
    "repetition_penalty": 2.0,
    "min_p": 0.05,
    "top_p": 1.0,
    "output_format": "wav",
    "normalize_output": True,
    "streaming_output": False,
    "speaker_voice_map": {},
    "lexicon": {},
    "chapter_queue": [],
    "seed": None,
    "pause_mode": "Normal",
    "custom_pause": 0.22,
    "director_enabled": False,
    "director_endpoint": "http://127.0.0.1:8080/v1/chat/completions",
    "director_model": "qwen4",
    "release_tts_before_director": True,
    "avoid_gpu_overlap": True,
    "profiles": PROFILE_DEFAULTS,
}

DIRECTOR_SYSTEM_PROMPT = """Eres un director de narración para TTS en español latinoamericano. Analiza frase por frase la emoción, intención, cambios de intensidad, suspenso, tensión, humor, tristeza y sorpresa. Reconoce diálogos que ya estén escritos e identifica al hablante solo si el texto lo permite; si no, usa Narrador. No inventes voces ni atribuciones.
Responde SOLO JSON válido, sin Markdown, con esta forma:
{"segments":[{"text":"subcadena literal","emotion":"Neutral","intent":"...","direction":"...","speaker":"Narrador","intensity":0.65,"speed":1.0,"exaggeration":0.5,"cfg_weight":0.5,"temperature":0.8,"pause_after":0.22}]}
Divide en frases o unidades narrativas cortas. La concatenación exacta de todos los campos text DEBE ser idéntica al texto de entrada, incluidos espacios, saltos de línea y puntuación. No resumas, corrijas, agregues, quites ni cambies caracteres; no inventes diálogos ni palabras. Las indicaciones son metadatos y nunca se agregan al texto hablado. Usa solo estos nombres de emoción: """ + ", ".join(EMOTIONS) + ". Clasifica con prudencia; no fuerces emoción donde no sea clara. Describe suspenso, tensión y humor en intent/direction cuando corresponda. intensity entre 0 y 1, speed entre 0.8 y 1.25, exaggeration entre 0.25 y 2, cfg_weight entre 0.2 y 1, temperature entre 0.2 y 1.5, pause_after entre 0 y 2 segundos."


def load_preferences(path: Path) -> dict[str, Any]:
    """Carga preferencias con defaults y sin persistir credenciales."""
    result = json.loads(json.dumps(DEFAULT_PREFERENCES))
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            result.update({k: v for k, v in saved.items() if k in DEFAULT_PREFERENCES and k != "profiles"})
            profiles = saved.get("profiles")
            if isinstance(profiles, dict):
                for name, values in profiles.items():
                    if name in PROFILE_DEFAULTS and isinstance(values, dict):
                        result["profiles"][name] = _validated_profile(values, PROFILE_DEFAULTS[name])
    except (OSError, ValueError, TypeError):
        pass
    if result.get("profile") not in EMOTIONS:
        result["profile"] = "Neutral"
    if result.get("pause_mode") not in {*PAUSE_MODES, "Personalizada"}:
        result["pause_mode"] = "Normal"
    if result.get("output_format") not in {"wav", "mp3"}:
        result["output_format"] = "wav"
    result["normalize_output"] = bool(result.get("normalize_output", True))
    result["streaming_output"] = bool(result.get("streaming_output", False))
    result["speaker_voice_map"] = {
        str(key)[:100]: str(value)[:200]
        for key, value in (result.get("speaker_voice_map") or {}).items()
    } if isinstance(result.get("speaker_voice_map"), dict) else {}
    result["lexicon"] = {
        str(key)[:200]: str(value)[:200]
        for key, value in (result.get("lexicon") or {}).items()
    } if isinstance(result.get("lexicon"), dict) else {}
    result["chapter_queue"] = [
        str(item)[:5000] for item in (result.get("chapter_queue") or [])[:100]
    ] if isinstance(result.get("chapter_queue"), list) else []
    return result


def save_preferences(path: Path, values: dict[str, Any]) -> None:
    """Guarda una lista permitida de opciones; no persiste claves ni secretos."""
    safe = {key: values[key] for key in DEFAULT_PREFERENCES if key in values and key != "director_api_key"}
    if "director_endpoint" in safe:
        safe["director_endpoint"] = validate_local_endpoint(safe["director_endpoint"])
    safe["profiles"] = {
        name: _validated_profile(profile, PROFILE_DEFAULTS[name])
        for name, profile in (values.get("profiles") or PROFILE_DEFAULTS).items()
        if name in PROFILE_DEFAULTS and isinstance(profile, dict)
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(safe, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _validated_profile(values: dict[str, Any], fallback: dict[str, float]) -> dict[str, float]:
    bounds = {"exaggeration": (0.25, 2.0), "cfg_weight": (0.2, 1.0), "temperature": (0.2, 1.5), "speed": (0.8, 1.25)}
    clean: dict[str, float] = {}
    for key, (low, high) in bounds.items():
        try:
            number = float(values.get(key, fallback[key]))
        except (TypeError, ValueError):
            number = fallback[key]
        clean[key] = max(low, min(high, number))
    return clean


def split_text_exact(text: str, max_chars: int = 300) -> list[str]:
    """Separa frases/párrafos sin perder ni normalizar ningún carácter."""
    if not text:
        return []
    # Los límites de frase incluyen la puntuación y el espacio/salto siguiente.
    boundaries = [m.end() for m in re.finditer(r"[.!?…]+[\"'»”’)]*(?:[ \t]+|(?=\r?\n)|$)|\r?\n{2,}", text)]
    if not boundaries or boundaries[-1] != len(text):
        boundaries.append(len(text))
    phrases: list[str] = []
    start = 0
    for end in boundaries:
        if end > start:
            phrases.append(text[start:end])
            start = end
    if start < len(text):
        phrases.append(text[start:])

    segments: list[str] = []
    pending = ""
    for phrase in phrases:
        remaining = phrase
        while len(remaining) > max_chars:
            cut = remaining.rfind(" ", 0, max_chars + 1)
            newline = remaining.rfind("\n", 0, max_chars + 1)
            cut = max(cut, newline)
            if cut <= 0:
                cut = max_chars
            else:
                cut += 1
            piece, remaining = remaining[:cut], remaining[cut:]
            if pending and len(pending) + len(piece) > max_chars:
                segments.append(pending)
                pending = ""
            if pending and len(pending) + len(piece) <= max_chars:
                pending += piece
            else:
                if pending:
                    segments.append(pending)
                pending = piece
            if len(pending) >= max_chars:
                segments.append(pending)
                pending = ""
        if pending and len(pending) + len(remaining) > max_chars:
            segments.append(pending)
            pending = ""
        pending += remaining
    if pending:
        segments.append(pending)
    # Vacíos/espacios solo se unen a un segmento cercano para conservar orden/texto.
    return segments


def _validate_segments(payload: Any, original_text: str) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        payload = payload.get("segments")
    if not isinstance(payload, list) or not payload:
        raise ValueError("El director no devolvió una lista de segmentos.")
    clean: list[dict[str, Any]] = []
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            raise ValueError(f"El segmento {index} no contiene texto literal válido.")
        emotion = item.get("emotion", "Neutral")
        if emotion not in EMOTIONS:
            raise ValueError(f"Emoción no admitida en el segmento {index}: {emotion!r}.")
        segment = dict(item)
        segment["emotion"] = emotion
        segment["intent"] = str(item.get("intent", "Narración"))[:300]
        segment["direction"] = str(item.get("direction", ""))[:300]
        segment["speaker"] = str(item.get("speaker", "Narrador"))[:100]
        for key, default, low, high in (
            ("intensity", 0.65, 0.0, 1.0), ("speed", 1.0, 0.8, 1.25),
            ("exaggeration", 0.5, 0.25, 2.0), ("cfg_weight", 0.5, 0.2, 1.0),
            ("temperature", 0.8, 0.2, 1.5), ("pause_after", 0.22, 0.0, 2.0),
        ):
            try:
                segment[key] = max(low, min(high, float(item.get(key, default))))
            except (TypeError, ValueError):
                segment[key] = default
        clean.append(segment)
    reconstructed = "".join(item["text"] for item in clean)
    if reconstructed != original_text:
        raise ValueError("El director cambió, omitió o reordenó texto. No se usará esa respuesta; vuelve a analizar o corrige el JSON.")
    return clean


def parse_segments_json(raw: str, original_text: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError(f"JSON de segmentos no válido: {exc}") from exc
    return _validate_segments(payload, original_text)


def apply_lexicon(text: str, lexicon: dict[str, str] | None) -> str:
    """Aplica reemplazos literales y acotados para pronunciación local."""
    result = text
    for source, replacement in sorted((lexicon or {}).items(), key=lambda item: len(item[0]), reverse=True):
        if source:
            result = result.replace(source, replacement)
    return result


def parse_json_mapping(raw: str, label: str) -> dict[str, str]:
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} no contiene JSON válido: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{label} debe ser un objeto JSON.")
    return {str(key)[:200]: str(value)[:200] for key, value in payload.items()}


def default_segments(text: str, profile: str = "Neutral", intensity: float = 0.65, profiles: dict[str, Any] | None = None, speed: float | None = None) -> list[dict[str, Any]]:
    selected = profile if profile in EMOTIONS else "Neutral"
    settings = _validated_profile((profiles or PROFILE_DEFAULTS).get(selected, PROFILE_DEFAULTS[selected]), PROFILE_DEFAULTS[selected])
    return [
        {"text": part, "emotion": selected, "intent": "Narración", "direction": "", "speaker": "Narrador", "intensity": float(intensity), "speed": float(settings["speed"] if speed is None else speed), "exaggeration": settings["exaggeration"], "cfg_weight": settings["cfg_weight"], "temperature": settings["temperature"], "pause_after": 0.22}
        for part in split_text_exact(text)
    ]


def validate_local_endpoint(endpoint: str) -> str:
    """Acepta solo loopback HTTP(S) y evita guardar credenciales en preferencias."""
    value = (endpoint or "").strip()
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Endpoint local no válido: {exc}") from exc
    if parsed.scheme not in {"http", "https"} or not host:
        raise ValueError("El endpoint debe ser una URL HTTP(S) local, por ejemplo http://127.0.0.1:8080/v1/chat/completions.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("No incluyas credenciales, tokens, query ni fragmentos en el endpoint; no se guardan secretos.")
    is_loopback = host.casefold() == "localhost" or host.casefold().endswith(".localhost")
    if not is_loopback:
        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = False
    if not is_loopback:
        raise ValueError("Por privacidad y funcionamiento offline, el director solo admite endpoints en localhost/127.0.0.1/::1.")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("El puerto del endpoint debe estar entre 1 y 65535.")
    return value.rstrip("/")


def _analyze_director_chunk(text: str, endpoint: str, model: str, timeout: int = 180) -> list[dict[str, Any]]:
    """Analiza un bloque acotado mediante un endpoint OpenAI-compatible."""
    endpoint = validate_local_endpoint(endpoint)
    model = (model or "").strip()
    if not model:
        raise ValueError("Indica el nombre del modelo del director.")
    if not text.strip():
        raise ValueError("Escribe texto antes de analizarlo.")
    request_body = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": 4096,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": DIRECTOR_SYSTEM_PROMPT},
            {"role": "user", "content": "Analiza este texto. Debes conservarlo literalmente en los campos text:\n" + json.dumps(text, ensure_ascii=False)},
        ],
    }
    request = urllib.request.Request(endpoint, data=json.dumps(request_body, ensure_ascii=False).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        content = result["choices"][0]["message"]["content"]
        try:
            parsed = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            match = re.search(r"\{.*\}", str(content), flags=re.S)
            if not match:
                raise ValueError("La respuesta del director no contiene JSON.")
            parsed = json.loads(match.group(0))
        return _validate_segments(parsed, text)
    except urllib.error.URLError as exc:
        raise RuntimeError(f"No pude conectar con el director en {endpoint}: {exc}") from exc
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Respuesta incompatible con la API OpenAI-compatible: {exc}") from exc


def analyze_with_director(
    text: str, endpoint: str, model: str, timeout: int = 180,
    cancel_check: Callable[[], bool] | None = None,
) -> list[dict[str, Any]]:
    """Analiza textos largos en bloques secuenciales y valida la conservación global."""
    endpoint = validate_local_endpoint(endpoint)
    if not model or not model.strip():
        raise ValueError("Indica el nombre del modelo del director.")
    if not text or not text.strip():
        raise ValueError("Escribe texto antes de analizarlo.")
    chunks = split_text_exact(text, max_chars=2000)
    if not chunks:
        raise ValueError("No se pudo dividir el texto para analizarlo.")
    combined: list[dict[str, Any]] = []
    for chunk in chunks:
        if cancel_check and cancel_check():
            raise InterruptedError("Análisis cancelado después de la solicitud Qwen actual.")
        combined.extend(_analyze_director_chunk(chunk, endpoint, model, timeout))
    return _validate_segments(combined, text)


def segments_to_json(segments: list[dict[str, Any]]) -> str:
    return json.dumps({"segments": segments}, ensure_ascii=False, indent=2)
