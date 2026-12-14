# -*- coding: utf-8 -*-
"""
Plantilla de escena Manim sincronizada con una narración grabada.

Flujo típico:
    1. Copia tu narración como audios/narracion.wav (o guion.wav en la raíz).
    2. Ejecuta:  python transcribir.py
    3. Lee audios/alineacion.json y ajusta las constantes C_* de abajo.
    4. Renderiza:  powershell -ExecutionPolicy Bypass -File .\render.ps1

La escena funciona aunque todavía no exista el audio: en ese caso usa un
temporizador de 30 s sin sonido para poder revisar el diseño.
"""
import os
import wave
from contextlib import contextmanager

from manim import *

BASE = os.path.dirname(os.path.abspath(__file__))
AUDIO = os.path.join(BASE, "audios", "narracion.wav")
FOTO = os.path.join(BASE, "imagen.png")  # opcional, para el bloque de ejemplo

# ---------------------------------------------------------------------------
# Tiempos (segundos) tomados de audios/alineacion.json.
# Ajústalos a tu narración; el nombre es libre, pero empieza cada idea con C_.
# ---------------------------------------------------------------------------
C_DEMO = 5.0      # "veamos tres ideas..."
C_CIERRE = 18.0   # "para terminar..."
C_FINAL = 22.0    # fin de la voz

# ---------------------------------------------------------------------------
# Paleta del proyecto (puedes cambiarla)
# ---------------------------------------------------------------------------
FONDO = ManimColor("#0B0A14")
BLANCO = ManimColor("#F7F7FB")
GRIS = ManimColor("#9AA0B4")
AZUL = ManimColor("#0B5DC0")
AZUL_CLARO = ManimColor("#7FD4FF")
VERDE = ManimColor("#3EE07F")
ROJO = ManimColor("#FF4C6A")
AMARILLO = ManimColor("#FFD93D")
GRIS_OSC = ManimColor("#1B1A2A")


def txt(s, size=30, color=BLANCO, weight=BOLD):
    return Text(s, font="Arial", font_size=size, color=color, weight=weight)


