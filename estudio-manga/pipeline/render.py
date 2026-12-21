# -*- coding: utf-8 -*-
"""Render final: Ken Burns sobre paneles, concat, mux y subtítulos.

Entrada : build/timeline.json, build/paneles_meta.json, build/bg, build/fg,
          build/voice/narracion.wav, guion.json
Salida  : build/shots/shot_XXX.mp4
          build/final/<slug>.mp4
          build/final/subs/<slug>.ass|.srt
          build/final/<slug>_subtitled.mp4   (con --burn)

Uso:
    python render.py --proyecto "D:\\videos\\Player 12" --escala 0.5   # borrador
    python render.py --proyecto "D:\\videos\\Player 12" --burn        # final
"""
import argparse
import copy
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "herramientas"))

from comun import cargar_json, cargar_proyecto, correr_ffmpeg, dirs, ffmpeg, slug

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - Pillow es requisito del pipeline
    Image = ImageDraw = ImageFont = None

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
from compartido.qa import check_video
from compartido.revision_visual import revisar_visual
from compartido.workflow import make_render_report, validate_timeline

_FILE_FINGERPRINTS = {}
REPO_ROOT = Path(__file__).resolve().parents[2]
SFX_DIR = REPO_ROOT / "sfx-locales" / "wav"
SFX_CATALOGO = REPO_ROOT / "sfx-locales" / "catalogo.json"
MUSICA_DIR = REPO_ROOT / "musica-fondo" / "pistas"
MUSICA_CATALOGO = REPO_ROOT / "musica-fondo" / "catalogo.json"
ROTULO_COLOR = "#FFD93D"
ROTULO_POSICIONES = (
    "inferior_izquierda", "inferior_derecha",
    "superior_izquierda", "superior_derecha",
)


def _file_fingerprint(path):
    stat = os.stat(path)
    key = (os.path.abspath(path), stat.st_size, stat.st_mtime_ns)
    if key not in _FILE_FINGERPRINTS:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        _FILE_FINGERPRINTS[key] = digest.hexdigest()
    return {"path": key[0], "size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
            "sha256": _FILE_FINGERPRINTS[key]}


def normalizar_rotulo(valor):
    """Normaliza un rótulo de personaje para superponerlo sobre el panel."""
    if not valor:
        return None
    datos = {"texto": valor} if isinstance(valor, str) else valor
    if not isinstance(datos, dict):
        return None
    texto = datos.get("texto") or datos.get("text") or datos.get("caption")
    if not isinstance(texto, str):
        return None
    texto = " ".join(texto.split())
    if not texto:
        return None
    color = str(datos.get("color") or ROTULO_COLOR).strip()
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
        color = ROTULO_COLOR
    posicion = str(datos.get("posicion") or "inferior_izquierda").strip().lower()
    if posicion not in ROTULO_POSICIONES:
        posicion = "inferior_izquierda"
    try:
        tamano = float(datos.get("tamano", 0.055))
    except (TypeError, ValueError):
        tamano = 0.055
    if not math.isfinite(tamano) or not 0.02 <= tamano <= 0.14:
        tamano = 0.055
    return {"texto": texto[:64], "color": color, "posicion": posicion,
            "tamano": round(tamano, 4)}


def _fuente_rotulo(px):
    for nombre in ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(nombre):
            return ImageFont.truetype(nombre, px)
    return ImageFont.load_default()


