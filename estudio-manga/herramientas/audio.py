# -*- coding: utf-8 -*-
"""Construye build/timeline.json y build/voice/narracion.wav.

Modos:
  lineas     Usa voz/L01.wav, L02.wav... (o .mp3/.m4a/.flac). Recomendado
             cuando tu generador de voz produce un archivo por frase.
  narracion  Usa voz/narracion.wav con toda la narración y alinea el texto del
             guion con faster-whisper. El audio debe contener SOLO las frases
             (el título y el cierre se añaden como silencio).
  chatterbox Sintetiza todas las líneas con voz-tts local y luego actúa como
             "lineas"; no usa internet.
  edge       Retirado: el proyecto es local y no usa Edge TTS ni servicios
             online. Se mantiene en --modo solo para dar un error explícito.

Uso:
    python audio.py --proyecto "D:\\videos\\Player 12"
    python audio.py --proyecto ... --modo narracion
    python audio.py --proyecto ... --modo chatterbox
"""
import argparse
import array
import copy
import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from comun import cargar_glosario_serie, cargar_json, cargar_proyecto, correr_ffmpeg, dirs, guardar_json, normalizar
from guion import verificar_aprobacion

from compartido.alineacion import alinear_texto
from compartido.workflow import validate_timeline

SR = 48000
MIN_DURACION_LINEA_S = 1.5
FILTRO_VOZ_DEFECTO = "deesser=i=0.55:m=0.5:f=0.5"


def filtro_voz(cfg):
    """Filtro FFmpeg para suavizar sibilancias/picos agudos de la voz local."""
    if not cfg.get("limpiar_voz", True):
        return ""
    personalizado = cfg.get("filtro_voz")
    if isinstance(personalizado, str) and personalizado.strip():
        return personalizado.strip()
    return FILTRO_VOZ_DEFECTO


def timeline_version(titulo, cierre, total, modo, lineas, sample_rate):
    timeline = {
        "schema": "local-timeline/v1",
        "titulo": titulo,
        "cierre": cierre,
        "total": round(total, 3),
        "sample_rate": sample_rate,
        "modo": modo,
        "lineas": lineas,
        "cues": [
            {
                "id": ln["id"],
                "start": ln["inicio"],
                "end": ln["fin"],
                "text": ln["texto"],
                "panels": ln["paneles"],
            }
            for ln in lineas
        ],
    }
    errors = validate_timeline(timeline)
    if errors:
        raise ValueError("Timeline generada inválida: " + "; ".join(errors))
    return timeline


def convertir_wav(origen, destino, filtro=None):
    """Convierte cualquier audio a WAV 48 kHz mono s16, con limpieza opcional."""
    args = ["-i", origen]
    if filtro:
        args += ["-af", filtro]
    args += ["-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", destino]
    correr_ffmpeg(args, "convertir audio")


def leer_frames(ruta):
    try:
        with wave.open(ruta, "rb") as w:
            return w.readframes(w.getnframes()), w.getnframes()
    except (EOFError, OSError, wave.Error) as exc:
        raise SystemExit(f"Audio WAV inválido en {ruta}: {exc}") from exc


def validar_duracion_linea(identificador, duracion):
    if not math.isfinite(duracion) or duracion < MIN_DURACION_LINEA_S:
        raise SystemExit(
            f"El audio de {identificador} dura {duracion:.2f}s; "
            f"debe durar al menos {MIN_DURACION_LINEA_S:.1f}s."
        )


def silencio(seg):
    return b"\x00\x00" * int(round(seg * SR))


