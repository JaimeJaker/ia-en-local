# -*- coding: utf-8 -*-
"""Construye la lista canónica de paneles y las hojas de contacto.

Entrada : cortes.json, cortes/
Salida  : paneles.json, clasificacion.json, hojas/sheet_XX.jpg

Los paneles se numeran P001, P002... en orden de página y de corte. Para las
hojas, los paneles muy altos (>1500 px) se parten en dos vistas con las
etiquetas P003/1 y P003/2; el ID real sigue siendo P003.

Uso:
    python paneles.py --proyecto "D:\\videos\\Player 12"
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFont, ImageStat

from comun import cargar_proyecto, dirs, guardar_json, cargar_json, natural_key

BLANCO_STD = 6.0
ESQUIRLA_PX = 200
ALTO_AVISO = 1500


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--max-alto-hoja", type=int, default=ALTO_AVISO)
    args = ap.parse_args()
    if args.max_alto_hoja < 1:
        raise SystemExit("--max-alto-hoja debe ser mayor que cero.")

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    rep = cargar_json(os.path.join(d["raiz"], "cortes.json"))

    paneles, vacios, esquirlas, altos = [], [], [], []
    for pagina in rep["paginas"]:
        if pagina.get("tipo") not in {"tira", "pagina"}:
            continue
        for s in pagina.get("recortes", []):
            ruta = os.path.join(d["cortes"], s["archivo"])
            with Image.open(ruta) as im:
                std = ImageStat.Stat(im.convert("L")).stddev[0]
            if std < BLANCO_STD:
                vacios.append(s["archivo"])
                continue
            if s["h"] < ESQUIRLA_PX:
                esquirlas.append(s["archivo"])
                continue
            if s["h"] > 2200:
                altos.append((s["archivo"], s["h"]))
            paneles.append({"id": None, "archivo": s["archivo"],
                            "pagina": s["pagina"], "w": s["w"], "h": s["h"],
                            "x0": s.get("x0", 0), "y0": s["y0"]})

    if not paneles:
        raise SystemExit(
            "No se detectaron paneles utilizables. Revisa cortes.json/cortes/ "
            "o ajusta paneles_manual.json antes de generar hojas."
        )

    paneles.sort(key=lambda x: (natural_key(x["pagina"]), natural_key(x["archivo"])))
    for i, p in enumerate(paneles, 1):
        p["id"] = f"P{i:03d}"

    # --- hojas de contacto (3x3) ---
    items = []
    for p in paneles:
        if p["h"] > args.max_alto_hoja:
            items.extend((p, k, 2) for k in range(2))
        else:
            items.append((p, 0, 1))

    TW, PAD, COLS, ROWS = 400, 12, 3, 3
    por_hoja = COLS * ROWS
    hojas_manifest = {}
    for si in range(0, len(items), por_hoja):
        trozo = items[si:si + por_hoja]
        thumbs = []
        ids_hoja = []
        for p, k, partes in trozo:
            ruta = os.path.join(d["cortes"], p["archivo"])
            with Image.open(ruta) as source:
                if partes > 1:
                    top = k * p["h"] // partes
                    bot = p["h"] if k == partes - 1 else (k + 1) * p["h"] // partes
                    tile = source.crop((0, top, p["w"], bot))
                else:
                    tile = source.copy()
            tile.thumbnail((TW, 820), Image.Resampling.LANCZOS)
            thumbs.append((p, tile, k, partes))
            if p["id"] not in ids_hoja:
                ids_hoja.append(p["id"])
        alto_fila = max(t.height for _, t, _, _ in thumbs) + 30
        hoja = Image.new("RGB", (COLS * (TW + PAD) + PAD, ROWS * alto_fila + PAD),
                         (20, 20, 20))
        dr = ImageDraw.Draw(hoja)
        try:
            font = ImageFont.truetype("arial.ttf", 20)
        except Exception:
            font = ImageFont.load_default()
        for i, (p, t, k, partes) in enumerate(thumbs):
            cx = PAD + (i % COLS) * (TW + PAD)
            cy = PAD + (i // COLS) * alto_fila
            hoja.paste(t, (cx + (TW - t.width) // 2, cy))
            etiqueta = p["id"] + (f"/{k+1}" if partes > 1 else "")
            dr.text((cx + 2, cy + t.height + 4), etiqueta,
                    fill=(255, 210, 60), font=font)
        n = si // por_hoja + 1
        nombre_hoja = f"sheet_{n:02d}.jpg"
        hoja.save(os.path.join(d["hojas"], nombre_hoja), quality=90)
        hojas_manifest[nombre_hoja] = ids_hoja
        print(f"hoja {n:02d}: {len(trozo)} paneles")
    guardar_json(os.path.join(d["hojas"], "manifest.json"), {
        "schema": "manga-sheets/v1",
        "sheets": hojas_manifest,
    })

    # --- guardar ---
    limpio = []
    for p in paneles:
        limpio.append(p)
    guardar_json(os.path.join(d["raiz"], "paneles.json"), limpio)
    guardar_json(os.path.join(d["raiz"], "clasificacion.json"), {
        "ok": len(paneles), "vacios": vacios, "esquirlas": esquirlas,
        "altos": altos,
    })
    print(f"\nPANELES: {len(limpio)}  (vacíos {len(vacios)}, esquirlas {len(esquirlas)})")
    print(f"Hojas: {len(range(0, len(items), por_hoja))}")
    print("Siguiente: el agente lee hojas/ y escribe lotes/*.json")


if __name__ == "__main__":
    main()
