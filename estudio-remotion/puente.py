# -*- coding: utf-8 -*-
"""
Puente entre los JSON del estudio local y las composiciones de Remotion.

- `historia.json` (estudio-video)  -> props de la composición `Historia`.
- `timeline.json` (local-timeline/v1, estudio-manga) -> props de `Timeline`.

Uso:
    python puente.py props --historia historia.json --salida props.json
    python puente.py render --historia historia.json --salida out/video.mp4
    python puente.py render --timeline build/timeline.json --audio build/voice/narracion.wav \
        --salida out/manga.mp4 --escala 0.5 --manifiesto F:\\proyectos\\manga\\proyecto.local.json

El render se ejecuta en local con `npx remotion render --props=...`; el audio y
las fotos se copian a `public/jobs/<job>/` sin modificar los originales.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import wave
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from compartido.qa import check_video
from compartido.workflow import (
    MANIFEST_NAME,
    add_artifact,
    load_manifest,
    make_render_report,
    save_manifest,
    update_stage,
    validate_timeline,
)

ANCHO_BASE = 1920
ALTO_BASE = 1080
FPS_BASE = 30
TIPOS_BLOQUE = {
    "titulo",
    "capas",
    "dos_paneles",
    "tarjetas",
    "checks",
    "cierre",
    "linea_tiempo",
    "codigo",
    "grafica",
    "diagrama",
}

# Se resuelven en tiempo de ejecución para poder aislarlos en las pruebas.
PUBLIC_DIR = ROOT / "public"
JOBS_DIR = PUBLIC_DIR / "jobs"
SFX_LIBRERIA = REPO / "sfx-locales" / "wav"
SFX_CATALOGO = REPO / "sfx-locales" / "catalogo.json"
MUSICA_LIBRERIA = REPO / "musica-fondo" / "pistas"
MUSICA_CATALOGO = REPO / "musica-fondo" / "catalogo.json"


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def _leer_json(ruta: Path) -> Any:
    with ruta.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def duracion_wav(ruta: Path) -> float | None:
    try:
        with wave.open(str(ruta), "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return None


def slug(texto: str) -> str:
    normalizado = (
        unicodedata.normalize("NFKD", str(texto))
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    limpio = re.sub(r"[^a-zA-Z0-9]+", "-", normalizado).strip("-").lower()
    return (limpio or "video")[:48]


def _es_numero(valor: Any) -> bool:
    return (
        not isinstance(valor, bool)
        and isinstance(valor, (int, float))
        and math.isfinite(float(valor))
    )


def _ruta_absoluta(valor: str | os.PathLike[str], base: Path) -> Path:
    ruta = Path(valor).expanduser()
    if not ruta.is_absolute():
        ruta = base / ruta
    return ruta.resolve()


def _copiar_a_job(job: str, origen: Path) -> str:
    """Copia un recurso a public/jobs/<job>/ y devuelve su ruta para staticFile."""
    job_dir = JOBS_DIR / job
    job_dir.mkdir(parents=True, exist_ok=True)
    destino = job_dir / origen.name
    if origen.resolve() != destino.resolve():
        shutil.copy2(origen, destino)
    return f"jobs/{job}/{destino.name}"


# ---------------------------------------------------------------------------
# Efectos de sonido (SFX) y musica de fondo locales
# ---------------------------------------------------------------------------
def _cargar_catalogo(ruta: Path, clave: str) -> dict[str, dict[str, Any]]:
    """Devuelve {archivo: entrada} del catalogo local; {} si no se puede leer."""
    try:
        datos = _leer_json(ruta)
    except Exception:
        return {}
    lista = datos.get(clave) if isinstance(datos, dict) else None
    if not isinstance(lista, list):
        return {}
    salida: dict[str, dict[str, Any]] = {}
    for item in lista:
        if isinstance(item, dict) and isinstance(item.get("archivo"), str):
            salida[item["archivo"]] = item
    return salida


def _resolver_recurso(
    nombre: str, base: Path, libreria: Path
) -> Path | None:
    """Busca un recurso junto al JSON, en ruta absoluta o en la biblioteca local."""
    ruta = Path(nombre).expanduser()
    if ruta.is_absolute():
        return ruta.resolve() if ruta.is_file() else None
    candidato = (base / ruta).resolve()
    if candidato.is_file():
        return candidato
    # Solo nombres simples pueden resolverse contra la biblioteca local.
    if ruta.name == nombre and "/" not in nombre and "\\" not in nombre:
        raiz = libreria.resolve()
        candidato = (raiz / ruta.name).resolve()
        try:
            candidato.relative_to(raiz)
        except ValueError:
            return None
        if candidato.is_file():
            return candidato
    return None


def _numero_no_negativo(valor: Any, etiqueta: str) -> float:
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, float))
        or not math.isfinite(float(valor))
        or float(valor) < 0
    ):
        raise ValueError(f"{etiqueta} debe ser un numero no negativo.")
    return float(valor)


def _volumen_valido(valor: Any, etiqueta: str) -> float:
    if (
        isinstance(valor, bool)
        or not isinstance(valor, (int, float))
        or not math.isfinite(float(valor))
        or not 0 <= float(valor) <= 1
    ):
        raise ValueError(f"{etiqueta} debe estar entre 0 y 1.")
    return float(valor)


def _leer_sfx(
    valor: Any,
    base: Path,
    job: str,
    fps: int,
    duracion: float,
    catalogo: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    if valor is None:
        return [], []
    if not isinstance(valor, list):
        raise ValueError("'sfx' debe ser una lista de objetos.")
    avisos: list[str] = []
    cues: list[dict[str, Any]] = []
    total_frames = max(1, math.ceil(duracion * fps))
    for index, item in enumerate(valor, start=1):
        etiqueta = f"sfx {index}"
        if not isinstance(item, dict):
            raise ValueError(f"{etiqueta}: debe ser un objeto.")
        archivo = item.get("archivo")
        if not isinstance(archivo, str) or not archivo.strip():
            raise ValueError(f"{etiqueta}: falta 'archivo' (WAV de la biblioteca local).")
        archivo = archivo.strip()
        if "frame" in item:
            frame = int(round(_numero_no_negativo(item["frame"], f"{etiqueta}: 'frame'")))
        else:
            en = _numero_no_negativo(item.get("en", 0.0), f"{etiqueta}: 'en'")
            frame = int(round(en * fps))
        origen = _resolver_recurso(archivo, base, SFX_LIBRERIA)
        if origen is None:
            avisos.append(
                f"AVISO: {etiqueta}: no existe el efecto '{archivo}' en la "
                f"biblioteca local ({SFX_LIBRERIA}) ni junto al JSON; se omite."
            )
            continue
        volumen = item.get("volumen")
        if volumen is None:
            entrada = catalogo.get(origen.name) or {}
            volumen = entrada.get("volumen_sugerido", 0.25)
        volumen = _volumen_valido(volumen, f"{etiqueta}: 'volumen'")
        if frame >= total_frames:
            avisos.append(
                f"AVISO: {etiqueta} ('{origen.name}') empieza en el fotograma "
                f"{frame}, despues del final ({total_frames}); se omite."
            )
            continue
        rel = _copiar_a_job(job, origen)
        cues.append(
            {"frame": frame, "archivo": rel, "volumen": round(volumen, 3)}
        )
    cues.sort(key=lambda cue: (cue["frame"], cue["archivo"]))
    return cues, avisos


def _leer_musica(
    valor: Any,
    base: Path,
    job: str,
    con_voz: bool,
    catalogo: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, list[str]]:
    if valor is None:
        return None, []
    if not isinstance(valor, dict):
        raise ValueError("'musica' debe ser un objeto (o null).")
    archivo = valor.get("archivo")
    if not isinstance(archivo, str) or not archivo.strip():
        situacion = valor.get("situacion")
        if isinstance(situacion, str) and situacion.strip():
            clave = situacion.strip().lower()
            elegido = next(
                (
                    entrada
                    for entrada in catalogo.values()
                    if clave
                    in [str(s).lower() for s in entrada.get("situaciones", [])]
                ),
                None,
            )
            if elegido is None:
                return None, [
                    f"AVISO: no hay musica para la situacion '{situacion}' en el "
                    "catalogo local; se omite."
                ]
            archivo = elegido["archivo"]
        else:
            raise ValueError("'musica' requiere 'archivo' o 'situacion'.")
    archivo = str(archivo).strip()
    origen = _resolver_recurso(archivo, base, MUSICA_LIBRERIA)
    if origen is None:
        return None, [
            f"AVISO: no existe la musica '{archivo}' en la biblioteca local "
            f"({MUSICA_LIBRERIA}) ni junto al JSON; se omite."
        ]
    entrada = catalogo.get(origen.name) or {}
    volumen = valor.get("volumen")
    if volumen is None:
        por_defecto = 0.12 if con_voz else 0.20
        volumen = entrada.get(
            "volumen_con_voz" if con_voz else "volumen_sin_voz", por_defecto
        )
    volumen = _volumen_valido(volumen, "musica: 'volumen'")
    entrada_s = _numero_no_negativo(
        valor.get("entrada", 0.5), "musica: 'entrada'"
    )
    salida_s = _numero_no_negativo(
        valor.get("salida", 0.75), "musica: 'salida'"
    )
    bucle = valor.get("bucle", True)
    if not isinstance(bucle, bool):
        raise ValueError("musica: 'bucle' debe ser true o false.")
    rel = _copiar_a_job(job, origen)
    return (
        {
            "archivo": rel,
            "volumen": round(volumen, 3),
            "entrada": round(entrada_s, 3),
            "salida": round(salida_s, 3),
            "bucle": bucle,
        },
        [],
    )


# ---------------------------------------------------------------------------
# historia.json
# ---------------------------------------------------------------------------
def validar_bloques(bloques: Any) -> list[dict[str, Any]]:
    if not isinstance(bloques, list) or not bloques:
        raise ValueError("'bloques' debe ser una lista no vacía.")
    errores: list[str] = []
    anterior = -1.0
    for index, bloque in enumerate(bloques, start=1):
        if not isinstance(bloque, dict):
            errores.append(f"bloque {index}: debe ser un objeto")
            continue
        tipo = bloque.get("tipo")
        if tipo not in TIPOS_BLOQUE:
            errores.append(
                f"bloque {index}: tipo desconocido '{tipo}' "
                f"(válidos: {', '.join(sorted(TIPOS_BLOQUE))})"
            )
            continue
        inicio = bloque.get("inicio")
        if not _es_numero(inicio) or float(inicio) < 0:
            errores.append(f"bloque {index}: falta 'inicio' numérico no negativo")
            continue
        if float(inicio) <= anterior:
            errores.append(
                f"bloque {index}: 'inicio' debe ser creciente "
                f"({float(inicio)} <= {anterior})"
            )
        anterior = float(inicio)

        for key in ("titulo", "texto", "cabecera", "codigo"):
            valor = bloque.get(key)
            if key in bloque and isinstance(valor, str) and not valor.strip():
                errores.append(f"bloque {index}: '{key}' no puede estar vacío")

        if tipo == "linea_tiempo":
            if not isinstance(bloque.get("hitos"), list) or not bloque["hitos"]:
                errores.append(f"bloque {index}: linea_tiempo requiere hitos no vacíos")
        elif tipo == "codigo":
            if not isinstance(bloque.get("codigo"), str) or not bloque["codigo"].strip():
                errores.append(f"bloque {index}: codigo requiere texto no vacío")
            if not isinstance(bloque.get("rangos", []), list):
                errores.append(f"bloque {index}: rangos debe ser una lista")
        elif tipo == "grafica":
            datos = bloque.get("valores") or bloque.get("datos")
            if not isinstance(datos, list) or not datos:
                errores.append(f"bloque {index}: grafica requiere valores/datos no vacíos")
            else:
                for dato_index, dato in enumerate(datos, start=1):
                    if not isinstance(dato, dict) or not _es_numero(dato.get("valor")):
                        errores.append(
                            f"bloque {index}: dato {dato_index} requiere 'valor' numérico"
                        )
        elif tipo == "diagrama":
            if not isinstance(bloque.get("nodos"), list) or not bloque["nodos"]:
                errores.append(f"bloque {index}: diagrama requiere nodos no vacíos")
            flechas = bloque.get("flechas") or bloque.get("edges")
            if flechas is not None and not isinstance(flechas, list):
                errores.append(f"bloque {index}: flechas/edges debe ser una lista")

    if errores:
        raise ValueError("historia.json inválida: " + "; ".join(errores))
    return bloques


def _cues_de(bloque: dict[str, Any]) -> list[tuple[str, float]]:
    encontrados: list[tuple[str, float]] = []

    def recorrer(obj: Any) -> None:
        if isinstance(obj, dict):
            for clave, valor in obj.items():
                if clave in ("en", "etiquetas_en", "nota_en") and _es_numero(valor):
                    encontrados.append((clave, float(valor)))
                else:
                    recorrer(valor)
        elif isinstance(obj, list):
            for item in obj:
                recorrer(item)

    recorrer(bloque)
    return encontrados


def avisos_de_cues(bloques: list[dict[str, Any]]) -> list[str]:
    avisos: list[str] = []
    for index, bloque in enumerate(bloques):
        if bloque.get("tipo") not in TIPOS_BLOQUE:
            continue
        inicio = float(bloque.get("inicio", 0))
        siguiente = (
            float(bloques[index + 1]["inicio"])
            if index + 1 < len(bloques)
            else None
        )
        for nombre, valor in _cues_de(bloque):
            if valor < inicio - 0.05:
                avisos.append(
                    f"AVISO: bloque {index + 1}: '{nombre}'={valor:.2f} es anterior "
                    f"al inicio {inicio:.2f}"
                )
            if siguiente is not None and valor > siguiente - 0.10:
                avisos.append(
                    f"AVISO: bloque {index + 1}: '{nombre}'={valor:.2f} cae en el "
                    f"siguiente bloque ({siguiente:.2f})"
                )
    return avisos


def _duracion_historia(
    historia: dict[str, Any],
    bloques: list[dict[str, Any]],
    audio: Path | None,
    duracion: float | None,
) -> tuple[float, list[str]]:
    avisos: list[str] = []
    if duracion is not None:
        if not _es_numero(duracion) or float(duracion) <= 0:
            raise ValueError("--duracion debe ser un número positivo.")
        return float(duracion), avisos
    declarada = historia.get("duracion")
    if declarada is not None:
        if not _es_numero(declarada) or float(declarada) <= 0:
            raise ValueError("'duracion' de historia.json debe ser positiva.")
        return float(declarada), avisos

    ultimo = bloques[-1]
    inicio_ultimo = float(ultimo["inicio"])
    es_cierre = ultimo.get("tipo") == "cierre"
    espera = (
        max(0.5, float(ultimo.get("espera", 2.4))) if es_cierre else 0.0
    )
    if audio is not None:
        dur_audio = duracion_wav(audio)
        if dur_audio is not None and dur_audio > 0:
            if inicio_ultimo > dur_audio + 0.5:
                avisos.append(
                    f"AVISO: el último bloque empieza en {inicio_ultimo:.2f} s "
                    f"y el audio dura {dur_audio:.2f} s"
                )
            return (
                max(dur_audio, inicio_ultimo + (espera if es_cierre else 0.3), 0.2),
                avisos,
            )
        avisos.append(
            "AVISO: no se pudo leer la duración del audio; "
            "se calcula la duración a partir de los bloques."
        )
    cola = espera if es_cierre else 4.0
    return max(0.2, inicio_ultimo + cola), avisos


def normalizar_historia(
    historia_path: str | os.PathLike[str],
    *,
    job: str | None = None,
    fps: int = FPS_BASE,
    duracion: float | None = None,
    sin_audio: bool = False,
    audio_override: str | os.PathLike[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    ruta = Path(historia_path).expanduser().resolve()
    if not ruta.is_file():
        raise ValueError(f"No existe historia.json: {ruta}")
    if not _es_numero(fps) or int(fps) <= 0:
        raise ValueError("fps debe ser un entero positivo.")
    historia = _leer_json(ruta)
    if not isinstance(historia, dict):
        raise ValueError("historia.json debe ser un objeto JSON.")

    bloques_originales = validar_bloques(historia.get("bloques"))
    bloques = copy.deepcopy(bloques_originales)
    avisos = avisos_de_cues(bloques)
    base = ruta.parent
    job_slug = slug(job or ruta.stem)

    audio: Path | None = None
    if not sin_audio:
        if audio_override is not None:
            audio = _ruta_absoluta(audio_override, base)
            if not audio.is_file():
                raise ValueError(f"No existe el audio indicado: {audio}")
        else:
            valor_audio = historia.get("audio", "audios/narracion.wav")
            if isinstance(valor_audio, str) and valor_audio.strip():
                candidato = _ruta_absoluta(valor_audio, base)
                if candidato.is_file():
                    audio = candidato
                else:
                    avisos.append(
                        f"AVISO: no existe el audio {candidato}; se generará sin audio."
                    )
            else:
                avisos.append("AVISO: historia sin audio; se generará sin audio.")

    duracion_total, avisos_duracion = _duracion_historia(
        historia, bloques, audio, duracion
    )
    avisos.extend(avisos_duracion)

    rel_audio = _copiar_a_job(job_slug, audio) if audio is not None else None
    sfx, avisos_sfx = _leer_sfx(
        historia.get("sfx"),
        base,
        job_slug,
        int(fps),
        float(duracion_total),
        _cargar_catalogo(SFX_CATALOGO, "efectos"),
    )
    musica, avisos_musica = _leer_musica(
        historia.get("musica"),
        base,
        job_slug,
        audio is not None,
        _cargar_catalogo(MUSICA_CATALOGO, "pistas"),
    )
    avisos.extend(avisos_sfx)
    avisos.extend(avisos_musica)

    for index, bloque in enumerate(bloques, start=1):
        if bloque.get("tipo") != "capas":
            continue
        foto = bloque.get("foto")
        if not foto or not isinstance(foto, str):
            bloque["foto"] = None
            continue
        origen = _ruta_absoluta(foto, base)
        if origen.is_file():
            bloque["foto"] = _copiar_a_job(job_slug, origen)
        else:
            avisos.append(
                f"AVISO: no existe la foto {origen} (bloque {index}); se omite."
            )
            bloque["foto"] = None

    props = {
        "fps": int(fps),
        "ancho": ANCHO_BASE,
        "alto": ALTO_BASE,
        "duracion": round(float(duracion_total), 3),
        "audio": rel_audio,
        "sfx": sfx,
        "musica": musica,
        "titulo": str(historia.get("titulo", "")),
        "bloques": bloques,
    }
    return props, avisos


# ---------------------------------------------------------------------------
# timeline.json
# ---------------------------------------------------------------------------
def _audio_timeline(
    timeline_path: Path,
    audio: str | os.PathLike[str] | None,
    sin_audio: bool,
) -> tuple[Path | None, list[str]]:
    if sin_audio:
        return None, []
    if audio is not None:
        ruta = _ruta_absoluta(audio, Path.cwd())
        if not ruta.is_file():
            raise ValueError(f"No existe el audio indicado: {ruta}")
        return ruta, []
    for candidato in (
        timeline_path.parent / "voice" / "narracion.wav",
        timeline_path.parent / "build" / "voice" / "narracion.wav",
    ):
        if candidato.is_file():
            return candidato.resolve(), []
    return None, [
        "AVISO: timeline sin audio (indica --audio RUTA o usa --sin-audio)."
    ]


def normalizar_timeline(
    timeline_path: str | os.PathLike[str],
    *,
    job: str | None = None,
    fps: int = FPS_BASE,
    audio: str | os.PathLike[str] | None = None,
    duracion: float | None = None,
    sin_audio: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    ruta = Path(timeline_path).expanduser().resolve()
    if not ruta.is_file():
        raise ValueError(f"No existe timeline.json: {ruta}")
    if not _es_numero(fps) or int(fps) <= 0:
        raise ValueError("fps debe ser un entero positivo.")
    timeline = _leer_json(ruta)
    errores = validate_timeline(timeline)
    if errores:
        raise ValueError("timeline inválido: " + "; ".join(errores))

    cues_origen = timeline.get("cues")
    if not isinstance(cues_origen, list):
        lineas = timeline.get("lineas") or []
        cues_origen = [
            {
                "id": linea.get("id"),
                "start": linea.get("inicio"),
                "end": linea.get("fin"),
                "text": linea.get("texto", ""),
            }
            for linea in lineas
            if isinstance(linea, dict)
        ]

    cues: list[dict[str, Any]] = []
    for cue in cues_origen:
        if not isinstance(cue, dict):
            raise ValueError("Cada cue del timeline debe ser un objeto.")
        texto = cue.get("text")
        cues.append(
            {
                "id": cue.get("id"),
                "start": float(cue["start"]),
                "end": float(cue["end"]),
                "text": "" if texto is None else str(texto),
            }
        )

    total = float(timeline["total"])
    if duracion is not None:
        if not _es_numero(duracion) or float(duracion) <= 0:
            raise ValueError("--duracion debe ser un número positivo.")
        total = float(duracion)

    audio_path, avisos = _audio_timeline(ruta, audio, sin_audio)
    job_slug = slug(job or ruta.stem)
    rel_audio = _copiar_a_job(job_slug, audio_path) if audio_path is not None else None
    sfx, avisos_sfx = _leer_sfx(
        timeline.get("sfx"),
        ruta.parent,
        job_slug,
        int(fps),
        float(total),
        _cargar_catalogo(SFX_CATALOGO, "efectos"),
    )
    musica, avisos_musica = _leer_musica(
        timeline.get("musica"),
        ruta.parent,
        job_slug,
        audio_path is not None,
        _cargar_catalogo(MUSICA_CATALOGO, "pistas"),
    )
    avisos.extend(avisos_sfx)
    avisos.extend(avisos_musica)

    props = {
        "fps": int(fps),
        "ancho": ANCHO_BASE,
        "alto": ALTO_BASE,
        "total": round(total, 3),
        "audio": rel_audio,
        "sfx": sfx,
        "musica": musica,
        "subtitulos": True,
        "cues": cues,
    }
    return props, avisos


# ---------------------------------------------------------------------------
# Render, QA y manifiesto
# ---------------------------------------------------------------------------
def construir_comando_render(
    props_path: str | os.PathLike[str],
    salida: str | os.PathLike[str],
    composicion: str,
    *,
    escala: float = 1.0,
    crf: int | None = None,
    concurrencia: int | None = None,
) -> list[str]:
    npx = "npx.cmd" if os.name == "nt" else "npx"
    encontrado = shutil.which(npx)
    if encontrado:
        npx = encontrado
    comando = [
        npx,
        "remotion",
        "render",
        composicion,
        str(salida),
        f"--props={props_path}",
    ]
    if float(escala) != 1.0:
        comando.append(f"--scale={escala}")
    if crf is not None:
        comando.append(f"--crf={int(crf)}")
    if concurrencia is not None:
        comando.append(f"--concurrency={int(concurrencia)}")
    return comando


def _ejecutar(cmd: list[str], cwd: Path) -> None:
    resultado = subprocess.run(cmd, cwd=str(cwd), shell=False, check=False)
    if resultado.returncode != 0:
        raise RuntimeError(f"Remotion terminó con código {resultado.returncode}.")


def ejecutar_qa(
    salida: Path,
    *,
    ancho: int,
    alto: int,
    fps: int,
    requiere_audio: bool,
    duracion_esperada: float | None = None,
) -> tuple[dict[str, Any], Path, dict[str, Any], list[str]]:
    metadata, findings = check_video(
        salida,
        width=ancho,
        height=alto,
        fps=fps,
        require_audio=requiere_audio,
        expected_duration=duracion_esperada,
    )
    report = make_render_report(
        str(salida),
        duration=metadata.get("duration"),
        width=metadata.get("width"),
        height=metadata.get("height"),
        fps=metadata.get("fps"),
        has_audio=metadata.get("has_audio"),
        findings=findings,
    )
    report_path = salida.with_name(salida.stem + "_render_report.json")
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return report, report_path, metadata, findings


def _resolver_manifiesto(valor: str | os.PathLike[str] | None) -> Path | None:
    if not valor:
        return None
    ruta = Path(valor).expanduser()
    if ruta.is_dir():
        ruta = ruta / MANIFEST_NAME
    ruta = ruta.resolve()
    if not ruta.is_file():
        raise ValueError(
            f"No existe el manifiesto {ruta}; créalo con estudio_local.py init."
        )
    return ruta


def _relativa(manifiesto_path: Path, ruta: Path) -> str:
    try:
        return str(Path(ruta).resolve().relative_to(manifiesto_path.parent.resolve()))
    except ValueError:
        return str(Path(ruta).resolve())


def _registrar_artefacto(
    manifiesto: dict[str, Any],
    manifiesto_path: Path,
    nombre: str,
    ruta: Path,
    kind: str,
) -> None:
    ruta_abs = Path(ruta).resolve()
    add_artifact(manifiesto, nombre, ruta_abs, kind=kind)
    manifiesto["artifacts"][nombre]["path"] = _relativa(manifiesto_path, ruta_abs)


# ---------------------------------------------------------------------------
# Comandos
# ---------------------------------------------------------------------------
def command_props(args: argparse.Namespace) -> int:
    salida = Path(args.salida).expanduser().resolve()
    job = args.job or Path(args.historia or args.timeline).stem
    if args.historia:
        props, avisos = normalizar_historia(
            args.historia,
            job=job,
            fps=args.fps,
            duracion=args.duracion,
            sin_audio=args.sin_audio,
            audio_override=args.audio,
        )
    else:
        props, avisos = normalizar_timeline(
            args.timeline,
            job=job,
            fps=args.fps,
            audio=args.audio,
            duracion=args.duracion,
            sin_audio=args.sin_audio,
        )
    for aviso in avisos:
        print(aviso)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(
        json.dumps(props, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Props: {salida}")
    return 0


def command_render(args: argparse.Namespace) -> int:
    if not (0 < float(args.escala) <= 2):
        raise ValueError("--escala debe estar entre 0 y 2 (por ejemplo 0.5 para 960x540).")
    fuente = Path(args.historia or args.timeline).expanduser().resolve()
    if not fuente.is_file():
        raise ValueError(f"No existe la entrada: {fuente}")
    salida = Path(args.salida).expanduser().resolve()
    salida.parent.mkdir(parents=True, exist_ok=True)
    job = args.job or salida.stem
    manifiesto_path = _resolver_manifiesto(args.manifiesto)
    manifiesto = load_manifest(manifiesto_path) if manifiesto_path else None

    if args.historia:
        props, avisos = normalizar_historia(
            fuente,
            job=job,
            fps=args.fps,
            duracion=args.duracion,
            sin_audio=args.sin_audio,
            audio_override=args.audio,
        )
        composicion = args.composicion or "Historia"
        duracion_total = float(props["duracion"])
    else:
        props, avisos = normalizar_timeline(
            fuente,
            job=job,
            fps=args.fps,
            audio=args.audio,
            duracion=args.duracion,
            sin_audio=args.sin_audio,
        )
        composicion = args.composicion or "Timeline"
        duracion_total = float(props["total"])

    for aviso in avisos:
        print(aviso)

    props_path = (
        Path(args.props).expanduser().resolve()
        if args.props
        else salida.with_suffix(".props.json")
    )
    props_path.parent.mkdir(parents=True, exist_ok=True)
    props_path.write_text(
        json.dumps(props, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Props: {props_path}")

    if args.solo_props:
        return 0

    cmd = construir_comando_render(
        props_path,
        salida,
        composicion,
        escala=args.escala,
        crf=args.crf,
        concurrencia=args.concurrencia,
    )
    print("Comando:", subprocess.list2cmdline(cmd))
    if manifiesto is not None:
        update_stage(
            manifiesto,
            "render",
            "running",
            details={"motor": "remotion", "composicion": composicion, "escala": args.escala},
        )
        save_manifest(manifiesto_path, manifiesto)

    try:
        _ejecutar(cmd, ROOT)
        if not salida.is_file() or salida.stat().st_size <= 0:
            raise RuntimeError(f"Remotion no generó el vídeo esperado: {salida}")
    except Exception as exc:
        if manifiesto is not None:
            update_stage(
                manifiesto, "render", "failed", details={"error": str(exc)[:500]}
            )
            save_manifest(manifiesto_path, manifiesto)
        raise

    print(f"Vídeo: {salida}")
    if manifiesto is not None:
        update_stage(
            manifiesto,
            "render",
            "done",
            details={
                "composicion": composicion,
                "escala": args.escala,
                "props": _relativa(manifiesto_path, props_path),
                "video": _relativa(manifiesto_path, salida),
                "duracion": round(duracion_total, 3),
            },
        )
        _registrar_artefacto(manifiesto, manifiesto_path, "props", props_path, "file")
        _registrar_artefacto(manifiesto, manifiesto_path, "video", salida, "video")
        save_manifest(manifiesto_path, manifiesto)

    codigo = 0
    if not args.sin_qa:
        ancho = max(1, int(round(ANCHO_BASE * args.escala)))
        alto = max(1, int(round(ALTO_BASE * args.escala)))
        report, report_path, metadata, findings = ejecutar_qa(
            salida,
            ancho=ancho,
            alto=alto,
            fps=args.fps,
            requiere_audio=bool(
                props["audio"] or props.get("musica") or props.get("sfx")
            ),
            duracion_esperada=duracion_total,
        )
        print(json.dumps(metadata, ensure_ascii=False, indent=2))
        print(f"QA: {report_path}")
        if findings:
            print("FALLOS:")
            for finding in findings:
                print(f"  - {finding}")
            print("RESULTADO: rechazado")
            codigo = 1
        else:
            print("RESULTADO: aprobado")
        if manifiesto is not None:
            update_stage(
                manifiesto,
                "qa",
                "done" if not findings else "failed",
                details={
                    "report": _relativa(manifiesto_path, report_path),
                    "findings": findings,
                },
            )
            _registrar_artefacto(
                manifiesto, manifiesto_path, "render_report", report_path, "file"
            )
            save_manifest(manifiesto_path, manifiesto)

    print(
        json.dumps(
            {
                "video": str(salida),
                "props": str(props_path),
                "composicion": composicion,
                "duracion": round(duracion_total, 3),
                "escala": args.escala,
                "audio": bool(props["audio"]),
                "sfx": len(props.get("sfx", [])),
                "musica": bool(props.get("musica")),
            },
            ensure_ascii=False,
        )
    )
    return codigo


def _agregar_fuente(parser: argparse.ArgumentParser) -> None:
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--historia", help="historia.json de estudio-video")
    grupo.add_argument(
        "--timeline", help="timeline.json (local-timeline/v1) de estudio-manga"
    )
    parser.add_argument(
        "--audio",
        default=None,
        help="Audio a usar (por defecto el de historia.json o build/voice/narracion.wav)",
    )
    parser.add_argument("--job", default=None, help="Nombre de public/jobs/<job>/")
    parser.add_argument("--fps", type=int, default=FPS_BASE)
    parser.add_argument(
        "--duracion",
        type=float,
        default=None,
        help="Duración total en segundos (anula la calculada)",
    )
    parser.add_argument("--sin-audio", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Puente entre historia.json / timeline.json y Remotion"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_props = sub.add_parser(
        "props",
        help="Normaliza la entrada y escribe props.json (y copia recursos a public/jobs/)",
    )
    _agregar_fuente(p_props)
    p_props.add_argument("--salida", required=True, help="Ruta del props.json")
    p_props.set_defaults(func=command_props)

    p_render = sub.add_parser(
        "render",
        help="Genera props, renderiza con Remotion, valida con QA y registra en el manifiesto",
    )
    _agregar_fuente(p_render)
    p_render.add_argument("--salida", required=True, help="MP4 de salida")
    p_render.add_argument(
        "--composicion",
        default=None,
        help="Id de composición (por defecto Historia o Timeline)",
    )
    p_render.add_argument(
        "--escala",
        type=float,
        default=1.0,
        help="Escala del render (0.5 = 960x540, 0.25 = 480x270)",
    )
    p_render.add_argument("--crf", type=int, default=None)
    p_render.add_argument("--concurrencia", type=int, default=None)
    p_render.add_argument(
        "--props",
        default=None,
        help="Ruta de props.json (por defecto <salida>.props.json)",
    )
    p_render.add_argument(
        "--manifiesto",
        default=None,
        help="proyecto.local.json o carpeta que lo contiene",
    )
    p_render.add_argument("--sin-qa", action="store_true")
    p_render.add_argument(
        "--solo-props",
        action="store_true",
        help="Escribe props.json sin renderizar",
    )
    p_render.set_defaults(func=command_render)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (
        OSError,
        ValueError,
        RuntimeError,
        json.JSONDecodeError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"FALLO: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
