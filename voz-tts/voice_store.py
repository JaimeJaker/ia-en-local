"""Operaciones de bajo nivel sobre voces locales y papelera."""
from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path


def slugify_voice_name(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", (name or "").strip())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    slug = re.sub(r"[^\w-]+", "_", normalized, flags=re.UNICODE).strip("._-")[:60]
    if not slug:
        raise ValueError("Escribe un nombre válido para la voz.")
    if slug.upper() in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(COM|LPT)[1-9]", slug.upper()):
        slug = f"voz_{slug}"
    return slug


def voice_choices(voices_dir: Path, default_voice: str = "Voz integrada") -> list[str]:
    if not voices_dir.is_dir():
        return [default_voice]
    names = sorted(
        path.stem for path in voices_dir.glob("*.wav")
        if path.is_file() and not path.name.startswith(".")
    )
    return [default_voice, *names]


def move_voice_to_trash(
    voices_dir: Path,
    voice_name: str,
    trash_dir: Path | None = None,
) -> Path | None:
    source = (voices_dir / f"{voice_name}.wav").resolve()
    if source.parent != voices_dir.resolve():
        raise ValueError("La ruta de la voz no es válida.")
    destination_dir = trash_dir or (voices_dir / ".papelera")
    destination_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    trashed = destination_dir / f"{source.stem}_{timestamp}_{uuid.uuid4().hex[:6]}{source.suffix}"
    try:
        source.replace(trashed)
    except FileNotFoundError:
        return None
    return trashed
