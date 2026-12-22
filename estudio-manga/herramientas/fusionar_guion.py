# -*- coding: utf-8 -*-
"""Fusiona las tandas que escribe el modelo (lotes/*.json) en guion.json.

Acepta, por cada lote, cualquiera de estas formas:
    {"lineas": [ ... ]}
    [ ... ]
    {"lines": [ ... ]}
    { "texto": "...", "paneles": ["P001"], "pausa": 0.25 }   (una sola línea)

Cada línea puede usar texto/text/narracion/frase, paneles/panels/panel,
pausa/pause y rotulo/caption (opcional). Los IDs de panel se normalizan:
p003/1 -> P003.

Uso:
    python fusionar_guion.py --proyecto "D:\\videos\\Player 12"
"""
import argparse
import math
import os
import re

from comun import (
    cargar_json,
    cargar_glosario_serie,
    cargar_proyecto,
    dirs,
    guardar_json,
    natural_key,
)
from contratos import MAX_PANELES_SIMULTANEOS
from guion import texto_canonico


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
    glosario = cargar_glosario_serie(d["raiz"])
    carpeta = args.lotes or d["lotes"]
    archivos = sorted((f for f in os.listdir(carpeta) if f.lower().endswith(".json")),
                      key=natural_key)
    if not archivos:
        raise SystemExit(f"No hay lotes JSON en {carpeta}. El modelo aún no escribió nada.")

    paneles = cargar_json(os.path.join(d["raiz"], "paneles.json"))
    validos = {p["id"] for p in paneles}
    manifest_path = os.path.join(d["hojas"], "manifest.json")
    if not os.path.isfile(manifest_path):
        raise SystemExit("Falta hojas/manifest.json. Vuelve a ejecutar paneles.py antes de fusionar lotes.")
    manifest = cargar_json(manifest_path)
    if not isinstance(manifest, dict) or manifest.get("schema") != "manga-sheets/v1":
        raise SystemExit(f"Esquema inválido en {manifest_path}; vuelve a ejecutar paneles.py.")
    sheet_map = manifest.get("sheets")
    if not isinstance(sheet_map, dict):
        raise SystemExit(f"El mapa de hojas de {manifest_path} es inválido.")

    lineas, avisos, errores = [], [], []
    for fn in archivos:
        lote_match = re.fullmatch(r"lote_(\d+)", os.path.splitext(fn)[0], re.IGNORECASE)
        if not lote_match:
            errores.append(f"{fn}: nombre no reconocible; se esperaba lote_NN.json")
            continue
        hoja = f"sheet_{int(lote_match.group(1)):02d}.jpg"
        ids_hoja = sheet_map.get(hoja)
        if not isinstance(ids_hoja, list) or not ids_hoja:
            errores.append(f"{fn}: no hay IDs registrados para {hoja}")
            continue
        permitidos = {str(pid).upper() for pid in ids_hoja}
        obj = cargar_json(os.path.join(carpeta, fn))
        crudas = lineas_de(obj)
        if not 3 <= len(crudas) <= 6:
            errores.append(f"{fn}: cada lote debe tener entre 3 y 6 líneas.")
            continue
        errores_lote = []
        nuevas_lineas = []
        for cruda in crudas:
            if not isinstance(cruda, dict):
                errores_lote.append("línea no es objeto JSON")
                continue
            texto = str(campo(cruda, "texto", "text", "narracion", "frase", defecto="")).strip()
            if not texto:
                errores_lote.append("línea sin texto")
                continue
            texto = texto_canonico(texto, glosario)
            bruto = campo(cruda, "paneles", "panels", "panel", defecto=[])
            if isinstance(bruto, str):
                bruto = [bruto]
            if (not isinstance(bruto, list)
                    or not 1 <= len(bruto) <= MAX_PANELES_SIMULTANEOS):
                errores_lote.append(
                    f"referencias inválidas para la línea «{texto[:40]}» "
                    f"(1 panel por defecto; máximo {MAX_PANELES_SIMULTANEOS} "
                    "si son acción/reacción simultánea)"
                )
                continue
            pids = []
            for p in bruto:
                pid = norm_panel(p)
                if pid not in validos:
                    errores_lote.append(f"panel inexistente '{p}' -> '{pid}'")
                elif pid not in permitidos:
                    errores_lote.append(f"panel '{pid}' no pertenece a {hoja}")
                pids.append(pid)
            if len(set(pids)) != len(pids):
                errores_lote.append(f"panel repetido en la línea «{texto[:40]}»")
            try:
                pausa = float(campo(cruda, "pausa", "pause", defecto=cfg["pausa_defecto"]))
            except (TypeError, ValueError):
                errores_lote.append(f"pausa inválida en «{texto[:40]}»")
                continue
            if not math.isfinite(pausa) or not 0.2 <= pausa <= 0.5:
                errores_lote.append(f"pausa fuera del rango 0.2–0.5 en «{texto[:40]}»")
                continue
            nueva = {"texto": texto, "paneles": pids, "pausa": round(pausa, 3)}
            rotulo = campo(cruda, "rotulo", "caption", defecto=None)
            if isinstance(rotulo, dict):
                rotulo = campo(rotulo, "texto", "text", "caption", defecto=None)
            if isinstance(rotulo, str):
                rotulo = " ".join(rotulo.split())
                if len(rotulo) > 64:
                    errores_lote.append(f"rótulo demasiado largo en la línea «{texto[:40]}»")
                    continue
                if rotulo:
                    nueva["rotulo"] = rotulo
            elif rotulo is not None:
                errores_lote.append(f"rótulo inválido en la línea «{texto[:40]}»")
                continue
            nuevas_lineas.append(nueva)
        if errores_lote:
            errores.extend(f"{fn}: {error}" for error in errores_lote)
        else:
            lineas.extend(nuevas_lineas)

    if errores:
        raise SystemExit("No se fusionó el guion por errores de validación:\n  - " + "\n  - ".join(errores))
    if not lineas:
        raise SystemExit("No se pudo construir ninguna línea. Revisa los lotes.")

    for i, ln in enumerate(lineas, 1):
        ln["id"] = f"L{i:02d}"
        if len(ln["paneles"]) > 1:
            avisos.append(
                f"L{i:02d} usa {len(ln['paneles'])} paneles: "
                "solo si muestran acción/reacción simultánea."
            )

    usado = {p for ln in lineas for p in ln["paneles"]}
    sin_usar = sorted(validos - usado)
    guion = {
        "serie": cfg["serie"], "capitulo": cfg["capitulo"],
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
