# -*- coding: utf-8 -*-
"""Construye build/timeline.json y build/voice/narracion.wav.

Modos:
  lineas     Usa voz/L01.wav, L02.wav... (o .mp3/.m4a/.flac). Recomendado
             cuando tu generador de voz produce un archivo por frase.
  narracion  Usa voz/narracion.wav con toda la narración y alinea el texto del
             guion con faster-whisper. El audio debe contener SOLO las frases
             (el título y el cierre se añaden como silencio).
  edge       Sintetiza con Edge TTS las líneas que falten (online, solo
             previsualización) y luego actúa como "lineas".
  chatterbox Sintetiza todas las líneas con voz-tts local y luego actúa como
             "lineas"; no usa internet.

Uso:
    python audio.py --proyecto "D:\\videos\\Player 12"
    python audio.py --proyecto ... --modo narracion
    python audio.py --proyecto ... --modo edge
"""
import argparse
import asyncio
import difflib
import os
import shutil
import subprocess
import tempfile
import wave

from comun import (cargar_json, cargar_proyecto, dirs, guardar_json,
                   normalizar, correr_ffmpeg, ffmpeg)

SR = 48000


def convertir_wav(origen, destino):
    """Convierte cualquier audio a WAV 48 kHz mono s16."""
    subprocess.run([ffmpeg(), "-y", "-v", "error", "-i", origen,
                    "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", destino],
                   check=True)


def leer_frames(ruta):
    with wave.open(ruta, "rb") as w:
        return w.readframes(w.getnframes()), w.getnframes()


def silencio(seg):
    return b"\x00\x00" * int(round(seg * SR))


def buscar_audio(d, lid):
    for carpeta in (d["voz"], d["voice"]):
        for ext in (".wav", ".mp3", ".m4a", ".flac", ".ogg"):
            for nombre in (lid, lid.lower(), lid.upper()):
                p = os.path.join(carpeta, nombre + ext)
                if os.path.exists(p) and os.path.getsize(p) > 500:
                    return p
    return None


async def sintetizar_edge(texto, voz, rate, destino_mp3):
    import edge_tts
    for intento in range(4):
        try:
            c = edge_tts.Communicate(texto, voz, rate=rate)
            await c.save(destino_mp3)
            if os.path.getsize(destino_mp3) > 2000:
                return True
        except Exception as e:
            print("  reintento", intento + 1, e)
            await asyncio.sleep(1.5 * (intento + 1))
    return False


def modo_chatterbox(cfg, d, guion, guion_archivo="guion.json"):
    python_exe = r"C:\llm\envs\voz-tts\Scripts\python.exe"
    batch_script = r"F:\IA en local\voz-tts\batch_tts.py"
    guion_path = os.path.join(d["raiz"], guion_archivo)
    if not os.path.exists(python_exe):
        raise SystemExit(f"No existe el entorno local de voz: {python_exe}")
    if not os.path.exists(batch_script):
        raise SystemExit(f"No existe el runner batch: {batch_script}")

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

    subprocess.run(args, check=True, shell=False)
    return modo_lineas(cfg, d, guion, usar_edge=False, forzar_reconvertir=True)


