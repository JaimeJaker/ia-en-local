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
import time
from pathlib import Path

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "herramientas"))

from comun import (
    cargar_json, cargar_proyecto, correr_ffmpeg, dirs, ffmpeg, guardar_json, slug,
)
from contratos import MAX_PANELES_SIMULTANEOS, agrupar_paneles
from montaje import analizar_montaje
from qa_capitulo import registrar_estado_render, verificar_borrador_aprobado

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


def _mapa_lineas(timeline):
    if not isinstance(timeline, dict):
        return {}
    mapa = {}
    for ln in timeline.get("lineas") or []:
        if isinstance(ln, dict) and ln.get("id"):
            mapa[str(ln["id"]).strip().upper()] = ln
    return mapa


def preparar_sfx(cfg, total, fps, timeline=None):
    """Normaliza `sfx` de proyecto.json a cues con archivo, inicio y volumen."""
    valor = cfg.get("sfx")
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise SystemExit("'sfx' debe ser una lista de objetos.")
    catalogo = _catalogo_por_archivo(SFX_CATALOGO, "efectos")
    lineas_por_id = _mapa_lineas(timeline)
    cues = []
    for index, item in enumerate(valor, start=1):
        etiqueta = f"sfx {index}"
        if not isinstance(item, dict):
            raise SystemExit(f"{etiqueta}: debe ser un objeto.")
        archivo = item.get("archivo")
        if not isinstance(archivo, str) or not archivo.strip():
            raise SystemExit(f"{etiqueta}: falta 'archivo'.")
        en_linea = item.get("en_linea") if "en_linea" in item else item.get("linea")
        if en_linea is not None:
            if not isinstance(en_linea, str) or not en_linea.strip():
                raise SystemExit(f"{etiqueta}: 'en_linea' debe ser un ID de línea válido.")
            if not lineas_por_id:
                raise SystemExit(f"{etiqueta}: 'en_linea' requiere timeline.json.")
            lid = en_linea.strip().upper()
            if lid not in lineas_por_id:
                raise SystemExit(
                    f"{etiqueta}: la línea '{lid}' no está en la timeline."
                )
            offset = item.get("offset", 0.0)
            if (isinstance(offset, bool) or not isinstance(offset, (int, float))
                    or not math.isfinite(float(offset))):
                raise SystemExit(f"{etiqueta}: 'offset' debe ser un número finito.")
            inicio = max(0.0, float(lineas_por_id[lid]["inicio"]) + float(offset))
        elif "frame" in item:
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


def _dimensiones_musica(valor, catalogo, cfg, total, etiqueta="musica"):
    """Normaliza un objeto de música (global o segmento) a un dict reproducible."""
    if not isinstance(valor, dict):
        raise SystemExit(f"{etiqueta} debe ser un objeto JSON.")
    archivo = valor.get("archivo")
    if not isinstance(archivo, str) or not archivo.strip():
        situacion = valor.get("situacion")
        if not isinstance(situacion, str) or not situacion.strip():
            raise SystemExit(f"{etiqueta} requiere 'archivo' o 'situacion'.")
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
        resultado["volumen"] = round(_volumen_0_1(volumen, f"{etiqueta}: 'volumen'"), 3)
    for campo in ("entrada", "salida"):
        numero = valor.get(campo, 0.5 if campo == "entrada" else 0.75)
        if (isinstance(numero, bool) or not isinstance(numero, (int, float))
                or not math.isfinite(float(numero)) or float(numero) < 0):
            raise SystemExit(f"{etiqueta}: '{campo}' debe ser un número no negativo.")
        resultado[campo] = round(min(float(numero), float(total)), 3)
    bucle = valor.get("bucle", True)
    if not isinstance(bucle, bool):
        raise SystemExit(f"{etiqueta}: 'bucle' debe ser true o false.")
    resultado["bucle"] = bucle
    return resultado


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
    if isinstance(valor, list):
        raise SystemExit("'musica' es una lista de escenas; usa preparar_musicas().")
    catalogo = _catalogo_por_archivo(MUSICA_CATALOGO, "pistas")
    return _dimensiones_musica(valor, catalogo, cfg, total)


