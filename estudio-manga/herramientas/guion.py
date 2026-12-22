# -*- coding: utf-8 -*-
"""Validación y aprobación general del guion de estudio-manga."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
from pathlib import Path

from comun import cargar_json, cargar_proyecto, cargar_glosario_serie, dirs, guardar_json
from contratos import validar_linea


PATRONES_PROHIBIDOS = (
    ("Parte 1", "Parte 1"),
    ("parte1", "parte1"),
    ("en la imagen", "descripción de viñeta"),
    ("en este panel", "descripción de viñeta"),
    ("NOMBRE:", "etiqueta de hablante"),
    ("Narrador:", "etiqueta de hablante"),
)


def texto_canonico(texto: str, glosario: dict) -> str:
    """Reemplaza aliases explícitos por nombres canónicos de forma reversible."""
    resultado = str(texto)
    canonicos = glosario.get("canonicos")
    if isinstance(canonicos, dict):
        pares = sorted(
            ((str(alias).strip(), str(canonico).strip())
             for alias, canonico in canonicos.items()
             if str(alias).strip() and str(canonico).strip()),
            key=lambda par: len(par[0]),
            reverse=True,
        )
        for alias, canonico in pares:
            if alias.lower() == canonico.lower():
                continue
            patron = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", re.IGNORECASE)
            resultado = patron.sub(canonico, resultado)
    aliases = glosario.get("aliases")
    if isinstance(aliases, dict):
        pares = []
        for canonico, lista in aliases.items():
            if not isinstance(lista, list):
                continue
            for alias in lista:
                if isinstance(alias, str) and alias.strip():
                    pares.append((alias.strip(), str(canonico).strip()))
        pares.sort(key=lambda par: len(par[0]), reverse=True)
        for alias, canonico in pares:
            patron = re.compile(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", re.IGNORECASE)
            resultado = patron.sub(canonico, resultado)
    return " ".join(resultado.split())


def descripcion_glosario(glosario: dict) -> str:
    canonicos = glosario.get("canonicos")
    aliases = glosario.get("aliases")
    partes = []
    if isinstance(canonicos, dict) and canonicos:
        parejas = []
        for alias, canonico in canonicos.items():
            parejas.append(f"{alias}→{canonico}")
        partes.append("Nombres canónicos: " + "; ".join(parejas[:40]))
    if isinstance(aliases, dict) and aliases:
        parejas = []
        for canonico, lista in aliases.items():
            if isinstance(lista, list):
                parejas.append(f"{canonico}: " + ", ".join(str(item) for item in lista[:8]))
        partes.append("Aliases visuales: " + "; ".join(parejas[:40]))
    return "\n".join(partes)


def validar_guion(raiz: str) -> tuple[list[str], list[str], dict | None]:
    raiz = os.path.abspath(raiz)
    ruta = os.path.join(raiz, "guion.json")
    if not os.path.isfile(ruta):
        return ["No existe guion.json"], [], None
    try:
        guion = cargar_json(ruta)
    except json.JSONDecodeError as exc:
        return [f"guion.json contiene JSON inválido: {exc}"], [], None
    if not isinstance(guion, dict) or not isinstance(guion.get("lineas"), list):
        return ["guion.json no contiene la lista lineas"], [], None

    errores = []
    avisos = []
    glosario = cargar_glosario_serie(raiz)
    ids_vistos = set()
    paneles_vistos = set()

    for index, linea in enumerate(guion["lineas"], 1):
        if not isinstance(linea, dict):
            errores.append(f"Línea {index}: debe ser un objeto")
            continue
        lid = str(linea.get("id", f"L{index:02d}"))
        for error in validar_linea(linea):
            errores.append(f"{lid}: {error}")
        if lid in ids_vistos:
            errores.append(f"{lid}: ID repetido")
        ids_vistos.add(lid)

        texto = str(linea.get("texto", "")).strip()
        texto_lower = texto.lower()
        for patron, motivo in PATRONES_PROHIBIDOS:
            if patron.lower() in texto_lower:
                errores.append(f"{lid}: texto prohibido por {motivo}: «{patron}»")

        palabras = len(re.findall(r"\b[\wÁÉÍÓÚÜÑáéíóúüñ]+\b", texto))
        if palabras and not 10 <= palabras <= 25:
            avisos.append(
                f"{lid}: tiene {palabras} palabras; se recomienda entre 10 y 25"
            )

        paneles = linea.get("paneles")
        if isinstance(paneles, list):
            for panel in paneles:
                paneles_vistos.add(str(panel).upper())
        repetidos = [
            str(panel).upper()
            for panel in paneles
            if isinstance(paneles, list)
            and str(panel).upper() in paneles_vistos
            and index > 1
        ] if isinstance(paneles, list) else []

    if isinstance(guion.get("lineas"), list):
        for index, linea in enumerate(guion["lineas"][1:], 1):
            anterior = guion["lineas"][index - 1].get("paneles")
            actual = linea.get("paneles")
            if isinstance(anterior, list) and isinstance(actual, list):
                comun = set(str(p).upper() for p in anterior) & set(str(p).upper() for p in actual)
                if len(comun) == 1 and len(anterior) == 1 and len(actual) == 1:
                    avisos.append(
                        f"{linea.get('id', '?')}: repite el panel de la línea anterior; "
                        "verificar que aporta una expresión o acción nueva"
                    )

    canonicos = glosario.get("canonicos")
    aliases = glosario.get("aliases")
    cambios = []
    if isinstance(canonicos, dict) or isinstance(aliases, dict):
        for linea in guion["lineas"]:
            if not isinstance(linea, dict):
                continue
            original = str(linea.get("texto", ""))
            corregido = texto_canonico(original, glosario)
            if corregido != original:
                cambios.append({
                    "id": linea.get("id"),
                    "antes": original,
                    "después": corregido,
                })

    return errores, avisos + [
        f"{cambio['id']}: normalizar nombre «{cambio['antes']}» a «{cambio['después']}»"
        for cambio in cambios
    ], guion


def hash_guion(guion: dict) -> str:
    canonico = json.dumps(
        guion,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def aprobar_guion(raiz: str) -> dict:
    raiz = os.path.abspath(raiz)
    cfg = cargar_proyecto(raiz)
    errores, avisos, guion = validar_guion(raiz)
    if errores:
        raise SystemExit("Guion no aprobado:\n  - " + "\n  - ".join(errores))
    manifest_path = os.path.join(raiz, "manifiesto.json")
    if os.path.isfile(manifest_path):
        manifest = cargar_json(manifest_path)
    else:
        manifest = {
            "schema": "manga-manifiesto/v1",
            "serie": cfg["serie"],
            "capitulo": cfg["capitulo"],
            "etapas": {},
        }
    etapas = manifest.setdefault("etapas", {})
    etapas["guion"] = {"estado": "ok"}
    etapas["aprobacion_guion"] = {
        "estado": "aprobado",
        "hash": hash_guion(guion),
    }
    guardar_json(manifest_path, manifest)
    return {
        "manifiesto": manifest_path,
        "hash": hash_guion(guion),
        "avisos": avisos,
    }


def verificar_aprobacion(raiz: str, guion: dict | None = None) -> tuple[bool, str]:
    """Comprueba aprobación solo cuando el proyecto usa manifiesto.

    Proyectos antiguos sin manifiesto conservan compatibilidad. Proyectos
    nuevos deben aprobar guion.json antes de iniciar voz o timeline.
    """
    raiz = os.path.abspath(raiz)
    manifest_path = os.path.join(raiz, "manifiesto.json")
    if not os.path.isfile(manifest_path):
        return True, "proyecto sin manifiesto (compatibilidad)"
    manifest = cargar_json(manifest_path)
    approval = manifest.get("etapas", {}).get("aprobacion_guion")
    if not isinstance(approval, dict) or approval.get("estado") != "aprobado":
        return False, "guion no aprobado; ejecuta guion.py aprobar --proyecto RUTA"
    if guion is None:
        guion_path = os.path.join(raiz, "guion.json")
        if not os.path.isfile(guion_path):
            return False, "falta guion.json"
        guion = cargar_json(guion_path)
    actual = hash_guion(guion)
    guardado = approval.get("hash")
    if actual != guardado:
        return False, "guion.json cambió después de la aprobación; vuelve a aprobar"
    return True, "guion aprobado"


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="comando", required=True)

    validar = sub.add_parser("validar")
    validar.add_argument("--proyecto", required=True)

    aprobar = sub.add_parser("aprobar")
    aprobar.add_argument("--proyecto", required=True)

    args = parser.parse_args()
    cfg = cargar_proyecto(args.proyecto)
    raiz = cfg["_raiz"]
    if args.comando == "validar":
        errores, avisos, guion = validar_guion(raiz)
        if errores:
            raise SystemExit("Guion inválido:\n  - " + "\n  - ".join(errores))
        print("Guion válido")
        for aviso in avisos:
            print("AVISO:", aviso)
    else:
        resultado = aprobar_guion(raiz)
        print("Guion aprobado")
        print("Hash:", resultado["hash"])
        for aviso in resultado["avisos"]:
            print("AVISO:", aviso)


if __name__ == "__main__":
    main()
