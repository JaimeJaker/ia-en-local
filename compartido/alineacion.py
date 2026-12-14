"""Utilidades compartidas de normalización y alineación temporal."""
from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Iterable


def normalizar(texto: str) -> list[str]:
    texto = unicodedata.normalize("NFKC", texto).casefold()
    texto = re.sub(r"[^\w]+", " ", texto, flags=re.UNICODE)
    return texto.strip().split()


def alinear_texto(referencia: Iterable[str], hipotesis: Iterable[str]) -> dict[int, int]:
    ref = list(referencia)
    hyp = list(hipotesis)
    matcher = difflib.SequenceMatcher(None, ref, hyp, autojunk=False)
    mapa: dict[int, int] = {}
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            mapa[block.a + offset] = block.b + offset
    return mapa
