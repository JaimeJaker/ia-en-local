# -*- coding: utf-8 -*-
"""Memoria persistente y contexto compacto para proyectos estudio-manga."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Iterable

from comun import cargar_json, cargar_proyecto, guardar_json
from contratos import validar_memoria


def memoria_vacia(serie: str) -> dict:
    return {
        "schema": "manga-memoria/v1",
        "serie": serie,
        "memoria_corta": {
            "ultimas_lineas": [],
            "personaje_activo": None,
            "lugar": None,
            "conflicto": None,
        },
        "memoria_capitulo": {
            "personajes": [],
            "relaciones": [],
            "decisiones": [],
            "revelaciones": [],
            "amenazas": [],
            "estado_final": {},
        },
        "memoria_serie": {
            "hechos_confirmados": [],
            "hilos_abiertos": [],
            "arcos": [],
        },
        "hilos_abiertos": [],
    }


def cargar_memoria(raiz: str, serie: str | None = None) -> dict:
    ruta = os.path.join(os.path.abspath(raiz), "memoria.json")
    if os.path.isfile(ruta):
        datos = cargar_json(ruta)
        if not isinstance(datos, dict):
            raise SystemExit(f"{ruta} debe contener un objeto JSON.")
        return datos
    return memoria_vacia(serie or "Serie")


def guardar_memoria(raiz: str, memoria: dict) -> str:
    ruta = os.path.join(os.path.abspath(raiz), "memoria.json")
    guardar_json(ruta, memoria)
    return ruta


def _lista_unica(valores: Iterable) -> list:
    resultado = []
    vistos = set()
    for valor in valores:
        if not isinstance(valor, (str, dict)):
            continue
        clave = json.dumps(valor, ensure_ascii=False, sort_keys=True) if isinstance(valor, dict) else valor
        if clave in vistos:
            continue
        vistos.add(clave)
        resultado.append(valor)
    return resultado


def _personajes_linea(linea: dict) -> list[str]:
    resultado = []
    for clave in ("personajes", "personaje"):
        valor = linea.get(clave)
        if isinstance(valor, str):
            resultado.append(valor)
        elif isinstance(valor, list):
            resultado.extend(str(item).strip() for item in valor if str(item).strip())
    rotulo = linea.get("rotulo")
    if isinstance(rotulo, str) and rotulo.strip():
        resultado.append(rotulo.strip())
    elif isinstance(rotulo, dict):
        texto = rotulo.get("texto")
        if isinstance(texto, str) and texto.strip():
            resultado.append(texto.strip())
    return _lista_unica(resultado)


def actualizar_memoria_corta(memoria: dict, lineas: list[dict], limite: int = 8) -> dict:
    cortas = memoria.setdefault("memoria_corta", {})
    lineas_validas = []
    personaje_activo = None
    for linea in lineas:
        if not isinstance(linea, dict):
            continue
        texto = str(linea.get("texto", "")).strip()
        if texto:
            lineas_validas.append({"id": linea.get("id"), "texto": texto})
        personajes = _personajes_linea(linea)
        if personajes:
            personaje_activo = personajes[-1]
    cortas["ultimas_lineas"] = lineas_validas[-limite:]
    cortas["personaje_activo"] = personaje_activo
    return memoria


def actualizar_memoria_capitulo(
    memoria: dict,
    lineas: list[dict],
    relaciones: Iterable | None = None,
    decisiones: Iterable | None = None,
    revelaciones: Iterable | None = None,
    amenazas: Iterable | None = None,
) -> dict:
    capitulo = memoria.setdefault("memoria_capitulo", {})
    personajes = []
    hechos = []
    lugares = []
    for linea in lineas:
        if not isinstance(linea, dict):
            continue
        personajes.extend(_personajes_linea(linea))
        for clave in ("hechos", "hecho"):
            valor = linea.get(clave)
            if isinstance(valor, str):
                hechos.append(valor)
            elif isinstance(valor, list):
                hechos.extend(str(item).strip() for item in valor if str(item).strip())
        lugar = linea.get("lugar")
        if isinstance(lugar, str) and lugar.strip():
            lugares.append(lugar.strip())

    capitulo["personajes"] = _lista_unica(personajes)
    capitulo["relaciones"] = _lista_unica(list(relaciones or []))
    capitulo["decisiones"] = _lista_unica(list(decisiones or []))
    capitulo["revelaciones"] = _lista_unica(list(revelaciones or []))
    capitulo["amenazas"] = _lista_unica(list(amenazas or []))
    capitulo["estado_final"] = {
        "ultimo_texto": str(lineas[-1].get("texto", "")).strip() if lineas and isinstance(lineas[-1], dict) else "",
        "lugares": _lista_unica(lugares),
        "hechos": _lista_unica(hechos),
    }
    if lineas:
        textos = [str(linea.get("texto", "")).strip() for linea in lineas if isinstance(linea, dict)]
        resumen = " ".join(textos)
        palabras = resumen.split()
        capitulo["resumen"] = " ".join(palabras[:120]) + ("..." if len(palabras) > 120 else "")
    return memoria


def actualizar_memoria_serie(memoria: dict) -> dict:
    capitulo = memoria.setdefault("memoria_capitulo", {})
    serie = memoria.setdefault("memoria_serie", {})
    hechos = list(capitulo.get("estado_final", {}).get("hechos", []))
    revelaciones = list(capitulo.get("revelaciones", []))
    serie["hechos_confirmados"] = _lista_unica(
        list(serie.get("hechos_confirmados", [])) + hechos + revelaciones
    )
    serie["hilos_abiertos"] = _lista_unica(
        list(serie.get("hilos_abiertos", []))
        + list(capitulo.get("amenazas", []))
        + list(memoria.get("hilos_abiertos", []))
    )
    memoria["hilos_abiertos"] = _lista_unica(serie["hilos_abiertos"])
    return memoria


def cerrar_capitulo(raiz: str) -> dict:
    cfg = cargar_proyecto(raiz)
    memoria = cargar_memoria(raiz, cfg["serie"])
    ruta_guion = os.path.join(os.path.abspath(raiz), "guion.json")
    lineas = []
    if os.path.isfile(ruta_guion):
        guion = cargar_json(ruta_guion)
        if isinstance(guion, dict) and isinstance(guion.get("lineas"), list):
            lineas = guion["lineas"]
    memoria = actualizar_memoria_corta(memoria, lineas)
    memoria = actualizar_memoria_capitulo(memoria, lineas)
    memoria = actualizar_memoria_serie(memoria)
    guardar_memoria(raiz, memoria)
    return memoria


def importar_desde(origen: str, destino: str) -> dict:
    origen_cfg = cargar_proyecto(origen)
    destino_cfg = cargar_proyecto(destino)
    memoria_origen = cargar_memoria(origen, origen_cfg["serie"])
    memoria_destino = cargar_memoria(destino, destino_cfg["serie"])
    for etiqueta, datos in (("origen", memoria_origen), ("destino", memoria_destino)):
        errores = validar_memoria(datos)
        if errores:
            raise SystemExit(
                f"memoria.json de {etiqueta} inválida:\n  - "
                + "\n  - ".join(errores)
            )
    serie_origen = str(origen_cfg["serie"]).strip()
    serie_destino = str(destino_cfg["serie"]).strip()
    if serie_origen.casefold() != serie_destino.casefold():
        raise SystemExit(
            "No se puede importar memoria entre series distintas "
            f"({serie_origen!r} -> {serie_destino!r})."
        )
    for etiqueta, memoria, esperada in (
        ("origen", memoria_origen, serie_origen),
        ("destino", memoria_destino, serie_destino),
    ):
        registrada = str(memoria.get("serie") or "").strip()
        if registrada and registrada.casefold() != esperada.casefold():
            raise SystemExit(
                f"La memoria de {etiqueta} pertenece a {registrada!r}, "
                f"no a {esperada!r}; no se mezclará el contexto."
            )
    memoria_destino["serie"] = serie_destino
    memoria_destino["memoria_serie"] = {
        "hechos_confirmados": _lista_unica(
            list(memoria_destino["memoria_serie"].get("hechos_confirmados", []))
            + list(memoria_origen["memoria_serie"].get("hechos_confirmados", []))
        ),
        "hilos_abiertos": _lista_unica(
            list(memoria_destino["memoria_serie"].get("hilos_abiertos", []))
            + list(memoria_origen["memoria_serie"].get("hilos_abiertos", []))
        ),
        "arcos": _lista_unica(
            list(memoria_destino["memoria_serie"].get("arcos", []))
            + list(memoria_origen["memoria_serie"].get("arcos", []))
        ),
    }
    memoria_destino["hilos_abiertos"] = _lista_unica(
        memoria_destino["memoria_serie"]["hilos_abiertos"]
    )
    resumen_anterior = memoria_origen.get("memoria_capitulo", {}).get("resumen")
    memoria_destino.setdefault("contexto_anterior", {})
    memoria_destino["contexto_anterior"] = {
        "serie": origen_cfg["serie"],
        "capitulo": origen_cfg["capitulo"],
        "resumen": str(resumen_anterior).strip() if resumen_anterior else "",
        "personajes": _lista_unica(
            memoria_origen.get("memoria_capitulo", {}).get("personajes", [])
        ),
        "hilos_abiertos": _lista_unica(
            memoria_origen["memoria_serie"].get("hilos_abiertos", [])
        ),
    }
    guardar_memoria(destino, memoria_destino)
    return memoria_destino


def contexto_para_prompt(memoria: dict, limite_lineas: int = 5) -> str:
    cortas = memoria.get("memoria_corta", {})
    lineas = cortas.get("ultimas_lineas", [])
    if isinstance(lineas, list):
        textos = [
            str(linea.get("texto", "")).strip()
            for linea in lineas[-limite_lineas:]
            if isinstance(linea, dict) and str(linea.get("texto", "")).strip()
        ]
    else:
        textos = []

    partes = []
    if textos:
        partes.append("Últimas líneas confirmadas: " + " ".join(textos))
    if cortas.get("personaje_activo"):
        partes.append("Personaje activo: " + str(cortas["personaje_activo"]))
    if cortas.get("lugar"):
        partes.append("Lugar: " + str(cortas["lugar"]))
    if cortas.get("conflicto"):
        partes.append("Conflicto: " + str(cortas["conflicto"]))

    hilos = memoria.get("hilos_abiertos", [])
    if not hilos:
        hilos = memoria.get("memoria_serie", {}).get("hilos_abiertos", [])
    if isinstance(hilos, list) and hilos:
        partes.append("Hilos abiertos: " + "; ".join(str(item) for item in hilos[:8]))

    hechos = memoria.get("memoria_serie", {}).get("hechos_confirmados", [])
    if isinstance(hechos, list) and hechos:
        partes.append("Hechos confirmados: " + "; ".join(str(item) for item in hechos[:12]))

    contexto_anterior = memoria.get("contexto_anterior")
    if isinstance(contexto_anterior, dict):
        resumen = str(contexto_anterior.get("resumen", "")).strip()
        if resumen:
            partes.append("Resumen del capítulo anterior: " + resumen)

    return "\n".join(partes)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="comando", required=True)

    contexto = sub.add_parser("contexto")
    contexto.add_argument("--proyecto", required=True)
    contexto.add_argument("--limite-lineas", type=int, default=5)

    cerrar = sub.add_parser("cerrar")
    cerrar.add_argument("--proyecto", required=True)

    importar = sub.add_parser("importar")
    importar.add_argument("--desde", required=True)
    importar.add_argument("--proyecto", required=True)

    args = parser.parse_args()
    if args.comando == "contexto":
        cfg = cargar_proyecto(args.proyecto)
        memoria = cargar_memoria(cfg["_raiz"], cfg["serie"])
        print(contexto_para_prompt(memoria, args.limite_lineas))
    elif args.comando == "cerrar":
        memoria = cerrar_capitulo(args.proyecto)
        print("Memoria cerrada: " + os.path.join(os.path.abspath(args.proyecto), "memoria.json"))
        print("Personajes: " + ", ".join(str(item) for item in memoria["memoria_capitulo"].get("personajes", [])))
    elif args.comando == "importar":
        memoria = importar_desde(args.desde, args.proyecto)
        print("Contexto heredado: " + os.path.join(os.path.abspath(args.proyecto), "memoria.json"))


if __name__ == "__main__":
    main()
