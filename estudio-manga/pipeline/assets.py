# -*- coding: utf-8 -*-
"""Prepara fondos desenfocados, primeros planos, subtrocezados y tarjetas.

Entrada : paneles.json, cortes/
Salida  : build/bg/*.png, build/fg/*.png, build/paneles_meta.json,
          build/bg/_titulo.png (si titulo_dur > 0),
          build/bg/_cierre.png (si cierre_dur > 0)

Además clasifica cada panel: los paneles que solo tienen texto, onomatopeya
o blanco se marcan ``util: false`` con un ``sustituto`` vecino útil, y los
paneles muy altos se dividen en subtrozos (``partes``) para que cada escena
se vea a un tamaño aprovechable.

Uso:
    python assets.py --proyecto "D:\\videos\\Player 12"
"""
import argparse
import math
import os
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "herramientas"))

from comun import cargar_json, cargar_proyecto, dirs, guardar_json
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageStat

OSCURO_BG = 0.45
UMBRAL_BLANCO = 246
AJUSTE_ENCUADRE = 0.94
ESCALA_MAXIMA = 2.0

# Clasificación de paneles con dibujo real (calibrada con Plaything cap. 1).
PANEL_ALTO_RATIO = 2.2      # h/w a partir del cual el panel se divide
MAX_RATIO_TROZO = 2.2       # proporción máxima h/w de cada subtrozo
UMBRAL_MID = 0.10           # fracción de píxeles en luminancia intermedia
UMBRAL_MID_CROMA = 0.085    # caso oscuro/tenue con color que sí es arte
UMBRAL_CROMA = 0.015
UMBRAL_TINTA = 0.01         # menos tinta que esto se considera blanco


def fuente(px):
    for f in ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, px)
    return ImageFont.load_default()