def recortar_silencio(frames, sr=SR, umbral=300, margen=0.06, ventana=0.02):
    """Recorta el silencio inicial y final de un WAV mono s16 (en memoria)."""
    if not frames or len(frames) < 4:
        return frames
    muestras = array.array("h")
    muestras.frombytes(frames[:len(frames) - len(frames) % 2])
    paso = max(1, int(sr * ventana))
    activos = [
        i for i in range(0, len(muestras), paso)
        if max((abs(v) for v in muestras[i:i + paso]), default=0) > umbral
    ]
    if not activos:
        return frames
    pad = int(margen * sr)
    inicio = max(0, activos[0] - pad)
    fin = min(len(muestras), activos[-1] + paso + pad)
    if fin - inicio < len(muestras) * 0.05:
        return frames
    return muestras[inicio:fin].tobytes()


def buscar_audio(d, lid):
    for carpeta in (d["voz"], d["voice"]):
        for ext in (".wav", ".mp3", ".m4a", ".flac", ".ogg"):
            for nombre in (lid, lid.lower(), lid.upper()):
                p = os.path.join(carpeta, nombre + ext)
                if os.path.exists(p) and os.path.getsize(p) > 500:
                    return p
    return None


def _mapa_pronunciacion(cfg):
    glosario = cargar_glosario_serie(cfg["_raiz"])
    mapa = {}
    for fuente in (glosario.get("pronunciacion"), cfg.get("pronunciacion")):
        if isinstance(fuente, dict):
            for k, v in fuente.items():
                if isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip():
                    mapa[k.strip()] = v.strip()
    return mapa


def _mapa_canonicos(cfg):
    glosario = cargar_glosario_serie(cfg["_raiz"])
    mapa = {}
    canonicos = glosario.get("canonicos")
    if isinstance(canonicos, dict):
        mapa.update({
            str(alias).strip(): str(canonico).strip()
            for alias, canonico in canonicos.items()
            if str(alias).strip() and str(canonico).strip()
        })
    aliases = glosario.get("aliases")
    if isinstance(aliases, dict):
        for canonico, lista in aliases.items():
            nombre = str(canonico).strip()
            if not nombre or not isinstance(lista, list):
                continue
            mapa[nombre] = nombre
            for alias in lista:
                if isinstance(alias, str) and alias.strip():
                    mapa[alias.strip()] = nombre
    proyecto = cfg.get("canonicos")
    if isinstance(proyecto, dict):
        mapa.update({
            str(alias).strip(): str(canonico).strip()
            for alias, canonico in proyecto.items()
            if str(alias).strip() and str(canonico).strip()
        })
    return mapa


def aplicar_pronunciacion(texto, mapa):
    """Reemplaza nombres por su grafía fonética para TTS sin tocar guion.json."""
    if not mapa or not texto:
        return texto
    salida = texto
    for origen in sorted(mapa, key=len, reverse=True):
        salida = re.sub(re.escape(origen), mapa[origen], salida)
    return salida


def aplicar_canonicos(texto, mapa):
    """Unifica nombres visibles y de TTS usando el glosario de la serie."""
    if not mapa or not texto:
        return texto
    salida = texto
    for origen in sorted(mapa, key=len, reverse=True):
        salida = re.sub(re.escape(origen), mapa[origen], salida)
    return salida


