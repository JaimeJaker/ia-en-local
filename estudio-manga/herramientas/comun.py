# -*- coding: utf-8 -*-
"""Utilidades compartidas por el toolkit estudio-manga.

Todos los scripts aceptan --proyecto RUTA. Si se omite, usan la carpeta
actual. La carpeta del proyecto debe contener proyecto.json.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT_MONOREPO = Path(__file__).resolve().parents[2]
if str(ROOT_MONOREPO) not in sys.path:
    sys.path.insert(0, str(ROOT_MONOREPO))


from compartido.alineacion import normalizar as normalizar

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

try:
    import imageio_ffmpeg
except Exception:  # pragma: no cover
    imageio_ffmpeg = None

RAIZ_TOOLKIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "serie": "Serie",
    "capitulo": 1,
    "titulo": "RESUMEN",
    "subtitulo": "",
    "siguiente": "",
    "personajes": "",
    "voz": "es-MX-JorgeNeural",
    "rate": "+0%",
    "fps": 30,
    "ancho": 1920,
    "alto": 1080,
    "fg_ancho": 1280,
    "encuadre": "contain",
    "modo_color": "auto",
    "scroll_paneles_altos": True,
    "subs_max_chars": 44,
    "recortar_silencios": True,
    "limpiar_voz": True,
    "filtro_voz": "",
    "crf": 20,
    "preset": "medium",
    "pausa_defecto": 0.25,
    "titulo_dur": 0.0,
    "cierre_dur": 0.0,
    "voz_chatterbox": "",
    "perfil_voz": "Neutral",
    "usar_director": False,
    "direccion_lectura": "rtl",
    "whisper_model_path": "",
    "whisper_device": "cpu",
    "whisper_compute_type": "int8",
    "whisper_cpu_threads": 4,
    "chatterbox_python": "",
    "chatterbox_batch_script": "",
}


def cargar_proyecto(ruta=None):
    """Devuelve (config, raiz). Busca proyecto.json en ruta o en el cwd."""
    raiz = os.path.abspath(ruta or os.getcwd())
    archivo = os.path.join(raiz, "proyecto.json")
    if not os.path.exists(archivo):
        raise SystemExit(
            f"No existe proyecto.json en {raiz}. Crea el proyecto con "
            f"nuevo_proyecto.py o pasa --proyecto RUTA.")
    with open(archivo, encoding="utf-8") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise SystemExit(f"{archivo} debe contener un objeto JSON.")
    for k, v in DEFAULTS.items():
        cfg.setdefault(k, v)
    cfg["_raiz"] = raiz
    return cfg


def dirs(cfg=None):
    """Crea y devuelve las carpetas de trabajo del proyecto."""
    raiz = (cfg or {}).get("_raiz", os.getcwd())
    d = {
        "raiz": raiz,
        "paginas": os.path.join(raiz, "paginas"),
        "cortes": os.path.join(raiz, "cortes"),
        "hojas": os.path.join(raiz, "hojas"),
        "lotes": os.path.join(raiz, "lotes"),
        "voz": os.path.join(raiz, "voz"),
        "build": os.path.join(raiz, "build"),
        "bg": os.path.join(raiz, "build", "bg"),
        "fg": os.path.join(raiz, "build", "fg"),
        "shots": os.path.join(raiz, "build", "shots"),
        "voice": os.path.join(raiz, "build", "voice"),
        "borrador": os.path.join(raiz, "build", "borrador"),
        "preview": os.path.join(raiz, "build", "preview"),
        "final": os.path.join(raiz, "build", "final"),
        "subs": os.path.join(raiz, "build", "final", "subs"),
        "revision": os.path.join(raiz, "revision"),
    }
    for v in d.values():
        os.makedirs(v, exist_ok=True)
    return d


def slug(cfg):
    serie = re.sub(r"[^A-Za-z0-9]+", "_", str(cfg.get("serie", "serie"))).strip("_")
    return f"{serie}_cap{int(cfg['capitulo']):02d}"


PAUSA_MIN = 0.2
PAUSA_MAX = 0.5


def cargar_json(ruta):
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def cargar_glosario_serie(raiz):
    """Carga glosario_serie.json del proyecto o de su carpeta padre si existe."""
    candidatos = [
        os.path.join(raiz, "glosario_serie.json"),
        os.path.join(os.path.dirname(os.path.abspath(raiz)), "glosario_serie.json"),
    ]
    for ruta in candidatos:
        if os.path.isfile(ruta):
            try:
                datos = cargar_json(ruta)
                if isinstance(datos, dict):
                    return datos
            except (OSError, ValueError):
                continue
    return {}


def guardar_json(ruta, obj):
    destino = os.path.abspath(ruta)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    temporal = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=os.path.dirname(destino),
            prefix=os.path.basename(destino) + ".", suffix=".tmp", delete=False,
        ) as f:
            temporal = f.name
            json.dump(obj, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(temporal, destino)
    finally:
        if temporal and os.path.exists(temporal):
            os.remove(temporal)


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower()
            for t in re.split(r"(\d+)", str(s))]


def imagenes(carpeta):
    ext = (".jpg", ".jpeg", ".png", ".webp")
    if not os.path.isdir(carpeta):
        return []
    return sorted((f for f in os.listdir(carpeta) if f.lower().endswith(ext)),
                  key=natural_key)


def ffmpeg():
    if imageio_ffmpeg is None:
        raise SystemExit("Falta imageio-ffmpeg en el Python del venv.")
    ruta = imageio_ffmpeg.get_ffmpeg_exe()
    if not os.path.exists(ruta):
        raise SystemExit(f"ffmpeg no encontrado: {ruta}")
    return ruta


def correr_ffmpeg(args, desc, timeout=3600):
    try:
        r = subprocess.run([ffmpeg(), "-y", "-v", "error"] + args,
                           capture_output=True, text=True, timeout=timeout,
                           check=False, shell=False)
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f"FFmpeg excedió {timeout}s durante {desc}.") from exc
    if r.returncode != 0:
        raise SystemExit(f"FALLO {desc}:\n{r.stderr[-1600:]}")


# normalizar() importada desde compartido.alineacion.