def _recortar_banda_blanca_con_marco(gris, umbral):
    """Recorta bandas blancas externas y líneas finas de marco (<=4px) con blanco detrás."""
    w, h = gris.size
    if w < 16 or h < 16:
        return (0, 0, w, h)
    step_x = max(1, w // 128)
    step_y = max(1, h // 128)
    px = gris.load()

    def fila_blanca(y):
        muestras = range(0, w, step_x)
        blancas = sum(1 for x in muestras if px[x, y] >= umbral)
        return blancas / max(1, len(muestras)) >= 0.97

    def col_blanca(x, y0, y1):
        muestras = range(y0, y1, step_y)
        blancas = sum(1 for y in muestras if px[x, y] >= umbral)
        return blancas / max(1, len(muestras)) >= 0.97

    y0 = 0
    while y0 < h and fila_blanca(y0):
        y0 += 1
    y1 = h
    while y1 > y0 and fila_blanca(y1 - 1):
        y1 -= 1

    # Si tras el primer recorte hay una línea fina de marco (<=4px) seguida de >=6px blancos, saltar el marco
    if y1 - y0 > 20:
        borde = y0
        while borde < min(y1, y0 + 5) and not fila_blanca(borde):
            borde += 1
        if y0 < borde <= y0 + 4:
            tras = borde
            while tras < y1 and fila_blanca(tras):
                tras += 1
            if tras - borde >= 6:
                y0 = tras

        borde_inf = y1 - 1
        while borde_inf >= max(y0, y1 - 5) and not fila_blanca(borde_inf):
            borde_inf -= 1
        if y1 - 5 <= borde_inf < y1 - 1:
            tras_inf = borde_inf
            while tras_inf >= y0 and fila_blanca(tras_inf):
                tras_inf -= 1
            if borde_inf - tras_inf >= 6:
                y1 = tras_inf + 1

    x0 = 0
    while x0 < w and col_blanca(x0, y0, y1):
        x0 += 1
    x1 = w
    while x1 > x0 and col_blanca(x1 - 1, y0, y1):
        x1 -= 1

    if x1 - x0 > 20:
        borde_izq = x0
        while borde_izq < min(x1, x0 + 5) and not col_blanca(borde_izq, y0, y1):
            borde_izq += 1
        if x0 < borde_izq <= x0 + 4:
            tras_izq = borde_izq
            while tras_izq < x1 and col_blanca(tras_izq, y0, y1):
                tras_izq += 1
            if tras_izq - borde_izq >= 6:
                x0 = tras_izq

        borde_der = x1 - 1
        while borde_der >= max(x0, x1 - 5) and not col_blanca(borde_der, y0, y1):
            borde_der -= 1
        if x1 - 5 <= borde_der < x1 - 1:
            tras_der = borde_der
            while tras_der >= x0 and col_blanca(tras_der, y0, y1):
                tras_der -= 1
            if borde_der - tras_der >= 6:
                x1 = tras_der + 1
    return (x0, y0, x1, y1)


def _recortar_bandas_negras(im, umbral=32, profundidad=6):
    """Recorta bandas negras externas uniformes; conserva marcos finos <=3 px."""
    gris = im.convert("L")
    w, h = gris.size
    if w < 16 or h < 16:
        return (0, 0, w, h)
    px = gris.load()

    def fila_uniforme_negra(y):
        muestras = [px[x, y] for x in range(0, w, max(1, w // 128))]
        medio = sum(muestras) / len(muestras)
        variacion = max(muestras) - min(muestras)
        return medio <= umbral and variacion <= 10

    def col_uniforme_negra(x, y0, y1):
        muestras = [px[x, y] for y in range(y0, y1, max(1, (y1 - y0) // 128))]
        if not muestras:
            return False
        medio = sum(muestras) / len(muestras)
        variacion = max(muestras) - min(muestras)
        return medio <= umbral and variacion <= 10

    y0, y1 = 0, h
    while y0 < h and y0 < profundidad and fila_uniforme_negra(y0):
        y0 += 1
    if y0 >= profundidad:
        while y0 < h and fila_uniforme_negra(y0):
            y0 += 1

    y1 = h
    while y1 - 1 >= y0 and h - y1 < profundidad and fila_uniforme_negra(y1 - 1):
        y1 -= 1
    if h - y1 >= profundidad:
        while y1 - 1 >= y0 and fila_uniforme_negra(y1 - 1):
            y1 -= 1

    x0, x1 = 0, w
    while x0 < w and x0 < profundidad and col_uniforme_negra(x0, y0, y1):
        x0 += 1
    if x0 >= profundidad:
        while x0 < w and col_uniforme_negra(x0, y0, y1):
            x0 += 1

    while x1 - 1 >= x0 and w - x1 < profundidad and col_uniforme_negra(x1 - 1, y0, y1):
        x1 -= 1
    if w - x1 >= profundidad:
        while x1 - 1 >= x0 and col_uniforme_negra(x1 - 1, y0, y1):
            x1 -= 1
    return (x0, y0, x1, y1)


def recortar_margenes(im, umbral=UMBRAL_BLANCO, proporcion_minima=0.2):
    """Quita los márgenes blancos (y marcos finos externos) alrededor del dibujo."""
    gris = im.convert("L")
    caja = gris.point(lambda v: 255 if v < umbral else 0).getbbox()
    if not caja:
        return im
    fx0, fy0, fx1, fy1 = _recortar_banda_blanca_con_marco(gris, umbral)
    bx0, by0, bx1, by1 = _recortar_bandas_negras(im)
    x0 = max(caja[0], fx0, bx0)
    y0 = max(caja[1], fy0, by0)
    x1 = min(caja[2], fx1, bx1)
    y1 = min(caja[3], fy1, by1)
    if x1 <= x0 or y1 <= y0:
        x0, y0, x1, y1 = caja
    if (x1 - x0) * (y1 - y0) < proporcion_minima * im.width * im.height:
        return im
    pad = max(2, round(min(im.width, im.height) * 0.01))
    return im.crop((max(0, x0 - pad), max(0, y0 - pad),
                    min(im.width, x1 + pad), min(im.height, y1 + pad)))


def metricas_panel(im, es_bn=False):
    """Clasifica un panel por luminancia intermedia, croma y tinta.

    Devuelve ``mid`` (fracción de píxeles en luminancia 36..224), ``croma``
    (fracción de píxeles con color y brillo medios), ``tinta`` (fracción no
    blanca), ``util`` y ``tipo`` (arte/texto/blanco). En manga B/N (``es_bn``)
    tolera ``croma`` cercano a cero si hay densidad de tinta y medios tonos.
    """
    muestra = im.convert("RGB")
    maxlado = 320
    if max(muestra.size) > maxlado:
        r = maxlado / max(muestra.size)
        muestra = muestra.resize(
            (max(1, round(muestra.width * r)), max(1, round(muestra.height * r))),
            Image.Resampling.BOX,
        )
    gris = muestra.convert("L")
    hist = gris.histogram()
    total = float(sum(hist)) or 1.0
    mid = sum(hist[36:225]) / total
    tinta = sum(hist[:232]) / total
    hsv = muestra.convert("HSV")
    s_ch = hsv.getchannel("S")
    v_ch = hsv.getchannel("V")
    mascara_v = v_ch.point(lambda v: 255 if 36 < v < 235 else 0)
    mascara = ImageChops.multiply(
        s_ch.point(lambda v: 255 if v > 45 else 0), mascara_v)
    croma = ImageStat.Stat(mascara).mean[0] / 255.0
    util = bool(
        mid >= UMBRAL_MID
        or (mid >= UMBRAL_MID_CROMA and croma >= UMBRAL_CROMA)
        or (es_bn and tinta >= 0.09 and mid >= 0.05)
    )
    if util:
        tipo = "arte"
    elif tinta < UMBRAL_TINTA:
        tipo = "blanco"
    else:
        tipo = "texto"
    return {"mid": round(mid, 4), "croma": round(croma, 4),
            "tinta": round(tinta, 4), "util": util, "tipo": tipo}


def _bandas_uniformes(im):
    """Busca bandas horizontales uniformes o separadores oscuros (cortes y)."""
    gris = im.convert("L")
    w, h = gris.size
    if h < 40:
        return []
    ancho = min(64, w)
    pequena = gris.resize((ancho, h), Image.Resampling.BOX)
    px = pequena.load()
    medias, palef, darkf = [], [], []
    for y in range(h):
        vals = [px[x, y] for x in range(ancho)]
        medias.append(sum(vals) / ancho)
        palef.append(sum(1 for v in vals if v >= 225) / ancho)
        darkf.append(sum(1 for v in vals if v <= 60) / ancho)
    candidatos = set()
    y = 0
    while y < h:
        if palef[y] >= 0.88 or darkf[y] >= 0.88:
            inicio = y
            while y < h and (palef[y] >= 0.88 or darkf[y] >= 0.88):
                y += 1
            if y - inicio >= 3:
                candidatos.add((inicio + y) // 2)
        else:
            y += 1
    ventana = 12
    for y in range(ventana, h - ventana):
        if darkf[y] < 0.6:
            continue
        around = medias[y - ventana:y + ventana + 1]
        mediana = sorted(around)[len(around) // 2]
        if mediana > 0 and medias[y] < max(110, 0.68 * mediana):
            candidatos.add(y)
    # cambios bruscos de fila a fila (bordes entre escenas apiladas)
    if w >= 16 and h >= 64:
        color = im.convert("RGB").resize((min(48, w), h), Image.Resampling.BOX)
        cpx = color.load()
        ancho_color = color.width
        difs = []
        for y in range(1, h):
            total = 0
            for x in range(ancho_color):
                a = cpx[x, y - 1]
                b = cpx[x, y]
                total += abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])
            difs.append((y, total / (3.0 * ancho_color)))
        if difs:
            mediana = sorted(d for _, d in difs)[len(difs) // 2]
            umbral = max(18.0, 6.0 * mediana)
            for y, d in difs:
                if d >= umbral and ventana <= y <= h - ventana:
                    candidatos.add(y)
    orden = sorted(candidatos)
    salida = []
    for c in orden:
        if salida and c - salida[-1] <= 4:
            salida[-1] = (salida[-1] + c) // 2
        else:
            salida.append(c)
    return salida


def dividir_alto(im, ratio_max=MAX_RATIO_TROZO):
    """Divide un panel alto en recortes verticales (y0, y1) equilibrados."""
    w, h = im.size
    if w <= 0 or h <= w * PANEL_ALTO_RATIO:
        return [(0, h)]
    n = max(2, math.ceil(h / (w * ratio_max)))
    candidatos = _bandas_uniformes(im)
    min_alto = max(10, int(w * 0.35))
    cortes = [0]
    for k in range(1, n):
        ideal = round(h * k / n)
        margen = max(8, int(h * 0.12))
        limite_inf = cortes[-1] + min_alto
        limite_sup = h - min_alto
        cerca = [c for c in candidatos
                 if abs(c - ideal) <= margen and limite_inf <= c <= limite_sup]
        y = min(cerca, key=lambda c: abs(c - ideal)) if cerca else ideal
        if y < limite_inf or y > limite_sup:
            y = ideal
        cortes.append(y)
    cortes.append(h)
    salida = []
    for i in range(len(cortes) - 1):
        y0, y1 = cortes[i], cortes[i + 1]
        if y1 - y0 >= 2:
            salida.append((y0, y1))
    return salida or [(0, h)]


def fondo(im, W, H, oscuro=OSCURO_BG):
    s = max(W / im.width, H / im.height)
    grande = im.resize((max(W, int(im.width * s)), max(H, int(im.height * s))),
                       Image.Resampling.LANCZOS)
    x = (grande.width - W) // 2
    y = (grande.height - H) // 2
    bg = grande.crop((x, y, x + W, y + H)).filter(ImageFilter.GaussianBlur(32))
    return bg.point(lambda v: int(v * oscuro))


def figura(im, W, H, FG_W, encuadre):
    """Escala la figura según el encuadre y devuelve (imagen, pan)."""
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
    return fg, pan


def _meta_panel(original, recorte, fg, encuadre, pan, clasificacion, extra=None):
    datos = {
        "src": None,
        "w": original.width,
        "h": original.height,
        "recorte": [recorte.width, recorte.height],
        "fg_w": fg.width,
        "fg_h": fg.height,
        "encuadre": encuadre,
        "pan": pan,
    }
    datos.update(clasificacion)
    if extra:
        datos.update(extra)
    return datos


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
    modo_color = str(cfg.get("modo_color") or "auto").strip().lower()
    if modo_color == "bn":
        es_bn = True
    elif modo_color == "color":
        es_bn = False
    else:
        muestra_croma = []
        for p in paneles[:16]:
            with Image.open(os.path.join(d["cortes"], p["archivo"])) as im_m:
                muestra_croma.append(metricas_panel(im_m)["croma"])
        es_bn = bool(muestra_croma and sum(1 for c in muestra_croma if c < 0.012) / len(muestra_croma) >= 0.85)

    meta = {}
    for p in paneles:
        pid = p["id"]
        ruta = os.path.join(d["cortes"], p["archivo"])
        original = Image.open(ruta).convert("RGB")
        im = recortar_margenes(original)
        clasificacion = metricas_panel(original, es_bn=es_bn)
        fondo(im, W, H).save(os.path.join(d["bg"], pid + ".png"))
        fg, pan = figura(im, W, H, FG_W, encuadre)
        fg.save(os.path.join(d["fg"], pid + ".png"))
        item = _meta_panel(original, im, fg, encuadre, pan, clasificacion)
        item["src"] = p["archivo"]
        meta[pid] = item

        if clasificacion["util"]:
            cortes = dividir_alto(im)
            if len(cortes) > 1:
                partes = []
                for k, (y0, y1) in enumerate(cortes, 1):
                    sub = im.crop((0, y0, im.width, y1))
                    ajustado = recortar_margenes(sub)
                    if (ajustado.width < 8 or ajustado.height < 8
                            or ajustado.height < sub.height * 0.05):
                        ajustado = sub
                    sub = ajustado
                    part_id = f"{pid}_{k}"
                    fondo(sub, W, H).save(os.path.join(d["bg"], part_id + ".png"))
                    fg_sub, pan_sub = figura(sub, W, H, FG_W, encuadre)
                    fg_sub.save(os.path.join(d["fg"], part_id + ".png"))
                    datos_parte = _meta_panel(
                        original, sub, fg_sub, encuadre, pan_sub, clasificacion,
                        extra={"parte_de": pid, "src": p["archivo"]},
                    )
                    meta[part_id] = datos_parte
                    partes.append(part_id)
                item["partes"] = partes

    ids = [p["id"] for p in paneles]
    utiles = [bool(meta[pid].get("util")) for pid in ids]
    for indice, pid in enumerate(ids):
        if utiles[indice]:
            continue
        sustituto = None
        for distancia in range(1, len(ids)):
            if indice + distancia < len(ids) and utiles[indice + distancia]:
                sustituto = ids[indice + distancia]
                break
            if indice - distancia >= 0 and utiles[indice - distancia]:
                sustituto = ids[indice - distancia]
                break
        meta[pid]["sustituto"] = sustituto or pid
    guardar_json(os.path.join(d["build"], "paneles_meta.json"), meta)

    titulo_dur = float(cfg.get("titulo_dur", 0.0) or 0.0)
    if titulo_dur > 0:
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

    cierre_dur = float(cfg.get("cierre_dur", 0.0) or 0.0)
    if cierre_dur > 0:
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

    no_utiles = sum(1 for pid in ids if not meta[pid].get("util"))
    partes = sum(len(meta[pid].get("partes", [])) for pid in ids)
    print(f"Assets: {len(ids)} paneles ({no_utiles} sin arte filtrados, "
          f"{partes} subtrozos de paneles altos) + tarjetas en {d['build']}")
    print("Siguiente: python render.py --proyecto \"%s\" --escala 0.5" % cfg["_raiz"])


if __name__ == "__main__":
    main()
