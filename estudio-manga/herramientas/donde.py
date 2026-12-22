# -*- coding: utf-8 -*-
"""Inspector rápido: qué suena y qué se ve en un segundo T o línea LXX.

Uso:
    python donde.py --proyecto "F:\\ruta\\proyecto" --segundo 45
    python donde.py --proyecto "F:\\ruta\\proyecto" --linea L14 --json
"""
import argparse
import json
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PKG_ROOT = os.path.dirname(_HERE)
_PIPELINE = os.path.join(_PKG_ROOT, "pipeline")
for _p in (_HERE, _PIPELINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from comun import cargar_json, cargar_proyecto, dirs
import render as render_mod


def _cargar_opcional(ruta, defecto):
    if os.path.isfile(ruta):
        return cargar_json(ruta)
    return defecto


def _resolver_sfx_en(item, inicios_linea, fps):
    if "en_linea" in item or "linea" in item:
        lid = str(item.get("en_linea") or item.get("linea") or "").strip().upper()
        if lid not in inicios_linea:
            return None
        return round(max(0.0, inicios_linea[lid] + float(item.get("offset", 0.0))), 3)
    if "frame" in item:
        return round(float(item["frame"]) / max(1, int(fps)), 3)
    if "en" in item:
        return round(float(item["en"]), 3)
    return None


def _musica_activa(cfg, timeline, t, total):
    valor = cfg.get("musica")
    if not valor:
        return []
    if isinstance(valor, str):
        return [{"archivo": valor, "volumen_db": cfg.get("musica_db", -22)}]
    if isinstance(valor, dict):
        return [{"archivo": valor.get("archivo"), "situacion": valor.get("situacion"),
                 "volumen": valor.get("volumen")}]
    if not isinstance(valor, list):
        return []

    mapa = {
        str(ln["id"]).strip().upper(): ln
        for ln in timeline.get("lineas") or []
        if isinstance(ln, dict) and ln.get("id")
    }
    activas = []
    for item in valor:
        if not isinstance(item, dict):
            continue
        en_linea = item.get("en_linea") or item.get("inicio_linea")
        if en_linea is not None:
            lid = str(en_linea).strip().upper()
            if lid not in mapa:
                continue
            inicio = float(mapa[lid]["inicio"])
        else:
            inicio = float(item.get("en", item.get("inicio", 0.0)))
        hasta_linea = item.get("hasta_linea") or item.get("fin_linea")
        if hasta_linea is not None:
            lid_fin = str(hasta_linea).strip().upper()
            fin = float(mapa[lid_fin]["fin"]) if lid_fin in mapa else float(total)
        else:
            fin = float(item.get("hasta", item.get("fin", total)))
        fin = min(fin, float(total))
        if inicio <= t <= fin:
            activas.append({
                "archivo": item.get("archivo"),
                "situacion": item.get("situacion"),
                "inicio": round(inicio, 3),
                "fin": round(fin, 3),
                "volumen": item.get("volumen"),
            })
    return activas


def inspeccionar_proyecto(proyecto=None, segundo=None, linea_id=None):
    """Devuelve un resumen estructurado de qué se ve y suena en un segundo o línea."""
    if (segundo is None) == (linea_id is None):
        raise ValueError("Indica exactamente uno de 'segundo' o 'linea_id'.")

    cfg = cargar_proyecto(proyecto)
    d = dirs(cfg)
    tl_path = os.path.join(d["build"], "timeline.json")
    if not os.path.isfile(tl_path):
        raise FileNotFoundError(f"Falta {tl_path}. Ejecuta audio.py primero.")
    timeline = cargar_json(tl_path)
    lineas = timeline.get("lineas") or []
    if not lineas:
        raise ValueError("La timeline no contiene líneas.")

    meta = _cargar_opcional(os.path.join(d["build"], "paneles_meta.json"), {})
    guion = _cargar_opcional(os.path.join(d["raiz"], "guion.json"), {})
    guion_por_id = {
        str(ln.get("id", "")).strip().upper(): ln
        for ln in guion.get("lineas") or []
        if isinstance(ln, dict) and ln.get("id")
    }

    total = float(timeline.get("total", 0.0))
    titulo = float(timeline.get("titulo", 0.0))
    cierre = float(timeline.get("cierre", 0.0))

    linea_obj = None
    zona = "linea"
    if linea_id is not None:
        objetivo = str(linea_id).strip().upper()
        for ln in lineas:
            if str(ln.get("id", "")).strip().upper() == objetivo:
                linea_obj = ln
                break
        if linea_obj is None:
            raise ValueError(f"No existe la línea '{linea_id}' en timeline.json.")
        t = float(linea_obj["inicio"])
    else:
        t = float(segundo)
        if not math.isfinite(t) or t < 0 or t > total:
            raise ValueError(f"Segundo fuera de rango (0.0 .. {total:.3f}): {segundo}")
        if titulo > 0 and t < titulo:
            zona = "titulo"
        elif cierre > 0 and t >= total - cierre:
            zona = "cierre"
        else:
            for idx, ln in enumerate(lineas):
                inicio = float(ln["inicio"])
                fin = float(ln["fin"])
                fin_ext = float(lineas[idx + 1]["inicio"]) if idx + 1 < len(lineas) else (total - cierre)
                if inicio <= t < fin:
                    linea_obj = ln
                    zona = "linea"
                    break
                if fin <= t < fin_ext:
                    linea_obj = ln
                    zona = "pausa_entre_lineas"
                    break
            if linea_obj is None and lineas:
                linea_obj = lineas[-1]
                zona = "pausa_entre_lineas"

    shot_info = None
    paneles_detalle = []
    if meta:
        shots = render_mod.build_shots(timeline, meta)
        elegido = None
        elegido_idx = None
        for idx, sh in enumerate(shots):
            if float(sh["start"]) <= t < float(sh["end"]) or (
                t == float(sh["end"]) and idx == len(shots) - 1
            ):
                elegido = sh
                elegido_idx = idx
                break
        if elegido is not None:
            pids = elegido.get("paneles") or [elegido["panel"]]
            tipo_shot = "collage" if len(pids) >= 2 else "unico"
            if len(pids) >= 2:
                movimiento = "collage_escalonado"
            else:
                movimiento = render_mod.kb_params(pids[0], elegido_idx, meta, int(cfg["alto"]))["modo"]
            shot_info = {
                "index": elegido_idx,
                "archivo": os.path.join(d["shots"], f"shot_{elegido_idx:03d}.mp4"),
                "start": elegido["start"],
                "end": elegido["end"],
                "tipo": tipo_shot,
                "movimiento": movimiento,
                "paneles": pids,
            }
            for pid in pids:
                if pid.startswith("_"):
                    paneles_detalle.append({
                        "id": pid,
                        "bg_ruta": os.path.join(d["bg"], pid + ".png"),
                    })
                    continue
                pm = meta.get(pid) or {}
                src = pm.get("src")
                paneles_detalle.append({
                    "id": pid,
                    "src": src,
                    "corte_ruta": os.path.join(d["cortes"], src) if src else None,
                    "fg_ruta": os.path.join(d["fg"], pid + ".png"),
                    "util": pm.get("util"),
                    "tipo": pm.get("tipo"),
                    "parte_de": pm.get("parte_de"),
                    "encuadre": pm.get("encuadre"),
                    "w": pm.get("w"),
                    "h": pm.get("h"),
                })

    inicios_linea = {
        str(ln["id"]).strip().upper(): float(ln["inicio"])
        for ln in lineas if isinstance(ln, dict) and ln.get("id")
    }
    fps = int(cfg.get("fps", 30))
    sfx_cercanos = []
    for item in cfg.get("sfx") or []:
        if not isinstance(item, dict):
            continue
        en_t = _resolver_sfx_en(item, inicios_linea, fps)
        if en_t is None:
            continue
        if abs(en_t - t) <= 3.0 or (
            linea_obj is not None and float(linea_obj["inicio"]) - 0.5 <= en_t <= float(linea_obj["fin"]) + 0.5
        ):
            sfx_cercanos.append({
                "en": en_t,
                "en_linea": item.get("en_linea"),
                "archivo": item.get("archivo"),
                "volumen": item.get("volumen"),
            })

    linea_resumen = None
    if linea_obj is not None:
        lid = str(linea_obj["id"]).strip().upper()
        extra = guion_por_id.get(lid, {})
        linea_resumen = {
            "id": linea_obj["id"],
            "texto": linea_obj.get("texto"),
            "inicio": linea_obj.get("inicio"),
            "fin": linea_obj.get("fin"),
            "dur": linea_obj.get("dur"),
            "pausa": extra.get("pausa"),
            "rotulo": linea_obj.get("rotulo") or extra.get("rotulo"),
            "emocion": extra.get("emocion"),
            "paneles_guion": linea_obj.get("paneles"),
        }

    return {
        "schema": "estudio-manga-inspect/v1",
        "proyecto": d["raiz"],
        "segundo": round(t, 3),
        "total": total,
        "zona": zona,
        "linea": linea_resumen,
        "shot": shot_info,
        "paneles_detalle": paneles_detalle,
        "sfx_cercanos": sfx_cercanos,
        "musica_activa": _musica_activa(cfg, timeline, t, total),
    }


def _imprimir_texto(info):
    print(f"Segundo: {info['segundo']:.2f}s / {info['total']:.2f}s  [{info['zona']}]")
    ln = info.get("linea")
    if ln:
        print(f"Línea  : {ln['id']} ({ln['inicio']:.2f}s–{ln['fin']:.2f}s) -> {ln['texto']}")
        if ln.get("rotulo"):
            print(f"Rótulo : {ln['rotulo']}")
        if ln.get("emocion"):
            print(f"Emoción: {ln['emocion']}")
    sh = info.get("shot")
    if sh:
        print(f"Shot   : shot_{sh['index']:03d}.mp4 ({sh['start']:.2f}s–{sh['end']:.2f}s) [{sh['tipo']} / {sh['movimiento']}]")
    for pd in info.get("paneles_detalle") or []:
        if pd["id"].startswith("_"):
            print(f"  - {pd['id']} ({pd['bg_ruta']})")
        else:
            print(f"  - {pd['id']} src={pd.get('src')} tipo={pd.get('tipo')} util={pd.get('util')} parte_de={pd.get('parte_de')}")
    if info.get("musica_activa"):
        print("Música :", json.dumps(info["musica_activa"], ensure_ascii=False))
    if info.get("sfx_cercanos"):
        print("SFX    :", json.dumps(info["sfx_cercanos"], ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description="Inspecciona qué se ve y suena en un segundo o línea.")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--segundo", type=float, default=None)
    ap.add_argument("--linea", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        info = inspeccionar_proyecto(args.proyecto, segundo=args.segundo, linea_id=args.linea)
    except (FileNotFoundError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc

    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        _imprimir_texto(info)


if __name__ == "__main__":
    main()
