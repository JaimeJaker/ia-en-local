# -*- coding: utf-8 -*-
"""Detecta cortes en tiras verticales de webtoon y guarda los recortes.

Entrada : paginas/*.jpg
Salida  : cortes/<pagina>_NNN.jpg, cortes.json, revision/cortes_*.png

Uso:
    python cortar.py --proyecto "D:\\videos\\Player 12"
"""
import argparse
import json
import os

from comun import cargar_proyecto, dirs, guardar_json, imagenes
from PIL import Image, ImageDraw, ImageFont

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
    cortes, inicio, media_inicio = [], None, None
    for i, (lo, hi, media) in enumerate(stats):
        uniforme_extremo = (hi - lo) <= rango and (media >= 232 or media <= 22)
        uniforme_color = (hi - lo) <= min(rango, 6)
        uniforme = uniforme_extremo or uniforme_color
        if uniforme:
            if inicio is None:
                inicio = i
                media_inicio = media
            elif abs(media - media_inicio) > 15:
                n = i - inicio
                if n * px_por_muestra >= hueco:
                    cortes.append(int((inicio + i) / 2 * px_por_muestra))
                inicio = i
                media_inicio = media
        else:
            if inicio is not None:
                n = i - inicio
                if n * px_por_muestra >= hueco:
                    cortes.append(int((inicio + i) / 2 * px_por_muestra))
                inicio = None
                media_inicio = None
    if inicio is not None:
        n = len(stats) - inicio
        if n * px_por_muestra >= hueco:
            cortes.append(int((inicio + len(stats)) / 2 * px_por_muestra))
    return cortes


def detectar_gutters(im, eje, min_gutter=8):
    """Detecta bandas claras/oscuras que cruzan toda la página."""
    gray = im.convert("L")
    if eje == "horizontal":
        sample = gray.resize((64, max(1, round(im.height * 64 / im.width))),
                             Image.Resampling.BOX)
        scale = im.height / sample.height
        lines = ([sample.getpixel((x, y)) for x in range(sample.width)]
                 for y in range(sample.height))
        line_count = sample.height
        dimension = im.height
    elif eje == "vertical":
        sample = gray.resize((max(1, round(im.width * 64 / im.height)), 64),
                             Image.Resampling.BOX)
        scale = im.width / sample.width
        lines = ([sample.getpixel((x, y)) for y in range(sample.height)]
                 for x in range(sample.width))
        line_count = sample.width
        dimension = im.width
    else:
        raise ValueError("eje debe ser horizontal o vertical.")

    bands = []
    start = None
    for index, values in enumerate(lines):
        pale = sum(value >= 232 for value in values) / len(values)
        dark = sum(value <= 22 for value in values) / len(values)
        uniform_gutter = max(pale, dark) >= 0.97
        if uniform_gutter:
            if start is None:
                start = index
        elif start is not None:
            if (index - start) * scale >= min_gutter:
                bands.append((round(start * scale), round(index * scale)))
            start = None
    if start is not None and (line_count - start) * scale >= min_gutter:
        bands.append((round(start * scale), dimension))

    margin = max(4, round(dimension * 0.015))
    return [(a, b) for a, b in bands if a >= margin and b <= dimension - margin]


def _spans(dimension, gutters):
    result, start = [], 0
    for left, right in gutters:
        if left > start:
            result.append((start, left))
        start = max(start, right)
    if start < dimension:
        result.append((start, dimension))
    return result


