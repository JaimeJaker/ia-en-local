# -*- coding: utf-8 -*-
"""Filtrado posterior de paneles sin arte (texto/onomatopeya/blanco).

Los paneles se conservan durante cortes, paneles, hojas y guion porque sirven
de contexto. Terminado y fusionado el guion, este script:

- clasifica cada panel (usa build/paneles_meta.json si existe; si falta o está
  incompleto, aplica las mismas métricas de pipeline/assets.py sobre cortes/),
- sustituye en guion.json las referencias a paneles sin arte por su sustituto
  útil o el vecino útil (evitando repetir paneles de líneas contiguas),
- reduce paneles.json a los paneles con arte y los anota con util/tipo,
- guarda copia de seguridad guion.json.bak / paneles.json.bak y el informe
  build/paneles_podados.json.

Uso:
    python podar_paneles.py --proyecto "D:\\videos\\Player 12"
    python podar_paneles.py --proyecto "D:\\videos\\Player 12" --dry-run
    python podar_paneles.py --proyecto "D:\\videos\\Player 12" --json
"""
import argparse
import json
import os
import shutil
import sys

from comun import cargar_json, cargar_proyecto, dirs, guardar_json

RAIZ_TOOLKIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ_TOOLKIT, "pipeline"))

try:
    import assets as assets_mod
except Exception:  # pragma: no cover - solo se necesita si falta paneles_meta.json
    assets_mod = None


def _norm_panel(pid):
    return str(pid).strip().upper().split("/")[0]


def _es_bn(cfg, d, paneles):
    from PIL import Image

    modo = str(cfg.get("modo_color") or "auto").strip().lower()
    if modo == "bn":
        return True
    if modo == "color":
        return False
    cromas = []
    for p in paneles[:16]:
        if not isinstance(p, dict):
            continue
        ruta = os.path.join(d["cortes"], str(p.get("archivo") or ""))
        if not os.path.isfile(ruta):
            continue
        with Image.open(ruta) as im:
            cromas.append(assets_mod.metricas_panel(im)["croma"])
    return bool(cromas and sum(1 for c in cromas if c < 0.012) / len(cromas) >= 0.85)


def cargar_clasificacion(cfg, d, paneles):
    """Devuelve meta por ID con util/tipo/sustituto; completa lo que falte."""
    meta_path = os.path.join(d["build"], "paneles_meta.json")
    meta = {}
    if os.path.isfile(meta_path):
        try:
            datos = cargar_json(meta_path)
            if isinstance(datos, dict):
                meta = datos
        except (OSError, ValueError):
            meta = {}

    faltan = [
        p for p in paneles
        if isinstance(p, dict) and p.get("id")
        and not (isinstance(meta.get(_norm_panel(p["id"])), dict)
                 and "util" in meta[_norm_panel(p["id"])])
    ]
    if faltan:
        if assets_mod is None:
            raise SystemExit("No se puede importar pipeline/assets.py para clasificar los paneles.")
        from PIL import Image

        es_bn = _es_bn(cfg, d, paneles)
        for p in faltan:
            pid = _norm_panel(p["id"])
            ruta = os.path.join(d["cortes"], str(p.get("archivo") or ""))
            if not os.path.isfile(ruta):
                raise SystemExit(
                    f"Falta el corte del panel {pid}: {ruta}. "
                    "Ejecuta cortar.py/paneles.py o assets.py antes de podar."
                )
            with Image.open(ruta) as im:
                clasificacion = assets_mod.metricas_panel(im, es_bn=es_bn)
            actual = dict(meta.get(pid) or {})
            actual.update(clasificacion)
            meta[pid] = actual

    ids = [_norm_panel(p["id"]) for p in paneles
           if isinstance(p, dict) and p.get("id")]
    for indice, pid in enumerate(ids):
        datos = meta.get(pid)
        if not isinstance(datos, dict):
            continue
        if datos.get("util"):
            continue
        actual = datos.get("sustituto")
        if (isinstance(actual, str) and actual in ids and actual != pid
                and (meta.get(actual) or {}).get("util")):
            continue
        sustituto = None
        for distancia in range(1, len(ids)):
            for j in (indice + distancia, indice - distancia):
                if 0 <= j < len(ids) and (meta.get(ids[j]) or {}).get("util"):
                    sustituto = ids[j]
                    break
            if sustituto:
                break
        datos["sustituto"] = sustituto or pid
    return meta


