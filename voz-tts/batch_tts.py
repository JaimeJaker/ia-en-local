#!/usr/bin/env python3
"""Síntesis por lote offline para estudio-manga y estudio-video."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

from voz_config import load_config

CONFIG = load_config()
PROJECT_DIR = Path(CONFIG["project_dir"])
OUTPUT_DEFAULT = PROJECT_DIR / "salidas"
DEFAULT_PROXY_ENDPOINT = "http://127.0.0.1:8082/v1/chat/completions"

os.environ["HF_HOME"] = str(CONFIG["cache_dir"])
os.environ["TORCH_HOME"] = str(CONFIG["cache_dir"])
os.environ["PIP_CACHE_DIR"] = str(CONFIG["cache_dir"])
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"


def load_script(path: Path) -> list[dict]:
    if not path.is_file():
        raise ValueError(f"No existe el guion: {path}")
    if path.suffix.lower() == ".json":
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(payload, dict):
            raw_lines = payload.get("lineas") or payload.get("lines") or payload.get("bloques") or payload.get("guion")
        else:
            raw_lines = payload
        if not isinstance(raw_lines, list):
            raise ValueError("El JSON debe contener una lista en lineas, lines, bloques o guion.")
        lines = []
        for index, item in enumerate(raw_lines, start=1):
            if isinstance(item, str):
                text = item.strip()
                line_id = f"L{index:02d}"
                panels = []
                pause = 0.22
            elif isinstance(item, dict):
                text = str(item.get("texto") or item.get("text") or item.get("content") or "").strip()
                line_id = str(item.get("id") or f"L{index:02d}")
                panels = item.get("paneles") or item.get("panels") or []
                try:
                    pause = min(2.0, max(0.0, float(item.get("pausa", item.get("pause", 0.22)))))
                except (TypeError, ValueError):
                    pause = 0.22
            else:
                continue
            if text:
                lines.append({"id": line_id, "text": text, "panels": panels, "pause": pause})
        if not lines:
            raise ValueError("No se encontraron líneas de texto.")
        return lines

    text = path.read_text(encoding="utf-8-sig")
    blocks = [block.strip() for block in text.split("\n\n") if block.strip()]
    lines = []
    for block in blocks:
        pieces = [piece.strip() for piece in block.replace("\r", "").split("\n") if piece.strip()]
        for piece in pieces:
            lines.append({"id": f"L{len(lines) + 1:02d}", "text": piece, "panels": [], "pause": 0.22})
    if not lines:
        raise ValueError("El archivo de texto no contiene contenido.")
    return lines


def map_director_segments_to_lines(
    lines: list[dict],
    director_segments: list[dict],
    fallback_profile: str,
    profiles: dict,
    default_segments_fn,
    profile_values_fn,
) -> list[list[dict]]:
    """Asigna los segmentos exactos del director a cada línea sin perder fragmentos."""
    if not director_segments:
        return [
            default_segments_fn(line["text"], fallback_profile, 0.65, profiles, None)
            for line in lines
        ]

    spans: list[tuple[int, int, dict]] = []
    cursor = 0
    for segment in director_segments:
        seg_text = str(segment.get("text", ""))
        spans.append((cursor, cursor + len(seg_text), segment))
        cursor += len(seg_text)

    mapped: list[list[dict]] = []
    line_cursor = 0
    for index, line in enumerate(lines):
        line_start = line_cursor
        line_end = line_start + len(line["text"])
        line_cursor = line_end + (1 if index + 1 < len(lines) else 0)

        line_segs: list[dict] = []
        for seg_start, seg_end, segment in spans:
            overlap_start = max(line_start, seg_start)
            overlap_end = min(line_end, seg_end)
            if overlap_start >= overlap_end:
                continue
            piece = str(segment.get("text", ""))[overlap_start - seg_start : overlap_end - seg_start]
            if not piece.strip():
                continue
            emotion = str(segment.get("emotion", "Neutral"))
            if emotion == "Neutral" and fallback_profile != "Neutral":
                emotion = fallback_profile
            values = profile_values_fn(profiles, emotion)
            item = dict(segment)
            item["text"] = piece
            item["emotion"] = emotion
            item["exaggeration"] = values["exaggeration"]
            item["cfg_weight"] = values["cfg_weight"]
            item["temperature"] = values["temperature"]
            item["speed"] = values["speed"]
            line_segs.append(item)

        if not line_segs:
            line_segs = default_segments_fn(line["text"], fallback_profile, 0.65, profiles, None)
        mapped.append(line_segs)
    return mapped


def _render_line_with_fallback(
    voice_app,
    model,
    device: str,
    segments: list[dict],
    prompt_path: Path | None,
    seed_value: int | None,
):
    import torch

    try:
        audio, cancelled, completed = voice_app._render_narration_segments(
            model,
            segments,
            prompt_path,
            "Personalizada",
            0.08,
            seed_value,
            None,
            2.0,
            0.05,
            1.0,
        )
        return model, device, audio, cancelled, completed
    except (torch.cuda.OutOfMemoryError, RuntimeError) as exc:
        if device != "cuda" or not voice_app._is_cuda_oom(exc):
            raise
        voice_app._release_model()
        model = voice_app._load_latam_model("cpu")
        voice_app._MODEL = model
        voice_app._MODEL_DEVICE = "cpu"
        audio, cancelled, completed = voice_app._render_narration_segments(
            model,
            segments,
            prompt_path,
            "Personalizada",
            0.08,
            seed_value,
            None,
            2.0,
            0.05,
            1.0,
        )
        return model, "cpu", audio, cancelled, completed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sintetiza guiones completos con Chatterbox LatAm")
    parser.add_argument("--guion", required=True, type=Path)
    parser.add_argument("--salida-dir", required=True, type=Path)
    parser.add_argument("--voz", default="Voz integrada")
    parser.add_argument("--perfil", default="Neutral")
    parser.add_argument("--director", action="store_true")
    parser.add_argument("--endpoint", default=DEFAULT_PROXY_ENDPOINT)
    parser.add_argument("--modelo", default="qwen4")
    parser.add_argument("--seed", default="")
    parser.add_argument("--dispositivo", choices=["Auto", "GPU", "CPU"], default="Auto")
    parser.add_argument("--sin-normalizar", action="store_true")
    parser.add_argument("--reanudar", action="store_true",
                        help="Conservar WAV existentes y continuar solo las líneas pendientes")
    parser.add_argument("--solo-analizar-director", action="store_true",
                        help="Analizar emociones con Qwen y guardar el JSON, sin sintetizar audio")
    args = parser.parse_args(argv)

    lines = load_script(args.guion)
    output_dir = args.salida_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    os.chdir(PROJECT_DIR)
    sys.path.insert(0, str(PROJECT_DIR))
    import app as voice_app
    import soundfile as sf
    from audio_output import normalize_lufs
    from narration import analyze_with_director, apply_lexicon, validate_local_endpoint

    prompt_path = voice_app._voice_path(args.voz)
    preferred_device = "cuda" if args.dispositivo == "GPU" else "cpu" if args.dispositivo == "CPU" else None

    seed_value = None
    if args.seed.strip():
        try:
            seed_value = int(args.seed)
        except ValueError as exc:
            raise SystemExit("La semilla debe ser un entero.") from exc

    director_segments: list[dict] = []
    if args.director:
        endpoint = validate_local_endpoint(args.endpoint)
        full_text = "\n".join(line["text"] for line in lines)
        try:
            director_segments = analyze_with_director(full_text, endpoint, args.modelo)
        except Exception as exc:
            raise SystemExit(f"No pude analizar el guion con el director: {exc}") from exc
        voice_app._sleep_qwen_proxy(wait=True)
        director_path = output_dir / "director_segmentos.json"
        director_payload = {
            "schema": "local-tts-director/v1",
            "source": str(args.guion),
            "model": args.modelo,
            "text": full_text,
            "segments": director_segments,
        }
        director_path.write_text(
            json.dumps(director_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        emotion_counts: dict[str, int] = {}
        for segment in director_segments:
            emotion = str(segment.get("emotion", "Neutral"))
            emotion_counts[emotion] = emotion_counts.get(emotion, 0) + 1
        print(
            "Interpretación automática:"
            f" {len(director_segments)} segmentos;"
            f" emociones={emotion_counts}"
        )
        print(f"Director JSON: {director_path}")
        if args.solo_analizar_director:
            return 0

    profiles = voice_app.PREFERENCES.get("profiles", voice_app.PROFILE_DEFAULTS)
    lexicon = voice_app.PREFERENCES.get("lexicon", {})
    per_line_segments = map_director_segments_to_lines(
        lines,
        director_segments,
        args.perfil,
        profiles,
        voice_app.default_segments,
        voice_app._profile_values,
    )

    model, device, reason = voice_app._get_model(
        preferred_device=preferred_device,
        avoid_gpu_overlap=(args.dispositivo != "CPU"),
    )
    should_normalize = bool(voice_app.PREFERENCES.get("normalize_output", True)) and not args.sin_normalizar
    lufs_target = float(CONFIG["lufs_target"])

    manifest_lines = []
    started = time.time()

    for line, segments in zip(lines, per_line_segments):
        output_path = output_dir / f"{line['id']}.wav"
        if args.reanudar and output_path.is_file() and output_path.stat().st_size > 500:
            manifest_lines.append({
                "id": line["id"],
                "text": line["text"],
                "file": str(output_path),
                "panels": line["panels"],
                "pause": line["pause"],
                "profile": args.perfil,
                "seed": seed_value,
                "resumed": True,
            })
            print(f"{line['id']} -> existente: {output_path}")
            continue
        for seg in segments:
            seg["text"] = apply_lexicon(str(seg.get("text", "")), lexicon)

        model, device, audio, cancelled, completed = _render_line_with_fallback(
            voice_app,
            model,
            device,
            segments,
            prompt_path,
            seed_value,
        )
        if cancelled or audio is None:
            raise SystemExit(f"Generación cancelada en la línea {line['id']}.")

        if should_normalize:
            audio = normalize_lufs(audio, model.sr, lufs_target)

        sf.write(output_path, audio, model.sr, subtype="PCM_16")
        manifest_lines.append({
            "id": line["id"],
            "text": line["text"],
            "file": str(output_path),
            "panels": line["panels"],
            "pause": line["pause"],
            "profile": segments[0].get("emotion", args.perfil),
            "speed": segments[0].get("speed"),
            "segments_completed": completed,
            "seed": seed_value,
        })
        print(f"{line['id']} -> {output_path}")

    manifest = {
        "schema": "local-tts-batch/v1",
        "source": str(args.guion),
        "output_dir": str(output_dir),
        "voice": args.voz,
        "profile": args.perfil,
        "device": device,
        "device_reason": reason,
        "director": bool(args.director),
        "normalized_lufs": lufs_target if should_normalize else None,
        "seed": seed_value,
        "batch_id": uuid.uuid4().hex,
        "elapsed_seconds": round(time.time() - started, 3),
        "lines": manifest_lines,
    }
    manifest_path = output_dir / "lote_resultado.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Manifiesto: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
