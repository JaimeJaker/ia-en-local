# -*- coding: utf-8 -*-
"""
PARTE 4 - Explicaciones de lo visto y conclusiones
Torre de densidades (Grupo Lambda - Ingeniería Aplicada)

Escena de Manim sincronizada con la narración real del estudiante
(audios/04_conclusiones.wav, ~135.7 s).

Los tiempos de cada idea salen de la transcripción con faster-whisper
(audios/alineacion.json). Si se vuelve a grabar la voz, se corre
transcribir.py y se actualizan las constantes C_* de abajo.

Render:
    powershell -ExecutionPolicy Bypass -File .\render.ps1
"""
import os
import wave
from contextlib import contextmanager

from manim import *

BASE = os.path.dirname(os.path.abspath(__file__))
AUDIO = os.path.join(BASE, "audios", "04_conclusiones.wav")
FOTO = os.path.join(BASE, "Experimento.jpeg")

# ---------------------------------------------------------------------------
# Tiempos (segundos) tomados de la transcripción real
# ---------------------------------------------------------------------------
C_ESQUEMA = 4.6       # "Si miramos el esquema de la torre de densidad..."
C_CAPAS = 12.3        # "Miel, jabón líquido verde, agua teñida de rojo..."
C_POLAR = 18.9        # "Esto funciona porque el agua y el alcohol son polares..."
C_BARRERA = 23.0      # "...el aceite, al ser apolar, actúa como barrera temporal"
C_TEMPORAL = 30.4     # "Sin embargo, con el tiempo, por difusión..."
C_INTERFASES = 36.5   # "las interfaces pueden cambiar y no son permanentes"
C_VISCOSIDAD = 40.4   # "También vimos que la viscosidad..."
C_SUAVE = 45.6        # "al echar los líquidos despacio y con apoyo..."
C_RECIPIENTE = 50.1   # "Además, el recipiente marcó la diferencia..."
C_VIDRIO = 54.5       # "el frasco de vidrio transparente..."
C_VASO = 63.5         # "mientras que el vaso plástico translúcido..."
C_HALO = 69.7         # "...como un tono rosado arriba"
C_SOLIDOS = 74.7      # "En cuanto a los sólidos..."
C_TORNILLO = 79.9     # "El tornillo metálico..."
C_ALMENDRA = 84.6     # "La almendra queda en una posición intermedia..."
C_ALMENDRA_EQ = 88.8  # "...donde se equilibran su peso, el empuje..."
C_BOLA = 93.1         # "La bola plástica se estabiliza..."
C_TAPA = 98.1         # "La tapa plástica, al atrapar aire..."
C_TAPA_FLOTA = 100.8  # "...reduce su densidad aparente y flota"
C_CONCLUSION = 104.5  # "Como conclusión, comprobamos..."
C_ORDEN = 108.6       # "...respetando el orden de las densidades"
C_APOLAR = 113.5      # "vertiendo suavemente y usando una capa apolar"
C_TIEMPO = 117.4      # "...teniendo en cuenta el efecto del tiempo..."
C_MEJORAS = 122.7     # "Para mejorar las futuras pruebas..."
C_GRADUADOS = 127.1   # "usar recipientes graduados, verter el alcohol..."
C_DENSIDADES = 130.0  # "...permitiría calcular densidades reales"
C_FINAL = 135.0       # fin de la voz -> tarjeta de despedida

# ---------------------------------------------------------------------------
# Paleta (tomada de la imagen del experimento)
# ---------------------------------------------------------------------------
FONDO = ManimColor("#0B0A14")
BLANCO = ManimColor("#F7F7FB")
GRIS = ManimColor("#9AA0B4")
AZUL = ManimColor("#0B5DC0")
AZUL_CLARO = ManimColor("#7FD4FF")
MIEL = ManimColor("#8A4B12")
JABON = ManimColor("#1FA53C")
AGUA = ManimColor("#E01B24")
ACEITE = ManimColor("#F2CF00")
ALCOHOL = ManimColor("#BFE6F7")
VERDE = ManimColor("#3EE07F")
ROJO = ManimColor("#FF4C6A")
AMARILLO = ManimColor("#FFD93D")
ROSA = ManimColor("#FF7FB0")
GRIS_OSC = ManimColor("#1B1A2A")