def preparar_musicas(cfg, total, timeline=None):
    """Devuelve una lista de segmentos de música; admite pista única o por escenas.

    Cada segmento de `musica` (lista) puede llevar `en`/`inicio` (o `en_linea`)
    y `hasta`/`fin` (o `hasta_linea`) para sonar solo en esa escena; sin ellos
    ocupa toda la duración.
    """
    valor = cfg.get("musica")
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return []
    if not isinstance(valor, list):
        unico = preparar_musica(cfg, total)
        return [unico] if unico else []
    catalogo = _catalogo_por_archivo(MUSICA_CATALOGO, "pistas")
    lineas_por_id = _mapa_lineas(timeline)
    segmentos = []
    for index, item in enumerate(valor, start=1):
        etiqueta = f"musica[{index}]"
        if not isinstance(item, dict):
            raise SystemExit(f"{etiqueta} debe ser un objeto JSON.")
        segmento = _dimensiones_musica(item, catalogo, cfg, total, etiqueta)
        if segmento is None:
            continue
        en_linea = item.get("en_linea") if "en_linea" in item else item.get("inicio_linea")
        if en_linea is not None:
            if not isinstance(en_linea, str) or not en_linea.strip():
                raise SystemExit(f"{etiqueta}: 'en_linea' debe ser un ID de línea válido.")
            if not lineas_por_id:
                raise SystemExit(f"{etiqueta}: 'en_linea' requiere timeline.json.")
            lid = en_linea.strip().upper()
            if lid not in lineas_por_id:
                raise SystemExit(
                    f"{etiqueta}: la línea '{lid}' no está en la timeline."
                )
            inicio = float(lineas_por_id[lid]["inicio"])
        else:
            inicio = item.get("en", item.get("inicio", 0.0))
            if (isinstance(inicio, bool) or not isinstance(inicio, (int, float))
                    or not math.isfinite(float(inicio)) or float(inicio) < 0):
                raise SystemExit(f"{etiqueta}: 'en/inicio' debe ser un número no negativo.")
            inicio = float(inicio)

        hasta_linea = item.get("hasta_linea") if "hasta_linea" in item else item.get("fin_linea")
        if hasta_linea is not None:
            if not isinstance(hasta_linea, str) or not hasta_linea.strip():
                raise SystemExit(f"{etiqueta}: 'hasta_linea' debe ser un ID de línea válido.")
            if not lineas_por_id:
                raise SystemExit(f"{etiqueta}: 'hasta_linea' requiere timeline.json.")
            lid_fin = hasta_linea.strip().upper()
            if lid_fin not in lineas_por_id:
                raise SystemExit(
                    f"{etiqueta}: la línea '{lid_fin}' no está en la timeline."
                )
            fin = float(lineas_por_id[lid_fin]["fin"])
        else:
            fin = item.get("hasta", item.get("fin", total))
            if (isinstance(fin, bool) or not isinstance(fin, (int, float))
                    or not math.isfinite(float(fin)) or float(fin) < 0):
                raise SystemExit(f"{etiqueta}: 'hasta/fin' debe ser un número no negativo.")
            fin = float(fin)

        fin = min(fin, float(total))
        if inicio >= float(total):
            continue
        if fin <= inicio:
            print(f"AVISO: {etiqueta}: termina antes de empezar; se omite.")
            continue
        segmento["inicio"] = round(inicio, 3)
        segmento["fin"] = round(fin, 3)
        duracion = fin - inicio
        segmento["entrada"] = round(min(segmento["entrada"], duracion), 3)
        segmento["salida"] = round(min(segmento["salida"], duracion), 3)
        segmento["en_linea"] = item.get("en_linea") or item.get("inicio_linea")
        segmento["hasta_linea"] = item.get("hasta_linea") or item.get("fin_linea")
        segmento["situacion"] = item.get("situacion")
        segmentos.append(segmento)
    segmentos.sort(key=lambda s: (s["inicio"], s["fin"], s["archivo"]))
    return encadenar_musicas(segmentos, float(total))