def _resolver_lineas(lineas, meta, orden):
    """Sustituye paneles sin arte por útiles sin repetir líneas contiguas."""
    pos = {pid: i for i, pid in enumerate(orden)}

    def es_util(pid):
        return bool((meta.get(pid) or {}).get("util"))

    def vecino(pid, evitar=()):
        if pid not in pos:
            return None
        i = pos[pid]
        for distancia in range(1, len(orden)):
            for j in (i + distancia, i - distancia):
                if 0 <= j < len(orden):
                    candidato = orden[j]
                    if candidato not in evitar and es_util(candidato):
                        return candidato
        return None

    resueltos, informes = [], []
    for i, ln in enumerate(lineas):
        if not isinstance(ln, dict):
            resueltos.append([])
            informes.append({"id": f"L{i + 1:02d}", "antes": [], "despues": [],
                             "cambios": []})
            continue
        refs = [_norm_panel(pid) for pid in (ln.get("paneles") or [])]
        previos = set(resueltos[-1]) if resueltos else set()
        siguientes = set()
        for sig in lineas[i + 1:i + 3]:
            if not isinstance(sig, dict):
                continue
            for pid in (sig.get("paneles") or []):
                candidato = _norm_panel(pid)
                if es_util(candidato):
                    siguientes.add(candidato)
        explicitos = {pid for pid in refs if es_util(pid)}
        linea, cambios = [], []
        for pid in refs:
            if es_util(pid):
                if pid not in linea:
                    linea.append(pid)
                continue
            datos = meta.get(pid) or {}
            fijo = datos.get("sustituto")
            if not (isinstance(fijo, str) and es_util(fijo) and fijo != pid):
                fijo = vecino(pid)
            if not fijo:
                cambios.append({"panel": pid, "reemplazo": None,
                                "motivo": "sin panel con arte"})
                continue
            if fijo in linea or fijo in explicitos:
                alternativa = vecino(
                    pid, evitar=set(linea) | explicitos | previos | siguientes)
                if alternativa:
                    fijo = alternativa
                else:
                    cambios.append({"panel": pid, "reemplazo": None,
                                    "motivo": "sustituto repetido"})
                    continue
            if fijo in previos or fijo in siguientes:
                alternativa = vecino(
                    pid, evitar=set(linea) | explicitos | previos | siguientes)
                if alternativa:
                    fijo = alternativa
                elif explicitos or linea:
                    cambios.append({"panel": pid, "reemplazo": None,
                                    "motivo": "sustituto en línea vecina"})
                    continue
            if fijo not in linea:
                linea.append(fijo)
                cambios.append({"panel": pid, "reemplazo": fijo, "motivo": "sustituido"})

        if not linea:
            for pid in orden:
                if es_util(pid):
                    linea = [pid]
                    cambios.append({
                        "panel": refs[0] if refs else None,
                        "reemplazo": pid,
                        "motivo": "sustituto de emergencia",
                    })
                    break
        resueltos.append(linea)
        informes.append({
            "id": ln.get("id") or f"L{i + 1:02d}",
            "antes": refs,
            "despues": linea,
            "cambios": cambios,
        })
    return resueltos, informes


