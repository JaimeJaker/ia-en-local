# -*- coding: utf-8 -*-
# ---------------------------------------------------------------------------
# Generado por estudio-video/generador/generar.py
# No edites este archivo a mano si puedes volver a generar desde historia.json.
# ---------------------------------------------------------------------------
import os
import wave
from contextlib import contextmanager

from manim import *

BASE = os.path.dirname(os.path.abspath(__file__))
AUDIO = os.path.join(BASE, "audios", "narracion.wav")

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


def torre(capas, centro=(0, 0, 0), alto=5.2, ancho=2.7, aire=0.42):
    """capas: lista de dicts con nombre, color y alto (de abajo hacia arriba)."""
    alto_liq = alto - aire
    escala = alto_liq / sum(c["alto"] for c in capas)
    x0, y0 = centro[0], centro[1]
    y = y0 - alto / 2.0

    rects, ys, alturas = {}, {}, {}
    for c in capas:
        hh = c["alto"] * escala
        nombre = c["nombre"]
        rect = Rectangle(
            width=ancho - 0.10, height=max(hh - 0.02, 0.06),
            stroke_width=0, fill_color=ManimColor(c["color"]), fill_opacity=0.95,
        ).move_to([x0, y + hh / 2.0, 0])
        rects[nombre] = rect
        ys[nombre] = y + hh / 2.0
        alturas[nombre] = hh
        y += hh

    borde = RoundedRectangle(
        corner_radius=0.14, width=ancho, height=alto,
        color=BLANCO, stroke_width=3, fill_opacity=0,
    ).move_to([x0, y0, 0])
    brillo = Line(
        [x0 - ancho / 2.0 + 0.16, y0 + alto / 2.0 - 0.30, 0],
        [x0 - ancho / 2.0 + 0.16, y0 - alto / 2.0 + 0.40, 0],
        color=BLANCO, stroke_width=3, stroke_opacity=0.22,
    )
    boca = RoundedRectangle(
        corner_radius=0.06, width=ancho * 1.06, height=0.16,
        color=BLANCO, stroke_width=2, fill_opacity=0,
    ).next_to(borde, UP, buff=-0.02)

    grupo = VGroup(*rects.values())
    if aire > 0:
        aire_rect = Rectangle(
            width=ancho - 0.10, height=max(aire - 0.04, 0.02),
            stroke_width=0, fill_color=BLANCO, fill_opacity=0.05,
        ).move_to([x0, y0 + alto / 2.0 - aire / 2.0, 0])
        grupo.add(aire_rect)
    grupo.add(borde, boca, brillo)

    return {
        "grupo": grupo, "capas": rects, "ys": ys, "alturas": alturas,
        "borde": borde, "alto": alto, "ancho": ancho,
        "arriba": y0 - alto / 2.0 + alto_liq, "abajo": y0 - alto / 2.0,
        "arriba_vaso": y0 + alto / 2.0,
    }