PUENTE_MUSICA_MAX = 3.0


def encadenar_musicas(segmentos, total):
    """Encadena segmentos contiguos y avisa de huecos, solapes o un solo ánimo."""
    if not segmentos:
        return segmentos
    for i in range(len(segmentos) - 1):
        actual, siguiente = segmentos[i], segmentos[i + 1]
        hueco = float(siguiente["inicio"]) - float(actual["fin"])
        if hueco > PUENTE_MUSICA_MAX:
            print(
                f"AVISO: hueco de música de {hueco:.2f}s entre "
                f"{actual['inicio']:.2f}s y {siguiente['inicio']:.2f}s; "
                "la cobertura debería ser continua (R12)."
            )
        elif hueco < -0.05:
            print(
                f"AVISO: segmentos de música solapados {abs(hueco):.2f}s entre "
                f"{actual['inicio']:.2f}s y {siguiente['inicio']:.2f}s."
            )
    animos = []
    for seg in segmentos:
        clave = seg.get("situacion") or Path(seg["archivo"]).name
        animos.append(str(clave).lower())
    if len(set(animos)) < 2:
        print(
            "AVISO: la música usa un solo ánimo en todo el vídeo; "
            "R12 pide 2–3 ánimos distintos por escenas."
        )
    for a, b in zip(segmentos, segmentos[1:]):
        if a["archivo"] == b["archivo"]:
            print(
                "AVISO: la misma pista de música se repite en escenas contiguas: "
                f"{Path(a['archivo']).name}."
            )
    return segmentos


def _filtros_musica(segmento, total):
    """Filtros FFmpeg de volumen y fundidos para un segmento de música."""
    volumen = (f"volume={segmento['volumen_db']:.1f}dB" if segmento.get("usar_db")
               else f"volume={segmento['volumen']:.3f}")
    filtros = [volumen]
    if segmento.get("entrada", 0) > 0:
        filtros.append(
            f"afade=t=in:st=0:d={min(segmento['entrada'], total):.3f}")
    if segmento.get("salida", 0) > 0:
        salida = min(segmento["salida"], total)
        inicio_salida = max(0.0, total - salida)
        filtros.append(
            f"afade=t=out:st={inicio_salida:.3f}:d="
            f"{min(salida, max(0.01, total - inicio_salida)):.3f}"
        )
    return filtros


def _construir_grafo_musicas_escenas(musicas, sfx, total):
    """Monta varios segmentos de música posicionados en sus escenas."""
    cadenas, entradas, mezclas = [], [], []
    cadenas.append("[1:a]asplit=2[narr_mix][narr_sc]")
    mezclas.append("[narr_mix]")
    mezclas_musica = []
    for numero, segmento in enumerate(musicas):
        if segmento.get("bucle", True):
            entradas.extend(["-stream_loop", "-1"])
        entradas.extend(["-i", segmento["archivo"]])
        indice = 2 + numero
        inicio = float(segmento.get("inicio", 0.0))
        fin = float(segmento.get("fin", total))
        duracion = max(0.05, min(fin, float(total)) - inicio)
        filtros = [f"atrim=start=0:duration={duracion:.3f}",
                   "asetpts=PTS-STARTPTS"]
        filtros.extend(_filtros_musica(segmento, duracion))
        if inicio > 0:
            filtros.append(f"adelay=delays={int(round(inicio * 1000))}:all=1")
        cadenas.append(f"[{indice}:a]{','.join(filtros)}[m{numero}]")
        mezclas_musica.append(f"[m{numero}]")
    if len(mezclas_musica) == 1:
        cadenas.append(f"{mezclas_musica[0]}anull[bg]")
    else:
        cadenas.append(
            f"{''.join(mezclas_musica)}amix=inputs={len(mezclas_musica)}:"
            "duration=longest:dropout_transition=0:normalize=0[bg]"
        )
    cadenas.append(
        "[bg][narr_sc]sidechaincompress="
        "threshold=0.03:ratio=8:attack=30:release=500[duck]"
    )
    mezclas.append("[duck]")
    indice = 2 + len(musicas)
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


