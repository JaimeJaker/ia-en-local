# -*- coding: utf-8 -*-
"""Fusiona las tandas que escribe el modelo (lotes/*.json) en guion.json.

Acepta, por cada lote, cualquiera de estas formas:
    {"lineas": [ ... ]}
    [ ... ]
    {"lines": [ ... ]}
    { "texto": "...", "paneles": ["P001"], "pausa": 0.25 }   (una sola línea)

Cada línea puede usar texto/text/narracion/frase, paneles/panels/panel y
pausa/pause. Los IDs de panel se normalizan: p003/1 -> P003.

Uso:
    python fusionar_guion.py --proyecto "D:\\videos\\Player 12"
"""
import argparse
import os
import re
import sys

from comun import (cargar_json, cargar_proyecto, dirs, guardar_json,
                   natural_key)


def lineas_de(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for clave in ("lineas", "lines", "guion", "dialogos"):
            if isinstance(obj.get(clave), list):
                return obj[clave]
        if any(k in obj for k in ("texto", "text", "narracion", "frase")):
            return [obj]
    return []


def campo(d, *nombres, defecto=None):
    for n in nombres:
        if n in d and d[n] not in (None, ""):
            return d[n]
    return defecto


def norm_panel(p):
    s = str(p).strip().upper()
    s = s.split("/")[0]
    if re.fullmatch(r"\d+", s):
        s = "P" + s.zfill(3)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--lotes", default=None)
    ap.add_argument("--salida", default="guion.json")
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    carpeta = args.lotes or d["lotes"]
    archivos = sorted((f for f in os.listdir(carpeta) if f.lower().endswith(".json")),
                      key=natural_key)
    if not archivos:
        raise SystemExit(f"No hay lotes JSON en {carpeta}. El modelo aún no escribió nada.")

    paneles = cargar_json(os.path.join(d["raiz"], "paneles.json"))
    validos = {p["id"] for p in paneles}

    lineas, avisos = [], []
    for fn in archivos:
        obj = cargar_json(os.path.join(carpeta, fn))
        crudas = lineas_de(obj)
        if not crudas:
            avisos.append(f"{fn}: sin líneas reconocibles")
            continue
        for cruda in crudas:
            if not isinstance(cruda, dict):
                avisos.append(f"{fn}: línea no es objeto JSON")
                continue
            texto = str(campo(cruda, "texto", "text", "narracion", "frase", defecto="")).strip()
            if not texto:
                avisos.append(f"{fn}: línea sin texto, se omite")
                continue
            bruto = campo(cruda, "paneles", "panels", "panel", defecto=[])
            if isinstance(bruto, str):
                bruto = [bruto]
            pids = []
            for p in bruto:
                pid = norm_panel(p)
                if pid not in validos:
                    avisos.append(f"{fn}: panel inexistente '{p}' -> '{pid}' (se conserva)")
                pids.append(pid)
            if not pids:
                avisos.append(f"{fn}: línea sin paneles: {texto[:40]}...")
            try:
                pausa = float(campo(cruda, "pausa", "pause", defecto=cfg["pausa_defecto"]))
            except (TypeError, ValueError):
                pausa = cfg["pausa_defecto"]
            pausa = min(max(pausa, 0.1), 1.5)
            lineas.append({"texto": texto, "paneles": pids, "pausa": round(pausa, 3)})

    if not lineas:
        raise SystemExit("No se pudo construir ninguna línea. Revisa los lotes.")

    for i, ln in enumerate(lineas, 1):
        ln["id"] = f"L{i:02d}"

    usado = {p for ln in lineas for p in ln["paneles"]}
    sin_usar = sorted(validos - usado)
    guion = {
        "serie": cfg["serie"], "capitulo": cfg["capitulo"], "parte": cfg["parte"],
        "voz": cfg["voz"], "rate": cfg["rate"],
        "lineas": lineas,
    }
    ruta = os.path.join(d["raiz"], args.salida)
    guardar_json(ruta, guion)

    print(f"Guion: {ruta}")
    print(f"Líneas: {len(lineas)}   paneles usados: {len(usado)}/{len(validos)}")
    if sin_usar:
        print(f"Paneles sin usar ({len(sin_usar)}): {', '.join(sin_usar[:20])}"
              + (" ..." if len(sin_usar) > 20 else ""))
    for a in avisos:
        print("  AVISO:", a)
    print("\nSiguiente: prepara voz/ y ejecuta audio.py")


if __name__ == "__main__":
    main()
