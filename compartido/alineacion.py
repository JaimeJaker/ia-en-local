"""Utilidades compartidas de normalización y alineación temporal."""
from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Iterable


def normalizar(texto: str) -> list[str]:
    """Minúsculas, sin tildes, solo letras/números ASCII, para alinear audio."""
    texto = unicodedata.normalize("NFKD", str(texto).lower())
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    return re.findall(r"[a-z0-9]+", texto)


def alinear_texto(referencia: Iterable[str], hipotesis: Iterable[str]) -> dict[int, int]:
    ref = list(referencia)
    hyp = list(hipotesis)
    matcher = difflib.SequenceMatcher(None, ref, hyp, autojunk=False)
    mapa: dict[int, int] = {}
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            mapa[block.a + offset] = block.b + offset
    return mapa