# (nombre interno, color, alto relativo, densidad)
CAPAS = [
    ("Miel", MIEL, 1.50, "1.42"),
    ("Jabon", JABON, 1.12, "1.06"),
    ("Agua", AGUA, 0.95, "1.00"),
    ("Aceite", ACEITE, 0.95, "0.92"),
    ("Alcohol", ALCOHOL, 0.82, "0.86"),
]
NOMBRES = {
    "Miel": "Miel",
    "Jabon": "Jabón líquido",
    "Agua": "Agua roja",
    "Aceite": "Aceite",
    "Alcohol": "Alcohol",
}
COLOR = {c[0]: c[1] for c in CAPAS}
DENS = {c[0]: c[3] for c in CAPAS}
ORDEN = [c[0] for c in CAPAS]


def txt(s, size=30, color=BLANCO, weight=BOLD):
    return Text(s, font="Arial", font_size=size, color=color, weight=weight)


class Parte4_Conclusiones(Scene):

    # ------------------------------------------------------------------
    # Audio + sincronización
    # ------------------------------------------------------------------
    @contextmanager
    def reproducir_audio(self, ruta):
        with wave.open(ruta, "rb") as w:
            duracion = w.getnframes() / float(w.getframerate())
        self.add_sound(ruta)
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

    def torre(self, centro=(0, 0, 0), alto=5.2, ancho=2.7, aire=0.42):
        """Dibuja el frasco con las 5 capas y un pequeño espacio de aire arriba."""
        alto_liq = alto - aire
        escala = alto_liq / sum(c[2] for c in CAPAS)
        x0, y0 = centro[0], centro[1]
        y = y0 - alto / 2.0

        capas, ys, alturas = {}, {}, {}
        for nombre, color, h, dens in CAPAS:
            hh = h * escala
            rect = Rectangle(
                width=ancho - 0.10, height=max(hh - 0.02, 0.06),
                stroke_width=0, fill_color=color, fill_opacity=0.95,
            ).move_to([x0, y + hh / 2.0, 0])
            capas[nombre] = rect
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

        grupo = VGroup(*capas.values())
        if aire > 0:
            aire_rect = Rectangle(width=ancho - 0.10, height=max(aire - 0.04, 0.02),
                                  stroke_width=0, fill_color=BLANCO,
                                  fill_opacity=0.05
                                  ).move_to([x0, y0 + alto / 2.0 - aire / 2.0, 0])
            grupo.add(aire_rect)
        grupo.add(borde, boca, brillo)
        interfaces = {}
        for i in range(len(ORDEN) - 1):
            interfaces[f"{ORDEN[i]}/{ORDEN[i + 1]}"] = (
                ys[ORDEN[i]] + alturas[ORDEN[i]] / 2.0
            )

        return {
            "grupo": grupo, "capas": capas, "ys": ys, "alturas": alturas,
            "interfaces": interfaces, "centro": [x0, y0, 0],
            "borde": borde, "boca": boca,
            "alto": alto, "ancho": ancho,
            "arriba": y0 - alto / 2.0 + alto_liq, "abajo": y0 - alto / 2.0,
            "arriba_vaso": y0 + alto / 2.0,
        }

    # ------------------------------------------------------------------
    # BLOQUE 0 - Título
    # ------------------------------------------------------------------
    def intro(self, t):
        globo = Circle(radius=2.2, color=AZUL, fill_opacity=0.10,
                       stroke_width=0).move_to([0, 0.4, 0])
        titulo = txt("Explicaciones", 62, BLANCO)
        titulo2 = txt("y conclusiones", 62, AZUL_CLARO)
        bloque = VGroup(titulo, titulo2).arrange(DOWN, buff=0.18).move_to([0, 0.55, 0])
        linea = Line(LEFT * 2.6, RIGHT * 2.6, color=AZUL, stroke_width=6
                     ).next_to(bloque, DOWN, buff=0.35)
        sub = txt("Parte 4  ·  Torre de densidades", 30, GRIS
                  ).next_to(linea, DOWN, buff=0.30)

        self.play(GrowFromCenter(globo), run_time=0.7)
        self.play(FadeIn(titulo, shift=UP * 0.3), run_time=0.6)
        self.play(FadeIn(titulo2, shift=UP * 0.3), run_time=0.5)
        self.play(Create(linea), FadeIn(sub, shift=UP * 0.15), run_time=0.5)
        t.wait_until(C_ESQUEMA - 0.45)
        self.play(FadeOut(VGroup(globo, bloque, linea, sub)), run_time=0.45)

    # ------------------------------------------------------------------
    # BLOQUE 1 - Esquema de la torre + orden de densidades
    # ------------------------------------------------------------------
    def esquema(self, t):
        cab = self.cabecera("El esquema de la torre")
        torre = self.torre(centro=(-4.35, -0.45, 0), alto=5.15, ancho=2.75)

        self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.45)
        self.play(Create(torre["borde"]), run_time=0.5)
        self.play(
            *[GrowFromEdge(torre["capas"][c], DOWN) for c in ORDEN],
            run_time=1.2,
        )

        menos = txt("↑ menos denso", 19, GRIS).move_to([-4.35, 2.35, 0])
        mas = txt("más denso ↓", 19, GRIS).move_to([-4.35, -3.42, 0])
        self.play(FadeIn(menos), FadeIn(mas), run_time=0.4)

        # foto real del experimento
        foto = ImageMobject(FOTO)
        foto.height = 3.7
        foto.move_to([3.30, -0.50, 0])
        marco = SurroundingRectangle(foto, color=BLANCO, buff=0.05, stroke_width=3)
        pie = txt("Registro del experimento", 22, GRIS).next_to(marco, DOWN, buff=0.15)
        self.play(FadeIn(foto, shift=LEFT * 0.25), Create(marco), FadeIn(pie),
                  run_time=0.6)

        # ---- lista de capas ----
        t.wait_until(C_CAPAS - 0.35)
        self.play(FadeOut(foto), FadeOut(marco), FadeOut(pie), run_time=0.35)

        unidad = txt("densidad  (g/cm³)", 19, GRIS).move_to([2.10, 2.10, 0])
        self.play(FadeIn(unidad), run_time=0.3)

        etiquetas, flechas = VGroup(), VGroup()
        for nombre in ORDEN:
            caja = RoundedRectangle(corner_radius=0.13, width=3.6, height=0.58,
                                    color=COLOR[nombre], fill_color=COLOR[nombre],
                                    fill_opacity=0.26, stroke_width=3)
            et = txt(f"{NOMBRES[nombre]}   {DENS[nombre]}", 23, BLANCO)
            fila = VGroup(caja, et).move_to([1.95, torre["ys"][nombre], 0])
            flecha = Arrow(
                [0.10, torre["ys"][nombre], 0],
                [-4.35 + 2.75 / 2.0 + 0.06, torre["ys"][nombre], 0],
                color=COLOR[nombre], stroke_width=4, buff=0,
                max_tip_length_to_length_ratio=0.14,
            )
            etiquetas.add(fila)
            flechas.add(flecha)

        for i, nombre in enumerate(ORDEN):
            t.wait_until(C_CAPAS + 0.20 + 1.10 * i)
            brillo_capa = SurroundingRectangle(torre["capas"][nombre],
                                               color=BLANCO, buff=0.015,
                                               stroke_width=3)
            self.play(
                FadeIn(etiquetas[i], shift=LEFT * 0.20),
                GrowArrow(flechas[i]),
                Create(brillo_capa),
                run_time=0.40,
            )
            self.play(FadeOut(brillo_capa), run_time=0.18)

        t.wait_until(C_POLAR - 0.35)
        self.limpiar()

    # ------------------------------------------------------------------
    # BLOQUE 2 - Polaridad, miscibilidad y barrera de aceite
    # ------------------------------------------------------------------
    def polaridad(self, t):
        cab = self.cabecera("¿Por qué no se mezclan?")
        self.play(FadeIn(cab), run_time=0.4)

        ancho, alto = 4.2, 1.05
        agua = RoundedRectangle(corner_radius=0.08, width=ancho, height=alto,
                                color=AGUA, fill_opacity=0.95, stroke_width=2
                                ).move_to([-3.9, -1.55, 0])
        alco = RoundedRectangle(corner_radius=0.08, width=ancho, height=alto,
                                color=ALCOHOL, fill_opacity=0.95, stroke_width=2
                                ).move_to([-3.9, -0.10, 0])
        t_agua = txt("Agua  (polar)", 23, BLANCO).move_to(agua)
        t_alco = txt("Alcohol  (polar)", 23, FONDO).move_to(alco)
        self.play(FadeIn(VGroup(agua, alco, t_agua, t_alco)), run_time=0.5)

        t1 = txt("Agua y alcohol son polares", 29, BLANCO).move_to([2.75, 2.20, 0])
        t2 = txt("se mezclan: MISCIBLES", 29, AMARILLO).move_to([2.75, 1.62, 0])
        self.play(Write(t1), FadeIn(t2, shift=UP * 0.15), run_time=0.8)

        # símbolo de mezcla entre las dos bandas
        mezcla = txt("≈", 54, AMARILLO).move_to([-3.9, -0.82, 0])
        self.play(FadeIn(mezcla, scale=1.6), run_time=0.4)

        # ---- aparece el aceite como barrera ----
        t.wait_until(C_BARRERA - 0.2)
        aceite = RoundedRectangle(corner_radius=0.08, width=ancho, height=0.82,
                                  color=ACEITE, fill_opacity=0.98, stroke_width=2
                                  ).move_to([-3.9, -0.82, 0])
        t_aceite = txt("Aceite  (apolar)", 22, FONDO).move_to(aceite)
        self.play(
            agua.animate.move_to([-3.9, -2.10, 0]),
            t_agua.animate.move_to([-3.9, -2.10, 0]),
            alco.animate.move_to([-3.9, 0.48, 0]),
            t_alco.animate.move_to([-3.9, 0.48, 0]),
            FadeOut(mezcla), FadeOut(t1), FadeOut(t2),
            run_time=0.7,
        )
        self.play(FadeIn(aceite), FadeIn(t_aceite), run_time=0.45)
        b1 = txt("El aceite es apolar:", 28, BLANCO).move_to([2.75, 2.20, 0])
        b2 = txt("barrera temporal", 28, AMARILLO).move_to([2.75, 1.62, 0])
        self.play(FadeIn(b1, shift=LEFT * 0.2), FadeIn(b2, shift=LEFT * 0.2),
                  run_time=0.45)

        # ---- difusión / tensoactivos -> TEMPORAL ----
        t.wait_until(C_TEMPORAL - 0.2)
        self.play(FadeOut(b1), FadeOut(b2), run_time=0.3)
        d1 = txt("difusión + tensoactivos", 27, GRIS).move_to([2.75, 2.20, 0])
        self.play(FadeIn(d1, shift=LEFT * 0.15), run_time=0.4)

        dif_arriba = Arrow([-2.20, 0.10, 0], [-2.20, -0.42, 0], color=ROJO,
                           stroke_width=6, buff=0.02,
                           max_tip_length_to_length_ratio=0.45)
        dif_abajo = Arrow([-2.20, -1.24, 0], [-2.20, -1.76, 0], color=ROJO,
                          stroke_width=6, buff=0.02,
                          max_tip_length_to_length_ratio=0.45)
        self.play(GrowArrow(dif_arriba), GrowArrow(dif_abajo), run_time=0.5)

        sello = txt("TEMPORAL", 44, ROJO).move_to([2.75, 0.55, 0])
        sello_caja = SurroundingRectangle(sello, color=ROJO, buff=0.16, stroke_width=5)
        self.play(FadeIn(sello, scale=1.8), Create(sello_caja), run_time=0.45)

        t.wait_until(C_INTERFASES - 0.2)
        n1 = txt("las interfaces cambian", 26, GRIS).move_to([2.75, -0.85, 0])
        n2 = txt("no son permanentes", 26, ROJO).move_to([2.75, -1.45, 0])
        self.play(FadeIn(n1, shift=UP * 0.15), run_time=0.4)
        self.play(FadeIn(n2, shift=UP * 0.15), run_time=0.4)

        t.wait_until(C_VISCOSIDAD - 0.35)
        self.limpiar()

    # ------------------------------------------------------------------
    # BLOQUE 3 - Viscosidad y forma de verter
    # ------------------------------------------------------------------
    def vertido(self, t):
        cab = self.cabecera("Viscosidad y forma de verter")
        self.play(FadeIn(cab), run_time=0.4)

        izq = self.torre(centro=(-3.5, -0.45, 0), alto=4.2, ancho=2.15)
        der = self.torre(centro=(3.5, -0.45, 0), alto=4.2, ancho=2.15)
        self.play(FadeIn(izq["grupo"]), FadeIn(der["grupo"]), run_time=0.5)

        cap_izq = txt("Vertido brusco", 25, BLANCO).move_to([-3.5, -2.82, 0])
        cap_der = txt("Vertido suave por la pared", 25, BLANCO
                      ).move_to([3.5, -2.82, 0])
        self.play(FadeIn(cap_izq), FadeIn(cap_der), run_time=0.35)

        # chorro brusco (cae recto por el centro)
        chorro_izq = Line([-3.5, 2.80, 0], [-3.5, izq["arriba"] - 0.22, 0],
                          color=AGUA, stroke_width=18, stroke_opacity=0.85)
        # chorro suave (se desliza por la pared)
        chorro_der = VMobject()
        chorro_der.set_points_smoothly([
            [3.45, 2.80, 0], [2.48, 2.10, 0], [2.43, 1.70, 0],
            [2.43, der["arriba"] - 0.22, 0],
        ])
        chorro_der.set_stroke(color=AZUL_CLARO, width=14, opacity=0.85)

        self.play(Create(chorro_izq), run_time=0.6)
        self.play(
            *[Wiggle(izq["capas"][c], scale_value=1.06, rotation_angle=0.02 * TAU)
              for c in ORDEN],
            run_time=1.4,
        )
        self.play(Create(chorro_der), run_time=0.7)

        t.wait_until(C_SUAVE - 0.15)
        no = self.cruz(ROJO, 0.90).move_to([-1.95, 2.15, 0])
        ok = self.check(VERDE, 0.90).move_to([4.95, 2.15, 0])
        turb = txt("turbulencia", 21, ROJO).move_to([cap_izq.get_x(), -3.35, 0])
        calma = txt("capas nítidas", 21, VERDE).move_to([cap_der.get_x(), -3.35, 0])
        self.play(FadeIn(no, scale=1.4), FadeIn(turb), run_time=0.4)
        self.play(FadeIn(ok, scale=1.4), FadeIn(calma), run_time=0.4)

        t.wait_until(C_RECIPIENTE - 0.35)
        self.limpiar()

    # ------------------------------------------------------------------
    # BLOQUE 4 - El recipiente: frasco de vidrio vs vaso plástico
    # ------------------------------------------------------------------
    def recipiente(self, t):
        cab = self.cabecera("El recipiente también importa")
        self.play(FadeIn(cab), run_time=0.4)

        vidrio = self.torre(centro=(-3.3, -0.55, 0), alto=4.4, ancho=3.0)
        vaso = self.torre(centro=(3.4, -0.55, 0), alto=4.4, ancho=1.55)
        velo = Rectangle(width=1.62, height=4.46, stroke_width=0,
                         fill_color=BLANCO, fill_opacity=0.10).move_to([3.4, -0.55, 0])

        self.play(FadeIn(vidrio["grupo"]), FadeIn(vaso["grupo"]), FadeIn(velo),
                  run_time=0.6)
        nom_v = txt("Frasco de vidrio", 25, BLANCO).next_to(vidrio["grupo"], DOWN, buff=0.18)
        nom_p = txt("Vaso plástico", 25, BLANCO).next_to(vaso["grupo"], DOWN, buff=0.18)
        self.play(FadeIn(nom_v), FadeIn(nom_p), run_time=0.35)

        t.wait_until(C_VIDRIO - 0.15)
        marco_v = SurroundingRectangle(vidrio["grupo"], color=AZUL_CLARO,
                                       buff=0.14, stroke_width=3,
                                       corner_radius=0.18)
        v1 = txt("vidrio transparente", 23, AZUL_CLARO).move_to([-3.3, 2.45, 0])
        v2 = txt("disipa la energía del vertido", 21, BLANCO).move_to([-3.3, 2.04, 0])
        self.play(Create(marco_v), FadeIn(v1), FadeIn(v2), run_time=0.45)

        t.wait_until(C_VASO - 0.15)
        marco_p = SurroundingRectangle(VGroup(vaso["grupo"], velo), color=ROJO,
                                       buff=0.12, stroke_width=3,
                                       corner_radius=0.18)
        p1 = txt("más estrecho y translúcido", 21, ROJO).move_to([3.4, 2.45, 0])
        p2 = txt("difícil de distinguir", 21, BLANCO).move_to([3.4, 2.04, 0])
        self.play(Create(marco_p), FadeIn(p1), FadeIn(p2), run_time=0.45)

        # halo rosado arriba del vaso estrecho
        t.wait_until(C_HALO - 0.15)
        rosado = Ellipse(width=1.28, height=0.42, color=ROSA, fill_opacity=0.60,
                         stroke_width=2).move_to([3.4, vaso["arriba"] - 0.14, 0])
        et_rosa = txt("halo rosado", 20, ROSA).move_to([5.50, vaso["arriba"] - 0.12, 0])
        flecha_r = Arrow(et_rosa.get_left(), rosado.get_right() + RIGHT * 0.03,
                         color=ROSA, stroke_width=3, buff=0,
                         max_tip_length_to_length_ratio=0.30)
        self.play(FadeIn(rosado), FadeIn(et_rosa, shift=LEFT * 0.15),
                  GrowArrow(flecha_r), run_time=0.5)

        t.wait_until(C_SOLIDOS - 0.35)
        self.limpiar()

    # ------------------------------------------------------------------
    # BLOQUE 5 - Sólidos y principio de Arquímedes
    # ------------------------------------------------------------------
    def solidos(self, t):
        cab = self.cabecera("Los sólidos y el principio de Arquímedes")
        self.play(FadeIn(cab), run_time=0.4)

        tr = self.torre(centro=(-3.6, -0.55, 0), alto=5.0, ancho=2.55)
        self.play(FadeIn(tr["grupo"]), run_time=0.6)

        # ---- piezas ----
        def tornillo():
            cabeza = RoundedRectangle(corner_radius=0.03, width=0.42, height=0.15,
                                      color=GRIS, fill_color=GRIS,
                                      fill_opacity=1, stroke_width=1)
            cuerpo = Rectangle(width=0.17, height=0.44, color=GRIS,
                               fill_color=GRIS, fill_opacity=1, stroke_width=1)
            cuerpo.next_to(cabeza, DOWN, buff=0)
            punta = Triangle(color=GRIS, fill_color=GRIS, fill_opacity=1,
                             stroke_width=1).scale(0.11
                                                   ).next_to(cuerpo, DOWN, buff=-0.02)
            rosca = VGroup(*[
                Line([-0.085, y, 0], [0.085, y, 0], color=FONDO, stroke_width=2)
                for y in (-0.06, -0.16, -0.26)
            ])
            rosca.move_to(cuerpo)
            return VGroup(cabeza, cuerpo, punta, rosca)

        def almendra():
            cuerpo = Ellipse(width=0.40, height=0.56, color=ManimColor("#C06E22"),
                             fill_color=ManimColor("#C06E22"), fill_opacity=1,
                             stroke_width=2)
            surco = Line(UP * 0.19, DOWN * 0.19, color=ManimColor("#7A4413"),
                         stroke_width=2)
            return VGroup(cuerpo, surco)

        def bola():
            return Circle(radius=0.17, color=ROJO, fill_color=ROJO,
                          fill_opacity=1, stroke_width=2)

        def tapa():
            c = RoundedRectangle(corner_radius=0.05, width=0.42, height=0.20,
                                 color=BLANCO, fill_color=BLANCO,
                                 fill_opacity=1, stroke_width=2)
            hueco = Ellipse(width=0.28, height=0.10, color=GRIS,
                            fill_color=GRIS_OSC, fill_opacity=1, stroke_width=1)
            return VGroup(c, hueco)

        piezas = [
            ("Tornillo", tornillo(), C_TORNILLO, "fondo (en la miel)",
             "7.80 g/cm³", tr["abajo"] + 0.38),
            ("Almendra", almendra(), C_ALMENDRA, "jabón / agua",
             "1.05 - 1.10", tr["interfaces"]["Jabon/Agua"]),
            ("Bola", bola(), C_BOLA, "aceite / alcohol",
             "0.90 - 0.95", tr["interfaces"]["Aceite/Alcohol"]),
            ("Tapa", tapa(), C_TAPA, "superficie",
             "0.3 - 0.5 aparente", tr["arriba"] + 0.06),
        ]

        # tarjetas de la derecha
        tarjetas = []
        for i, (nombre, obj, cue, pos, dens, _y) in enumerate(piezas):
            caja = RoundedRectangle(corner_radius=0.13, width=6.1, height=0.90,
                                    color=GRIS_OSC, fill_color=GRIS_OSC,
                                    fill_opacity=1, stroke_width=2)
            caja.move_to([3.55, 2.25 - i * 1.02, 0])
            n = txt(nombre, 25, BLANCO).move_to(
                caja.get_left() + RIGHT * 0.30 + UP * 0.19, aligned_edge=LEFT)
            d = txt(dens, 21, AMARILLO).move_to(
                caja.get_right() + LEFT * 0.25 + UP * 0.19, aligned_edge=RIGHT)
            p = txt(pos, 18, GRIS).move_to(
                caja.get_left() + RIGHT * 0.30 + DOWN * 0.21, aligned_edge=LEFT)
            tarjetas.append(VGroup(caja, n, d, p))

        # ---- animación de cada sólido ----
        for i, (nombre, obj, cue, pos, dens, y_destino) in enumerate(piezas):
            t.wait_until(cue - 0.25)
            obj.move_to([-3.6, 2.50, 0])
            self.play(FadeIn(obj), FadeIn(tarjetas[i], shift=LEFT * 0.2), run_time=0.4)
            self.play(obj.animate.move_to([-3.6, y_destino, 0]),
                      run_time=1.1, rate_func=smooth)
            if nombre == "Almendra":
                t.wait_until(C_ALMENDRA_EQ - 0.15)
                ec = txt("peso = empuje + viscosidad", 23, VERDE).move_to([3.55, -2.00, 0])
                self.play(FadeIn(ec, shift=UP * 0.15), run_time=0.4)

        t.wait_until(C_TAPA_FLOTA - 0.15)
        flota = txt("densidad aparente más baja: FLOTA", 23, VERDE
                    ).move_to([3.55, -2.55, 0])
        self.play(FadeIn(flota, shift=UP * 0.15), run_time=0.4)

        t.wait_until(C_CONCLUSION - 0.35)
        self.limpiar()

    # ------------------------------------------------------------------
    # BLOQUE 6 - Conclusiones y mejoras
    # ------------------------------------------------------------------
    def cierre(self, t):
        cab = self.cabecera("Conclusiones", VERDE)
        self.play(FadeIn(cab), run_time=0.4)

        items = [
            ("varias capas líquidas en equilibrio", C_CONCLUSION + 0.6),
            ("respetando el orden de densidades", C_ORDEN - 0.1),
            ("vertido lento por la pared", C_APOLAR - 0.1),
            ("capa apolar intermedia (aceite)", C_APOLAR + 1.7),
            ("tiempo, miscibilidad y envase", C_TIEMPO - 0.1),
        ]
        filas = VGroup()
        for i, (texto, cue) in enumerate(items):
            caja = RoundedRectangle(corner_radius=0.12, width=10.3, height=0.86,
                                    color=GRIS_OSC, fill_color=GRIS_OSC,
                                    fill_opacity=1, stroke_width=2)
            caja.move_to([0.15, 2.42 - i * 1.18, 0])
            et = txt(texto, 27, BLANCO).move_to(
                caja.get_left() + RIGHT * 1.00, aligned_edge=LEFT)
            filas.add(VGroup(caja, et))

        for i, (texto, cue) in enumerate(items):
            t.wait_until(cue - 0.15)
            marca = self.check(VERDE, 0.85).move_to(
                filas[i][0].get_left() + RIGHT * 0.45)
            self.play(FadeIn(filas[i], shift=RIGHT * 0.2),
                      FadeIn(marca, scale=1.5), run_time=0.45)
            filas[i].add(marca)

        # ---- panel de mejoras ----
        t.wait_until(C_MEJORAS - 0.35)
        self.play(FadeOut(filas), FadeOut(cab), run_time=0.35)
        cab2 = self.cabecera("Para mejorar la próxima prueba", AZUL)
        self.play(FadeIn(cab2), run_time=0.4)

        mejoras = [
            ("Balanza: medir masas exactas", C_MEJORAS + 0.4),
            ("Probeta graduada: espesor de cada capa", C_GRADUADOS - 0.1),
            ("Pipeta: verter el alcohol con precisión", C_GRADUADOS + 1.6),
        ]
        tarjetas = VGroup()
        for i, (texto, cue) in enumerate(mejoras):
            caja = RoundedRectangle(corner_radius=0.12, width=10.3, height=0.92,
                                    color=AZUL, fill_color=AZUL,
                                    fill_opacity=0.16, stroke_width=2)
            caja.move_to([0.15, 1.80 - i * 1.22, 0])
            punto = Dot(radius=0.09, color=AZUL_CLARO).move_to(
                caja.get_left() + RIGHT * 0.45)
            tarjetas.add(VGroup(caja, punto, txt(texto, 27, BLANCO).move_to(
                caja.get_center() + RIGHT * 0.15)))

        for i, (texto, cue) in enumerate(mejoras):
            t.wait_until(cue - 0.15)
            self.play(FadeIn(tarjetas[i], shift=UP * 0.2), run_time=0.45)

        t.wait_until(C_DENSIDADES - 0.1)
        nota = txt("así se calculan densidades y grosores reales", 24, GRIS
                   ).move_to([0.15, -2.30, 0])
        self.play(FadeIn(nota, shift=UP * 0.15), run_time=0.4)

        # ---- tarjeta final ----
        t.wait_until(C_FINAL + 0.15)
        self.limpiar(run_time=0.4)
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
            self.esquema(t)
            self.polaridad(t)
            self.vertido(t)
            self.recipiente(t)
            self.solidos(t)
            self.cierre(t)
