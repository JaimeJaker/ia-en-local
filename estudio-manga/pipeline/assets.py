# -*- coding: utf-8 -*-
"""Prepara fondos desenfocados, primeros planos y tarjetas de portada/cierre.

Entrada : paneles.json, cortes/
Salida  : build/bg/*.png, build/fg/*.png, build/paneles_meta.json,
          build/bg/_titulo.png, build/bg/_cierre.png

Uso:
    python assets.py --proyecto "D:\\videos\\Player 12"
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "herramientas"))

from comun import cargar_json, cargar_proyecto, dirs, guardar_json
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OSCURO_BG = 0.45
UMBRAL_BLANCO = 246
AJUSTE_ENCUADRE = 0.94
ESCALA_MAXIMA = 2.0


def fuente(px):
    for f in ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, px)
    return ImageFont.load_default()


def recortar_margenes(im, umbral=UMBRAL_BLANCO, proporcion_minima=0.2):
    """Quita los márgenes blancos que rodean al dibujo dentro de un corte."""
    gris = im.convert("L")
    caja = gris.point(lambda v: 255 if v < umbral else 0).getbbox()
    if not caja:
        return im
    x0, y0, x1, y1 = caja
    if (x1 - x0) * (y1 - y0) < proporcion_minima * im.width * im.height:
        return im
    pad = max(2, round(min(im.width, im.height) * 0.01))
    return im.crop((max(0, x0 - pad), max(0, y0 - pad),
                    min(im.width, x1 + pad), min(im.height, y1 + pad)))


def fondo(im, W, H, oscuro=OSCURO_BG):
    s = max(W / im.width, H / im.height)
    grande = im.resize((max(W, int(im.width * s)), max(H, int(im.height * s))),
                       Image.Resampling.LANCZOS)
    x = (grande.width - W) // 2
    y = (grande.height - H) // 2
    bg = grande.crop((x, y, x + W, y + H)).filter(ImageFilter.GaussianBlur(32))
    return bg.point(lambda v: int(v * oscuro))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    W, H = int(cfg["ancho"]), int(cfg["alto"])
    FG_W = int(cfg["fg_ancho"])

    paneles = cargar_json(os.path.join(d["raiz"], "paneles.json"))
    if not paneles:
        raise SystemExit("paneles.json no contiene paneles; ejecuta cortar.py y paneles.py y revisa sus reportes.")
    encuadre = str(cfg.get("encuadre") or "contain").strip().lower()
    if encuadre not in {"contain", "ancho"}:
        raise SystemExit("'encuadre' debe ser 'contain' (imagen completa) o 'ancho' (recorte vertical clásico).")
    meta = {}
    for p in paneles:
        ruta = os.path.join(d["cortes"], p["archivo"])
        original = Image.open(ruta).convert("RGB")
        im = recortar_margenes(original)
        fondo(im, W, H).save(os.path.join(d["bg"], p["id"] + ".png"))

        if encuadre == "ancho":
            fg_ancho = FG_W
            fg_h = round(im.height * FG_W / im.width)
            pan = max(0, fg_h - H)
        else:
            escala = min(W / im.width, H / im.height, ESCALA_MAXIMA) * AJUSTE_ENCUADRE
            fg_ancho = max(1, round(im.width * escala))
            fg_h = max(1, round(im.height * escala))
            pan = 0
        fg = im.resize((fg_ancho, fg_h), Image.Resampling.LANCZOS)
        fg = fg.filter(ImageFilter.UnsharpMask(radius=2, percent=70, threshold=3))
        fg.save(os.path.join(d["fg"], p["id"] + ".png"))

        meta[p["id"]] = {"src": p["archivo"], "w": original.width, "h": original.height,
                         "recorte": [im.width, im.height], "fg_w": fg_ancho, "fg_h": fg_h,
                         "encuadre": encuadre, "pan": pan}
    guardar_json(os.path.join(d["build"], "paneles_meta.json"), meta)

    # --- portada ---
    p1 = Image.open(os.path.join(d["cortes"], paneles[0]["archivo"])).convert("RGB")
    base = fondo(recortar_margenes(p1), W, H, 0.55)
    dr = ImageDraw.Draw(base)
    dr.text((W / 2, H * 0.35), str(cfg["serie"]).upper(), font=fuente(round(H * 0.14)),
            fill=(255, 255, 255), anchor="mm")
    dr.text((W / 2, H * 0.49), str(cfg["titulo"]), font=fuente(round(H * 0.059)),
            fill=(255, 214, 64), anchor="mm")
    dr.text((W / 2, H * 0.59), str(cfg["subtitulo"]), font=fuente(round(H * 0.041)),
            fill=(200, 200, 200), anchor="mm")
    base.save(os.path.join(d["bg"], "_titulo.png"))

    # --- cierre ---
    pn = Image.open(os.path.join(d["cortes"], paneles[-1]["archivo"])).convert("RGB")
    fin = fondo(recortar_margenes(pn), W, H)
    dr = ImageDraw.Draw(fin)
    texto = str(cfg.get("siguiente") or "FIN")
    dr.text((W / 2, H * 0.435), texto, font=fuente(round(H * 0.102)),
            fill=(255, 255, 255), anchor="mm")
    subt = "EN EL PRÓXIMO VIDEO" if cfg.get("siguiente") else "GRACIAS POR VER"
    dr.text((W / 2, H * 0.565), subt, font=fuente(round(H * 0.048)),
            fill=(255, 214, 64), anchor="mm")
    fin.save(os.path.join(d["bg"], "_cierre.png"))

    print(f"Assets: {len(meta)} paneles + portada/cierre en {d['build']}")
    print("Siguiente: python render.py --proyecto \"%s\" --escala 0.5" % cfg["_raiz"])


if __name__ == "__main__":
    main()
