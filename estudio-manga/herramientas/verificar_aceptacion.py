# -*- coding: utf-8 -*-
"""Puerta local de aceptación para proyectos de manga/manhwa/webtoon."""
import argparse
import json
import os
import sys

from comun import cargar_json

RAIZ_HERRAMIENTAS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RAIZ_HERRAMIENTAS)
import audio_ambiente
import montaje
from contratos import MAX_PANELES_SIMULTANEOS


def _texto_contiene_parte(valor):
    if not isinstance(valor, str):
        return False
    return "parte" in valor.lower()


def verificar_aceptacion(proyecto, video=None):
    raiz = os.path.abspath(proyecto)
    errores = []
    avisos = []
    metricas = {}

    ruta_cfg = os.path.join(raiz, "proyecto.json")
    ruta_plan = os.path.join(raiz, "plan.md")
    if not os.path.isfile(ruta_cfg):
        errores.append("Falta proyecto.json en la raíz.")
        cfg = {}
    else:
        cfg = cargar_json(ruta_cfg)
    if not os.path.isfile(ruta_plan):
        errores.append("Falta plan.md en la raíz.")

    if os.path.isdir(os.path.join(raiz, "proyecto")):
        errores.append("Existe una subcarpeta proyecto/ prohibida por R3.")

    for clave in ("serie", "titulo", "subtitulo", "siguiente",
                  "nombre_salida", "slug", "archivo_salida"):
        if _texto_contiene_parte(cfg.get(clave)):
            errores.append(f"{clave} contiene «parte».")

    if float(cfg.get("titulo_dur", 0) or 0) != 0:
        errores.append("titulo_dur debe ser 0.")
    if float(cfg.get("cierre_dur", 0) or 0) != 0:
        errores.append("cierre_dur debe ser 0.")
    if str(cfg.get("encuadre", "contain")).lower() != "contain":
        avisos.append("encuadre recomendado: contain.")

    ruta_guion = os.path.join(raiz, "guion.json")
    lineas = []
    if os.path.isfile(ruta_guion):
        guion = cargar_json(ruta_guion)
        lineas = guion.get("lineas") or []
    else:
        errores.append("Falta guion.json.")

    total_lineas = len(lineas)
    con_un_panel = 0
    con_dos_paneles = 0
    con_tres_paneles = 0
    con_mas_tres = 0
    ids_linea = set()
    for linea in lineas:
        if not isinstance(linea, dict):
            continue
        lid = str(linea.get("id") or "").strip().upper()
        if lid:
            ids_linea.add(lid)
        paneles = linea.get("paneles") or []
        if not isinstance(paneles, list):
            paneles = [paneles]
        cantidad = len([pid for pid in paneles if pid])
        if cantidad == 1:
            con_un_panel += 1
        elif cantidad == 2:
            con_dos_paneles += 1
        elif cantidad == 3:
            con_tres_paneles += 1
        elif cantidad > MAX_PANELES_SIMULTANEOS:
            con_mas_tres += 1
            errores.append(
                f"{lid or 'línea'} usa {cantidad} paneles "
                f"(>{MAX_PANELES_SIMULTANEOS})."
            )
        texto = str(linea.get("texto") or "")
        if "en la imagen" in texto.lower() or "en este panel" in texto.lower():
            errores.append(f"{lid or 'línea'} describe una viñeta.")
        if "parte " in texto.lower():
            errores.append(f"{lid or 'línea'} contiene «Parte».")
    porcentaje_un_panel = (
        round(con_un_panel * 100.0 / total_lineas, 1) if total_lineas else 0.0
    )
    metricas.update({
        "lineas": total_lineas,
        "una_imagen": con_un_panel,
        "dos_imagenes": con_dos_paneles,
        "tres_imagenes": con_tres_paneles,
        "mas_tres": con_mas_tres,
        "porcentaje_un_panel": porcentaje_un_panel,
    })
    if porcentaje_un_panel < 95.0 and total_lineas:
        avisos.append("Menos del 95 % de líneas usa un solo panel.")

    ruta_meta = os.path.join(raiz, "build", "paneles_meta.json")
    if os.path.isfile(ruta_meta):
        meta = cargar_json(ruta_meta)
        refs_sin_arte = []
        for linea in lineas:
            for pid in linea.get("paneles") or []:
                datos = meta.get(str(pid).strip().upper()) or {}
                if datos.get("util") is False:
                    refs_sin_arte.append(str(pid).strip().upper())
        if refs_sin_arte:
            errores.append(
                "Guion cita paneles sin arte: " + ", ".join(sorted(set(refs_sin_arte)))
            )

    ruta_timeline = os.path.join(raiz, "build", "timeline.json")
    if os.path.isfile(ruta_timeline):
        timeline = cargar_json(ruta_timeline)
        ruta_meta = os.path.join(raiz, "build", "paneles_meta.json")
        meta_montaje = cargar_json(ruta_meta) if os.path.isfile(ruta_meta) else {}
        revision_montaje = montaje.analizar_montaje(timeline, meta_montaje, guion if os.path.isfile(ruta_guion) else None)
        errores.extend(revision_montaje["errores"])
        avisos.extend(revision_montaje["avisos"])
        metricas["montaje"] = revision_montaje["metricas"]
        lineas_timeline = timeline.get("lineas") or []
        ids_timeline = {
            str(linea.get("id")).strip().upper()
            for linea in lineas_timeline
            if isinstance(linea, dict) and linea.get("id")
        }
        faltantes = sorted(ids_linea - ids_timeline)
        if faltantes:
            errores.append(
                "Líneas ausentes de timeline: " + ", ".join(faltantes)
            )
    else:
        errores.append("Falta build/timeline.json.")
        timeline = {}

    pistas = audio_ambiente.cargar_catalogo_musica()
    efectos = audio_ambiente.cargar_catalogo_sfx()
    if timeline:
        revision = audio_ambiente.revisar_audio(
            cfg, timeline, pistas, efectos, raiz=raiz
        )
        errores.extend(revision["errores"])
        avisos.extend(revision["avisos"])
        metricas["musica"] = revision["musica"]
        metricas["sfx"] = revision["sfx"]

    if video:
        from compartido.media import check_video
        metadata, fallos = check_video(
            video,
            width=1920,
            height=1080,
            fps=30,
            require_audio=not cfg.get("sin_audio", False),
        )
        metricas["video"] = metadata
        errores.extend(fallos)

    resultado = {
        "ok": not errores,
        "errores": errores,
        "avisos": avisos,
        "metricas": metricas,
    }
    return resultado


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--proyecto", required=True)
    parser.add_argument("--video", default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    resultado = verificar_aceptacion(args.proyecto, args.video)
    if args.json:
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
    else:
        print("Aceptación:", "OK" if resultado["ok"] else "NO APROBADA")
        for error in resultado["errores"]:
            print(f"  ERROR: {error}")
        for aviso in resultado["avisos"]:
            print(f"  aviso: {aviso}")
        print(f"  líneas: {resultado['metricas'].get('lineas', 0)}")
    return 0 if resultado["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