def construir_grafo_audio(musica, sfx, total):
    """Devuelve (cadenas, entradas_extra, mezclas) para narrar con música/SFX.

    `musica` puede ser un dict (pista global, formato histórico) o una lista de
    segmentos por escena (con `inicio`/`fin`). `sfx` puede ser una lista vacía.
    """
    if isinstance(musica, list):
        if musica:
            return _construir_grafo_musicas_escenas(musica, sfx, total)
        musica = None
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
        filtros = _filtros_musica(musica, float(total))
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
        "render_revision": 5,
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


def _ids_base_meta(meta):
    def clave(pid):
        coincidencia = re.fullmatch(r"P(\d+)", str(pid))
        if coincidencia:
            return (0, int(coincidencia.group(1)), "")
        return (1, 0, str(pid))

    return sorted(
        (pid for pid, datos in meta.items()
         if isinstance(datos, dict) and "parte_de" not in datos),
        key=clave,
    )


def _panel_util(pid, meta):
    datos = meta.get(pid) if isinstance(meta, dict) else None
    return (isinstance(datos, dict) and datos.get("util") is not False
            and "parte_de" not in datos)


def _vecino_util(pid, meta, orden, evitar=(), distancia_max=2):
    if pid not in orden:
        return None
    indice = orden.index(pid)
    for distancia in range(1, distancia_max + 1):
        for posicion in (indice + distancia, indice - distancia):
            if 0 <= posicion < len(orden):
                candidato = orden[posicion]
                if candidato in evitar:
                    continue
                if _panel_util(candidato, meta):
                    return candidato
    return None


def _resolver_lineas(lineas, meta):
    """Sustituye paneles sin arte evitando reutilizar los de líneas vecinas."""
    orden = _ids_base_meta(meta)
    resueltos = []
    for i, ln in enumerate(lineas):
        ids = ln["paneles"]
        previos = set(resueltos[-1]) if resueltos else set()
        siguientes = set()
        for siguiente in lineas[i + 1:i + 3]:
            for pid in siguiente["paneles"]:
                if _panel_util(pid, meta):
                    siguientes.add(pid)
        explicitos = {pid for pid in ids if _panel_util(pid, meta)}
        linea = []
        for pid in ids:
            datos = meta.get(pid) or {}
            if datos.get("util") is not False:
                if pid not in linea:
                    linea.append(pid)
                continue
            fijo = datos.get("sustituto")
            if not (isinstance(fijo, str) and fijo in meta and _panel_util(fijo, meta)):
                fijo = _vecino_util(pid, meta, orden)
            if not fijo:
                continue
            if fijo in linea or fijo in explicitos:
                continue
            if fijo in previos or fijo in siguientes:
                if explicitos or linea:
                    continue
                alternativa = _vecino_util(
                    pid, meta, orden,
                    evitar=set(linea) | explicitos | previos | siguientes,
                )
                if alternativa:
                    fijo = alternativa
                elif datos.get("tipo") == "texto":
                    fijo = pid
            if fijo not in linea:
                linea.append(fijo)
        if not linea:
            for pid in ids:
                datos = meta.get(pid) or {}
                fijo = datos.get("sustituto")
                if len(ids) == 1 and datos.get("tipo") == "texto":
                    linea.append(pid)
                    break
                if isinstance(fijo, str) and fijo in meta and _panel_util(fijo, meta):
                    linea.append(fijo)
                    break
        if not linea:
            linea = [ids[0]]
        resueltos.append(linea)
    return resueltos


