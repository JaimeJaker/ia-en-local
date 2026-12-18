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
    "Neutral": {"exaggeration": 0.42, "cfg_weight": 0.62, "temperature": 0.74, "speed": 1.00},
    "Feliz": {"exaggeration": 0.95, "cfg_weight": 0.30, "temperature": 0.98, "speed": 1.10},
    "Triste": {"exaggeration": 0.78, "cfg_weight": 0.68, "temperature": 0.65, "speed": 1.00},
    "Enfadado": {"exaggeration": 1.00, "cfg_weight": 0.28, "temperature": 0.98, "speed": 1.08},
    "Sorprendido": {"exaggeration": 0.94, "cfg_weight": 0.30, "temperature": 1.05, "speed": 1.10},
    "Asustado": {"exaggeration": 0.88, "cfg_weight": 0.48, "temperature": 0.95, "speed": 1.00},
    "Emocionado": {"exaggeration": 1.08, "cfg_weight": 0.26, "temperature": 1.05, "speed": 1.14},
    "Susurrante": {"exaggeration": 0.48, "cfg_weight": 0.62, "temperature": 0.70, "speed": 1.00},
    "Dramático": {"exaggeration": 1.00, "cfg_weight": 0.30, "temperature": 0.68, "speed": 1.00},
    "Humorístico": {"exaggeration": 0.92, "cfg_weight": 0.34, "temperature": 0.95, "speed": 1.05},
    "Narrador de documentales": {"exaggeration": 0.42, "cfg_weight": 0.68, "temperature": 0.70, "speed": 1.00},
    "Narrador de cuentos": {"exaggeration": 0.82, "cfg_weight": 0.44, "temperature": 0.80, "speed": 1.00},
}
EMOTIONS = tuple(PROFILE_DEFAULTS)
AUTOMATIC_MODE = "Automático"
PAUSE_MODES = {"Corta": 0.04, "Normal": 0.10, "Dramática": 0.32}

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
    "custom_pause": 0.12,
    "director_enabled": False,
    "director_endpoint": "http://127.0.0.1:8082/v1/chat/completions",
    "director_model": "qwen4",
    "release_tts_before_director": True,
    "avoid_gpu_overlap": True,
    "profiles": PROFILE_DEFAULTS,
}

DIRECTOR_SYSTEM_PROMPT = """Eres un director de narración para TTS en español latinoamericano. Clasifica la emoción de cada fragmento de entrada. Identifica al hablante solo si el texto lo permite; si no, usa Narrador.
Devuelve SOLO JSON válido, sin Markdown. Para cada objeto de entrada devuelve exactamente su mismo index, una emoción y los metadatos de hablante/intensidad/pausa; no copies ni reescribas el texto. Usa solo estas emociones: """ + ", ".join(EMOTIONS) + """. Nunca uses Narrador como emoción; si no hay una emoción clara, usa Neutral. No omitas ni dupliques índices. intensity va de 0 a 1 y pause_after de 0 a 2 segundos."""

DIRECTOR_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "voice_director_segments",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "segments": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "index": {"type": "integer"},
                            "emotion": {"type": "string", "enum": list(EMOTIONS)},
                            "speaker": {"type": "string"},
                            "intensity": {"type": "number"},
                            "pause_after": {"type": "number"},
                        },
                        "required": ["index", "emotion", "speaker", "intensity", "pause_after"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["segments"],
            "additionalProperties": False,
        },
    },
}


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
    if result.get("profile") not in (*EMOTIONS, AUTOMATIC_MODE):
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
    bounds = {"exaggeration": (0.25, 2.0), "cfg_weight": (0.2, 1.0), "temperature": (0.2, 1.5), "speed": (1.0, 1.25)}
    clean: dict[str, float] = {}
    for key, (low, high) in bounds.items():
        try:
            number = float(values.get(key, fallback[key]))
        except (TypeError, ValueError):
            number = fallback[key]
        clean[key] = max(low, min(high, number))
    return clean


