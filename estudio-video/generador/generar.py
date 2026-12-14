# -*- coding: utf-8 -*-
"""
Convierte historia.json en una escena Manim sincronizada (escena.py).

Uso:
    python generar.py
    python generar.py --historia historia.json --salida escena.py --clase Video

El JSON solo describe bloques y textos; este programa escribe el codigo Manim
con los helpers probados. Si un bloque no existe en la biblioteca, se detiene
con un mensaje claro.
"""
import argparse
import json
import os
import sys
import wave

from bloques import EMISORES

CABECERA = '''# -*- coding: utf-8 -*-
# ---------------------------------------------------------------------------
# Generado por estudio-video/generador/generar.py
# No edites este archivo a mano si puedes volver a generar desde historia.json.
# ---------------------------------------------------------------------------
import os
import wave
from contextlib import contextmanager

from manim import *

BASE = os.path.dirname(os.path.abspath(__file__))
'''

PALETA = '''
FONDO = ManimColor("#0B0A14")
BLANCO = ManimColor("#F7F7FB")
GRIS = ManimColor("#9AA0B4")
AZUL = ManimColor("#0B5DC0")
AZUL_CLARO = ManimColor("#7FD4FF")
VERDE = ManimColor("#3EE07F")
ROJO = ManimColor("#FF4C6A")
AMARILLO = ManimColor("#FFD93D")
GRIS_OSC = ManimColor("#1B1A2A")
'''

AYUDAS = '''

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
'''

CLASE_BASE = '''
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
'''

CONSTRUCT = '''
    # ------------------------------------------------------------------
    def construct(self):
        self.camera.background_color = FONDO
        with self.reproducir_audio(AUDIO) as t:
{llamadas}
'''


def indentar(lineas, espacios=8):
    prefijo = " " * espacios
    salida = []
    for linea in lineas:
        for sub in str(linea).split("\n"):
            salida.append(prefijo + sub if sub.strip() else "")
    return "\n".join(salida)


def ruta_audio(valor):
    valor = str(valor).replace("\\", "/")
    if os.path.isabs(valor):
        return "AUDIO = " + json.dumps(valor, ensure_ascii=False)
    partes = [p for p in valor.split("/") if p]
    args = ", ".join(json.dumps(p, ensure_ascii=False) for p in partes)
    return "AUDIO = os.path.join(BASE, " + args + ")"