def _expandir_partes(resueltos, meta):
    """Asigna subtrozos de paneles altos a líneas repetidas o a una sola línea."""
    apariciones = {}
    for i, ids in enumerate(resueltos):
        for pid in ids:
            datos = meta.get(pid) or {}
            partes = datos.get("partes")
            if (isinstance(partes, list) and partes
                    and all(parte in meta for parte in partes)):
                apariciones.setdefault(pid, []).append(i)
    asignacion = {}
    for pid, indices in apariciones.items():
        partes = list(meta[pid]["partes"])
        if len(indices) == 1:
            asignacion[(indices[0], pid)] = partes
        elif len(indices) <= len(partes):
            for k, indice in enumerate(indices):
                asignacion[(indice, pid)] = [partes[k]]
        else:
            for k, indice in enumerate(indices):
                asignacion[(indice, pid)] = [partes[k % len(partes)]]
    expandidos = []
    for i, ids in enumerate(resueltos):
        salida = []
        for pid in ids:
            for pieza in asignacion.get((i, pid), [pid]):
                if pieza not in salida:
                    salida.append(pieza)
        expandidos.append(salida)
    return expandidos


def _dividir_grupos(piezas, maximo=MAX_PANELES_SIMULTANEOS):
    """Reparte paneles en grupos secuenciales que no superen el máximo simultáneo."""
    return agrupar_paneles(piezas, maximo)


def build_shots(timeline, meta, scroll_altos=False):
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

    entries = []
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
        if (not isinstance(ids, list) or not ids
                or any(not isinstance(pid, str) or not pid for pid in ids)):
            raise SystemExit(
                f"La línea {ln.get('id', i + 1)} debe referenciar una lista no vacía "
                "de paneles válidos."
            )
        for pid in ids:
            if pid not in meta:
                raise SystemExit(f"Panel inexistente {pid} en {ln['id']}")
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
        entries.append({"ln": ln, "paneles": ids, "start": start, "end": end,
                        "fin_extendido": fin_extendido, "rotulo": rotulo})
        previous_end = end

    resueltos = _resolver_lineas(entries, meta)
    expandidos = _expandir_partes(resueltos, meta)
    shots = [{"panel": "_titulo", "start": 0.0, "end": titulo}] if titulo > 0 else []
    for i, entry in enumerate(entries):
        start = entry["start"]
        fin_extendido = entry["fin_extendido"]
        rotulo = entry["rotulo"]
        pid_unico = resueltos[i][0] if len(resueltos[i]) == 1 else None
        datos_unico = meta.get(pid_unico) or {} if pid_unico else {}
        if scroll_altos and pid_unico and datos_unico.get("partes"):
            shot = {
                "panel": pid_unico,
                "scroll": "vertical",
                "start": round(start, 3),
                "end": round(fin_extendido, 3),
            }
            if rotulo:
                shot["rotulo"] = rotulo
            shots.append(shot)
            continue

        piezas = expandidos[i]
        secuencia_partes = len(resueltos[i]) == 1 and len(piezas) > 1
        if len(resueltos[i]) == 1:
            grupos = [[pieza] for pieza in piezas] if len(piezas) > 1 else [piezas]
        else:
            grupos = _dividir_grupos(piezas) or [resueltos[i][:1]]
        cantidad = len(grupos)
        span = (entry["end"] - start) if secuencia_partes else (fin_extendido - start)
        for k, grupo in enumerate(grupos):
            inicio = start + k * span / cantidad
            fin = start + (k + 1) * span / cantidad
            if k == cantidad - 1:
                fin = fin_extendido
            if len(grupo) >= 2:
                shot = {"paneles": grupo, "start": round(inicio, 3),
                        "end": round(fin, 3)}
            else:
                shot = {"panel": grupo[0], "start": round(inicio, 3),
                        "end": round(fin, 3)}
            if rotulo:
                shot["rotulo"] = rotulo
            shots.append(shot)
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
    escala = min(caja_w / max(1, fg.width), caja_h / max(1, fg.height))
    nuevo = (max(1, round(fg.width * escala)), max(1, round(fg.height * escala)))
    if fg.size != nuevo:
        fg = fg.resize(nuevo, Image.Resampling.LANCZOS)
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
    """Distribuye dos o tres tarjetas sin mostrar más del máximo simultáneo."""
    if n not in (2, MAX_PANELES_SIMULTANEOS):
        raise SystemExit(
            f"El collage solo admite de 2 a {MAX_PANELES_SIMULTANEOS} "
            "paneles simultáneos."
        )
    margen_x = round(W * 0.03)
    margen_y = round(H * 0.055)
    hueco = round(W * 0.022)
    cw = (W - 2 * margen_x - hueco) // 2
    x_derecha = margen_x + cw + hueco
    if n == 2:
        ch = H - 2 * margen_y
        return [(margen_x, margen_y, cw, ch),
                (x_derecha, margen_y, cw, ch)]
    hueco_y = round(H * 0.035)
    ch = (H - 2 * margen_y - hueco_y) // 2
    y_inferior = margen_y + ch + hueco_y
    x_centro = (W - cw) // 2
    return [
        (margen_x, margen_y, cw, ch),
        (x_derecha, margen_y, cw, ch),
        (x_centro, y_inferior, cw, ch),
    ]


