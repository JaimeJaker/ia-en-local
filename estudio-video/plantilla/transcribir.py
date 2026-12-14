# -*- coding: utf-8 -*-
"""
Recorta el silencio inicial de una narración y la transcribe con faster-whisper
para obtener los tiempos exactos de cada frase.

Uso:
    python transcribir.py
    python transcribir.py --origen guion.wav --destino audios/narracion.wav \
        --recorte 1.6 --cola 0.6 --modelo small --idioma es

Salidas:
    audios/narracion.wav    audio recortado que usa la escena
    audios/alineacion.json  segmentos y palabras con tiempos del wav recortado
"""
import argparse
import json
import os
import sys
import wave

import numpy as np
from faster_whisper import WhisperModel

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def recortar(origen, destino, recorte, cola):
    with wave.open(origen, "rb") as w:
        params = w.getparams()
        canales = params.nchannels
        ancho = params.sampwidth
        datos = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)

    # Trabaja por frames para no romper audio estéreo intercalado.
    if canales > 1:
        datos = datos.reshape(-1, canales)
        datos = datos[int(recorte * params.framerate):]
        relleno = np.zeros((int(cola * params.framerate), canales), dtype=np.int16)
        datos = np.concatenate([datos, relleno])
    else:
        datos = datos[int(recorte * params.framerate):]
        relleno = np.zeros(int(cola * params.framerate), dtype=np.int16)
        datos = np.concatenate([datos, relleno])

    with wave.open(destino, "wb") as w:
        w.setparams(params)
        w.writeframes(datos.tobytes())

    return len(datos) / params.framerate


def leer_audio_16k(ruta):
    """Devuelve el WAV como float32 mono a 16 kHz (sin depender de PyAV)."""
    with wave.open(ruta, "rb") as w:
        sr = w.getframerate()
        canales = w.getnchannels()
        ancho = w.getsampwidth()
        datos = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    if canales > 1:
        datos = datos.reshape(-1, canales).mean(axis=1).astype(np.int16)
    if ancho != 2:
        raise ValueError("Se esperaba audio PCM de 16 bits.")
    audio = datos.astype(np.float32) / 32768.0
    if sr != 16000:
        n = int(round(len(audio) * 16000 / sr))
        audio = np.interp(
            np.linspace(0, len(audio) - 1, n, dtype=np.float64),
            np.arange(len(audio)),
            audio,
        ).astype(np.float32)
    return audio


def transcribir(ruta_audio, ruta_json, modelo_nombre, idioma):
    modelo = WhisperModel(modelo_nombre, device="cpu", compute_type="int8")
    segmentos, info = modelo.transcribe(
        leer_audio_16k(ruta_audio),
        language=idioma,
        beam_size=5,
        vad_filter=False,
        word_timestamps=True,
    )

    salida = []
    for seg in segmentos:
        palabras = [
            {"inicio": round(p.start, 3), "fin": round(p.end, 3), "texto": p.word}
            for p in (seg.words or [])
        ]
        salida.append(
            {
                "inicio": round(seg.start, 3),
                "fin": round(seg.end, 3),
                "texto": seg.text.strip(),
                "palabras": palabras,
            }
        )
        print(f"[{seg.start:7.2f} - {seg.end:7.2f}] {seg.text.strip()}")

    with open(ruta_json, "w", encoding="utf-8") as f:
        json.dump(
            {
                "audio": os.path.basename(ruta_audio),
                "duracion": round(info.duration, 3),
                "segmentos": salida,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    return salida


def main():
    base = os.path.dirname(os.path.abspath(__file__))
    p = argparse.ArgumentParser(description="Recorta y transcribe una narración.")
    p.add_argument("--origen", default=os.path.join(base, "guion.wav"))
    p.add_argument("--destino", default=os.path.join(base, "audios", "narracion.wav"))
    p.add_argument("--alineacion", default=os.path.join(base, "audios", "alineacion.json"))
    p.add_argument("--recorte", type=float, default=1.6,
                   help="segundos que se quitan del comienzo")
    p.add_argument("--cola", type=float, default=0.6,
                   help="segundos de silencio que se agregan al final")
    p.add_argument("--modelo", default="small")
    p.add_argument("--idioma", default="es")
    args = p.parse_args()

    if not os.path.exists(args.origen):
        raise SystemExit(f"No existe el audio de origen: {args.origen}")
    carpeta = os.path.dirname(args.destino)
    if carpeta:
        os.makedirs(carpeta, exist_ok=True)
    carpeta_json = os.path.dirname(args.alineacion)
    if carpeta_json:
        os.makedirs(carpeta_json, exist_ok=True)

    dur = recortar(args.origen, args.destino, args.recorte, args.cola)
    print(f"Audio recortado: {args.destino} ({dur:.2f} s)")
    print(f"Transcribiendo con faster-whisper '{args.modelo}' (CPU/int8)...")
    segs = transcribir(args.destino, args.alineacion, args.modelo, args.idioma)
    print(f"\n{len(segs)} segmentos -> {args.alineacion}")


if __name__ == "__main__":
    main()
