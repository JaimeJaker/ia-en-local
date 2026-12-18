# -*- coding: utf-8 -*-
"""OCR local opcional mediante Tesseract."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path


def find_tesseract() -> str | None:
    configured = os.environ.get("TESSERACT_CMD")
    if configured and configured.strip():
        route = Path(configured).expanduser()
        if not route.is_file():
            raise RuntimeError(f"TESSERACT_CMD apunta a un archivo inexistente: {route}")
        return str(route.resolve())
    return shutil.which("tesseract")


def _installed_languages(executable: str) -> set[str]:
    try:
        result = subprocess.run(
            [executable, "--list-langs"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Tesseract excedió el tiempo consultando los idiomas instalados.") from exc
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-1200:] or "No se pudieron consultar los idiomas de Tesseract.")
    return {
        line.strip()
        for line in (result.stdout + "\n" + result.stderr).splitlines()
        if re.fullmatch(r"[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)?", line.strip())
    }


def ocr_image(path: str | Path, *, language: str = "spa") -> str:
    route = Path(path)
    if not route.is_file():
        raise ValueError(f"No existe la imagen: {route}")
    executable = find_tesseract()
    if not executable:
        raise RuntimeError(
            "No se encontró Tesseract. Configura TESSERACT_CMD o añade tesseract.exe a PATH."
        )
    language_parts = language.split("+") if isinstance(language, str) else []
    if (not language_parts
            or any(not re.fullmatch(r"[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)?", part)
                   for part in language_parts)):
        raise ValueError("language debe contener códigos de idioma Tesseract separados por '+'.")
    available = _installed_languages(executable)
    missing = [part for part in language_parts if part not in available]
    if missing:
        raise RuntimeError(
            f"Faltan datos de idioma de Tesseract: {', '.join(missing)}. "
            f"Disponibles: {', '.join(sorted(available)) or '(ninguno)'}."
        )
    try:
        result = subprocess.run(
            [executable, str(route), "stdout", "-l", language],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Tesseract excedió el tiempo máximo de 120 segundos.") from exc
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-1200:] or "Tesseract terminó con error")
    return result.stdout.strip()