def podar(cfg, d, guion_nombre="guion.json", dry_run=False):
    raiz = d["raiz"]
    paneles_path = os.path.join(raiz, "paneles.json")
    guion_path = os.path.join(raiz, guion_nombre)
    if not os.path.isfile(paneles_path):
        raise SystemExit(f"Falta {paneles_path}. Ejecuta paneles.py primero.")
    if not os.path.isfile(guion_path):
        raise SystemExit(f"Falta {guion_path}. Fusiona y revisa el guion primero.")

    paneles = cargar_json(paneles_path)
    if not isinstance(paneles, list) or not paneles:
        raise SystemExit(f"{paneles_path} no contiene una lista de paneles válida.")
    guion = cargar_json(guion_path)
    lineas = guion.get("lineas") if isinstance(guion, dict) else None
    if not isinstance(lineas, list) or not lineas:
        raise SystemExit(f"{guion_path} no contiene una lista 'lineas' válida.")

    meta = cargar_clasificacion(cfg, d, paneles)
    orden = [_norm_panel(p["id"]) for p in paneles if isinstance(p, dict) and p.get("id")]
    if not any((meta.get(pid) or {}).get("util") for pid in orden):
        raise SystemExit(
            "No hay ningún panel con arte en paneles.json; revisa cortes/ y build/paneles_meta.json."
        )

    resueltos, informes = _resolver_lineas(lineas, meta, orden)
    eliminados = [
        {
            "id": pid,
            "tipo": (meta.get(pid) or {}).get("tipo"),
            "sustituto": (meta.get(pid) or {}).get("sustituto"),
        }
        for pid in orden if not (meta.get(pid) or {}).get("util")
    ]

    restantes, cambios_paneles = [], bool(eliminados)
    for p in paneles:
        if not isinstance(p, dict) or not p.get("id"):
            continue
        pid = _norm_panel(p["id"])
        if not (meta.get(pid) or {}).get("util"):
            continue
        nuevo = dict(p)
        tipo = (meta.get(pid) or {}).get("tipo", "arte")
        if p.get("util") is not True or p.get("tipo") != tipo:
            cambios_paneles = True
        nuevo["util"] = True
        nuevo["tipo"] = tipo
        restantes.append(nuevo)

    lineas_cambiadas = sum(1 for inf in informes if inf["antes"] != inf["despues"])
    referencias_sustituidas = sum(
        1 for inf in informes for c in inf["cambios"] if c["reemplazo"])
    hubo_cambios = bool(lineas_cambiadas or eliminados or cambios_paneles)
    backups = []
    if hubo_cambios and not dry_run:
        for ruta in (guion_path, paneles_path):
            destino = ruta + ".bak"
            shutil.copy2(ruta, destino)
            backups.append(destino)
        for ln, res in zip(lineas, resueltos):
            if isinstance(ln, dict):
                ln["paneles"] = res
        guardar_json(guion_path, guion)
        guardar_json(paneles_path, restantes)

    resultado = {
        "ok": True,
        "dry_run": bool(dry_run),
        "aplicado": bool(hubo_cambios and not dry_run),
        "guion": guion_path,
        "paneles": paneles_path,
        "backups": backups,
        "paneles_antes": len(orden),
        "paneles_despues": len(restantes),
        "eliminados": eliminados,
        "lineas_cambiadas": lineas_cambiadas,
        "referencias_sustituidas": referencias_sustituidas,
        "lineas": informes,
    }
    if hubo_cambios and not dry_run:
        resultado["informe"] = os.path.join(d["build"], "paneles_podados.json")
        guardar_json(resultado["informe"], resultado)
    return resultado


def main():
    ap = argparse.ArgumentParser(description="Filtrado posterior de paneles sin arte")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--guion", default="guion.json")
    ap.add_argument("--dry-run", action="store_true",
                    help="Muestra los cambios sin editar guion.json ni paneles.json.")
    ap.add_argument("--json", action="store_true", help="Devuelve el resultado en JSON.")
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    resultado = podar(cfg, d, guion_nombre=args.guion, dry_run=args.dry_run)
    if args.json:
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return
    print(
        f"Paneles: {resultado['paneles_antes']} -> {resultado['paneles_despues']} "
        f"({len(resultado['eliminados'])} sin arte)   "
        f"líneas cambiadas: {resultado['lineas_cambiadas']}   "
        f"referencias sustituidas: {resultado['referencias_sustituidas']}"
    )
    for inf in resultado["lineas"]:
        if inf["antes"] != inf["despues"]:
            print(f"  {inf['id']}: {inf['antes']} -> {inf['despues']}")
    if resultado["dry_run"]:
        print("Dry-run: no se han modificado archivos.")
    elif not resultado["aplicado"]:
        print("Sin cambios: no había paneles sin arte ni referencias que podar.")
    else:
        for ruta in resultado["backups"]:
            print(f"Copia de seguridad: {ruta}")
        print(f"Informe: {resultado['informe']}")
        print("Siguiente: python pipeline\\assets.py --proyecto \"%s\"" % cfg["_raiz"])


if __name__ == "__main__":
    main()