def split_text_exact(text: str, max_chars: int = 300, merge_phrases: bool = True) -> list[str]:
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
            if not merge_phrases:
                segments.append(piece)
                continue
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
        if merge_phrases:
            if pending and len(pending) + len(remaining) > max_chars:
                segments.append(pending)
                pending = ""
            pending += remaining
        elif remaining:
            segments.append(remaining)
    if merge_phrases:
        if pending:
            segments.append(pending)
    else:
        attached: list[str] = []
        leading_whitespace = ""
        for segment in segments:
            if segment.isspace():
                if attached:
                    attached[-1] += segment
                else:
                    leading_whitespace += segment
            else:
                attached.append(leading_whitespace + segment)
                leading_whitespace = ""
        if leading_whitespace and attached:
            attached[-1] += leading_whitespace
        segments = attached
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


def _analyze_director_chunk(
    source_segments: list[str], endpoint: str, model: str, timeout: int = 180,
) -> list[dict[str, Any]]:
    """Analiza un bloque acotado mediante un endpoint OpenAI-compatible."""
    endpoint = validate_local_endpoint(endpoint)
    model = (model or "").strip()
    if not model:
        raise ValueError("Indica el nombre del modelo del director.")
    if not source_segments or not any(segment.strip() for segment in source_segments):
        raise ValueError("Escribe texto antes de analizarlo.")
    source_text = "".join(source_segments)
    request_body = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": 8192,
        "reasoning_effort": "off",
        "chat_template_kwargs": {
            "reasoning_effort": "off",
            "enable_thinking": False,
            "preserve_thinking": False,
        },
        "response_format": DIRECTOR_RESPONSE_FORMAT,
        "messages": [
            {"role": "system", "content": DIRECTOR_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "Clasifica cada fragmento sin modificarlo. Devuelve cada índice exactamente una vez:\n"
                + json.dumps(
                    [{"index": index, "text": segment} for index, segment in enumerate(source_segments)],
                    ensure_ascii=False,
                ),
            },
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
                raise RuntimeError("Qwen devolvió una respuesta sin JSON válido; no se generó audio.")
            try:
                parsed = json.loads(match.group(0))
            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    f"Qwen devolvió JSON incompleto o inválido: {exc}. No se generó audio; vuelve a intentarlo."
                ) from exc
        predictions = parsed.get("segments") if isinstance(parsed, dict) else None
        if not isinstance(predictions, list) or len(predictions) != len(source_segments):
            raise ValueError("El director no devolvió una clasificación para cada fragmento.")
        by_index: dict[int, dict[str, Any]] = {}
        for item in predictions:
            if not isinstance(item, dict):
                raise ValueError("El director devolvió un fragmento con formato inválido.")
            index = item.get("index")
            if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(source_segments):
                raise ValueError("El director devolvió un índice de fragmento inválido.")
            if index in by_index:
                raise ValueError("El director repitió un índice de fragmento.")
            by_index[index] = item
        if set(by_index) != set(range(len(source_segments))):
            raise ValueError("El director omitió uno o más índices de fragmento.")
        segments = []
        for index, source_segment in enumerate(source_segments):
            item = by_index[index]
            segments.append({
                "text": source_segment,
                "emotion": item.get("emotion"),
                "speaker": item.get("speaker", "Narrador"),
                "intensity": item.get("intensity", 0.65),
                "pause_after": item.get("pause_after", 0.22),
            })
        return _validate_segments({"segments": segments}, source_text)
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
    source_segments = split_text_exact(text, max_chars=300, merge_phrases=False)
    if not source_segments:
        raise ValueError("No se pudo dividir el texto para analizarlo.")
    chunks: list[list[str]] = []
    current: list[str] = []
    current_length = 0
    for segment in source_segments:
        if current and (len(current) >= 5 or current_length + len(segment) > 1200):
            chunks.append(current)
            current = []
            current_length = 0
        current.append(segment)
        current_length += len(segment)
    if current:
        chunks.append(current)
    combined: list[dict[str, Any]] = []
    for chunk in chunks:
        if cancel_check and cancel_check():
            raise InterruptedError("Análisis cancelado después de la solicitud Qwen actual.")
        combined.extend(_analyze_director_chunk(chunk, endpoint, model, timeout))
    return _validate_segments(combined, text)


def segments_to_json(segments: list[dict[str, Any]]) -> str:
    return json.dumps({"segments": segments}, ensure_ascii=False, indent=2)