def _render_scroll_vertical(shot, idx, d, meta, W, H, fg_ancho, fps, cfg):
    """Renderiza un panel alto con paneo vertical continuo de arriba hacia abajo."""
    pid = shot["panel"]
    datos = meta.get(pid) or {}
    src = datos.get("src")
    corte_path = os.path.join(d["cortes"], src) if src else None
    if not corte_path or not os.path.isfile(corte_path) or Image is None:
        return None

    from assets import recortar_margenes

    with Image.open(corte_path) as raw_im:
        im = recortar_margenes(raw_im.convert("RGB"))
    escala_proj = W / float(cfg.get("ancho") or W)
    scroll_w = min(round(W * 0.68), max(W // 2, round(float(fg_ancho) * escala_proj)))
    scroll_w = max(2, scroll_w - (scroll_w % 2))
    scroll_h = max(2, round(im.height * scroll_w / max(1, im.width)))
    scroll_h = scroll_h - (scroll_h % 2)
    if scroll_h <= H + 8:
        return None

    start = float(shot["start"])
    end = float(shot["end"])
    dur = max(0.05, end - start)
    fps = max(1, int(fps))
    n = max(1, int(round(end * fps)) - int(round(start * fps)))
    dur_exacta = n / fps

    fuentes = {
        "background": os.path.join(d["bg"], pid + ".png"),
        "corte": corte_path,
    }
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
    fg_scroll_png = os.path.join(d["shots"], f"shot_{idx:03d}_scroll.png")
    try:
        _crear_base(pid, d, meta, W, H, fg_ancho, cfg, base_png, solo_fondo=True)
        fg_resized = im.resize((scroll_w, scroll_h), Image.Resampling.LANCZOS)
        fg_resized.save(fg_scroll_png)

        denom = max(1, n - 1)
        entradas = [
            "-i", base_png,
            "-loop", "1", "-framerate", str(fps), "-t", f"{dur_exacta:.3f}", "-i", fg_scroll_png,
        ]
        graph = (
            f"[0:v]zoompan=z='1+0.0200*(on/{denom})':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':"
            f"d={n}:s={W}x{H}:fps={fps}[v0];"
            f"[1:v]format=rgba[fg];"
            f"[v0][fg]overlay=x='(W-w)/2':y='(H-h)*clip(t/{dur_exacta:.3f},0,1)':"
            f"eval=frame:format=auto[v1]"
        )
        actual = "v1"
        if overlay is not None:
            entradas += ["-loop", "1", "-framerate", str(fps), "-t", f"{dur_exacta:.3f}", "-i", overlay]
            graph += f";[2:v]format=rgba[vr];[{actual}][vr]overlay=0:0:format=auto[v2]"
            actual = "v2"
        graph += f";[{actual}]format=yuv420p[v]"
        correr_ffmpeg(entradas + [
            "-filter_complex", graph, "-map", "[v]",
            "-frames:v", str(n), "-r", str(fps),
            "-c:v", "libx264", "-crf", str(cfg["crf"]),
            "-preset", str(cfg["preset"]), "-pix_fmt", "yuv420p",
            "-an", out], f"scroll {idx}")
        _write_cache_signature(cache_file, signature)
        print(f"  shot {idx:03d}  {pid}  {dur:.2f}s  scroll_vertical")
    finally:
        for ruta in (base_png, fg_scroll_png):
            try:
                os.remove(ruta)
            except OSError:
                pass
    return out


def render_shot(shot, idx, d, meta, W, H, fg_ancho, fps, cfg):
    paneles = shot.get("paneles")
    if isinstance(paneles, list) and len(paneles) >= 2:
        return _render_collage(shot, idx, d, meta, W, H, fg_ancho, fps, cfg)
    if shot.get("scroll") == "vertical":
        res = _render_scroll_vertical(shot, idx, d, meta, W, H, fg_ancho, fps, cfg)
        if res is not None:
            return res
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
    if not 2 <= len(paneles) <= MAX_PANELES_SIMULTANEOS:
        raise SystemExit(
            f"El collage admite como máximo {MAX_PANELES_SIMULTANEOS} "
            "paneles simultáneos; los demás deben mostrarse en secuencia."
        )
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
    max_chars = min(46, max(42, int(max_chars)))
    palabras, out, cur = texto.split(), [], ""
    for w in palabras:
        trozos = [w[index:index + max_chars]
                  for index in range(0, len(w), max_chars)]
        for trozo in trozos:
            if len(cur) + len(trozo) + 1 > max_chars and cur:
                out.append(cur)
                cur = trozo
            else:
                cur = f"{cur} {trozo}".strip()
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


def escribir_subs(timeline, d, nombre, escala, max_chars=44):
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
            piezas = split_text(ln["texto"], max_chars=max_chars)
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
    inicio_proceso = time.perf_counter()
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
    if not math.isfinite(esc) or esc <= 0 or esc > 1:
        raise SystemExit("--escala debe estar entre 0 y 1.")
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
    ancho_objetivo = int(cfg["ancho"])
    alto_objetivo = int(cfg["alto"])
    if args.hasta is not None:
        etapa = "preview"
    elif (W, H) == (ancho_objetivo, alto_objetivo):
        etapa = "final"
    elif (W, H) == (
        round(ancho_objetivo * 0.5), round(alto_objetivo * 0.5)
    ):
        etapa = "borrador"
    else:
        raise SystemExit(
            "Usa --escala 0.5 para el borrador o la resolución completa "
            "para el final; --hasta crea una vista previa."
        )
    if etapa == "final":
        aprobado, motivo = verificar_borrador_aprobado(d["raiz"])
        if not aprobado:
            raise SystemExit(
                "Render final bloqueado: " + motivo
                + ". Revisa el borrador antes del final."
            )
    meta = cargar_json(os.path.join(d["build"], "paneles_meta.json"))
    guion_path = os.path.join(d["raiz"], "guion.json")
    guion = cargar_json(guion_path) if os.path.isfile(guion_path) else None
    revision_montaje = analizar_montaje(timeline, meta, guion)
    if revision_montaje["errores"]:
        raise SystemExit(
            "Montaje no aprobado:\n  - "
            + "\n  - ".join(revision_montaje["errores"])
        )
    for aviso in revision_montaje["avisos"]:
        print("AVISO montaje:", aviso)
    base_nombre = args.salida or slug(cfg)
    if etapa == "borrador":
        nombre = f"{base_nombre}_borrador"
    elif etapa == "preview":
        nombre = (
            f"{base_nombre}_{float(args.hasta):g}s"
            if float(args.hasta) < total_original else f"{base_nombre}_preview"
        )
    else:
        nombre = base_nombre

    carpeta_etapa = d[etapa]
    d_etapa = dict(d)
    d_etapa["final"] = carpeta_etapa
    d_etapa["subs"] = os.path.join(carpeta_etapa, "subs")
    os.makedirs(d_etapa["subs"], exist_ok=True)

    scroll_altos = bool(cfg.get("scroll_paneles_altos", True))
    shots = build_shots(timeline, meta, scroll_altos=scroll_altos)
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
    final = os.path.join(carpeta_etapa, nombre + ".mp4")
    total = float(timeline["total"])
    musicas = preparar_musicas(cfg, total, timeline=timeline)
    sfx = preparar_sfx(cfg, total, fps, timeline=timeline)
    cadenas, entradas_extra, mezclas = construir_grafo_audio(musicas, sfx, total)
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
    ass, srt = escribir_subs(
        timeline, d_etapa, nombre, esc,
        max_chars=int(cfg.get("subs_max_chars", 44)),
    )
    delivery = final
    if args.burn:
        probe = subprocess.run([ffmpeg(), "-hide_banner", "-filters"],
                               capture_output=True, text=True, timeout=15, check=False, shell=False)
        if probe.returncode == 0 and "subtitles" in (probe.stdout + probe.stderr):
            quemado = os.path.join(carpeta_etapa, nombre + "_subtitled.mp4")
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
    report["stage"] = etapa
    report["deep"] = True
    report["video_sha256"] = _file_fingerprint(delivery)["sha256"]
    report["elapsed_seconds"] = round(time.perf_counter() - inicio_proceso, 3)
    report["warnings"] = list(
        (metadata.get("quality") or {}).get("warnings") or []
    )
    informe_visual = None
    error_visual = None
    try:
        informe_visual = revisar_visual(
            delivery,
            quality=metadata.get("quality"),
            metadata=metadata,
            salida=os.path.join(carpeta_etapa, nombre + "_revision_visual.json"),
        )
    except Exception as exc:  # la revisión visual no invalida el render objetivo
        error_visual = str(exc)
        print(f"AVISO: no se pudo completar la revisión visual: {exc}")
    if informe_visual and informe_visual.get("informe"):
        visual_path = informe_visual["informe"]
        visual_doc = cargar_json(visual_path)
        visual_doc["stage"] = etapa
        visual_doc["video_sha256"] = report["video_sha256"]
        guardar_json(visual_path, visual_doc)
    else:
        visual_path = None
    report_path = os.path.join(carpeta_etapa, nombre + "_render_report.json")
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
        print("QA técnico: aprobado")
    if error_visual:
        print("Revisión visual: pendiente (" + error_visual + ")")
    print("Subtítulos:", ass)
    ruta_resumen = None
    if etapa == "final":
        ruta_resumen = os.path.join(carpeta_etapa, nombre + "_resumen_qa.json")
        resumen = {
            "schema": "manga-final-summary/v1",
            "estado": "rechazado" if findings else (
                "requiere_revision_visual" if error_visual else "qa_tecnico_aprobado"
            ),
            "serie": cfg.get("serie"),
            "capitulo": cfg.get("capitulo"),
            "video": delivery,
            "duracion_s": metadata["duration"],
            "tiempo_render_s": report["elapsed_seconds"],
            "resolucion": {
                "ancho": metadata["width"],
                "alto": metadata["height"],
                "fps": metadata["fps"],
            },
            "qa_tecnico": {
                "estado": report["status"],
                "informe": report_path,
                "hallazgos": findings,
                "avisos": report["warnings"],
            },
            "revision_visual": {
                "estado": informe_visual.get("estado") if informe_visual else "error",
                "informe": visual_path,
                "tramos_sospechosos": len(informe_visual.get("tramos") or [])
                if informe_visual else None,
                "error": error_visual,
            },
            "audio": {
                "segmentos_musica": len(musicas),
                "sfx": len(sfx),
            },
            "montaje": revision_montaje.get("metricas", {}),
            "lineas_narradas": len(timeline.get("lineas") or []),
        }
        with open(ruta_resumen, "w", encoding="utf-8") as handle:
            json.dump(resumen, handle, ensure_ascii=False, indent=2)
        print("Resumen:", ruta_resumen)
    registrar_estado_render(
        d["raiz"], etapa, report, report_path, visual_path, ruta_resumen,
    )
    if findings:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