def modo_chatterbox(cfg, d, guion, guion_archivo="guion.json"):
    repo_root = Path(__file__).resolve().parents[2]
    python_exe = str(cfg.get("chatterbox_python") or os.environ.get("CHATTERBOX_PYTHON") or sys.executable)
    batch_script = str(cfg.get("chatterbox_batch_script") or repo_root / "voz-tts" / "batch_tts.py")
    guion_path = os.path.join(d["raiz"], guion_archivo)
    if not os.path.exists(python_exe):
        raise SystemExit(f"No existe el entorno local de voz: {python_exe}")
    if not os.path.exists(batch_script):
        raise SystemExit(f"No existe el runner batch: {batch_script}")

    mapa_canonicos = _mapa_canonicos(cfg)
    mapa_pron = _mapa_pronunciacion(cfg)
    if mapa_canonicos or mapa_pron:
        guion_canonico = copy.deepcopy(guion)
        guion_tts = copy.deepcopy(guion)
        for ln in guion_canonico.get("lineas") or []:
            if isinstance(ln, dict) and isinstance(ln.get("texto"), str):
                ln["texto"] = aplicar_canonicos(ln["texto"], mapa_canonicos)
        for ln in guion_tts.get("lineas") or []:
            if isinstance(ln, dict) and isinstance(ln.get("texto"), str):
                ln["texto"] = aplicar_canonicos(ln["texto"], mapa_canonicos)
                ln["texto"] = aplicar_pronunciacion(ln["texto"], mapa_pron)
        guion_path = os.path.join(d["voice"], "guion_tts_pronunciacion.json")
        guardar_json(guion_path, guion_tts)
        guion = guion_canonico

    args = [
        python_exe,
        "-B",
        batch_script,
        "--guion",
        guion_path,
        "--salida-dir",
        d["voz"],
        "--voz",
        str(cfg.get("voz_chatterbox") or cfg.get("voz") or "Voz integrada"),
        "--perfil",
        str(cfg.get("perfil_voz") or "Neutral"),
    ]
    if bool(cfg.get("usar_director", False)):
        args.append("--director")

    subprocess.run(args, check=True, shell=False, timeout=3600)
    return modo_lineas(cfg, d, guion, forzar_reconvertir=True)


