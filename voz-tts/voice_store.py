"""Operaciones de bajo nivel sobre voces locales y historial."""
from __future__ import annotations

import re
import unicodedata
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


def voice_choices(voices_dir: Path) -> list[str]:
    if not voices_dir.is_dir():
        return ["Voz integrada"]
    names = sorted(
        path.stem for path in voices_dir.glob("*.wav")
        if path.is_file()
    )
    return ["Voz integrada", *names]


def move_voice_to_trash(voices_dir: Path, voice_name: str) -> Path | None:
    source = (voices_dir / f"{voice_name}.wav").resolve()
    if source.parent != voices_dir.resolve() or not source.is_file():
        return None
    trash_dir = voices_dir / ".papelera"
    trash_dir.mkdir(parents=True, exist_ok=True)
    trashed = trash_dir / source.name
    counter = 1
    while trashed.exists():
        trashed = trash_dir / f"{source.stem}_{counter}{source.suffix}"
        counter += 1
    source.replace(trashed)
    return trashed