def duracion_wav(ruta):
    try:
        with wave.open(ruta, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return None


def validar_historia(ruta):
    ruta = os.path.abspath(ruta)
    if not os.path.isfile(ruta):
        print(f"FALLO: no existe {ruta}")
        return 1
    try:
        with open(ruta, encoding="utf-8") as f:
            historia = json.load(f)
    except json.JSONDecodeError as exc:
        print(f"FALLO: JSON inválido en {ruta}: {exc}")
        return 1
    if not isinstance(historia, dict):
        print("FALLO: historia.json debe ser un objeto.")
        return 1
    bloques = historia.get("bloques")
    if not isinstance(bloques, list) or not bloques:
        print("FALLO: bloques debe ser una lista no vacía.")
        return 1

    errores = []
    avisos = []
    anterior = -1.0
    for index, bloque in enumerate(bloques, start=1):
        if not isinstance(bloque, dict):
            errores.append(f"bloque {index}: debe ser un objeto")
            continue
        tipo = bloque.get("tipo")
        if tipo not in EMISORES:
            errores.append(f"bloque {index}: tipo desconocido '{tipo}'")
            continue
        try:
            inicio = float(bloque["inicio"])
        except (KeyError, TypeError, ValueError):
            errores.append(f"bloque {index}: falta inicio numérico")
            continue
        if inicio <= anterior:
            errores.append(f"bloque {index}: inicio debe ser creciente")
        anterior = inicio

        for key in ("titulo", "texto", "cabecera", "codigo"):
            if key in bloque and isinstance(bloque[key], str) and not bloque[key].strip():
                errores.append(f"bloque {index}: '{key}' no puede estar vacío")

        if tipo == "linea_tiempo":
            if not isinstance(bloque.get("hitos"), list) or not bloque["hitos"]:
                errores.append(f"bloque {index}: linea_tiempo requiere hitos no vacíos")
        elif tipo == "codigo":
            if not isinstance(bloque.get("codigo"), str) or not bloque["codigo"].strip():
                errores.append(f"bloque {index}: codigo requiere texto no vacío")
            rangos = bloque.get("rangos", [])
            if not isinstance(rangos, list):
                errores.append(f"bloque {index}: rangos debe ser una lista")
        elif tipo == "grafica":
            datos = bloque.get("valores") or bloque.get("datos")
            if not isinstance(datos, list) or not datos:
                errores.append(f"bloque {index}: grafica requiere valores/datos no vacíos")
            else:
                for dato_index, dato in enumerate(datos, start=1):
                    if not isinstance(dato, dict) or "valor" not in dato:
                        errores.append(f"bloque {index}: dato {dato_index} requiere valor")
        elif tipo == "diagrama":
            nodos = bloque.get("nodos")
            flechas = bloque.get("flechas") or bloque.get("edges")
            if not isinstance(nodos, list) or not nodos:
                errores.append(f"bloque {index}: diagrama requiere nodos no vacíos")
            if flechas is not None and not isinstance(flechas, list):
                errores.append(f"bloque {index}: flechas/edges debe ser una lista")

    audio = historia.get("audio")
    if audio:
        base = os.path.dirname(ruta)
        audio_path = audio if os.path.isabs(str(audio)) else os.path.join(base, str(audio).replace("/", os.sep))
        duracion = duracion_wav(audio_path)
        if duracion is not None:
            ultimo = max((float(b["inicio"]) for b in bloques if isinstance(b, dict) and isinstance(b.get("inicio"), (int, float))), default=0)
            if ultimo > duracion:
                avisos.append(f"el último bloque empieza en {ultimo:.2f} s; el audio dura {duracion:.2f} s")
        else:
            avisos.append("no se pudo leer la duración del WAV; se omite la comprobación temporal")

    if errores:
        print("FALLOS:")
        for error in errores:
            print("  - " + error)
        return 1
    print(f"OK: {ruta}")
    print(f"Bloques: {len(bloques)}")
    for aviso in avisos:
        print("  AVISO: " + aviso)
    return 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--historia", default="historia.json")
    p.add_argument("--salida", default="escena.py")
    p.add_argument("--clase", default=None)
    p.add_argument("--validar", action="store_true",
                   help="Solo valida historia.json y no genera escena.py")
    args = p.parse_args()

    if not os.path.exists(args.historia):
        print(f"FALLO: no existe {args.historia}")
        return 1
    if args.validar:
        return validar_historia(args.historia)

    with open(args.historia, encoding="utf-8") as f:
        historia = json.load(f)

    bloques = historia.get("bloques") or []
    if not bloques:
        print("FALLO: historia.json no tiene bloques.")
        return 1

    clase = args.clase or historia.get("clase") or "Video"
    audio = historia.get("audio", "audios/narracion.wav")

    # --- validaciones ---
    errores, avisos = [], []
    anterior = -1.0
    for i, b in enumerate(bloques, 1):
        tipo = b.get("tipo")
        if tipo not in EMISORES:
            errores.append(f"bloque {i}: tipo desconocido '{tipo}' "
                           f"(validos: {', '.join(EMISORES)})")
            continue
        try:
            inicio = float(b["inicio"])
        except (KeyError, TypeError, ValueError):
            errores.append(f"bloque {i}: falta 'inicio' numerico")
            continue
        if inicio <= anterior:
            errores.append(f"bloque {i}: 'inicio' debe ser creciente "
                           f"({inicio} <= {anterior})")
        anterior = inicio

    dur = None
    if audio:
        base_historia = os.path.dirname(os.path.abspath(args.historia))
        ruta_audio_abs = audio if os.path.isabs(str(audio)) else os.path.join(
            base_historia, str(audio).replace("\\", "/").replace("/", os.sep))
        dur = duracion_wav(ruta_audio_abs)

    # --- cues internos dentro de su bloque ---
    def cues_de(bloque):
        encontrados = []

        def recorrer(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k in ("en", "etiquetas_en", "nota_en") and isinstance(v, (int, float)):
                        encontrados.append((k, float(v)))
                    else:
                        recorrer(v)
            elif isinstance(obj, list):
                for x in obj:
                    recorrer(x)

        recorrer(bloque)
        return encontrados

    for i, b in enumerate(bloques):
        if b.get("tipo") not in EMISORES:
            continue
        inicio = float(b["inicio"])
        siguiente = float(bloques[i + 1]["inicio"]) if i + 1 < len(bloques) else None
        for nombre, valor in cues_de(b):
            if valor < inicio - 0.05:
                avisos.append(f"bloque {i + 1}: '{nombre}'={valor:.2f} es anterior "
                              f"al inicio {inicio:.2f}")
            if siguiente is not None and valor > siguiente - 0.10:
                avisos.append(f"bloque {i + 1}: '{nombre}'={valor:.2f} cae en el "
                              f"siguiente bloque ({siguiente:.2f})")
    if dur:
        ultimo = max(float(b.get("inicio", 0)) for b in bloques)
        if ultimo > dur:
            avisos.append(f"el ultimo bloque empieza en {ultimo:.2f} s "
                          f"pero el audio dura {dur:.2f} s")
    if bloques and float(bloques[0].get("inicio", 0)) > 0.5:
        avisos.append("el primer bloque no empieza en 0; el audio arrancara en silencio")

    if errores:
        print("FALLOS:")
        for e in errores:
            print("  - " + e)
        return 1

    # --- metodos ---
    metodos = []
    for i, b in enumerate(bloques, 1):
        tipo = b["tipo"]
        siguiente = float(bloques[i]["inicio"]) if i < len(bloques) else None
        cuerpo = EMISORES[tipo](b, i, siguiente)
        firma = f"    def bloque_{i}_{tipo}(self, t):"
        metodos.append(firma + "\n" + indentar(cuerpo))

    # --- construct ---
    llamadas = []
    for i, b in enumerate(bloques, 1):
        llamadas.append(f"            self.bloque_{i}_{b['tipo']}(t)")
        if i < len(bloques):
            fin = float(bloques[i]["inicio"])
            llamadas.append(f"            t.wait_until({fin:.3f} - 0.35)")
            llamadas.append("            self.limpiar()")
    construct = CONSTRUCT.format(llamadas="\n".join(llamadas))

    codigo = CABECERA
    codigo += ruta_audio(audio) + "\n"
    codigo += PALETA + AYUDAS
    codigo += "\n\nclass " + clase + "(Scene):\n"
    codigo += CLASE_BASE
    codigo += "\n\n" + "\n\n".join(metodos)
    codigo += "\n" + construct

    with open(args.salida, "w", encoding="utf-8") as f:
        f.write(codigo)

    print(f"Escena generada: {args.salida}  (clase {clase})")
    print(f"Bloques: {len(bloques)}")
    for i, b in enumerate(bloques, 1):
        print(f"  {i}. {b['tipo']:<12} inicio {float(b['inicio']):7.2f} s")
    if dur:
        print(f"Audio: {dur:.2f} s")
    for a in avisos:
        print("  AVISO: " + a)
    print("\nSiguiente:")
    print(f"  python -m py_compile {args.salida}")
    print(f"  powershell -ExecutionPolicy Bypass -File .\\render.ps1 -Escena {clase} -Calidad l")
    return 0


if __name__ == "__main__":
    sys.exit(main())
