# -*- coding: utf-8 -*-
"""Valida los contratos generales de un proyecto estudio-manga."""
import argparse
import os
import sys

from comun import cargar_proyecto

if __package__:
    from .contratos import cargar_validar
else:
    sys.path.insert(0, os.path.dirname(__file__))
    from contratos import cargar_validar


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--proyecto", default=None)
    args = parser.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    raiz = cfg["_raiz"]
    contratos = (
        ("serie", "serie.json"),
        ("capitulo", "capitulo.json"),
        ("memoria", "memoria.json"),
        ("manifiesto", "manifiesto.json"),
    )
    problemas = []
    encontrados = 0
    for tipo, nombre in contratos:
        ruta = os.path.join(raiz, nombre)
        if not os.path.isfile(ruta):
            continue
        encontrados += 1
        _, errores = cargar_validar(ruta, tipo)
        if errores:
            problemas.extend(f"{nombre}: {error}" for error in errores)

    ruta_escenas = os.path.join(raiz, "escenas.json")
    if os.path.isfile(ruta_escenas):
        encontrados += 1
        import json
        try:
            with open(ruta_escenas, "r", encoding="utf-8") as handle:
                escenas = json.load(handle)
        except json.JSONDecodeError as exc:
            problemas.append(f"escenas.json: JSON invalido: {exc}")
        else:
            if not isinstance(escenas, list):
                problemas.append("escenas.json debe contener una lista")
            else:
                from contratos import validar
                for index, escena in enumerate(escenas, 1):
                    for error in validar("escena", escena):
                        problemas.append(f"escenas.json[{index}]: {error}")

    ruta_guion = os.path.join(raiz, "guion.json")
    if os.path.isfile(ruta_guion):
        import json
        try:
            with open(ruta_guion, "r", encoding="utf-8") as handle:
                guion = json.load(handle)
        except json.JSONDecodeError as exc:
            problemas.append(f"guion.json: JSON invalido: {exc}")
        else:
            encontrados += 1
            lineas = guion.get("lineas") if isinstance(guion, dict) else None
            if not isinstance(lineas, list):
                problemas.append("guion.json: falta la lista lineas")
            else:
                from contratos import validar
                for index, linea in enumerate(lineas, 1):
                    for error in validar("linea", linea):
                        problemas.append(f"guion.json lineas[{index}]: {error}")

    if encontrados == 0:
        raise SystemExit(
            "No se encontraron contratos para validar. Ejecuta nuevo_proyecto.py "
            "o crea serie.json, capitulo.json y memoria.json."
        )
    if problemas:
        raise SystemExit("Contratos invalidos:\n  - " + "\n  - ".join(problemas))
    print(f"Contratos validos en: {raiz}")


if __name__ == "__main__":
    main()
