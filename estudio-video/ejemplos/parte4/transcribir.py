# -*- coding: utf-8 -*-
"""
Recorta el silencio inicial de guion.wav y transcribe la narracion con
faster-whisper para obtener los tiempos exactos de cada frase.

Salidas:
  audios/04_conclusiones.wav   audio recortado que usa el video
  audios/alineacion.json       segmentos y palabras con tiempos (referidos al wav recortado)
"""
import json
import os
import wave

import numpy as np
from faster_whisper import WhisperModel

BASE = os.path.dirname(os.path.abspath(__file__))
ORIGEN = os.path.join(BASE, "guion.wav")
DESTINO = os.path.join(BASE, "audios", "04_conclusiones.wav")
ALINEACION = os.path.join(BASE, "audios", "alineacion.json")

RECORTE_INICIO = 1.6   # segundos que se quitan del comienzo
COLA_FINAL = 0.6       # segundos de silencio que se agregan al final


def recortar():
    with wave.open(ORIGEN, "rb") as w:
        params = w.getparams()
        datos = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)

    inicio = int(RECORTE_INICIO * params.framerate)
    datos = datos[inicio:]
    cola = np.zeros(int(COLA_FINAL * params.framerate), dtype=np.int16)
    datos = np.concatenate([datos, cola])

    with wave.open(DESTINO, "wb") as w:
        w.setparams(params)
        w.writeframes(datos.tobytes())

    return len(datos) / params.framerate


def leer_audio_16k(ruta):
    """Lee el WAV y lo devuelve como float32 mono a 16 kHz (sin depender de PyAV)."""
    with wave.open(ruta, "rb") as w:
        sr = w.getframerate()
        datos = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    audio = datos.astype(np.float32) / 32768.0
    if sr != 16000:
        n = int(round(len(audio) * 16000 / sr))
        audio = np.interp(
            np.linspace(0, len(audio) - 1, n, dtype=np.float64),
            np.arange(len(audio)),
            audio,
        ).astype(np.float32)
    return audio


def transcribir():
    modelo = WhisperModel("small", device="cpu", compute_type="int8")
    segmentos, info = modelo.transcribe(
        leer_audio_16k(DESTINO),
        language="es",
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

    with open(ALINEACION, "w", encoding="utf-8") as f:
        json.dump(
            {
                "audio": "audios/04_conclusiones.wav",
                "duracion": round(info.duration, 3),
                "segmentos": salida,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    return salida


if __name__ == "__main__":
    dur = recortar()
    print(f"Audio recortado: {DESTINO} ({dur:.2f} s)")
    print("Transcribiendo (la primera vez descarga el modelo small)...")
    segs = transcribir()
    print(f"\n{len(segs)} segmentos -> {ALINEACION}")