def modo_lineas(cfg, d, guion, usar_edge=False, forzar_reconvertir=False):
    lineas = guion["lineas"]
    titulo, cierre = float(cfg["titulo_dur"]), float(cfg["cierre_dur"])

    if usar_edge:
        faltan = [ln for ln in lineas if not buscar_audio(d, ln["id"])]
        if faltan:
            print(f"Sintetizando {len(faltan)} líneas con Edge TTS ({cfg['voz']})...")

            async def tarea():
                for ln in faltan:
                    mp3 = os.path.join(d["voice"], ln["id"] + ".mp3")
                    if os.path.exists(mp3) and os.path.getsize(mp3) > 2000:
                        continue
                    ok = await sintetizar_edge(ln["texto"], cfg["voz"], cfg["rate"], mp3)
                    print(("  ok " if ok else "  FALLO ") + ln["id"])
            asyncio.run(tarea())

    chunks, cursor, tl = [], titulo, []
    for ln in lineas:
        origen = buscar_audio(d, ln["id"])
        if not origen:
            raise SystemExit(
                f"Falta el audio de {ln['id']}. Copia voz/{ln['id']}.wav o usa --modo edge.")
        wav = os.path.join(d["voice"], ln["id"] + ".wav")
        necesita_convertir = (
            forzar_reconvertir
            or not (os.path.exists(wav) and os.path.getsize(wav) > 500)
            or (
                os.path.abspath(origen) != os.path.abspath(wav)
                and os.path.getmtime(origen) > os.path.getmtime(wav)
            )
        )
        if necesita_convertir:
            convertir_wav(origen, wav)
        frames, n = leer_frames(wav)
        dur = n / SR
        inicio = cursor
        fin = inicio + dur
        chunks.append(frames)
        cursor = fin + ln["pausa"]
        chunks.append(silencio(ln["pausa"]))
        tl.append({"id": ln["id"], "texto": ln["texto"], "paneles": ln["paneles"],
                   "inicio": round(inicio, 3), "fin": round(fin, 3),
                   "dur": round(dur, 3)})

    total = cursor + cierre
    wav_out = os.path.join(d["voice"], "narracion.wav")
    with wave.open(wav_out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(silencio(titulo))
        for c in chunks:
            w.writeframes(c)
        w.writeframes(silencio(cierre))

    timeline = {"titulo": titulo, "cierre": cierre, "total": round(total, 3),
                "sample_rate": SR, "modo": "lineas", "lineas": tl}
    guardar_json(os.path.join(d["build"], "timeline.json"), timeline)
    print(f"Narración: {total:.1f} s  ({len(tl)} líneas) -> {wav_out}")
    return timeline


def modo_narracion(cfg, d, guion):
    origen = os.path.join(d["voz"], "narracion.wav")
    if not os.path.exists(origen):
        raise SystemExit(f"No existe {origen}. Copia ahí la narración completa.")
    titulo, cierre = float(cfg["titulo_dur"]), float(cfg["cierre_dur"])

    tmp = tempfile.mkdtemp(prefix="manga_audio_")
    wav = os.path.join(tmp, "narracion48.wav")
    convertir_wav(origen, wav)
    frames, n = leer_frames(wav)
    dur_audio = n / SR

    from faster_whisper import WhisperModel
    print("Alineando texto con faster-whisper (small, CPU/int8)...")
    modelo = WhisperModel("small", device="cpu", compute_type="int8")
    segmentos, _ = modelo.transcribe(wav, language="es", word_timestamps=True,
                                     vad_filter=False)
    hyp = []
    for seg in segmentos:
        for w in (seg.words or []):
            tok = normalizar(w.word)
            if tok:
                hyp.append((tok, float(w.start), float(w.end)))
    # aplanar tokens reconocidos
    hyp_tokens = [t for t, _, _ in hyp]

    ref_tokens, bordes = [], []
    for ln in guion["lineas"]:
        toks = normalizar(ln["texto"])
        bordes.append((len(ref_tokens), len(ref_tokens) + len(toks)))
        ref_tokens.extend(toks)

    mapa = {}
    sm = difflib.SequenceMatcher(None, ref_tokens, hyp_tokens, autojunk=False)
    for a, b, size in sm.get_matching_blocks():
        for k in range(size):
            mapa[a + k] = b + k

    def tiempo(i):
        if i in mapa:
            return hyp[mapa[i]][1], hyp[mapa[i]][2]
        return None

    tl = []
    cursor_prev = 0.0
    for ln, (a, b) in zip(guion["lineas"], bordes):
        inicio = fin = None
        for i in range(a, b):
            t = tiempo(i)
            if t:
                inicio = t[0] if inicio is None else inicio
                fin = t[1]
        if inicio is None or fin is None or fin <= inicio:
            # proporcional entre el final anterior y el siguiente ancla
            proporcion = max(1, b - a)
            inicio = cursor_prev
            fin = min(dur_audio, cursor_prev + proporcion * 0.35)
        cursor_prev = fin
        tl.append({"id": ln["id"], "texto": ln["texto"], "paneles": ln["paneles"],
                   "inicio": round(titulo + inicio, 3),
                   "fin": round(titulo + fin, 3),
                   "dur": round(fin - inicio, 3)})

    total = titulo + dur_audio + cierre
    wav_out = os.path.join(d["voice"], "narracion.wav")
    with wave.open(wav_out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(silencio(titulo))
        w.writeframes(frames)
        w.writeframes(silencio(cierre))

    timeline = {"titulo": titulo, "cierre": cierre, "total": round(total, 3),
                "sample_rate": SR, "modo": "narracion", "lineas": tl}
    guardar_json(os.path.join(d["build"], "timeline.json"), timeline)
    print(f"Narración alineada: {total:.1f} s  ({len(tl)} líneas)")
    shutil.rmtree(tmp, ignore_errors=True)
    return timeline


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--modo", choices=["auto", "lineas", "narracion", "edge", "chatterbox"],
                    default="auto")
    ap.add_argument("--guion", default="guion.json")
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    guion = cargar_json(os.path.join(d["raiz"], args.guion))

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
        modo_lineas(cfg, d, guion, usar_edge=(modo == "edge"))


if __name__ == "__main__":
    main()
