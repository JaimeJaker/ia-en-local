#!/usr/bin/env python3
"""Genera efectos de sonido sinteticos locales, sin descargas ni servicios externos.

Uso:
    python generar_sfx.py

Salida:
    wav/*.wav        efectos en 48 kHz, 16 bits, mono
    catalogo.json    nombre, duracion, uso recomendado y volumen sugerido
"""
from __future__ import annotations

import json
import math
import random
import struct
import wave
from pathlib import Path

SR = 48000
ROOT = Path(__file__).resolve().parent
WAV_DIR = ROOT / "wav"
RNG = random.Random(20261216)


def clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def fade(samples: list[float], ms_in: float = 4.0, ms_out: float = 12.0) -> list[float]:
    n = len(samples)
    if n == 0:
        return samples
    a = max(1, min(n // 2, int(SR * ms_in / 1000)))
    b = max(1, min(n // 2, int(SR * ms_out / 1000)))
    for i in range(a):
        samples[i] *= i / a
    for i in range(b):
        samples[n - 1 - i] *= i / b
    return samples


def write_wav(name: str, samples: list[float], peak: float = 0.7) -> float:
    """Normaliza a `peak` (-3 dBFS aprox.) y escribe un WAV mono de 16 bits."""
    current = max(1e-9, max(abs(sample) for sample in samples))
    gain = peak / current
    frames = bytearray()
    for sample in samples:
        frames += struct.pack("<h", int(clamp(sample * gain) * 32767))
    path = WAV_DIR / name
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(bytes(frames))
    return len(samples) / SR


def click(duration: float = 0.045) -> list[float]:
    n = int(SR * duration)
    out: list[float] = []
    for i in range(n):
        t = i / SR
        env = math.exp(-t / 0.008)
        tone = 0.6 * math.sin(2 * math.pi * 2200 * t) * env
        noise = 0.4 * (RNG.random() * 2 - 1) * math.exp(-t / 0.003)
        out.append(tone + noise)
    return fade(out)


def beep(freq: float = 880.0, duration: float = 0.12) -> list[float]:
    n = int(SR * duration)
    out: list[float] = []
    for i in range(n):
        t = i / SR
        env = min(1.0, t / 0.005, max(0.0, (duration - t) / 0.02))
        out.append(math.sin(2 * math.pi * freq * t) * env)
    return fade(out)


def pop(duration: float = 0.14) -> list[float]:
    n = int(SR * duration)
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        t = i / SR
        x = i / max(1, n - 1)
        freq = 700 * math.exp(-x * 3.5) + 120
        phase += 2 * math.pi * freq / SR
        out.append(math.sin(phase) * math.exp(-t / 0.045))
    return fade(out)


def whoosh(
    duration: float = 0.7,
    f_start: float = 400.0,
    f_peak: float = 2600.0,
    f_end: float = 700.0,
) -> list[float]:
    """Ruido filtrado con frecuencia central que sube y baja (barrido)."""
    n = int(SR * duration)
    out: list[float] = []
    low = 0.0
    band = 0.0
    for i in range(n):
        x = i / max(1, n - 1)
        if x < 0.45:
            center = f_start + (f_peak - f_start) * (x / 0.45)
        else:
            center = f_peak + (f_end - f_peak) * ((x - 0.45) / 0.55)
        f = 2 * math.sin(math.pi * center / SR)
        q = 0.9
        noise = RNG.random() * 2 - 1
        high = noise - low - q * band
        band += f * high
        low += f * band
        env = math.sin(math.pi * x) ** 2
        out.append(band * env * 2.0)
    return fade(out, ms_in=20, ms_out=40)


def riser(duration: float = 1.4) -> list[float]:
    n = int(SR * duration)
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        x = i / max(1, n - 1)
        freq = 180 * (1500 / 180) ** x
        phase += 2 * math.pi * freq / SR
        env = (x**1.6) * min(1.0, (1.0 - x) / 0.08)
        noise = RNG.random() * 2 - 1
        out.append((0.7 * math.sin(phase) + 0.3 * noise) * env)
    return fade(out, ms_in=10, ms_out=20)


def impact(duration: float = 0.55) -> list[float]:
    n = int(SR * duration)
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        t = i / SR
        x = i / max(1, n - 1)
        freq = 85 * math.exp(-x * 2.2) + 38
        phase += 2 * math.pi * freq / SR
        body = 0.8 * math.sin(phase) * math.exp(-t / 0.16)
        noise = 0.5 * (RNG.random() * 2 - 1) * math.exp(-t / 0.03)
        out.append(body + noise)
    return fade(out, ms_in=2, ms_out=30)


def sub_drop(duration: float = 0.8) -> list[float]:
    n = int(SR * duration)
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        t = i / SR
        x = i / max(1, n - 1)
        freq = 120 * math.exp(-x * 3.0) + 28
        phase += 2 * math.pi * freq / SR
        out.append(math.sin(phase) * math.exp(-t / 0.35))
    return fade(out, ms_in=2, ms_out=40)


def notification() -> list[float]:
    gap = [0.0] * int(SR * 0.04)
    return beep(660, 0.16) + gap + beep(990, 0.22)


def glitch(duration: float = 0.28) -> list[float]:
    n = int(SR * duration)
    out: list[float] = []
    for i in range(n):
        t = i / SR
        block = int(t / 0.018)
        if block % 3 == 0:
            sample = RNG.random() * 2 - 1
        elif block % 3 == 1:
            sample = math.sin(2 * math.pi * (300 + block * 70) * t)
        else:
            sample = 0.0
        sample = round(sample * 8) / 8  # bitcrush suave
        tail = 1.0 if i < n - 120 else (n - i) / 120
        out.append(sample * tail)
    return fade(out, ms_in=1, ms_out=15)


def typing(duration: float = 0.6) -> list[float]:
    out = [0.0] * int(SR * duration)
    for _ in range(5):
        start = int(RNG.uniform(0, duration - 0.06) * SR)
        key = click(0.035)
        for offset, sample in enumerate(key):
            index = start + offset
            if index < len(out):
                out[index] += sample * 0.8
    return fade(out)


EFFECTS = [
    ("click.wav", click(), "Clic seco de interfaz o confirmacion", 0.25),
    ("beep.wav", beep(), "Aviso corto tipo sistema", 0.20),
    ("pop.wav", pop(), "Aparicion de un elemento", 0.25),
    ("whoosh.wav", whoosh(), "Transicion o barrido largo", 0.30),
    ("whoosh_corto.wav", whoosh(0.35, 500, 2200, 900), "Transicion rapida", 0.30),
    ("riser.wav", riser(), "Tension creciente antes de un corte", 0.28),
    ("impacto.wav", impact(), "Golpe o aparicion fuerte", 0.35),
    ("sub_drop.wav", sub_drop(), "Caida grave para dramatismo", 0.30),
    ("notificacion.wav", notification(), "Dos notas de aviso", 0.25),
    ("glitch.wav", glitch(), "Error o fallo digital", 0.20),
    ("tecleo.wav", typing(), "Teclas rapidas", 0.20),
]


def main() -> None:
    WAV_DIR.mkdir(parents=True, exist_ok=True)
    catalog_path = ROOT / "catalogo.json"
    # Conserva los efectos de otros packs (Kenney/soundcn, remotion.media)
    # que ya estuvieran en el catalogo: regenerar los sinteticos no los borra.
    otros = []
    version = 1
    if catalog_path.is_file():
        try:
            anterior = json.loads(catalog_path.read_text(encoding="utf-8"))
            version = int(anterior.get("version", 1))
            sinteticos = {name for name, _, _, _ in EFFECTS}
            otros = [
                efecto
                for efecto in anterior.get("efectos", [])
                if isinstance(efecto, dict)
                and efecto.get("archivo") not in sinteticos
            ]
        except Exception as exc:
            print(f"AVISO: no se pudo leer {catalog_path} ({exc}); se recrea.")
    catalog = []
    print(f"Generando efectos en {WAV_DIR}")
    for name, samples, use, volume in EFFECTS:
        duration = write_wav(name, samples)
        catalog.append(
            {
                "archivo": name,
                "duracion_s": round(duration, 3),
                "uso": use,
                "volumen_sugerido": volume,
                "categoria": "sintetico",
                "origen": "sintetico",
                "licencia": "CC0 1.0",
                "fuente": "generar_sfx.py (local)",
            }
        )
        print(f"  {name:20s} {duration:5.2f} s")
    catalog_path.write_text(
        json.dumps(
            {
                "version": max(version, 2),
                "frecuencia_hz": SR,
                "canales": 1,
                "bits": 16,
                "nota": (
                    "Biblioteca local de SFX en 48 kHz mono 16 bits. "
                    "Sinteticos (generar_sfx.py, CC0), packs Kenney via soundcn "
                    "(CC0 1.0) y demos de remotion.media (sin licencia explicita)."
                ),
                "efectos": catalog + otros,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Catalogo: {catalog_path} ({len(catalog) + len(otros)} efectos)")


if __name__ == "__main__":
    main()