class Video(Scene):

    # ------------------------------------------------------------------
    # Audio + sincronizacion
    # ------------------------------------------------------------------
    @contextmanager
    def reproducir_audio(self, ruta):
        if os.path.exists(ruta):
            with wave.open(ruta, "rb") as w:
                duracion = w.getnframes() / float(w.getframerate())
            self.add_sound(ruta)
        else:
            duracion = 30.0
            print("AVISO: no existe " + ruta + "; se usa un temporizador de 30 s sin audio.")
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


    def bloque_1_titulo(self, t):
        globo = Circle(radius=2.2, color=AZUL, fill_opacity=0.10, stroke_width=0).move_to([0, 0.4, 0])
        titulo = txt("Explicaciones", 60, BLANCO)
        titulo2 = txt("y conclusiones", 60, AZUL_CLARO)
        bloque = VGroup(titulo, titulo2).arrange(DOWN, buff=0.18).move_to([0, 0.55, 0])
        linea = Line(LEFT * 2.6, RIGHT * 2.6, color=AZUL, stroke_width=6).next_to(bloque, DOWN, buff=0.35)
        sub = txt("Parte 4 · Torre de densidades", 30, GRIS).next_to(linea, DOWN, buff=0.30)
        self.play(GrowFromCenter(globo), run_time=0.7)
        self.play(FadeIn(titulo, shift=UP * 0.3), run_time=0.5)
        self.play(FadeIn(titulo2, shift=UP * 0.3), run_time=0.5)
        self.play(Create(linea), FadeIn(sub, shift=UP * 0.15), run_time=0.5)

    def bloque_2_capas(self, t):
        cab = self.cabecera("El esquema de la torre")
        capas = [
            {
                "nombre": "Miel",
                "etiqueta": "Miel",
                "densidad": "1.42",
                "color": "#8A4B12",
                "alto": 1.5
            },
            {
                "nombre": "Jabon",
                "etiqueta": "Jabón líquido",
                "densidad": "1.06",
                "color": "#1FA53C",
                "alto": 1.12
            },
            {
                "nombre": "Agua",
                "etiqueta": "Agua roja",
                "densidad": "1.00",
                "color": "#E01B24",
                "alto": 0.95
            },
            {
                "nombre": "Aceite",
                "etiqueta": "Aceite",
                "densidad": "0.92",
                "color": "#F2CF00",
                "alto": 0.95
            },
            {
                "nombre": "Alcohol",
                "etiqueta": "Alcohol",
                "densidad": "0.86",
                "color": "#BFE6F7",
                "alto": 0.82
            }
        ]
        t_ = torre(capas, centro=(-4.35, -0.45, 0), alto=5.15, ancho=2.75)
        self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.45)
        self.play(Create(t_['borde']), run_time=0.5)
        self.play(*[GrowFromEdge(t_['capas'][c['nombre']], DOWN) for c in capas], run_time=1.2)
        menos = txt("↑ menos denso", 19, GRIS).move_to([-4.35, 2.35, 0])
        mas = txt("más denso ↓", 19, GRIS).move_to([-4.35, -3.42, 0])
        self.play(FadeIn(menos), FadeIn(mas), run_time=0.4)

        t.wait_until(12.300 - 0.35)
        unidad = txt("densidad (g/cm³)", 19, GRIS).move_to([2.10, 2.10, 0])
        self.play(FadeIn(unidad), run_time=0.3)

        for i, c in enumerate(capas):
            t.wait_until(12.300 + 0.20 + 1.1 * i)
            caja = RoundedRectangle(corner_radius=0.13, width=3.6, height=0.58,
                                    color=ManimColor(c['color']), fill_color=ManimColor(c['color']),
                                    fill_opacity=0.26, stroke_width=3)
            nombre = c.get('etiqueta', c['nombre'])
            et = txt(nombre + '   ' + c['densidad'], 23, BLANCO)
            fila = VGroup(caja, et).move_to([1.95, t_['ys'][c['nombre']], 0])
            flecha = Arrow([0.10, t_['ys'][c['nombre']], 0],
                           [-4.35 + 2.75 / 2.0 + 0.06, t_['ys'][c['nombre']], 0],
                           color=ManimColor(c['color']), stroke_width=4, buff=0,
                           max_tip_length_to_length_ratio=0.14)
            brillo = SurroundingRectangle(t_['capas'][c['nombre']], color=BLANCO, buff=0.015, stroke_width=3)
            self.play(FadeIn(fila, shift=LEFT * 0.20), GrowArrow(flecha), Create(brillo), run_time=0.40)
            self.play(FadeOut(brillo), run_time=0.18)

    def bloque_3_dos_paneles(self, t):
        cab = self.cabecera("¿Por qué no se mezclan?")
        self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.4)
        paneles = [
            {
                "x": -3.2,
                "titulo": "Agua + alcohol",
                "color": "#7FD4FF",
                "lineas": [
                    "polares",
                    "miscibles entre sí"
                ],
                "icono": "check",
                "en": 19.6
            },
            {
                "x": 3.2,
                "titulo": "Aceite",
                "color": "#F2CF00",
                "lineas": [
                    "apolar",
                    "barrera temporal"
                ],
                "icono": "cruz",
                "en": 23.2
            }
        ]
        for p in paneles:
            t.wait_until(p['en'] - 0.2)
            panel = RoundedRectangle(corner_radius=0.16, width=5.4, height=2.8,
                                     color=ManimColor(p['color']), fill_color=ManimColor(p['color']),
                                     fill_opacity=0.08, stroke_width=3).move_to([p['x'], -1.0, 0])
            titulo_p = txt(p['titulo'], 28, ManimColor(p['color'])).move_to([p['x'], 0.10, 0])
            lineas_p = VGroup(*[txt(linea, 22, BLANCO) for linea in p['lineas']]).arrange(DOWN, buff=0.24).move_to([p['x'], -0.85, 0])
            self.play(FadeIn(panel), FadeIn(titulo_p), FadeIn(lineas_p), run_time=0.45)
            if p['icono'] == 'check':
                icono = self.check(VERDE, 0.9).move_to([p['x'], 1.15, 0])
                self.play(FadeIn(icono, scale=1.4), run_time=0.35)
            elif p['icono'] == 'cruz':
                icono = self.cruz(ROJO, 0.9).move_to([p['x'], 1.15, 0])
                self.play(FadeIn(icono, scale=1.4), run_time=0.35)

        t.wait_until(30.480 - 0.2)
        caja_s = RoundedRectangle(corner_radius=0.10, width=3.4, height=0.72,
                                  color=ManimColor("#FF4C6A"), fill_color=ManimColor("#FF4C6A"),
                                  fill_opacity=0.14, stroke_width=3).move_to([0, -3.0, 0]).rotate(-0.04)
        texto_s = txt("TEMPORAL", 26, ManimColor("#FF4C6A")).move_to(caja_s).rotate(-0.04)
        self.play(FadeIn(caja_s, scale=1.1), FadeIn(texto_s, scale=1.1), run_time=0.4)

    def bloque_4_cierre(self, t):
        self.limpiar(run_time=0.4)
        globo = Circle(radius=2.4, color=VERDE, fill_opacity=0.10, stroke_width=0)
        gracias = txt("Gracias", 66, BLANCO)
        equipo = txt("Grupo Lambda · Ingeniería Aplicada", 28, VERDE)
        todo = VGroup(gracias, equipo).arrange(DOWN, buff=0.35)
        self.play(GrowFromCenter(globo), FadeIn(todo, shift=UP * 0.25), run_time=0.8)
        self.wait(0.5)

    # ------------------------------------------------------------------
    def construct(self):
        self.camera.background_color = FONDO
        with self.reproducir_audio(AUDIO) as t:
            self.bloque_1_titulo(t)
            t.wait_until(4.680 - 0.35)
            self.limpiar()
            self.bloque_2_capas(t)
            t.wait_until(18.980 - 0.35)
            self.limpiar()
            self.bloque_3_dos_paneles(t)
            t.wait_until(39.500 - 0.35)
            self.limpiar()
            self.bloque_4_cierre(t)