def crear_overlay_rotulo(rotulo, W, H, carpeta):
    """Dibuja el rótulo en un PNG RGBA transparente y devuelve su ruta."""
    if Image is None:
        raise SystemExit("Pillow es necesario para dibujar rótulos en el render.")
    os.makedirs(carpeta, exist_ok=True)
    clave = hashlib.sha1(json.dumps(
        {"rotulo": rotulo, "W": W, "H": H}, sort_keys=True, ensure_ascii=False,
    ).encode("utf-8")).hexdigest()[:16]
    ruta = os.path.join(carpeta, f"rotulo_{clave}.png")
    if os.path.exists(ruta):
        return ruta
    px = max(12, round(H * float(rotulo.get("tamano", 0.055))))
    fuente = _fuente_rotulo(px)
    imagen = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dibujo = ImageDraw.Draw(imagen)
    pad_x, pad_y = max(8, px // 2), max(4, px // 4)
    caja = dibujo.textbbox((0, 0), rotulo["texto"], font=fuente,
                           stroke_width=max(1, px // 18))
    ancho = caja[2] - caja[0] + 2 * pad_x
    alto = caja[3] - caja[1] + 2 * pad_y
    margen = max(8, round(W * 0.032))
    posicion = rotulo.get("posicion", "inferior_izquierda")
    x = margen if posicion.endswith("izquierda") else W - margen - ancho
    y = margen if posicion.startswith("superior") else H - margen - alto
    x, y = max(0, x), max(0, y)
    radio = max(4, px // 4)
    dibujo.rounded_rectangle((x, y, x + ancho, y + alto), radius=radio,
                             fill=(8, 8, 16, 185))
    color = tuple(int(rotulo["color"][i:i + 2], 16) for i in (1, 3, 5))
    dibujo.text((x + pad_x - caja[0], y + pad_y - caja[1]), rotulo["texto"],
                font=fuente, fill=color + (255,), stroke_width=max(1, px // 18),
                stroke_fill=(0, 0, 0, 220))
    imagen.save(ruta)
    return ruta


def _catalogo_por_archivo(ruta, clave):
    try:
        with open(ruta, encoding="utf-8") as handle:
            datos = json.load(handle)
    except (OSError, ValueError):
        return {}
    lista = datos.get(clave) if isinstance(datos, dict) else None
    if not isinstance(lista, list):
        return {}
    salida = {}
    for item in lista:
        if isinstance(item, dict) and isinstance(item.get("archivo"), str):
            salida[item["archivo"]] = item
    return salida


def _resolver_recurso_local(nombre, raiz, biblioteca):
    """Busca un recurso junto al proyecto o en una biblioteca local (solo nombre)."""
    if not isinstance(nombre, str) or not nombre.strip():
        return None
    limpio = nombre.strip()
    ruta = Path(limpio).expanduser()
    if ruta.is_absolute():
        return str(ruta.resolve()) if ruta.is_file() else None
    candidato = (Path(raiz) / ruta).resolve()
    if candidato.is_file():
        return str(candidato)
    if ruta.name == limpio and "/" not in limpio and "\\" not in limpio:
        base = Path(biblioteca).resolve()
        candidato = (base / limpio).resolve()
        try:
            candidato.relative_to(base)
        except ValueError:
            return None
        if candidato.is_file():
            return str(candidato)
    return None


def _volumen_0_1(valor, etiqueta):
    if (isinstance(valor, bool) or not isinstance(valor, (int, float))
            or not math.isfinite(float(valor)) or not 0.0 <= float(valor) <= 1.0):
        raise SystemExit(f"{etiqueta} debe estar entre 0 y 1.")
    return float(valor)


def preparar_sfx(cfg, total, fps):
    """Normaliza `sfx` de proyecto.json a cues con archivo, inicio y volumen."""
    valor = cfg.get("sfx")
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise SystemExit("'sfx' debe ser una lista de objetos.")
    catalogo = _catalogo_por_archivo(SFX_CATALOGO, "efectos")
    cues = []
    for index, item in enumerate(valor, start=1):
        etiqueta = f"sfx {index}"
        if not isinstance(item, dict):
            raise SystemExit(f"{etiqueta}: debe ser un objeto.")
        archivo = item.get("archivo")
        if not isinstance(archivo, str) or not archivo.strip():
            raise SystemExit(f"{etiqueta}: falta 'archivo'.")
        if "frame" in item:
            frame = item["frame"]
            if (isinstance(frame, bool) or not isinstance(frame, (int, float))
                    or not math.isfinite(float(frame)) or float(frame) < 0):
                raise SystemExit(f"{etiqueta}: 'frame' debe ser no negativo.")
            inicio = float(frame) / max(1, int(fps))
        else:
            inicio = item.get("en", 0.0)
            if (isinstance(inicio, bool) or not isinstance(inicio, (int, float))
                    or not math.isfinite(float(inicio)) or float(inicio) < 0):
                raise SystemExit(f"{etiqueta}: 'en' debe ser no negativo.")
            inicio = float(inicio)
        ruta = _resolver_recurso_local(archivo, cfg["_raiz"], SFX_DIR)
        if ruta is None:
            print(f"AVISO: {etiqueta}: no existe '{archivo}' en la biblioteca local; se omite.")
            continue
        if inicio >= float(total):
            print(f"AVISO: {etiqueta}: empieza en {inicio:.2f}s, tras el final; se omite.")
            continue
        volumen = item.get("volumen")
        if volumen is None:
            volumen = catalogo.get(Path(ruta).name, {}).get("volumen_sugerido", 0.25)
        volumen = _volumen_0_1(volumen, f"{etiqueta}: 'volumen'")
        cues.append({"inicio": round(inicio, 3), "archivo": ruta,
                     "volumen": round(volumen, 3)})
    cues.sort(key=lambda cue: (cue["inicio"], cue["archivo"]))
    return cues


def preparar_musica(cfg, total):
    """Acepta la cadena histórica `musica`/`musica_db` o un objeto de catálogo."""
    valor = cfg.get("musica")
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, str):
        ruta = _resolver_recurso_local(valor, cfg["_raiz"], MUSICA_DIR)
        if ruta is None:
            print(f"AVISO: no existe la música configurada: {valor}")
            return None
        try:
            db = float(cfg.get("musica_db", -22))
        except (TypeError, ValueError):
            db = -22.0
        if not math.isfinite(db):
            db = -22.0
        db = max(-60.0, min(0.0, db))
        return {"archivo": ruta, "usar_db": True, "volumen_db": round(db, 1),
                "entrada": 0.0, "salida": 0.0, "bucle": True}
    if not isinstance(valor, dict):
        raise SystemExit("'musica' debe ser una ruta o un objeto JSON.")
    catalogo = _catalogo_por_archivo(MUSICA_CATALOGO, "pistas")
    archivo = valor.get("archivo")
    if not isinstance(archivo, str) or not archivo.strip():
        situacion = valor.get("situacion")
        if not isinstance(situacion, str) or not situacion.strip():
            raise SystemExit("'musica' requiere 'archivo' o 'situacion'.")
        clave = situacion.strip().lower()
        elegido = next(
            (entrada for entrada in catalogo.values()
             if clave in [str(s).lower() for s in entrada.get("situaciones", [])]),
            None,
        )
        if elegido is None:
            print(f"AVISO: no hay música para la situación '{situacion}' en el catálogo local.")
            return None
        archivo = elegido["archivo"]
    ruta = _resolver_recurso_local(archivo, cfg["_raiz"], MUSICA_DIR)
    if ruta is None:
        print(f"AVISO: no existe la música '{archivo}' en la biblioteca local; se omite.")
        return None
    entrada = catalogo.get(Path(ruta).name, {})
    resultado = {"archivo": ruta, "usar_db": False, "entrada": 0.0, "salida": 0.0,
                 "bucle": True}
    if "volumen_db" in valor:
        try:
            db = float(valor["volumen_db"])
        except (TypeError, ValueError):
            db = -22.0
        db = max(-60.0, min(0.0, db if math.isfinite(db) else -22.0))
        resultado["usar_db"] = True
        resultado["volumen_db"] = round(db, 1)
    else:
        volumen = valor.get("volumen")
        if volumen is None:
            volumen = entrada.get("volumen_con_voz", 0.12)
        resultado["volumen"] = round(_volumen_0_1(volumen, "musica: 'volumen'"), 3)
    for campo in ("entrada", "salida"):
        numero = valor.get(campo, 0.5 if campo == "entrada" else 0.75)
        if (isinstance(numero, bool) or not isinstance(numero, (int, float))
                or not math.isfinite(float(numero)) or float(numero) < 0):
            raise SystemExit(f"musica: '{campo}' debe ser un número no negativo.")
        resultado[campo] = round(min(float(numero), float(total)), 3)
    bucle = valor.get("bucle", True)
    if not isinstance(bucle, bool):
        raise SystemExit("musica: 'bucle' debe ser true o false.")
    resultado["bucle"] = bucle
    return resultado


def construir_grafo_audio(musica, sfx, total):
    """Devuelve (cadenas, entradas_extra, mezclas) para narrar con música/SFX."""
    if not musica and not sfx:
        return [], [], []
    cadenas, entradas, mezclas = [], [], []
    if musica:
        if musica.get("bucle", True):
            entradas.extend(["-stream_loop", "-1"])
        entradas.extend(["-i", musica["archivo"]])
        cadenas.append("[1:a]asplit=2[narr_mix][narr_sc]")
        mezclas.append("[narr_mix]")
        base = "[2:a]"
        volumen = (f"volume={musica['volumen_db']:.1f}dB" if musica.get("usar_db")
                   else f"volume={musica['volumen']:.3f}")
        filtros = [volumen]
        if musica.get("entrada", 0) > 0:
            filtros.append(f"afade=t=in:st=0:d={min(musica['entrada'], total):.3f}")
        if musica.get("salida", 0) > 0:
            salida = min(musica["salida"], total)
            inicio_salida = max(0.0, total - salida)
            filtros.append(
                f"afade=t=out:st={inicio_salida:.3f}:d={min(salida, max(0.01, total - inicio_salida)):.3f}"
            )
        cadenas.append(f"{base}{','.join(filtros)}[bg]")
        cadenas.append(
            "[bg][narr_sc]sidechaincompress="
            "threshold=0.03:ratio=8:attack=30:release=500[duck]"
        )
        mezclas.append("[duck]")
        indice = 3
    else:
        mezclas.append("[1:a]")
        indice = 2
    for numero, cue in enumerate(sfx):
        entradas.extend(["-i", cue["archivo"]])
        retardo = int(round(cue["inicio"] * 1000))
        cadenas.append(
            f"[{indice}:a]volume={cue['volumen']:.3f},"
            f"adelay=delays={retardo}:all=1[s{numero}]"
        )
        mezclas.append(f"[s{numero}]")
        indice += 1
    return cadenas, entradas, mezclas


def _ids_shot(shot):
    if shot.get("paneles"):
        return list(shot["paneles"])
    return [shot["panel"]]


def _render_signature(shot, idx, fuentes, meta, W, H, fg_ancho, fps, cfg):
    sources = {}
    for etiqueta, ruta in sorted(fuentes.items()):
        sources[etiqueta] = _file_fingerprint(ruta)
    payload = {
        "shot": shot,
        "index": idx,
        "sources": sources,
        "panel_meta": {pid: meta.get(pid) for pid in _ids_shot(shot)},
        "dimensions": [W, H, fg_ancho],
        "fps": fps,
        "crf": cfg["crf"],
        "preset": cfg["preset"],
        "render_revision": 3,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _write_cache_signature(path, signature):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump({"signature": signature}, handle)
    os.replace(temporary, path)


MODOS_MOVIMIENTO = (
    "zoom_in", "zoom_out", "pan_der", "pan_izq",
    "pan_abajo", "pan_arriba", "diag_ab", "diag_ba",
)


def kb_params(pid, idx, meta, H):
    """Elige un movimiento de cámara determinista para el panel."""
    h = int(hashlib.md5(f"{pid}|{idx}".encode("utf-8")).hexdigest(), 16)
    if pid.startswith("_"):
        modo = "zoom_in" if h % 2 == 0 else "zoom_out"
        return {"modo": modo, "seed": h}
    datos = meta.get(pid) if isinstance(meta, dict) else None
    if isinstance(datos, dict) and datos.get("encuadre") == "contain":
        return {"modo": MODOS_MOVIMIENTO[h % len(MODOS_MOVIMIENTO)], "seed": h}
    if isinstance(datos, dict) and datos.get("pan", 0) > 0:
        return {"modo": "pan_abajo" if h % 2 == 0 else "pan_arriba", "seed": h}
    return {"modo": MODOS_MOVIMIENTO[h % len(MODOS_MOVIMIENTO)], "seed": h}


def _expresion_zoompan(modo, n, zoom_max=0.065):
    denom = max(1, n - 1)
    p = f"(on/{denom})"
    cx = "(iw-iw/zoom)/2"
    cy = "(ih-ih/zoom)/2"
    z_fijo = f"{1 + zoom_max * 0.9:.4f}"
    if modo == "zoom_in":
        return f"1+{zoom_max:.4f}*{p}", cx, cy
    if modo == "zoom_out":
        return f"1+{zoom_max:.4f}*(1-{p})", cx, cy
    if modo == "pan_der":
        return z_fijo, f"(iw-iw/zoom)*{p}", cy
    if modo == "pan_izq":
        return z_fijo, f"(iw-iw/zoom)*(1-{p})", cy
    if modo == "pan_abajo":
        return z_fijo, cx, f"(ih-ih/zoom)*{p}"
    if modo == "pan_arriba":
        return z_fijo, cx, f"(ih-ih/zoom)*(1-{p})"
    if modo == "diag_ab":
        return z_fijo, f"(iw-iw/zoom)*{p}", f"(ih-ih/zoom)*{p}"
    if modo == "diag_ba":
        return z_fijo, f"(iw-iw/zoom)*(1-{p})", f"(ih-ih/zoom)*{p}"
    return f"1+{zoom_max:.4f}*{p}", cx, cy


def resolver_panel(pid, meta):
    """Aplica la sustitución de un panel sin arte por su vecino útil."""
    datos = meta.get(pid) if isinstance(meta, dict) else None
    if isinstance(datos, dict) and datos.get("util") is False:
        sustituto = datos.get("sustituto")
        if isinstance(sustituto, str) and sustituto in meta:
            return sustituto
    return pid


def build_shots(timeline, meta):
    try:
        titulo = float(timeline["titulo"])
        cierre = float(timeline["cierre"])
        total = float(timeline["total"])
    except (KeyError, TypeError, ValueError):
        raise SystemExit("La timeline debe incluir titulo, cierre y total numéricos.")
    if (not all(map(math.isfinite, (titulo, cierre, total)))
            or titulo < 0 or cierre < 0 or total <= 0 or titulo + cierre > total):
        raise SystemExit("La timeline tiene duraciones de título/cierre inválidas.")
    lineas = timeline.get("lineas")
    if not isinstance(lineas, list) or not lineas:
        raise SystemExit("La timeline debe contener al menos una línea narrada.")

    shots = [{"panel": "_titulo", "start": 0.0, "end": titulo}] if titulo > 0 else []
    previous_end = titulo
    for i, ln in enumerate(lineas):
        if not isinstance(ln, dict):
            raise SystemExit(f"La línea {i + 1} de la timeline no es un objeto.")
        if not isinstance(ln.get("id"), str) or not ln["id"]:
            raise SystemExit(f"La línea {i + 1} no tiene un ID válido.")
        try:
            start = float(ln["inicio"])
            end = float(ln["fin"])
        except (KeyError, TypeError, ValueError):
            raise SystemExit(f"La línea {ln.get('id', i + 1)} no tiene tiempos válidos.")
        ids = ln.get("paneles")
        if (not math.isfinite(start) or not math.isfinite(end)
                or start < previous_end or end <= start or end > total - cierre):
            raise SystemExit(f"La línea {ln.get('id', i + 1)} tiene tiempos inválidos.")
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 4
                or any(not isinstance(pid, str) or not pid for pid in ids)):
            raise SystemExit(f"La línea {ln.get('id', i + 1)} debe referenciar entre 1 y 4 paneles.")
        for pid in ids:
            if pid not in meta:
                raise SystemExit(f"Panel inexistente {pid} en {ln['id']}")
        resueltos = []
        for pid in ids:
            real = resolver_panel(pid, meta)
            if real not in meta:
                real = pid
            if real not in resueltos:
                resueltos.append(real)
        if not resueltos:
            raise SystemExit(f"La línea {ln['id']} no tiene paneles utilizables.")

        rotulo = normalizar_rotulo(ln.get("rotulo"))
        if i + 1 < len(lineas):
            next_line = lineas[i + 1]
            if not isinstance(next_line, dict):
                raise SystemExit(f"La línea {i + 2} de la timeline no es un objeto.")
            try:
                fin_extendido = float(next_line["inicio"])
            except (KeyError, TypeError, ValueError):
                raise SystemExit(
                    f"La línea {next_line.get('id', i + 2)} no tiene inicio válido."
                )
        else:
            fin_extendido = total - cierre

        if len(resueltos) >= 2:
            shot = {"paneles": resueltos, "start": round(start, 3),
                    "end": round(fin_extendido, 3)}
            if rotulo:
                shot["rotulo"] = rotulo
            shots.append(shot)
        else:
            pid = resueltos[0]
            datos = meta.get(pid) if isinstance(meta, dict) else None
            partes = datos.get("partes") if isinstance(datos, dict) else None
            if (not isinstance(partes, list) or not partes
                    or any(parte not in meta for parte in partes)):
                partes = [pid]
            n = len(partes)
            span = end - start
            for k, parte in enumerate(partes):
                s = start + k * span / n
                e = start + (k + 1) * span / n
                if k == n - 1:
                    e = fin_extendido
                shot = {"panel": parte, "start": round(s, 3), "end": round(e, 3)}
                if rotulo:
                    shot["rotulo"] = rotulo
                shots.append(shot)
        previous_end = end
    if cierre > 0:
        shots.append({"panel": "_cierre", "start": total - cierre, "end": total})
    return shots


def _resize_cover(im, w, h):
    escala = max(w / im.width, h / im.height)
    grande = im.resize((max(w, round(im.width * escala)),
                        max(h, round(im.height * escala))),
                       Image.Resampling.LANCZOS)
    x = (grande.width - w) // 2
    y = (grande.height - h) // 2
    return grande.crop((x, y, x + w, y + h))


def _dimensiones_fg(pid, meta, W, cfg, fg_ancho, alto_fg):
    ancho_proyecto = float(cfg.get("ancho") or W)
    escala = W / ancho_proyecto
    datos = meta.get(pid) if isinstance(meta, dict) else None
    if not pid.startswith("_") and isinstance(datos, dict):
        fg_w = datos.get("fg_w")
        fg_h = datos.get("fg_h")
        if isinstance(fg_w, (int, float)) and fg_w > 0:
            if isinstance(fg_h, (int, float)) and fg_h > 0:
                return float(fg_w) * escala, float(fg_h) * escala
            return float(fg_w) * escala, float(fg_w) * escala * alto_fg
    if not pid.startswith("_"):
        fg_w = float(fg_ancho)
        return fg_w * escala, fg_w * escala * alto_fg
    return float(W), float(W) * alto_fg


def _crear_base(pid, d, meta, W, H, fg_ancho, cfg, destino, solo_fondo=False, ss=2):
    if Image is None:
        raise SystemExit("Pillow es necesario para componer los planos del render.")
    TW, TH = W * ss, H * ss
    with Image.open(os.path.join(d["bg"], pid + ".png")) as fondo_img:
        base = _resize_cover(fondo_img.convert("RGB"), TW, TH)
    if not solo_fondo and not pid.startswith("_"):
        fg_path = os.path.join(d["fg"], pid + ".png")
        with Image.open(fg_path) as fg_img:
            fg = fg_img.convert("RGB")
            disp_w, disp_h = _dimensiones_fg(
                pid, meta, W, cfg, fg_ancho, fg.height / max(1, fg.width))
            disp_w = max(2, round(disp_w * ss))
            disp_h = max(2, round(disp_h * ss))
            if disp_w != fg.width or disp_h != fg.height:
                fg = fg.resize((disp_w, disp_h), Image.Resampling.LANCZOS)
            base.paste(fg, ((TW - disp_w) // 2, (TH - disp_h) // 2))
    base.save(destino)
    return destino


def _crear_tile(pid, d, cw, ch, destino, ss=2):
    if Image is None:
        raise SystemExit("Pillow es necesario para componer los collages.")
    CW, CH = cw * ss, ch * ss
    with Image.open(os.path.join(d["bg"], pid + ".png")) as fondo_img:
        tile = _resize_cover(fondo_img.convert("RGB"), CW, CH)
    with Image.open(os.path.join(d["fg"], pid + ".png")) as fg_img:
        fg = fg_img.convert("RGB")
    pad = max(4, round(CW * 0.035))
    caja_w = max(2, CW - 2 * pad)
    caja_h = max(2, CH - 2 * pad)
    fg.thumbnail((caja_w, caja_h), Image.Resampling.LANCZOS)
    tile.paste(fg, ((CW - fg.width) // 2, (CH - fg.height) // 2))
    radio = max(6, round(CW * 0.022))
    mascara = Image.new("L", (CW, CH), 0)
    ImageDraw.Draw(mascara).rounded_rectangle(
        (0, 0, CW - 1, CH - 1), radius=radio, fill=255)
    rgba = tile.convert("RGBA")
    rgba.putalpha(mascara)
    borde = ImageDraw.Draw(rgba)
    borde.rounded_rectangle(
        (1, 1, CW - 2, CH - 2), radius=radio,
        outline=(255, 255, 255, 90), width=max(1, CW // 320))
    rgba.save(destino)
    return destino


def _layout_collage(n, W, H):
    margen_x = round(W * 0.03)
    margen_y = round(H * 0.055)
    hueco = round(W * 0.022)
    if n == 2:
        cw = (W - 2 * margen_x - hueco) // 2
        ch = H - 2 * margen_y
        return [(margen_x, margen_y, cw, ch),
                (margen_x + cw + hueco, margen_y, cw, ch)]
    if n == 3:
        margen_x = round(W * 0.024)
        cw = (W - 2 * margen_x - 2 * hueco) // 3
        ch = H - 2 * margen_y
        return [(margen_x + k * (cw + hueco), margen_y, cw, ch)
                for k in range(3)]
    hueco_y = round(H * 0.03)
    cw = (W - 2 * margen_x - hueco) // 2
    ch = (H - 2 * margen_y - hueco_y) // 2
    celdas = []
    for fila in range(2):
        for col in range(2):
            celdas.append((margen_x + col * (cw + hueco),
                           margen_y + fila * (ch + hueco_y), cw, ch))
    return celdas[:n]


def render_shot(shot, idx, d, meta, W, H, fg_ancho, fps, cfg):
    paneles = shot.get("paneles")
    if isinstance(paneles, list) and len(paneles) >= 2:
        return _render_collage(shot, idx, d, meta, W, H, fg_ancho, fps, cfg)
    pid = shot["panel"]
    start = float(shot["start"])
    end = float(shot["end"])
    dur = max(0.05, end - start)
    fps = max(1, int(fps))
    n = max(1, int(round(end * fps)) - int(round(start * fps)))
    fuentes = {"background": os.path.join(d["bg"], pid + ".png")}
    if not pid.startswith("_"):
        fuentes["foreground"] = os.path.join(d["fg"], pid + ".png")
    overlay = None
    if shot.get("rotulo"):
        overlay = crear_overlay_rotulo(
            shot["rotulo"], W, H, os.path.join(d["build"], "overlays"))
        fuentes["rotulo"] = overlay
    out = os.path.join(d["shots"], f"shot_{idx:03d}.mp4")
    signature = _render_signature(shot, idx, fuentes, meta, W, H, fg_ancho, fps, cfg)
    cache_file = out + ".cache.json"
    try:
        with open(cache_file, encoding="utf-8") as handle:
            cached = json.load(handle).get("signature")
    except (OSError, ValueError, AttributeError):
        cached = None
    if os.path.exists(out) and os.path.getsize(out) > 10000 and cached == signature:
        return out
    try:
        os.remove(cache_file)
    except FileNotFoundError:
        pass
    base_png = os.path.join(d["shots"], f"shot_{idx:03d}_base.png")
    _crear_base(pid, d, meta, W, H, fg_ancho, cfg, base_png)
    modo = kb_params(pid, idx, meta, H)["modo"]
    zoom_max = 0.03 if pid.startswith("_") else 0.065
    z, x, y = _expresion_zoompan(modo, n, zoom_max)
    dur_exacta = n / fps
    entradas = ["-i", base_png]
    graph = (
        f"[0:v]zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={W}x{H}:fps={fps}[v0]"
    )
    if overlay is not None:
        entradas += ["-loop", "1", "-framerate", str(fps), "-t",
                     f"{dur_exacta:.3f}", "-i", overlay]
        graph += ";[1:v]format=rgba[vr];[v0][vr]overlay=0:0:format=auto[v1]"
        actual = "v1"
    else:
        actual = "v0"
    graph += f";[{actual}]format=yuv420p[v]"
    try:
        correr_ffmpeg(entradas + [
            "-filter_complex", graph, "-map", "[v]",
            "-frames:v", str(n), "-r", str(fps),
            "-c:v", "libx264", "-crf", str(cfg["crf"]),
            "-preset", str(cfg["preset"]), "-pix_fmt", "yuv420p",
            "-an", out], f"shot {idx}")
        _write_cache_signature(cache_file, signature)
        print(f"  shot {idx:03d}  {pid}  {dur:.2f}s  {modo}")
    finally:
        try:
            os.remove(base_png)
        except OSError:
            pass
    return out


def _render_collage(shot, idx, d, meta, W, H, fg_ancho, fps, cfg):
    paneles = shot["paneles"]
    start = float(shot["start"])
    end = float(shot["end"])
    dur = max(0.05, end - start)
    fps = max(1, int(fps))
    n = max(1, int(round(end * fps)) - int(round(start * fps)))
    dur_exacta = n / fps
    fuentes = {}
    for pid in paneles:
        fuentes["bg:" + pid] = os.path.join(d["bg"], pid + ".png")
        fuentes["fg:" + pid] = os.path.join(d["fg"], pid + ".png")
    overlay = None
    if shot.get("rotulo"):
        overlay = crear_overlay_rotulo(
            shot["rotulo"], W, H, os.path.join(d["build"], "overlays"))
        fuentes["rotulo"] = overlay
    out = os.path.join(d["shots"], f"shot_{idx:03d}.mp4")
    signature = _render_signature(shot, idx, fuentes, meta, W, H, fg_ancho, fps, cfg)
    cache_file = out + ".cache.json"
    try:
        with open(cache_file, encoding="utf-8") as handle:
            cached = json.load(handle).get("signature")
    except (OSError, ValueError, AttributeError):
        cached = None
    if os.path.exists(out) and os.path.getsize(out) > 10000 and cached == signature:
        return out
    try:
        os.remove(cache_file)
    except FileNotFoundError:
        pass
    temporales = []
    try:
        base_png = os.path.join(d["shots"], f"shot_{idx:03d}_base.png")
        temporales.append(base_png)
        _crear_base(paneles[0], d, meta, W, H, fg_ancho, cfg, base_png,
                    solo_fondo=True)
        modo_base = "zoom_in" if kb_params(
            paneles[0], idx, meta, H)["seed"] % 2 == 0 else "zoom_out"
        z, x, y = _expresion_zoompan(modo_base, n, 0.025)
        entradas = ["-i", base_png]
        graph = (
            f"[0:v]zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={W}x{H}:fps={fps}[v0]"
        )
        celdas = _layout_collage(len(paneles), W, H)
        paso = min(0.28, max(0.06, dur * 0.14))
        fade = min(0.45, max(0.16, dur * 0.26))
        for k, (pid, (cx, cy, cw, ch)) in enumerate(zip(paneles, celdas)):
            tile_png = os.path.join(d["shots"], f"shot_{idx:03d}_tile_{k}.png")
            temporales.append(tile_png)
            _crear_tile(pid, d, cw, ch, tile_png)
            entradas += ["-loop", "1", "-framerate", str(fps), "-t",
                         f"{dur_exacta:.3f}", "-i", tile_png]
            retraso = round(k * paso, 3)
            indice = k + 1
            graph += (
                f";[{indice}:v]scale={cw}:{ch}:flags=lanczos,format=rgba,"
                f"fade=t=in:st={retraso:.3f}:d={fade:.3f}:alpha=1[t{k}]"
            )
            progreso = f"clip((t-{retraso:.3f})/{fade:.3f},0,1)"
            if k % 3 == 0:
                dx, dy = 0, round(H * 0.055)
            elif k % 3 == 1:
                dx, dy = -round(W * 0.04), 0
            else:
                dx, dy = round(W * 0.04), 0
            ex = f"{cx}+({dx})*(1-{progreso})"
            ey = f"{cy}+({dy})*(1-{progreso})"
            graph += (
                f";[v{k}][t{k}]overlay=x='{ex}':y='{ey}':eval=frame:"
                f"format=auto[v{k + 1}]"
            )
        actual = f"v{len(paneles)}"
        if overlay is not None:
            entradas += ["-loop", "1", "-framerate", str(fps), "-t",
                         f"{dur_exacta:.3f}", "-i", overlay]
            indice_rot = len(paneles) + 1
            graph += (
                f";[{indice_rot}:v]format=rgba[vr];"
                f"[{actual}][vr]overlay=0:0:format=auto[vrot]"
            )
            actual = "vrot"
        graph += f";[{actual}]format=yuv420p[v]"
        correr_ffmpeg(entradas + [
            "-filter_complex", graph, "-map", "[v]",
            "-frames:v", str(n), "-r", str(fps),
            "-c:v", "libx264", "-crf", str(cfg["crf"]),
            "-preset", str(cfg["preset"]), "-pix_fmt", "yuv420p",
            "-an", out], f"collage {idx}")
        _write_cache_signature(cache_file, signature)
        print(f"  shot {idx:03d}  collage {len(paneles)} paneles  {dur:.2f}s")
    finally:
        for ruta in temporales:
            try:
                os.remove(ruta)
            except OSError:
                pass
    return out


def split_text(texto, max_chars=92):
    palabras, out, cur = texto.split(), [], ""
    for w in palabras:
        if len(cur) + len(w) + 1 > max_chars and cur:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out


def ts_ass(t):
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t - h * 3600 - m * 60
    return f"{h}:{m:02d}:{s:05.2f}"


def ts_srt(t):
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    if ms == 1000:
        s += 1
        ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def escribir_subs(timeline, d, nombre, escala):
    ass = os.path.join(d["subs"], nombre + ".ass")
    srt = os.path.join(d["subs"], nombre + ".srt")
    fs = max(16, round(46 * escala))
    mlr = max(30, round(80 * escala))
    mv = max(24, round(60 * escala))
    with open(ass, "w", encoding="utf-8") as a, open(srt, "w", encoding="utf-8") as s:
        a.write(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {round(1920 * escala)}
PlayResY: {round(1080 * escala)}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narr, Arial, {fs}, &H00FFFFFF, &H000000FF, &H00000000, &H80000000, 1, 0, 0, 0, 100, 100, 0, 0, 3, 2, 2, 2, {mlr}, {mlr}, {mv}, 1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""")
        for i, ln in enumerate(timeline["lineas"], 1):
            piezas = split_text(ln["texto"])
            total = sum(len(p) for p in piezas)
            cur = ln["inicio"]
            for p in piezas:
                dt = (ln["fin"] - ln["inicio"]) * len(p) / total
                nxt = cur + dt
                a.write(f"Dialogue: 0,{ts_ass(cur)},{ts_ass(nxt)},Narr,,0,0,0,,{p}\n")
                s.write(f"{i}\n{ts_srt(cur)} --> {ts_srt(nxt)}\n{p}\n\n")
                cur = nxt
    return ass, srt


def recortar_timeline(timeline, hasta):
    """Devuelve una copia de la timeline limitada a los primeros ``hasta`` s."""
    total = float(timeline.get("total", 0.0))
    if not math.isfinite(hasta) or hasta <= 0:
        raise SystemExit("--hasta debe ser un número positivo de segundos.")
    if hasta >= total:
        return copy.deepcopy(timeline)
    recorte = copy.deepcopy(timeline)
    cierre_original = float(recorte.get("cierre", 0.0) or 0.0)
    lineas = []
    for ln in recorte.get("lineas", []):
        if not isinstance(ln, dict):
            continue
        try:
            inicio = float(ln.get("inicio", 0.0))
            fin = float(ln.get("fin", 0.0))
        except (TypeError, ValueError):
            continue
        if inicio >= hasta:
            continue
        if fin > hasta:
            fin = hasta
        if fin <= inicio:
            continue
        nueva = dict(ln)
        nueva["fin"] = round(fin, 3)
        lineas.append(nueva)
    if not lineas:
        raise SystemExit("--hasta es demasiado corto: no entra ninguna línea narrada.")
    recorte["lineas"] = lineas
    inicio_cierre = total - cierre_original
    recorte["cierre"] = round(max(0.0, hasta - inicio_cierre), 3) if hasta > inicio_cierre else 0.0
    recorte["total"] = round(hasta, 3)
    if "cues" in recorte:
        recorte["cues"] = [
            {"id": ln.get("id"), "start": ln.get("inicio"), "end": ln.get("fin"),
             "text": ln.get("texto", ""), "panels": ln.get("paneles", [])}
            for ln in lineas
        ]
    return recorte


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--escala", type=float, default=1.0)
    ap.add_argument("--fps", type=int, default=0)
    ap.add_argument("--burn", action="store_true")
    ap.add_argument("--salida", default=None)
    ap.add_argument("--hasta", type=float, default=None,
                    help="Renderiza solo los primeros N segundos (borrador/preview).")
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    esc = args.escala
    W, H = round(cfg["ancho"] * esc), round(cfg["alto"] * esc)
    fps = args.fps or int(cfg["fps"])

    timeline = cargar_json(os.path.join(d["build"], "timeline.json"))
    timeline_errors = validate_timeline(timeline)
    if timeline_errors:
        raise SystemExit("Timeline inválida:\n  - " + "\n  - ".join(timeline_errors))
    total_original = float(timeline["total"])
    if args.hasta is not None:
        timeline = recortar_timeline(timeline, float(args.hasta))
        timeline_errors = validate_timeline(timeline)
        if timeline_errors:
            raise SystemExit("Timeline recortada inválida:\n  - " + "\n  - ".join(timeline_errors))
    meta = cargar_json(os.path.join(d["build"], "paneles_meta.json"))
    nombre = args.salida or slug(cfg)
    if args.salida is None and args.hasta is not None and float(args.hasta) < total_original:
        nombre = f"{nombre}_{float(args.hasta):g}s"

    shots = build_shots(timeline, meta)
    print(f"shots: {len(shots)}  {W}x{H}@{fps}  duración {timeline['total']:.1f}s")

    rutas = [render_shot(s, i, d, meta, W, H, cfg["fg_ancho"], fps, cfg)
             for i, s in enumerate(shots)]

    lista = os.path.join(d["shots"], "list.txt")
    with open(lista, "w", encoding="utf-8") as f:
        f.write("".join(f"file '{p}'\n" for p in rutas))
    mudo = os.path.join(d["build"], "mudo.mp4")
    correr_ffmpeg(["-f", "concat", "-safe", "0", "-i", lista,
                   "-c", "copy", mudo], "concat")

    wav = os.path.join(d["voice"], "narracion.wav")
    if not os.path.exists(wav):
        raise SystemExit(f"Falta {wav}. Ejecuta audio.py primero.")
    final = os.path.join(d["final"], nombre + ".mp4")
    total = float(timeline["total"])
    musica = preparar_musica(cfg, total)
    sfx = preparar_sfx(cfg, total, fps)
    cadenas, entradas_extra, mezclas = construir_grafo_audio(musica, sfx, total)
    if cadenas:
        filter_complex = ";".join(cadenas + [
            "".join(mezclas)
            + f"amix=inputs={len(mezclas)}:duration=first:"
              "dropout_transition=0:normalize=0,"
              "alimiter=limit=0.89:attack=5:release=50:level=disabled[a]"
        ])
        correr_ffmpeg([
            "-i", mudo, "-i", wav, *entradas_extra,
            "-filter_complex", filter_complex, "-map", "0:v:0", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-t", f"{total:.3f}", "-movflags", "+faststart", final,
        ], "mux con música/SFX locales y ducking")
    else:
        correr_ffmpeg(["-i", mudo, "-i", wav, "-c:v", "copy", "-c:a", "aac",
                       "-b:a", "192k", "-t", f"{total:.3f}", "-shortest",
                       "-movflags", "+faststart", final], "mux")
    print("Vídeo:", final)
    ass, srt = escribir_subs(timeline, d, nombre, esc)
    delivery = final
    if args.burn:
        probe = subprocess.run([ffmpeg(), "-hide_banner", "-filters"],
                               capture_output=True, text=True, timeout=15, check=False, shell=False)
        if probe.returncode == 0 and "subtitles" in (probe.stdout + probe.stderr):
            quemado = os.path.join(d["final"], nombre + "_subtitled.mp4")
            vf = srt.replace("\\", "/").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,")
            correr_ffmpeg(["-i", final, "-vf", f"subtitles=filename='{vf}'",
                           "-c:v", "libx264", "-crf", str(cfg["crf"]),
                           "-preset", str(cfg["preset"]), "-c:a", "copy",
                           quemado], "burn")
            delivery = quemado
            print("Quemado:", quemado)
        else:
            print("AVISO: este ffmpeg no trae libass; subtítulos solo como archivo.")
    metadata, findings = check_video(
        delivery,
        width=int(W),
        height=int(H),
        fps=fps,
        require_audio=True,
        expected_duration=float(timeline["total"]),
        duration_tolerance=1 / max(1, fps),
        deep=True,
    )
    report = make_render_report(
        delivery,
        duration=metadata["duration"],
        width=metadata["width"],
        height=metadata["height"],
        fps=metadata["fps"],
        has_audio=metadata["has_audio"],
        findings=findings,
    )
    informe_visual = None
    try:
        informe_visual = revisar_visual(
            delivery,
            quality=metadata.get("quality"),
            metadata=metadata,
            salida=os.path.join(d["final"], nombre + "_revision_visual.json"),
        )
    except Exception as exc:  # la revisión visual no invalida el render objetivo
        print(f"AVISO: no se pudo completar la revisión visual: {exc}")
    report_path = os.path.join(d["final"], nombre + "_render_report.json")
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print("Informe:", report_path)
    if informe_visual and informe_visual.get("informe"):
        print("Revisión visual:", informe_visual["informe"])
        print(f"  estado: {informe_visual['estado']} "
              f"({len(informe_visual.get('tramos', []))} tramos sospechosos)")
    if findings:
        print("HALLAZGOS DE QA:")
        for finding in findings:
            print("  - " + finding)
    else:
        print("QA: aprobado")
    print("Subtítulos:", ass)
    if findings:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
