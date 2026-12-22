# -*- coding: utf-8 -*-
"""Re-renderizado automático inteligente para proyectos de estudio-manga.

Detecta qué entradas cambiaron (guion.json, voz/, cortes/, paneles.json,
proyecto.json) y ejecuta solo las etapas necesarias en el orden correcto:
    audio.py (si cambió guion/voz/config de audio)
    -> assets.py (si cambió paneles/cortes/encuadre/portada)
    -> render.py (con caché por shot y QA profundo integrado)

Uso:
    python aplicar_edicion.py --proyecto "F:\\ruta\\proyecto" --escala 0.5 --hasta 60
    python aplicar_edicion.py --proyecto "F:\\ruta\\proyecto"
    python aplicar_edicion.py --proyecto "F:\\ruta\\proyecto" --dry-run --json
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

from comun import cargar_json, cargar_proyecto, dirs, guardar_json, slug

_HERE = os.path.dirname(os.path.abspath(__file__))
_PKG_ROOT = os.path.dirname(_HERE)
_AUDIO_SCRIPT = os.path.join(_HERE, "audio.py")
_ASSETS_SCRIPT = os.path.join(_PKG_ROOT, "pipeline", "assets.py")
_RENDER_SCRIPT = os.path.join(_PKG_ROOT, "pipeline", "render.py")


def _hash_archivo(ruta):
    if not os.path.isfile(ruta):
        return None
    h = hashlib.sha256()
    with open(ruta, "rb") as handle:
        for bloque in iter(lambda: handle.read(65536), b""):
            h.update(bloque)
    return h.hexdigest()


def _firma_carpeta(carpeta, extensiones=None):
    if not os.path.isdir(carpeta):
        return []
    items = []
    for nombre in sorted(os.listdir(carpeta)):
        if extensiones and not nombre.lower().endswith(extensiones):
            continue
        ruta = os.path.join(carpeta, nombre)
        if os.path.isfile(ruta):
            st = os.stat(ruta)
            items.append([nombre, st.st_size, st.st_mtime_ns])
    return items


def calcular_firmas(cfg, d, guion_archivo="guion.json"):
    """Calcula firmas deterministas para decidir si hace falta audio.py o assets.py."""
    audio_payload = {
        "guion": _hash_archivo(os.path.join(d["raiz"], guion_archivo)),
        "voz": _firma_carpeta(d["voz"], (".wav", ".mp3", ".m4a", ".flac", ".ogg")),
        "cfg": {
            "titulo_dur": cfg.get("titulo_dur"),
            "cierre_dur": cfg.get("cierre_dur"),
            "pausa_defecto": cfg.get("pausa_defecto"),
            "recortar_silencios": cfg.get("recortar_silencios", True),
            "limpiar_voz": cfg.get("limpiar_voz", True),
            "filtro_voz": cfg.get("filtro_voz", ""),
        },
    }
    assets_payload = {
        "paneles": _hash_archivo(os.path.join(d["raiz"], "paneles.json")),
        "paneles_manual": _hash_archivo(os.path.join(d["raiz"], "paneles_manual.json")),
        "cortes": _firma_carpeta(d["cortes"], (".jpg", ".jpeg", ".png", ".webp")),
        "cfg": {
            "ancho": cfg.get("ancho"),
            "alto": cfg.get("alto"),
            "fg_ancho": cfg.get("fg_ancho"),
            "encuadre": cfg.get("encuadre", "contain"),
            "titulo_dur": cfg.get("titulo_dur"),
            "cierre_dur": cfg.get("cierre_dur"),
            "serie": cfg.get("serie"),
            "titulo": cfg.get("titulo"),
            "subtitulo": cfg.get("subtitulo"),
            "siguiente": cfg.get("siguiente"),
        },
    }
    audio_sig = hashlib.sha256(
        json.dumps(audio_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    assets_sig = hashlib.sha256(
        json.dumps(assets_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return audio_sig, assets_sig


def planificar_pasos(cfg, d, guion_archivo="guion.json",
                     forzar_audio=False, forzar_assets=False):
    """Determina qué etapas ejecutar según los archivos vigentes y firmas previas."""
    estado_path = os.path.join(d["build"], ".edicion_state.json")
    estado = {}
    if os.path.isfile(estado_path):
        try:
            estado = cargar_json(estado_path)
        except (OSError, ValueError):
            estado = {}

    audio_sig, assets_sig = calcular_firmas(cfg, d, guion_archivo=guion_archivo)

    tl_existe = os.path.isfile(os.path.join(d["build"], "timeline.json"))
    wav_existe = os.path.isfile(os.path.join(d["voice"], "narracion.wav"))
    meta_existe = os.path.isfile(os.path.join(d["build"], "paneles_meta.json"))

    razon_audio = None
    if forzar_audio:
        razon_audio = "forzado"
    elif not (tl_existe and wav_existe):
        razon_audio = "faltan timeline.json o narracion.wav"
    elif estado.get("audio_sig") != audio_sig:
        razon_audio = "cambió guion.json, voz/ o configuración de audio"

    razon_assets = None
    if forzar_assets:
        razon_assets = "forzado"
    elif not meta_existe:
        razon_assets = "falta paneles_meta.json"
    elif estado.get("assets_sig") != assets_sig:
        razon_assets = "cambió paneles.json, cortes/ o encuadre/portada"

    return {
        "audio": {"ejecutar": razon_audio is not None, "razon": razon_audio or "sin cambios"},
        "assets": {"ejecutar": razon_assets is not None, "razon": razon_assets or "sin cambios"},
        "render": {"ejecutar": True, "razon": "render con caché por shot + QA"},
        "audio_sig": audio_sig,
        "assets_sig": assets_sig,
        "estado_path": estado_path,
        "estado_previo": estado,
    }


def _ejecutar_script(script_path, extra_args, nombre):
    cmd = [sys.executable, "-B", script_path] + extra_args
    proc = subprocess.run(cmd, check=False, shell=False)
    if proc.returncode != 0:
        raise SystemExit(f"Falló {nombre} (código {proc.returncode}).")


def _ruta_video_esperada(cfg, d, args):
    nombre = args.salida or slug(cfg)
    if args.hasta is not None:
        tl_path = os.path.join(d["build"], "timeline.json")
        total_orig = None
        if os.path.isfile(tl_path):
            try:
                total_orig = float(cargar_json(tl_path).get("total", 0.0))
            except (OSError, ValueError, TypeError):
                total_orig = None
        if total_orig is None or float(args.hasta) < total_orig:
            nombre = f"{nombre}_{float(args.hasta):g}s"
        else:
            nombre = f"{nombre}_preview"
        carpeta = d["preview"]
    elif round(cfg["ancho"] * args.escala) == cfg["ancho"] and round(
        cfg["alto"] * args.escala
    ) == cfg["alto"]:
        carpeta = d["final"]
    elif round(cfg["ancho"] * args.escala) == round(
        cfg["ancho"] * 0.5
    ) and round(cfg["alto"] * args.escala) == round(cfg["alto"] * 0.5):
        nombre = f"{nombre}_borrador"
        carpeta = d["borrador"]
    else:
        carpeta = d["final"]
    if args.burn:
        quemado = os.path.join(carpeta, nombre + "_subtitled.mp4")
        if os.path.isfile(quemado):
            return quemado
    return os.path.join(carpeta, nombre + ".mp4")


def main():
    ap = argparse.ArgumentParser(description="Re-renderiza solo las etapas afectadas tras editar.")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--guion", default="guion.json")
    ap.add_argument("--modo-audio", choices=["auto", "lineas", "narracion", "chatterbox"], default="auto")
    ap.add_argument("--escala", type=float, default=1.0)
    ap.add_argument("--fps", type=int, default=0)
    ap.add_argument("--hasta", type=float, default=None)
    ap.add_argument("--salida", default=None)
    ap.add_argument("--burn", action="store_true")
    ap.add_argument("--forzar-audio", action="store_true")
    ap.add_argument("--forzar-assets", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    plan = planificar_pasos(
        cfg, d,
        guion_archivo=args.guion,
        forzar_audio=args.forzar_audio,
        forzar_assets=args.forzar_assets,
    )

    if args.dry_run:
        resumen = {
            "ok": True,
            "dry_run": True,
            "proyecto": d["raiz"],
            "pasos": {k: plan[k] for k in ("audio", "assets", "render")},
        }
        if args.json:
            print(json.dumps(resumen, ensure_ascii=False, indent=2))
        else:
            for etapa in ("audio", "assets", "render"):
                p = plan[etapa]
                estado = "EJECUTAR" if p["ejecutar"] else "OMITIR"
                print(f"[{estado}] {etapa}: {p['razon']}")
        return

    estado = dict(plan["estado_previo"])
    ejecutados = []

    if plan["audio"]["ejecutar"]:
        print(f"==> Ejecutando audio.py ({plan['audio']['razon']})...")
        _ejecutar_script(
            _AUDIO_SCRIPT,
            ["--proyecto", d["raiz"], "--modo", args.modo_audio, "--guion", args.guion],
            "audio.py",
        )
        estado["audio_sig"] = plan["audio_sig"]
        guardar_json(plan["estado_path"], estado)
        ejecutados.append("audio")
    else:
        print(f"==> Omitiendo audio.py ({plan['audio']['razon']})")

    if plan["assets"]["ejecutar"]:
        print(f"==> Ejecutando assets.py ({plan['assets']['razon']})...")
        _ejecutar_script(_ASSETS_SCRIPT, ["--proyecto", d["raiz"]], "assets.py")
        estado["assets_sig"] = plan["assets_sig"]
        guardar_json(plan["estado_path"], estado)
        ejecutados.append("assets")
    else:
        print(f"==> Omitiendo assets.py ({plan['assets']['razon']})")

    render_args = ["--proyecto", d["raiz"], "--escala", str(args.escala)]
    if args.fps:
        render_args += ["--fps", str(args.fps)]
    if args.hasta is not None:
        render_args += ["--hasta", str(args.hasta)]
    if args.salida:
        render_args += ["--salida", args.salida]
    if args.burn:
        render_args.append("--burn")

    print("==> Ejecutando render.py...")
    _ejecutar_script(_RENDER_SCRIPT, render_args, "render.py")
    ejecutados.append("render")

    video_final = _ruta_video_esperada(cfg, d, args)
    resumen = {
        "ok": True,
        "proyecto": d["raiz"],
        "ejecutados": ejecutados,
        "pasos": {k: plan[k] for k in ("audio", "assets", "render")},
        "video": video_final,
    }
    if args.json:
        print(json.dumps(resumen, ensure_ascii=False, indent=2))
    else:
        print(f"\nEdición aplicada ({' -> '.join(ejecutados)}): {video_final}")


if __name__ == "__main__":
    main()