def modo_lineas(cfg, d, guion, forzar_reconvertir=False):
    lineas = guion["lineas"]
    titulo, cierre = float(cfg["titulo_dur"]), float(cfg["cierre_dur"])
    if not math.isfinite(titulo) or not math.isfinite(cierre) or titulo < 0 or cierre < 0:
        raise SystemExit("titulo_dur y cierre_dur deben ser duraciones finitas no negativas.")

    chunks, cursor, tl = [], titulo, []
    filtro = filtro_voz(cfg)
    marca = os.path.join(d["voice"], ".filtro_voz")
    try:
        with open(marca, encoding="utf-8") as handle:
            filtro_previo = handle.read().strip()
    except OSError:
        filtro_previo = None
    filtro_cambio = filtro_previo != filtro
    for ln in lineas:
        try:
            pausa = float(ln.get("pausa", cfg["pausa_defecto"]))
        except (TypeError, ValueError):
            raise SystemExit(f"Pausa inválida en {ln.get('id', 'línea sin ID')}.")
        if not math.isfinite(pausa) or not 0.2 <= pausa <= 0.5:
            raise SystemExit(f"La pausa de {ln.get('id', 'línea sin ID')} debe estar entre 0.2 y 0.5.")
        origen = buscar_audio(d, ln["id"])
        if not origen:
            raise SystemExit(
                f"Falta el audio de {ln['id']}. Copia voz/{ln['id']}.wav "
                "o sintetízalo en local con --modo chatterbox.")
        wav = os.path.join(d["voice"], ln["id"] + ".wav")
        necesita_convertir = (
            forzar_reconvertir
            or filtro_cambio
            or not (os.path.exists(wav) and os.path.getsize(wav) > 500)
            or (
                os.path.abspath(origen) != os.path.abspath(wav)
                and os.path.getmtime(origen) > os.path.getmtime(wav)
            )
        )
        if necesita_convertir:
            if os.path.abspath(origen) == os.path.abspath(wav) and filtro:
                temporal = wav + ".limpieza.wav"
                convertir_wav(origen, temporal, filtro)
                os.replace(temporal, wav)
            else:
                convertir_wav(origen, wav, filtro)
        frames, n = leer_frames(wav)
        if cfg.get("recortar_silencios", True):
            recortado = recortar_silencio(frames)
            if len(recortado) != len(frames):
                print(f"  {ln['id']}: silencio recortado {n / SR:.2f}s -> {len(recortado) / (2 * SR):.2f}s")
                frames = recortado
                n = len(frames) // 2
        dur = n / SR
        validar_duracion_linea(ln["id"], dur)
        inicio = cursor
        fin = inicio + dur
        chunks.append(frames)
        cursor = fin + pausa
        chunks.append(silencio(pausa))
        item = {"id": ln["id"], "texto": ln["texto"], "paneles": ln["paneles"],
                "inicio": round(inicio, 3), "fin": round(fin, 3),
                "dur": round(dur, 3)}
        if ln.get("rotulo"):
            item["rotulo"] = ln["rotulo"]
        tl.append(item)

    with open(marca, "w", encoding="utf-8") as handle:
        handle.write(filtro)

    total = cursor + cierre
    wav_out = os.path.join(d["voice"], "narracion.wav")
    with wave.open(wav_out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(silencio(titulo))
        for c in chunks:
            w.writeframes(c)
        w.writeframes(silencio(cierre))

    timeline = timeline_version(titulo, cierre, total, "lineas", tl, SR)
    guardar_json(os.path.join(d["build"], "timeline.json"), timeline)
    print(f"Narración: {total:.1f} s  ({len(tl)} líneas) -> {wav_out}")
    return timeline


def modo_narracion(cfg, d, guion):
    origen = os.path.join(d["voz"], "narracion.wav")
    if not os.path.exists(origen):
        raise SystemExit(f"No existe {origen}. Copia ahí la narración completa.")
    model_value = str(cfg.get("whisper_model_path") or "").strip()
    model_path = Path(model_value).expanduser().resolve() if model_value else None
    if model_path is None or not model_path.is_dir():
        raise SystemExit(
            "modo narracion requiere un modelo faster-whisper local. "
            "Configura whisper_model_path en proyecto.json; no se descargan modelos."
        )
    from faster_whisper import WhisperModel
    device = str(cfg.get("whisper_device", "cpu")).lower()
    compute_type = str(cfg.get("whisper_compute_type", "int8"))
    cpu_threads = int(cfg.get("whisper_cpu_threads", 4))
    if device not in {"cpu", "cuda"} or not 1 <= cpu_threads <= 32:
        raise SystemExit("whisper_device debe ser cpu/cuda y whisper_cpu_threads debe estar entre 1 y 32.")

    with tempfile.TemporaryDirectory(prefix="manga_audio_") as tmp:
        wav = os.path.join(tmp, "narracion48.wav")
        convertir_wav(origen, wav, filtro_voz(cfg))
        frames, n = leer_frames(wav)
        dur_audio = n / SR
        titulo, cierre = float(cfg["titulo_dur"]), float(cfg["cierre_dur"])

        print(f"Alineando texto con faster-whisper local ({model_path.name}, {device}/{compute_type})...")
        modelo = WhisperModel(
            str(model_path), device=device, compute_type=compute_type,
            cpu_threads=cpu_threads, local_files_only=True,
        )
        segmentos, _ = modelo.transcribe(
            wav, language="es", word_timestamps=True, vad_filter=False,
        )
        hyp = []
        for seg in segmentos:
            for word in (seg.words or []):
                for token in normalizar(word.word):
                    hyp.append((token, float(word.start), float(word.end)))
        del segmentos
        del modelo

        ref_tokens, borders = [], []
        for line in guion["lineas"]:
            tokens = normalizar(line["texto"])
            borders.append((len(ref_tokens), len(ref_tokens) + len(tokens)))
            ref_tokens.extend(tokens)
        alignment = alinear_texto(ref_tokens, [token for token, _, _ in hyp])

        bounds = [None] * len(guion["lineas"])
        for line_index, (start_token, end_token) in enumerate(borders):
            matched = [hyp[alignment[index]] for index in range(start_token, end_token)
                       if index in alignment]
            if matched:
                bounds[line_index] = (matched[0][1], matched[-1][2])

        cursor = 0
        while cursor < len(bounds):
            if bounds[cursor] is not None:
                cursor += 1
                continue
            group_start = cursor
            while cursor < len(bounds) and bounds[cursor] is None:
                cursor += 1
            group_end = cursor
            left = bounds[group_start - 1][1] if group_start else 0.0
            right = bounds[group_end][0] if group_end < len(bounds) else dur_audio
            if right <= left:
                raise SystemExit(
                    "No hay espacio temporal para alinear algunas líneas sin palabras reconocidas. "
                    "Revisa el guion/audio o usa un WAV por línea."
                )
            weights = [max(1, borders[index][1] - borders[index][0])
                       for index in range(group_start, group_end)]
            total_weight = sum(weights)
            elapsed = 0
            for offset, weight in enumerate(weights):
                index = group_start + offset
                start = left + (right - left) * elapsed / total_weight
                elapsed += weight
                end = left + (right - left) * elapsed / total_weight
                bounds[index] = (start, end)

        lines = []
        previous_end = 0.0
        for line, times in zip(guion["lineas"], bounds):
            start, end = times
            start = max(previous_end, min(dur_audio, start))
            end = min(dur_audio, max(start, end))
            if end <= start:
                raise SystemExit(
                    f"No se pudo asignar duración positiva a {line['id']}; "
                    "revisa la transcripción o usa WAVs individuales."
                )
            validar_duracion_linea(line["id"], end - start)
            previous_end = end
            item = {
                "id": line["id"], "texto": line["texto"], "paneles": line["paneles"],
                "inicio": round(titulo + start, 3),
                "fin": round(titulo + end, 3),
                "dur": round(end - start, 3),
            }
            if line.get("rotulo"):
                item["rotulo"] = line["rotulo"]
            lines.append(item)

        total = titulo + dur_audio + cierre
        wav_out = os.path.join(d["voice"], "narracion.wav")
        with wave.open(wav_out, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(SR)
            output.writeframes(silencio(titulo))
            output.writeframes(frames)
            output.writeframes(silencio(cierre))

        timeline = timeline_version(titulo, cierre, total, "narracion", lines, SR)
        guardar_json(os.path.join(d["build"], "timeline.json"), timeline)
        print(f"Narración alineada: {total:.1f} s  ({len(lines)} líneas)")
        return timeline


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--modo", choices=["auto", "lineas", "narracion", "edge", "chatterbox"],
                    default="auto")
    ap.add_argument("--guion", default="guion.json")
    args = ap.parse_args()

    if args.modo == "edge":
        raise SystemExit(
            "El modo 'edge' (Edge TTS online) está retirado: este proyecto solo "
            "admite audio local. Usa --modo lineas, chatterbox o narracion."
        )

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    guion = cargar_json(os.path.join(d["raiz"], args.guion))
    aprobado, motivo_aprobacion = verificar_aprobacion(d["raiz"], guion)
    if not aprobado:
        raise SystemExit(motivo_aprobacion)

    modo = args.modo
    if modo == "auto":
        tiene_lineas = any(buscar_audio(d, ln["id"]) for ln in guion["lineas"])
        tiene_full = os.path.exists(os.path.join(d["voz"], "narracion.wav"))
        modo = "lineas" if tiene_lineas else ("narracion" if tiene_full else "lineas")

    print(f"Modo: {modo}")
    if modo == "chatterbox":
        modo_chatterbox(cfg, d, guion, guion_archivo=args.guion)
    elif modo == "narracion":
        modo_narracion(cfg, d, guion)
    else:
        mapa_canonicos = _mapa_canonicos(cfg)
        guion_visible = copy.deepcopy(guion)
        for ln in guion_visible.get("lineas") or []:
            if isinstance(ln, dict) and isinstance(ln.get("texto"), str):
                ln["texto"] = aplicar_canonicos(ln["texto"], mapa_canonicos)
        modo_lineas(cfg, d, guion_visible)


if __name__ == "__main__":
    main()