def detectar_paneles(im, direccion="rtl"):
    """Divide páginas de cuadrícula usando gutters globales; devuelve cajas en orden de lectura."""
    if direccion not in {"rtl", "ltr"}:
        raise ValueError("direccion debe ser rtl o ltr.")
    verticales = _spans(im.width, detectar_gutters(im, "vertical"))
    horizontales = _spans(im.height, detectar_gutters(im, "horizontal"))
    cajas = [(x0, y0, x1, y1)
             for y0, y1 in horizontales
             for x0, x1 in verticales
             if x1 - x0 >= 80 and y1 - y0 >= 80]
    if direccion == "rtl":
        cajas.sort(key=lambda box: (box[1], -box[0]))
    else:
        cajas.sort(key=lambda box: (box[1], box[0]))
    return cajas or [(0, 0, im.width, im.height)]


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
    ap.add_argument("--direccion-lectura", choices=("rtl", "ltr"), default=None)
    ap.add_argument("--ajustes", default=None,
                    help="JSON opcional: {\"pagina.jpg\": [[x0,y0,x1,y1], ...]}.")
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    direccion = args.direccion_lectura or str(cfg.get("direccion_lectura", "rtl")).lower()
    if direccion not in {"rtl", "ltr"}:
        raise SystemExit("direccion_lectura en proyecto.json debe ser rtl o ltr.")
    ajustes_path = args.ajustes or os.path.join(cfg["_raiz"], "paneles_manual.json")
    try:
        if os.path.isfile(ajustes_path):
            with open(ajustes_path, encoding="utf-8") as handle:
                ajustes = json.load(handle)
        else:
            ajustes = {}
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"No se pudo leer el archivo de ajustes de paneles {ajustes_path}: {exc}") from exc
    if not isinstance(ajustes, dict):
        raise SystemExit("paneles_manual.json debe ser un objeto JSON.")
    d = dirs(cfg)
    paginas = imagenes(d["paginas"])
    if not paginas:
        raise SystemExit(f"No hay páginas en {d['paginas']}. Extrae el CBZ primero.")

    reporte = {"proyecto": cfg["_raiz"], "paginas": [], "totales": {}}
    todos = []

    for fn in paginas:
        ruta = os.path.join(d["paginas"], fn)
        with Image.open(ruta) as source:
            im = source.convert("RGB")
        w, h = im.size
        ratio = h / w
        pagina = {"archivo": fn, "w": w, "h": h, "ratio": round(ratio, 2)}

        stem = os.path.splitext(fn)[0]
        if ratio > 3.0:
            cortes = buscar_cortes(im, args.escala, args.hueco)
            segs = [(0, top, w, bot) for top, bot in segmentos(h, cortes, args.minimo)]
            pagina.update(tipo="tira", cortes=cortes, recortes=[])
        else:
            raw_boxes = ajustes.get(fn)
            if raw_boxes is None:
                boxes = detectar_paneles(im, direccion)
                pagina["deteccion"] = "gutters" if len(boxes) > 1 else "pagina-completa"
            else:
                if not isinstance(raw_boxes, list) or not raw_boxes:
                    raise SystemExit(f"Los ajustes de {fn} deben ser una lista no vacía de cajas.")
                boxes = []
                for box in raw_boxes:
                    if (not isinstance(box, list) or len(box) != 4
                            or not all(isinstance(value, int) for value in box)):
                        raise SystemExit(f"Caja manual inválida para {fn}: {box!r}")
                    x0, y0, x1, y1 = box
                    if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
                        raise SystemExit(f"Caja manual fuera de {w}x{h} para {fn}: {box!r}")
                    boxes.append((x0, y0, x1, y1))
                pagina["deteccion"] = "manual"
            segs = boxes
            pagina.update(tipo="pagina", cortes=[], recortes=[])

        for idx, (x0, y0, x1, y1) in enumerate(segs, 1):
            salida = os.path.join(d["cortes"], f"{stem}_{idx:03d}.jpg")
            im.crop((x0, y0, x1, y1)).save(salida, quality=95, subsampling=0)
            item = {"archivo": f"{stem}_{idx:03d}.jpg", "pagina": fn,
                    "idx": idx, "w": x1 - x0, "h": y1 - y0,
                    "x0": x0, "y0": y0, "x1": x1, "y1": y1}
            pagina["recortes"].append(item)
            todos.append(item)

        # hoja de verificación con líneas de corte
        prev = im.convert("RGB")
        dr = ImageDraw.Draw(prev)
        try:
            font = ImageFont.truetype("arial.ttf", 34)
        except Exception:
            font = ImageFont.load_default()
        if pagina["tipo"] == "tira":
            for c in cortes:
                dr.line([(0, c), (w, c)], fill=(255, 0, 0), width=4)
        for idx, (x0, y0, x1, y1) in enumerate(segs, 1):
            dr.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(255, 0, 0), width=4)
            dr.text((x0 + 8, y0 + 8), str(idx), fill=(255, 0, 0), font=font)
        prev.save(os.path.join(d["revision"], f"cortes_{stem}.png"))
        reporte["paginas"].append(pagina)
        print(f"{fn}: {w}x{h} -> {len(segs)} recortes ({pagina['tipo']})")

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
