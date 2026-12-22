# -*- coding: utf-8 -*-
"""Contratos de datos para proyectos de manga, manhwa y webtoon.

Los contratos de la fase 1 son independientes de Plaything y permiten que
serie, capítulo, escena, línea y memoria convivan con las herramientas actuales.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any


TIPOS = (
    "serie",
    "capitulo",
    "escena",
    "linea",
    "memoria",
    "manifiesto",
)

MAX_PANELES_SIMULTANEOS = 3


def agrupar_paneles(paneles: list[str], maximo: int = MAX_PANELES_SIMULTANEOS):
    if isinstance(maximo, bool) or not isinstance(maximo, int) or maximo < 1:
        raise ValueError("maximo debe ser un entero positivo.")
    if not paneles:
        return []
    cantidad_grupos = math.ceil(len(paneles) / maximo)
    base, resto = divmod(len(paneles), cantidad_grupos)
    grupos = []
    inicio = 0
    for indice in range(cantidad_grupos):
        tamano = base + (1 if indice < resto else 0)
        grupos.append(list(paneles[inicio:inicio + tamano]))
        inicio += tamano
    return grupos


def _es_objeto(valor: Any) -> bool:
    return isinstance(valor, dict)


def _es_lista(valor: Any) -> bool:
    return isinstance(valor, list)


def _texto(valor: Any) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _entero(valor: Any) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _numero(valor: Any) -> bool:
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _validar_personajes(valor: Any) -> str | None:
    if not _es_lista(valor):
        return "personajes debe ser una lista"
    for personaje in valor:
        if not _es_objeto(personaje):
            return "cada personaje debe ser un objeto"
        if not _texto(personaje.get("nombre")):
            return "cada personaje necesita nombre"
        for clave in ("aliases", "hechos", "habilidades"):
            if clave in personaje and not _es_lista(personaje[clave]):
                return f"personaje.{clave} debe ser una lista"
    return None


def validar_serie(documento: Any) -> list[str]:
    if not _es_objeto(documento):
        return ["serie debe ser un objeto"]
    errores = []
    if documento.get("schema") != "manga-serie/v1":
        errores.append("schema debe ser 'manga-serie/v1'")
    if not _texto(documento.get("serie")):
        errores.append("serie es obligatorio")
    error_personajes = _validar_personajes(documento.get("personajes", []))
    if error_personajes:
        errores.append(error_personajes)
    for clave in (
        "relaciones",
        "lugares",
        "habilidades",
        "hechos_confirmados",
        "hilos_abiertos",
    ):
        if clave in documento and not _es_lista(documento[clave]):
            errores.append(f"{clave} debe ser una lista")
    if "estilo" in documento and not _es_objeto(documento["estilo"]):
        errores.append("estilo debe ser un objeto")
    if "configuracion" in documento and not _es_objeto(documento["configuracion"]):
        errores.append("configuracion debe ser un objeto")
    return errores


def validar_capitulo(documento: Any) -> list[str]:
    if not _es_objeto(documento):
        return ["capitulo debe ser un objeto"]
    errores = []
    if documento.get("schema") != "manga-capitulo/v1":
        errores.append("schema debe ser 'manga-capitulo/v1'")
    if not _texto(documento.get("serie")):
        errores.append("serie es obligatorio")
    if not _entero(documento.get("numero")) or documento["numero"] < 1:
        errores.append("numero debe ser un entero mayor que cero")
    for clave in ("personajes_activos", "sucesos", "revelaciones", "hilos_abiertos"):
        if clave in documento and not _es_lista(documento[clave]):
            errores.append(f"{clave} debe ser una lista")
    if "escenas" in documento and not _es_lista(documento["escenas"]):
        errores.append("escenas debe ser una lista")
    if "estado" in documento:
        estados = {"pendiente", "paneles", "guion", "voz", "timeline", "montaje", "qa", "final"}
        if documento["estado"] not in estados:
            errores.append("estado tiene un valor no reconocido")
    return errores


def validar_escena(documento: Any) -> list[str]:
    if not _es_objeto(documento):
        return ["escena debe ser un objeto"]
    errores = []
    if documento.get("schema") != "manga-escena/v1":
        errores.append("schema debe ser 'manga-escena/v1'")
    if not _entero(documento.get("id")) or documento["id"] < 1:
        errores.append("id debe ser un entero mayor que cero")
    for clave in ("linea_inicio", "linea_fin"):
        if not _texto(documento.get(clave)):
            errores.append(f"{clave} es obligatorio")
    for clave in ("personajes", "acciones", "hechos"):
        if clave in documento and not _es_lista(documento[clave]):
            errores.append(f"{clave} debe ser una lista")
    for clave in ("lugar", "conflicto", "consecuencia", "animo"):
        if clave in documento and not isinstance(documento.get(clave), (str, type(None))):
            errores.append(f"{clave} debe ser texto o null")
    return errores


def validar_linea(documento: Any) -> list[str]:
    if not _es_objeto(documento):
        return ["linea debe ser un objeto"]
    errores = []
    if documento.get("schema") not in (None, "manga-linea/v1"):
        errores.append("schema debe ser 'manga-linea/v1'")
    if not re.fullmatch(r"L\d{2,}", str(documento.get("id", ""))):
        errores.append("id debe tener formato L01, L02, ...")
    if not _texto(documento.get("texto")):
        errores.append("texto es obligatorio")
    paneles = documento.get("paneles")
    if not _es_lista(paneles) or not 1 <= len(paneles) <= MAX_PANELES_SIMULTANEOS:
        errores.append(
            f"paneles debe contener entre 1 y {MAX_PANELES_SIMULTANEOS} IDs"
        )
    elif len(set(str(panel).upper() for panel in paneles)) != len(paneles):
        errores.append("paneles no puede repetir un ID")
    elif any(not re.fullmatch(r"P\d{3,}", str(panel).upper()) for panel in paneles):
        errores.append("cada panel debe tener formato P001, P002, ...")
    pausa = documento.get("pausa", 0.3)
    if not _numero(pausa) or not math.isfinite(float(pausa)):
        errores.append("pausa debe ser un numero")
    elif not 0.2 <= float(pausa) <= 0.5:
        errores.append("pausa debe estar entre 0.2 y 0.5")
    for clave in ("personajes", "hechos"):
        if clave in documento and not _es_lista(documento[clave]):
            errores.append(f"{clave} debe ser una lista")
    for clave in ("accion", "consecuencia", "motivo_visual"):
        if clave in documento and not isinstance(documento[clave], (str, type(None))):
            errores.append(f"{clave} debe ser texto o null")
    if "escena" in documento and not isinstance(documento["escena"], (int, str, type(None))):
        errores.append("escena debe ser entero, texto o null")
    return errores


def validar_memoria(documento: Any) -> list[str]:
    if not _es_objeto(documento):
        return ["memoria debe ser un objeto"]
    errores = []
    if documento.get("schema") != "manga-memoria/v1":
        errores.append("schema debe ser 'manga-memoria/v1'")
    if not _texto(documento.get("serie")):
        errores.append("serie es obligatorio")
    for clave in ("memoria_corta", "memoria_capitulo", "memoria_serie"):
        if clave not in documento:
            errores.append(f"{clave} es obligatorio")
        elif not _es_objeto(documento[clave]):
            errores.append(f"{clave} debe ser un objeto")
    if "hilos_abiertos" in documento and not _es_lista(documento["hilos_abiertos"]):
        errores.append("hilos_abiertos debe ser una lista")
    return errores


def validar_manifiesto(documento: Any) -> list[str]:
    if not _es_objeto(documento):
        return ["manifiesto debe ser un objeto"]
    errores = []
    if documento.get("schema") != "manga-manifiesto/v1":
        errores.append("schema debe ser 'manga-manifiesto/v1'")
    etapas = documento.get("etapas")
    if not _es_objeto(etapas):
        errores.append("etapas debe ser un objeto")
    else:
        for nombre, etapa in etapas.items():
            if not _es_objeto(etapa):
                errores.append(f"etapa {nombre} debe ser un objeto")
                continue
            if "estado" in etapa:
                estados = {"pendiente", "en_progreso", "ok", "error", "stale", "aprobado"}
                if etapa["estado"] not in estados:
                    errores.append(f"etapa {nombre} tiene un estado no reconocido")
    return errores


VALIDADORES = {
    "serie": validar_serie,
    "capitulo": validar_capitulo,
    "escena": validar_escena,
    "linea": validar_linea,
    "memoria": validar_memoria,
    "manifiesto": validar_manifiesto,
}


def validar(tipo: str, documento: Any) -> list[str]:
    if tipo not in VALIDADORES:
        raise ValueError(f"Tipo de contrato desconocido: {tipo}")
    return VALIDADORES[tipo](documento)


def cargar_validar(ruta: str | Path, tipo: str) -> tuple[Any, list[str]]:
    path = Path(ruta)
    if not path.is_file():
        return None, [f"no existe {path}"]
    try:
        with path.open("r", encoding="utf-8") as handle:
            documento = json.load(handle)
    except json.JSONDecodeError as exc:
        return None, [f"JSON invalido en {path}: {exc}"]
    return documento, validar(tipo, documento)
