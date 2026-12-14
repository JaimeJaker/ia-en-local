# -*- coding: utf-8 -*-
"""Detecta cortes en tiras verticales de webtoon y guarda los recortes.

Entrada : paginas/*.jpg
Salida  : cortes/<pagina>_NNN.jpg, cortes.json, revision/cortes_*.png

Uso:
    python cortar.py --proyecto "D:\\videos\\Player 12"
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFont

from comun import cargar_proyecto, dirs, guardar_json, imagenes, natural_key

ESCALA = 8
ANCHO_MUESTRA = 32
HUECO_MIN = 36
RANGO_UNIFORME = 10
MIN_RECORTE = 160
ALTO_AVISO = 2200


def estadisticas_filas(im, escala=ESCALA, ancho=ANCHO_MUESTRA):
    hs = max(1, im.height // escala)
    small = im.convert("L").resize((ancho, hs), Image.Resampling.BOX)
    px = small.load()
    out = []
    for y in range(hs):
        vals = [px[x, y] for x in range(ancho)]
        out.append((min(vals), max(vals), sum(vals) / ancho))
    return out, im.height / hs


def buscar_cortes(im, escala=ESCALA, hueco=HUECO_MIN, rango=RANGO_UNIFORME):
    stats, px_por_muestra = estadisticas_filas(im, escala)
    cortes, inicio = [], None
    for i, (lo, hi, media) in enumerate(stats):
        uniforme = (hi - lo) <= rango and (media >= 232 or media <= 22)
        if uniforme:
            if inicio is None:
                inicio = i
        else:
            if inicio is not None:
                n = i - inicio
                if n * px_por_muestra >= hueco:
                    cortes.append(int((inicio + i) / 2 * px_por_muestra))
                inicio = None
    return cortes


def segmentos(alto, cortes, minimo=MIN_RECORTE):
    puntos = [0] + [c for c in cortes if 0 < c < alto] + [alto]
    crudos = [(puntos[i], puntos[i + 1]) for i in range(len(puntos) - 1)]
    unidos = []
    for top, bot in crudos:
        if unidos and (bot - top) < minimo:
            unidos[-1] = (unidos[-1][0], bot)
        else:
            unidos.append((top, bot))
    return unidos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--escala", type=int, default=ESCALA)
    ap.add_argument("--hueco", type=int, default=HUECO_MIN)
    ap.add_argument("--minimo", type=int, default=MIN_RECORTE)
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    paginas = imagenes(d["paginas"])
    if not paginas:
        raise SystemExit(f"No hay páginas en {d['paginas']}. Extrae el CBZ primero.")

    reporte = {"proyecto": cfg["_raiz"], "paginas": [], "totales": {}}
    todos = []

    for fn in paginas:
        ruta = os.path.join(d["paginas"], fn)
        im = Image.open(ruta)
        w, h = im.size
        ratio = h / w
        pagina = {"archivo": fn, "w": w, "h": h, "ratio": round(ratio, 2)}

        if ratio <= 3.0:
            pagina.update(tipo="pagina", cortes=[], recortes=[])
            reporte["paginas"].append(pagina)
            continue

        cortes = buscar_cortes(im, args.escala, args.hueco)
        segs = segmentos(h, cortes, args.minimo)
        pagina.update(tipo="tira", cortes=cortes, recortes=[])

        stem = os.path.splitext(fn)[0]
        for idx, (top, bot) in enumerate(segs, 1):
            salida = os.path.join(d["cortes"], f"{stem}_{idx:03d}.jpg")
            im.crop((0, top, w, bot)).save(salida, quality=95, subsampling=0)
            item = {"archivo": f"{stem}_{idx:03d}.jpg", "pagina": fn,
                    "idx": idx, "w": w, "h": bot - top, "y0": top, "y1": bot}
            pagina["recortes"].append(item)
            todos.append(item)

        # hoja de verificación con líneas de corte
        prev = im.convert("RGB")
        dr = ImageDraw.Draw(prev)
        try:
            font = ImageFont.truetype("arial.ttf", 34)
        except Exception:
            font = ImageFont.load_default()
        for c in cortes:
            dr.line([(0, c), (w, c)], fill=(255, 0, 0), width=4)
        for idx, (top, bot) in enumerate(segs, 1):
            dr.text((10, top + 8), str(idx), fill=(255, 0, 0), font=font)
        prev.save(os.path.join(d["revision"], f"cortes_{stem}.png"))
        reporte["paginas"].append(pagina)
        print(f"{fn}: {h}px -> {len(segs)} recortes")

    alturas = [x["h"] for x in todos]
    reporte["totales"] = {
        "tiras": sum(1 for p in reporte["paginas"] if p["tipo"] == "tira"),
        "paginas_sueltas": sum(1 for p in reporte["paginas"] if p["tipo"] == "pagina"),
        "recortes": len(todos),
        "px_total": sum(alturas),
        "alto_medio": round(sum(alturas) / len(alturas), 1) if alturas else 0,
        "demasiado_altos": sum(1 for h in alturas if h > ALTO_AVISO),
        "pantallas_16x9": round(sum(alturas) / 450),
    }
    guardar_json(os.path.join(d["raiz"], "cortes.json"), reporte)
    print("Totales:", reporte["totales"])
    print("Siguiente: python paneles.py --proyecto \"%s\"" % cfg["_raiz"])


if __name__ == "__main__":
    main()
