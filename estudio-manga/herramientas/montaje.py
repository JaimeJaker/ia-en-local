# -*- coding: utf-8 -*-
"""Contratos y validaciones generales de montaje estudio-manga."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from comun import cargar_json, cargar_proyecto, dirs
from contratos import MAX_PANELES_SIMULTANEOS, agrupar_paneles


def _norm_panel(valor) -> str:
    return str(valor).strip().upper().split("/")[0]


def analizar_montaje(timeline: dict, meta: dict, guion: dict | None = None) -> dict:
    """Analiza línea, duración, panel y repetición sin conocer una serie concreta."""
    errores = []
    avisos = []
    metricas = {
        "lineas": 0,
        "una_imagen": 0,
        "dos_imagenes": 0,
        "tres_imagenes": 0,
        "lineas_secuenciales": 0,
        "paneles_repetidos": 0,
        "lineas_cortas": 0,
        "partes_altas": 0,
    }
    lineas = timeline.get("lineas") if isinstance(timeline, dict) else None
    if not isinstance(lineas, list):
        return {
            "ok": False,
            "errores": ["Timeline sin lista lineas"],
            "avisos": avisos,
            "metricas": metricas,
        }
    guion_por_id = {}
    if isinstance(guion, dict) and isinstance(guion.get("lineas"), list):
        guion_por_id = {
            str(linea.get("id", "")).strip().upper(): linea
            for linea in guion["lineas"]
            if isinstance(linea, dict)
        }

    anterior_conjunto = None
    anterior_id = None
    meta = meta if isinstance(meta, dict) else {}

    for index, linea in enumerate(lineas, 1):
        if not isinstance(linea, dict):
            errores.append(f"Línea {index}: no es un objeto")
            continue
        lid = str(linea.get("id") or f"L{index:02d}").strip().upper()
        metricas["lineas"] += 1
        paneles = linea.get("paneles")
        if not isinstance(paneles, list):
            paneles = [paneles] if paneles else []
        paneles = [_norm_panel(panel) for panel in paneles if panel]

        if not paneles:
            errores.append(f"{lid}: debe usar al menos un panel")
        elif len(agrupar_paneles(paneles)) > 1:
            metricas["lineas_secuenciales"] += 1
        elif len(paneles) == 1:
            metricas["una_imagen"] += 1
        elif len(paneles) == 2:
            metricas["dos_imagenes"] += 1
        else:
            metricas["tres_imagenes"] += 1

        for pid in paneles:
            if pid not in meta:
                errores.append(f"{lid}: panel inexistente {pid}")
                continue
            datos = meta[pid] if isinstance(meta[pid], dict) else {}
            if datos.get("util") is False:
                errores.append(f"{lid}: muestra el panel sin arte {pid}")
            if datos.get("encuadre") == "ancho":
                avisos.append(f"{lid}: el panel {pid} usa encuadre ancho; revisar recorte")
            if isinstance(datos.get("partes"), list) and datos["partes"]:
                metricas["partes_altas"] += 1

        conjunto = frozenset(paneles)
        if conjunto and conjunto == anterior_conjunto:
            metricas["paneles_repetidos"] += 1
            guion_actual = guion_por_id.get(lid, {})
            accion = guion_actual.get("accion") if isinstance(guion_actual, dict) else None
            consecuencia = guion_actual.get("consecuencia") if isinstance(guion_actual, dict) else None
            if not accion and not consecuencia:
                avisos.append(
                    f"{lid}: repite el conjunto visual de {anterior_id}; "
                    "confirmar que aporta expresión o acción nueva"
                )
        anterior_conjunto = conjunto
        anterior_id = lid

        try:
            inicio = float(linea["inicio"])
            fin = float(linea["fin"])
        except (KeyError, TypeError, ValueError):
            errores.append(f"{lid}: inicio o fin inválidos")
            continue
        duracion = fin - inicio
        if duracion < 1.5:
            metricas["lineas_cortas"] += 1
            avisos.append(
                f"{lid}: dura {duracion:.2f}s; confirmar que el panel tiene tiempo narrativo"
            )

    return {
        "ok": not errores,
        "errores": errores,
        "avisos": avisos,
        "metricas": metricas,
    }


def pasos_montaje(timeline: dict) -> list[dict]:
    """Devuelve una unidad visual por línea, sin importar el nombre de la serie."""
    salida = []
    if not isinstance(timeline, dict) or not isinstance(timeline.get("lineas"), list):
        return salida
    for linea in timeline["lineas"]:
        if not isinstance(linea, dict):
            continue
        paneles = linea.get("paneles")
        if not isinstance(paneles, list):
            paneles = [paneles] if paneles else []
        paneles = [_norm_panel(panel) for panel in paneles if panel]
        grupos = agrupar_paneles(paneles)
        salida.append({
            "id": linea.get("id"),
            "inicio": linea.get("inicio"),
            "fin": linea.get("fin"),
            "paneles": paneles,
            "grupos": grupos,
            "modo": (
                "secuencial" if len(grupos) > 1
                else "simultaneo" if len(paneles) > 1
                else "panel_unico"
            ),
        })
    return salida


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--proyecto", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    timeline_path = os.path.join(d["build"], "timeline.json")
    meta_path = os.path.join(d["build"], "paneles_meta.json")
    guion_path = os.path.join(d["raiz"], "guion.json")
    if not os.path.isfile(timeline_path):
        raise SystemExit("Falta build/timeline.json")
    if not os.path.isfile(meta_path):
        raise SystemExit("Falta build/paneles_meta.json")
    timeline = cargar_json(timeline_path)
    meta = cargar_json(meta_path)
    guion = cargar_json(guion_path) if os.path.isfile(guion_path) else None
    resultado = analizar_montaje(timeline, meta, guion)
    resultado["pasos"] = pasos_montaje(timeline)

    if args.json:
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
    else:
        print("Montaje:", "OK" if resultado["ok"] else "NO APROBADO")
        for error in resultado["errores"]:
            print("  ERROR:", error)
        for aviso in resultado["avisos"]:
            print("  aviso:", aviso)
        metricas = resultado["metricas"]
        print(
            f"  líneas: {metricas['lineas']}  "
            f"1 panel: {metricas['una_imagen']}  "
            f"2 paneles: {metricas['dos_imagenes']}  "
            f"3 paneles: {metricas['tres_imagenes']}  "
            f"líneas secuenciales: {metricas['lineas_secuenciales']}  "
            f"repetidos: {metricas['paneles_repetidos']}"
        )
    return 0 if resultado["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