class MiVideo(Scene):
    """Cambia el nombre de la clase y actualízalo en render.ps1."""

    # ------------------------------------------------------------------
    # Audio + sincronización
    # ------------------------------------------------------------------
    @contextmanager
    def reproducir_audio(self, ruta):
        if os.path.exists(ruta):
            with wave.open(ruta, "rb") as w:
                duracion = w.getnframes() / float(w.getframerate())
            self.add_sound(ruta)
        else:
            duracion = 30.0
            print(f"AVISO: no existe {ruta}; se usa un temporizador de 30 s sin audio.")
        t0 = self.renderer.time

        class Reloj:
            duration = duracion

            def wait_until(reloj_self, objetivo):
                espera = objetivo - (self.renderer.time - t0)
                if espera > 0:
                    self.wait(espera)

        yield Reloj()

        sobrante = duracion - (self.renderer.time - t0)
        if sobrante > 0:
            self.wait(sobrante)

    # ------------------------------------------------------------------
    # Piezas reutilizables
    # ------------------------------------------------------------------
    def cabecera(self, titulo, color=AZUL):
        barra = RoundedRectangle(
            corner_radius=0.16, width=12.7, height=0.82,
            color=color, fill_opacity=1, stroke_width=0,
        ).to_edge(UP, buff=0.30)
        texto = txt(titulo, 32, BLANCO).move_to(barra)
        return VGroup(barra, texto)

    def limpiar(self, run_time=0.30):
        if self.mobjects:
            self.play(*[FadeOut(m) for m in self.mobjects], run_time=run_time)

    def check(self, color=VERDE, escala=1.0):
        a = Line(LEFT * 0.30 + UP * 0.05, LEFT * 0.05 + DOWN * 0.26,
                 color=color, stroke_width=11)
        b = Line(LEFT * 0.05 + DOWN * 0.26, RIGHT * 0.34 + UP * 0.34,
                 color=color, stroke_width=11)
        return VGroup(a, b).scale(escala)

    def cruz(self, color=ROJO, escala=1.0):
        a = Line(LEFT * 0.30 + UP * 0.30, RIGHT * 0.30 + DOWN * 0.30,
                 color=color, stroke_width=11)
        b = Line(LEFT * 0.30 + DOWN * 0.30, RIGHT * 0.30 + UP * 0.30,
                 color=color, stroke_width=11)
        return VGroup(a, b).scale(escala)

    # ------------------------------------------------------------------
    # BLOQUE 0 - Título
    # ------------------------------------------------------------------
    def intro(self, t):
        globo = Circle(radius=2.2, color=AZUL, fill_opacity=0.10,
                       stroke_width=0).move_to([0, 0.4, 0])
        titulo = txt("Título del video", 60, BLANCO)
        titulo2 = txt("subtítulo", 60, AZUL_CLARO)
        bloque = VGroup(titulo, titulo2).arrange(DOWN, buff=0.18).move_to([0, 0.55, 0])
        linea = Line(LEFT * 2.6, RIGHT * 2.6, color=AZUL, stroke_width=6
                     ).next_to(bloque, DOWN, buff=0.35)
        sub = txt("Parte X  ·  Tema del laboratorio", 30, GRIS
                  ).next_to(linea, DOWN, buff=0.30)

        self.play(GrowFromCenter(globo), run_time=0.7)
        self.play(FadeIn(titulo, shift=UP * 0.3), run_time=0.5)
        self.play(FadeIn(titulo2, shift=UP * 0.3), run_time=0.5)
        self.play(Create(linea), FadeIn(sub, shift=UP * 0.15), run_time=0.5)

        t.wait_until(C_DEMO - 0.45)
        self.play(FadeOut(VGroup(globo, bloque, linea, sub)), run_time=0.45)

    # ------------------------------------------------------------------
    # BLOQUE 1 - Ejemplo de tarjetas con checks
    # ------------------------------------------------------------------
    def demo(self, t):
        cab = self.cabecera("Tres ideas clave")
        self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.4)

        filas = [
            ("primera idea", C_DEMO + 0.6),
            ("segunda idea", C_DEMO + 3.2),
            ("tercera idea", C_DEMO + 5.8),
        ]
        for i, (texto, cue) in enumerate(filas):
            t.wait_until(cue - 0.2)
            caja = RoundedRectangle(corner_radius=0.12, width=9.6, height=0.95,
                                    color=GRIS_OSC, fill_color=GRIS_OSC,
                                    fill_opacity=1, stroke_width=2
                                    ).move_to([0.2, 2.0 - i * 1.45, 0])
            marca = self.check(VERDE, 0.85).move_to(caja.get_left() + RIGHT * 0.55)
            et = txt(texto, 27, BLANCO).move_to(caja.get_left() + RIGHT * 1.35,
                                                aligned_edge=LEFT)
            self.play(FadeIn(caja, shift=RIGHT * 0.2), FadeIn(marca, scale=1.5),
                      FadeIn(et), run_time=0.45)

        t.wait_until(C_CIERRE - 0.35)
        self.limpiar()

    # ------------------------------------------------------------------
    # BLOQUE 2 - Cierre
    # ------------------------------------------------------------------
    def cierre(self, t):
        globo = Circle(radius=2.4, color=VERDE, fill_opacity=0.10, stroke_width=0)
        gracias = txt("Gracias", 66, BLANCO)
        equipo = txt("Grupo Lambda  ·  Ingeniería Aplicada", 28, VERDE)
        todo = VGroup(gracias, equipo).arrange(DOWN, buff=0.35)
        self.play(GrowFromCenter(globo), FadeIn(todo, shift=UP * 0.25), run_time=0.8)
        self.wait(2.4)

    # ------------------------------------------------------------------
    def construct(self):
        self.camera.background_color = FONDO
        with self.reproducir_audio(AUDIO) as t:
            self.intro(t)
            self.demo(t)
            self.cierre(t)
