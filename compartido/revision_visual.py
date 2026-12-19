# -*- coding: utf-8 -*-
"""Revisión visual automática de intervalos sospechosos de un borrador MP4.

No analiza el vídeo completo: parte del QA objetivo (`black`, `freeze`,
`silence` y cortes anómalos), elige tramos cortos alrededor de esos eventos y
pide fotogramas fechados a `video-vision` (`video_detail`) o, si el MCP no está
disponible, los extrae directamente con FFmpeg. Guarda un informe JSON y una
hoja de contacto por tramo para revisión humana.

Límites: cada llamada a `video_detail` cubre como máximo 5 minutos; los tramos
sospechosos se fusionan, se recortan a la duración del vídeo y se dividen si
hacen falta.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from .media import resolve_ffmpeg
from .qa import assess_video_quality, probe_video, scan_video_quality
from .workflow import now_iso

REPO_ROOT = Path(__file__).resolve().parents[1]
VIDEO_VISION_MODULE = REPO_ROOT / "video-vision" / "video_mcp_server.py"

MARGEN_S = 0.6
MAX_INTERVALO_S = 300.0
MAX_TRAMOS = 12
MAX_FOTOGRAMAS = 6
CORTE_MIN_SEPARACION_S = 0.08
RAFAGA_CORTES = 4
RAFAGA_VENTANA_S = 1.0


def _limite(valor: float, minimo: float = 0.0) -> float:
    return max(minimo, float(valor))


def _tramos_de_eventos(eventos: list[tuple[float, float, str]], duration: float,
                       *, margen: float, max_intervalo: float) -> list[dict[str, Any]]:
    if not math.isfinite(duration) or duration <= 0:
        return []
    previos: list[dict[str, Any]] = []
    for inicio, fin, motivo in sorted(eventos, key=lambda item: (item[0], item[1])):
        try:
            s = _limite(float(inicio) - margen)
            e = min(duration, _limite(float(fin) + margen))
        except (TypeError, ValueError):
            continue
        if e <= s:
            continue
        if e - s < 0.3:
            e = min(duration, s + 0.3)
        if e <= s:
            continue
        previos.append({"start": round(s, 3), "end": round(e, 3), "motivos": {motivo}})
    fusionados: list[dict[str, Any]] = []
    for tramo in previos:
        if fusionados and tramo["start"] <= fusionados[-1]["end"] + 0.25:
            fusionados[-1]["end"] = max(fusionados[-1]["end"], tramo["end"])
            fusionados[-1]["motivos"].update(tramo["motivos"])
        else:
            fusionados.append(dict(tramo))
    resultado: list[dict[str, Any]] = []
    for tramo in fusionados:
        inicio, fin = tramo["start"], tramo["end"]
        while fin - inicio > max_intervalo:
            resultado.append({"start": round(inicio, 3),
                              "end": round(inicio + max_intervalo, 3),
                              "motivos": sorted(tramo["motivos"])})
            inicio += max_intervalo
        if fin - inicio > 0.05:
            resultado.append({"start": round(inicio, 3), "end": round(fin, 3),
                              "motivos": sorted(tramo["motivos"])})
    return resultado


def _cortes_con_ffmpeg(video: str | Path, duration: float, *, umbral: float = 0.45,
                       timeout: float | None = None) -> list[float]:
    """Devuelve marcas de corte aproximadas usando el detector de escenas."""
    ffmpeg = resolve_ffmpeg()
    if timeout is None:
        timeout = max(60.0, min(900.0, float(duration) * 0.6 + 30))
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostats", "-i", str(video), "-an",
             "-vf", f"select='gt(scene,{umbral:.2f})',showinfo", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False, shell=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    cortes: list[float] = []
    for match in re.finditer(r"pts_time:\s*([0-9.]+)", result.stderr or ""):
        tiempo = float(match.group(1))
        if math.isfinite(tiempo) and 0.0 < tiempo < float(duration):
            cortes.append(tiempo)
    return sorted(set(round(item, 3) for item in cortes))


def planificar_tramos(
    duration: float,
    quality: dict[str, Any],
    *,
    margen: float = MARGEN_S,
    max_intervalo: float = MAX_INTERVALO_S,
    max_tramos: int = MAX_TRAMOS,
    cortes: list[float] | None = None,
) -> list[dict[str, Any]]:
    """Convierte eventos de QA y cortes anómalos en tramos para revisar."""
    eventos: list[tuple[float, float, str]] = []
    for clave, motivo in (("black", "pantalla_negra"), ("freeze", "congelamiento"),
                          ("silence", "silencio")):
        for item in quality.get(clave) or []:
            if not isinstance(item, dict):
                continue
            try:
                eventos.append((float(item["start"]), float(item["end"]), motivo))
            except (KeyError, TypeError, ValueError):
                continue
    marcas = sorted(cortes or [])
    for anterior, siguiente in zip(marcas, marcas[1:]):
        if siguiente - anterior < CORTE_MIN_SEPARACION_S:
            eventos.append((anterior, siguiente, "cortes_muy_juntos"))
    for indice, marca in enumerate(marcas):
        ventana = [m for m in marcas[indice:] if m - marca <= RAFAGA_VENTANA_S]
        if len(ventana) >= RAFAGA_CORTES:
            eventos.append((ventana[0], ventana[-1], "rafaga_de_cortes"))
    tramos = _tramos_de_eventos(eventos, float(duration), margen=margen,
                                max_intervalo=max_intervalo)
    if max_tramos > 0 and len(tramos) > max_tramos:
        tramos = tramos[:max_tramos]
    for indice, tramo in enumerate(tramos, start=1):
        tramo["id"] = f"T{indice:02d}"
    return tramos


def _cargar_video_vision():
    if not VIDEO_VISION_MODULE.is_file():
        return None
    nombre = "video_mcp_server_revision"
    if nombre in sys.modules:
        return sys.modules[nombre]
    spec = importlib.util.spec_from_file_location(nombre, VIDEO_VISION_MODULE)
    if spec is None or spec.loader is None:
        return None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nombre] = modulo
    try:
        spec.loader.exec_module(modulo)
    except Exception:  # pragma: no cover - dependencias locales opcionales
        sys.modules.pop(nombre, None)
        return None
    return modulo


def _decodificar_resultado_mcp(resultado: dict[str, Any], carpeta: Path) -> dict[str, Any]:
    textos: list[str] = []
    marcas: list[str] = []
    imagenes: list[str] = []
    contenido = resultado.get("content") if isinstance(resultado, dict) else None
    if not isinstance(contenido, list):
        raise RuntimeError("video_detail no devolvió contenido válido.")
    for item in contenido:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "text":
            texto = str(item.get("text", ""))
            if texto.startswith("Fotograma en "):
                marcas.append(texto)
            elif texto.strip():
                textos.append(texto)
        elif item.get("type") == "image":
            datos = item.get("data")
            if not isinstance(datos, str):
                continue
            try:
                binario = base64.b64decode(datos)
            except (ValueError, TypeError):
                continue
            if not binario:
                continue
            extension = "png" if item.get("mimeType") == "image/png" else "jpg"
            ruta = carpeta / f"frame_{len(imagenes) + 1:02d}.{extension}"
            ruta.write_bytes(binario)
            imagenes.append(str(ruta))
    if resultado.get("isError"):
        raise RuntimeError("\n".join(textos) or "video_detail devolvió error.")
    return {"texto": "\n".join(textos), "marcas": marcas, "imagenes": imagenes}


def _revisar_tramo_mcp(video: Path, tramo: dict[str, Any], carpeta: Path) -> dict[str, Any]:
    modulo = _cargar_video_vision()
    if modulo is None:
        raise RuntimeError("No está disponible video-vision.")
    cfg = modulo.load_config()
    raices = list(cfg.get("authorized_roots") or [])
    if str(video.parent) not in raices:
        raices.append(str(video.parent))
    cfg["authorized_roots"] = raices
    duracion = max(0.2, tramo["end"] - tramo["start"])
    fps = min(3.0, max(1.0, MAX_FOTOGRAMAS / duracion))
    resultado = modulo.video_detail({
        "path": str(video),
        "start": float(tramo["start"]),
        "end": float(tramo["end"]),
        "fps": fps,
        "max_frames": MAX_FOTOGRAMAS,
        "group_size": MAX_FOTOGRAMAS,
    }, cfg)
    analisis = _decodificar_resultado_mcp(resultado, carpeta)
    analisis["origen"] = "video_detail"
    return analisis


def _revisar_tramo_ffmpeg(video: Path, tramo: dict[str, Any], carpeta: Path) -> dict[str, Any]:
    ffmpeg = resolve_ffmpeg()
    duracion = max(0.2, tramo["end"] - tramo["start"])
    fps = min(3.0, max(1.0, MAX_FOTOGRAMAS / duracion))
    patron = str(carpeta / "frame_%02d.jpg")
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
         "-ss", f"{tramo['start']:.3f}", "-t", f"{duracion:.3f}",
         "-i", str(video), "-vf", f"fps={fps:.3f}", "-frames:v", str(MAX_FOTOGRAMAS),
         "-q:v", "3", patron],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=120, check=False, shell=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-800:] or "FFmpeg no pudo extraer fotogramas.")
    imagenes = sorted(str(ruta) for ruta in carpeta.glob("frame_*.jpg"))
    return {
        "origen": "ffmpeg",
        "texto": (f"Fotogramas extraídos de {tramo['start']:.2f}s a {tramo['end']:.2f}s "
                  f"({len(imagenes)} imágenes, {fps:.2f} fps)."),
        "marcas": [],
        "imagenes": imagenes,
    }


def crear_hoja_contacto(imagenes: list[str], salida: Path, *, ancho_mini: int = 360) -> str | None:
    if not imagenes:
        return None
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover - Pillow es requisito habitual
        return None
    try:
        miniaturas = []
        for ruta in imagenes:
            with Image.open(ruta) as imagen:
                copia = imagen.convert("RGB")
            alto = max(1, round(copia.height * ancho_mini / max(1, copia.width)))
            miniaturas.append(copia.resize((ancho_mini, alto), Image.Resampling.LANCZOS))
        columnas = min(3, len(miniaturas))
        filas = math.ceil(len(miniaturas) / columnas)
        alto_fila = max(item.height for item in miniaturas)
        margen = 8
        hoja = Image.new(
            "RGB",
            (columnas * ancho_mini + (columnas + 1) * margen,
             filas * alto_fila + (filas + 1) * margen),
            (12, 12, 20),
        )
        for indice, imagen in enumerate(miniaturas):
            columna, fila = indice % columnas, indice // columnas
            x = margen + columna * (ancho_mini + margen)
            y = margen + fila * (alto_fila + margen)
            hoja.paste(imagen, (x, y))
        salida.parent.mkdir(parents=True, exist_ok=True)
        hoja.save(salida, quality=85)
        return str(salida)
    except Exception:  # pragma: no cover - degradación elegante sin hoja
        return None


def revisar_visual(
    video: str | Path,
    *,
    salida: str | Path | None = None,
    quality: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    usar_mcp: bool = True,
    detectar_cortes: bool = True,
    maxima_tramos: int = MAX_TRAMOS,
) -> dict[str, Any]:
    """Revisa solo los tramos sospechosos y escribe el informe JSON."""
    ruta = Path(video).expanduser().resolve()
    meta = metadata or probe_video(ruta)
    duracion = float(meta.get("duration") or 0.0)
    calidad = quality
    if calidad is None:
        calidad = scan_video_quality(
            ruta, has_audio=bool(meta.get("has_audio")), duration=duracion,
        )
        hallazgos, avisos = assess_video_quality(meta, calidad)
        calidad = dict(calidad)
        calidad["findings"] = hallazgos
        calidad["warnings"] = avisos
    cortes = _cortes_con_ffmpeg(ruta, duracion) if detectar_cortes else []
    tramos = planificar_tramos(duracion, calidad, max_tramos=maxima_tramos, cortes=cortes)
    destino = Path(salida).expanduser().resolve() if salida else (
        ruta.parent / f"{ruta.stem}_revision_visual.json"
    )
    carpeta_base = destino.parent / f"{ruta.stem}_revision_visual"
    revisados: list[dict[str, Any]] = []
    for tramo in tramos:
        carpeta_tramo = carpeta_base / tramo["id"]
        carpeta_tramo.mkdir(parents=True, exist_ok=True)
        for viejo in carpeta_tramo.glob("frame_*"):
            viejo.unlink()
        resultado: dict[str, Any]
        if usar_mcp:
            try:
                resultado = _revisar_tramo_mcp(ruta, tramo, carpeta_tramo)
            except Exception as exc:
                resultado = _revisar_tramo_ffmpeg(ruta, tramo, carpeta_tramo)
                resultado["motivo_respaldo"] = str(exc)
        else:
            try:
                resultado = _revisar_tramo_ffmpeg(ruta, tramo, carpeta_tramo)
            except Exception as exc:
                resultado = {"origen": "error", "texto": str(exc), "marcas": [],
                             "imagenes": []}
        hoja = crear_hoja_contacto(
            resultado.get("imagenes", []),
            carpeta_tramo / "hoja_contacto.jpg",
        )
        revisados.append({
            **tramo,
            "origen": resultado.get("origen"),
            "fotogramas": len(resultado.get("imagenes", [])),
            "imagenes": resultado.get("imagenes", []),
            "hoja_contacto": hoja,
            "marcas": resultado.get("marcas", []),
            "analisis": resultado.get("texto", ""),
            **({"motivo_respaldo": resultado["motivo_respaldo"]}
               if resultado.get("motivo_respaldo") else {}),
        })
    informe = {
        "schema": "revision-visual/v1",
        "video": str(ruta),
        "duration": round(duracion, 3),
        "width": meta.get("width"),
        "height": meta.get("height"),
        "fps": meta.get("fps"),
        "has_audio": meta.get("has_audio"),
        "created_at": now_iso(),
        "metodo": "tramos_sospechosos",
        "estado": "revisado" if revisados else "sin_intervalos_sospechosos",
        "hallazgos_qa": list(calidad.get("findings") or []),
        "avisos_qa": list(calidad.get("warnings") or []),
        "cortes_detectados": [round(c, 3) for c in cortes],
        "tramos": revisados,
    }
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(destino.suffix + ".tmp")
    temporal.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    temporal.replace(destino)
    informe["informe"] = str(destino)
    return informe
