# -*- coding: utf-8 -*-
"""
Biblioteca de bloques para generar escenas Manim a partir de historia.json.

Cada funcion `emitir_*` recibe el bloque (dict), su indice y el inicio del
siguiente bloque; devuelve una lista de lineas de codigo Python (sin indentar)
que se insertan en el metodo correspondiente de la escena.
"""
import json


def q(valor):
    """Devuelve un literal de cadena valido en Python y JSON."""
    return json.dumps(str(valor), ensure_ascii=False)


def _json(valor):
    return json.dumps(valor, ensure_ascii=False, indent=4)


TITULO = {
    "tipo": "titulo",
    "inicio": 0.0,
    "titulo": "Explicaciones",
    "titulo2": "y conclusiones",
    "pie": "Parte 4  ·  Torre de densidades",
}

CAPAS_EJEMPLO = [
    {"nombre": "Miel", "etiqueta": "Miel", "densidad": "1.42",
     "color": "#8A4B12", "alto": 1.50},
    {"nombre": "Jabon", "etiqueta": "Jabón líquido", "densidad": "1.06",
     "color": "#1FA53C", "alto": 1.12},
    {"nombre": "Agua", "etiqueta": "Agua roja", "densidad": "1.00",
     "color": "#E01B24", "alto": 0.95},
    {"nombre": "Aceite", "etiqueta": "Aceite", "densidad": "0.92",
     "color": "#F2CF00", "alto": 0.95},
    {"nombre": "Alcohol", "etiqueta": "Alcohol", "densidad": "0.86",
     "color": "#BFE6F7", "alto": 0.82},
]


def emitir_titulo(b, i, siguiente):
    L = []
    L.append("globo = Circle(radius=2.2, color=AZUL, fill_opacity=0.10, "
             "stroke_width=0).move_to([0, 0.4, 0])")
    L.append(f"titulo = txt({q(b.get('titulo', 'Título'))}, 60, BLANCO)")
    tiene2 = bool(b.get("titulo2"))
    if tiene2:
        L.append(f"titulo2 = txt({q(b['titulo2'])}, 60, AZUL_CLARO)")
        L.append("bloque = VGroup(titulo, titulo2).arrange(DOWN, buff=0.18).move_to([0, 0.55, 0])")
    else:
        L.append("bloque = VGroup(titulo).move_to([0, 0.55, 0])")
    L.append("linea = Line(LEFT * 2.6, RIGHT * 2.6, color=AZUL, "
             "stroke_width=6).next_to(bloque, DOWN, buff=0.35)")
    L.append(f"sub = txt({q(b.get('pie', ''))}, 30, GRIS).next_to(linea, DOWN, buff=0.30)")
    L.append("self.play(GrowFromCenter(globo), run_time=0.7)")
    L.append("self.play(FadeIn(titulo, shift=UP * 0.3), run_time=0.5)")
    if tiene2:
        L.append("self.play(FadeIn(titulo2, shift=UP * 0.3), run_time=0.5)")
    L.append("self.play(Create(linea), FadeIn(sub, shift=UP * 0.15), run_time=0.5)")
    return L


def emitir_capas(b, i, siguiente):
    capas = b.get("capas") or CAPAS_EJEMPLO
    etiquetas_en = float(b.get("etiquetas_en", b["inicio"] + 6.0))
    paso = float(b.get("paso", 1.1))
    x_torre = float(b.get("x_torre", -4.35))
    y_torre = float(b.get("y_torre", -0.45))
    alto = float(b.get("alto_torre", 5.15))
    ancho = float(b.get("ancho_torre", 2.75))
    foto = b.get("foto")

    capas_json = _json(capas)
    L = []
    L.append(f"cab = self.cabecera({q(b.get('cabecera', 'El esquema'))})")
    L.append("capas = " + capas_json.replace("\n", "\n"))
    L.append(f"t_ = torre(capas, centro=({x_torre}, {y_torre}, 0), "
             f"alto={alto}, ancho={ancho})")
    L.append("self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.45)")
    L.append("self.play(Create(t_['borde']), run_time=0.5)")
    L.append("self.play(*[GrowFromEdge(t_['capas'][c['nombre']], DOWN) "
             "for c in capas], run_time=1.2)")
    L.append(f"menos = txt({q(b.get('menos', '↑ menos denso'))}, 19, GRIS"
             f").move_to([{x_torre}, 2.35, 0])")
    L.append(f"mas = txt({q(b.get('mas', 'más denso ↓'))}, 19, GRIS"
             f").move_to([{x_torre}, -3.42, 0])")
    L.append("self.play(FadeIn(menos), FadeIn(mas), run_time=0.4)")
    L.append("")
    if foto:
        L.append(f"foto_path = os.path.join(BASE, {q(foto)})")
        L.append("if os.path.exists(foto_path):")
        L.append("    foto = ImageMobject(foto_path)")
        L.append(f"    foto.height = {float(b.get('foto_altura', 3.7))}")
        L.append("    foto.move_to([3.30, -0.50, 0])")
        L.append("    marco = SurroundingRectangle(foto, color=BLANCO, buff=0.05, stroke_width=3)")
        L.append(f"    pie = txt({q(b.get('pie_foto', 'Registro del experimento'))}, 22, GRIS"
                 ").next_to(marco, DOWN, buff=0.15)")
        L.append("    self.play(FadeIn(foto, shift=LEFT * 0.25), Create(marco), "
                 "FadeIn(pie), run_time=0.6)")
    L.append(f"t.wait_until({etiquetas_en:.3f} - 0.35)")
    if foto:
        L.append("if os.path.exists(foto_path):")
        L.append("    self.play(FadeOut(foto), FadeOut(marco), FadeOut(pie), run_time=0.35)")
    L.append(f"unidad = txt({q(b.get('unidad', 'densidad  (g/cm³)'))}, 19, GRIS"
             ").move_to([2.10, 2.10, 0])")
    L.append("self.play(FadeIn(unidad), run_time=0.3)")
    L.append("")
    L.append("for i, c in enumerate(capas):")
    L.append(f"    t.wait_until({etiquetas_en:.3f} + 0.20 + {paso} * i)")
    L.append("    caja = RoundedRectangle(corner_radius=0.13, width=3.6, height=0.58,")
    L.append("                            color=ManimColor(c['color']), "
             "fill_color=ManimColor(c['color']),")
    L.append("                            fill_opacity=0.26, stroke_width=3)")
    L.append("    nombre = c.get('etiqueta', c['nombre'])")
    L.append("    et = txt(nombre + '   ' + c['densidad'], 23, BLANCO)")
    L.append("    fila = VGroup(caja, et).move_to([1.95, t_['ys'][c['nombre']], 0])")
    L.append("    flecha = Arrow([0.10, t_['ys'][c['nombre']], 0],")
    L.append(f"                   [{x_torre} + {ancho} / 2.0 + 0.06, "
             "t_['ys'][c['nombre']], 0],")
    L.append("                   color=ManimColor(c['color']), stroke_width=4, buff=0,")
    L.append("                   max_tip_length_to_length_ratio=0.14)")
    L.append("    brillo = SurroundingRectangle(t_['capas'][c['nombre']], "
             "color=BLANCO, buff=0.015, stroke_width=3)")
    L.append("    self.play(FadeIn(fila, shift=LEFT * 0.20), GrowArrow(flecha), "
             "Create(brillo), run_time=0.40)")
    L.append("    self.play(FadeOut(brillo), run_time=0.18)")
    return L


def emitir_dos_paneles(b, i, siguiente):
    paneles = []
    for lado, x in (("izquierda", -3.2), ("derecha", 3.2)):
        p = b.get(lado) or {}
        paneles.append({
            "x": x,
            "titulo": p.get("titulo", ""),
            "color": p.get("color", "#7FD4FF"),
            "lineas": p.get("lineas", []),
            "icono": p.get("icono", ""),
            "en": float(p.get("en", b["inicio"] + (1.0 if lado == "izquierda" else 3.0))),
        })

    sello = b.get("sello")
    L = []
    L.append(f"cab = self.cabecera({q(b.get('cabecera', 'Dos ideas'))})")
    L.append("self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.4)")
    L.append("paneles = " + _json(paneles).replace("\n", "\n"))
    L.append("for p in paneles:")
    L.append("    t.wait_until(p['en'] - 0.2)")
    L.append("    panel = RoundedRectangle(corner_radius=0.16, width=5.4, height=2.8,")
    L.append("                             color=ManimColor(p['color']), "
             "fill_color=ManimColor(p['color']),")
    L.append("                             fill_opacity=0.08, stroke_width=3"
             ").move_to([p['x'], -1.0, 0])")
    L.append("    titulo_p = txt(p['titulo'], 28, ManimColor(p['color'])"
             ").move_to([p['x'], 0.10, 0])")
    L.append("    lineas_p = VGroup(*[txt(linea, 22, BLANCO) for linea in p['lineas']]"
             ").arrange(DOWN, buff=0.24).move_to([p['x'], -0.85, 0])")
    L.append("    self.play(FadeIn(panel), FadeIn(titulo_p), FadeIn(lineas_p), run_time=0.45)")
    L.append("    if p['icono'] == 'check':")
    L.append("        icono = self.check(VERDE, 0.9).move_to([p['x'], 1.15, 0])")
    L.append("        self.play(FadeIn(icono, scale=1.4), run_time=0.35)")
    L.append("    elif p['icono'] == 'cruz':")
    L.append("        icono = self.cruz(ROJO, 0.9).move_to([p['x'], 1.15, 0])")
    L.append("        self.play(FadeIn(icono, scale=1.4), run_time=0.35)")
    if sello:
        L.append("")
        L.append(f"t.wait_until({float(sello.get('en', b['inicio'] + 8.0)):.3f} - 0.2)")
        L.append("caja_s = RoundedRectangle(corner_radius=0.10, width=3.4, height=0.72,")
        L.append(f"                          color={_color(sello.get('color', '#FF4C6A'))}, "
                 f"fill_color={_color(sello.get('color', '#FF4C6A'))},")
        L.append("                          fill_opacity=0.14, stroke_width=3"
                 ").move_to([0, -3.0, 0]).rotate(-0.04)")
        L.append(f"texto_s = txt({q(sello.get('texto', 'TEMPORAL'))}, 26, "
                 f"{_color(sello.get('color', '#FF4C6A'))}).move_to(caja_s).rotate(-0.04)")
        L.append("self.play(FadeIn(caja_s, scale=1.1), FadeIn(texto_s, scale=1.1), run_time=0.4)")
    return L


def _color(hexadecimal):
    return f"ManimColor({q(hexadecimal)})"


def emitir_tarjetas(b, i, siguiente):
    filas = b.get("filas") or []
    nota = b.get("nota")
    L = []
    L.append(f"cab = self.cabecera({q(b.get('cabecera', 'Datos'))})")
    L.append("self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.4)")
    L.append("filas = " + _json(filas).replace("\n", "\n"))
    L.append("for i, r in enumerate(filas):")
    L.append("    t.wait_until(r['en'] - 0.2)")
    L.append("    y = 2.0 - i * 1.15")
    L.append("    caja = RoundedRectangle(corner_radius=0.12, width=11.4, height=0.95,")
    L.append("                            color=GRIS_OSC, fill_color=GRIS_OSC, "
             "fill_opacity=1, stroke_width=2")
    L.append("                            ).move_to([0.15, y, 0])")
    L.append("    nombre = txt(r['texto'], 27, BLANCO).move_to("
             "[caja.get_left()[0] + 0.35, y + 0.17, 0], aligned_edge=LEFT)")
    L.append("    detalle = txt(r.get('detalle', ''), 19, GRIS).move_to("
             "[caja.get_left()[0] + 0.35, y - 0.22, 0], aligned_edge=LEFT)")
    L.append("    valor = txt(r['valor'], 25, ManimColor(r.get('color', '#FFD93D'))).move_to("
             "[caja.get_right()[0] - 0.35, y, 0], aligned_edge=RIGHT)")
    L.append("    self.play(FadeIn(caja, shift=RIGHT * 0.15), FadeIn(nombre), "
             "FadeIn(detalle), FadeIn(valor), run_time=0.45)")
    if nota:
        L.append("")
        L.append(f"t.wait_until({float(b.get('nota_en', b['inicio'] + 12.0)):.3f} - 0.15)")
        L.append(f"nota = txt({q(nota)}, 24, GRIS).move_to([0.15, -2.55, 0])")
        L.append("self.play(FadeIn(nota, shift=UP * 0.15), run_time=0.4)")
    return L


def emitir_checks(b, i, siguiente):
    items = b.get("items") or []
    mejoras = b.get("mejoras") or {}
    L = []
    L.append(f"cab = self.cabecera({q(b.get('cabecera', 'Conclusiones'))}, VERDE)")
    L.append("self.play(FadeIn(cab), run_time=0.4)")
    L.append("items = " + _json(items).replace("\n", "\n"))
    L.append("for i, it in enumerate(items):")
    L.append("    t.wait_until(it['en'] - 0.15)")
    L.append("    y = 2.35 - i * 1.15")
    L.append("    caja = RoundedRectangle(corner_radius=0.12, width=10.6, height=0.86,")
    L.append("                            color=GRIS_OSC, fill_color=GRIS_OSC, "
             "fill_opacity=1, stroke_width=2")
    L.append("                            ).move_to([0.15, y, 0])")
    L.append("    marca = self.check(VERDE, 0.85).move_to("
             "[caja.get_left()[0] + 0.45, y, 0])")
    L.append("    et = txt(it['texto'], 26, BLANCO).move_to("
             "[caja.get_left()[0] + 1.05, y, 0], aligned_edge=LEFT)")
    L.append("    self.play(FadeIn(caja, shift=RIGHT * 0.2), FadeIn(marca, scale=1.5), "
             "FadeIn(et), run_time=0.45)")

    if mejoras:
        m_items = mejoras.get("items") or []
        L.append("")
        L.append(f"t.wait_until({float(mejoras.get('en', b['inicio'] + 18.0)):.3f} - 0.5)")
        L.append("self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.35)")
        L.append(f"cab2 = self.cabecera({q(mejoras.get('cabecera', 'Para mejorar'))}, AZUL)")
        L.append("self.play(FadeIn(cab2), run_time=0.4)")
        L.append("mejoras = " + _json(m_items).replace("\n", "\n"))
        L.append("for i, it in enumerate(mejoras):")
        L.append("    t.wait_until(it['en'] - 0.15)")
        L.append("    y = 1.75 - i * 1.20")
        L.append("    caja = RoundedRectangle(corner_radius=0.12, width=10.6, height=0.92,")
        L.append("                            color=AZUL, fill_color=AZUL, "
                 "fill_opacity=0.16, stroke_width=2")
        L.append("                            ).move_to([0.15, y, 0])")
        L.append("    punto = Dot(radius=0.09, color=AZUL_CLARO).move_to("
                 "[caja.get_left()[0] + 0.45, y, 0])")
        L.append("    et = txt(it['texto'], 26, BLANCO).move_to("
                 "[caja.get_center()[0] + 0.15, y, 0])")
        L.append("    self.play(FadeIn(caja, shift=UP * 0.2), FadeIn(punto), "
                 "FadeIn(et), run_time=0.45)")
        if mejoras.get("nota"):
            L.append("")
            L.append(f"t.wait_until({float(mejoras.get('nota_en', b['inicio'] + 25.0)):.3f} - 0.1)")
            L.append(f"nota = txt({q(mejoras['nota'])}, 24, GRIS).move_to([0.15, -2.30, 0])")
            L.append("self.play(FadeIn(nota, shift=UP * 0.15), run_time=0.4)")
    return L


def emitir_cierre(b, i, siguiente):
    L = []
    L.append("self.limpiar(run_time=0.4)")
    L.append("globo = Circle(radius=2.4, color=VERDE, fill_opacity=0.10, stroke_width=0)")
    L.append(f"gracias = txt({q(b.get('texto', 'Gracias'))}, 66, BLANCO)")
    L.append(f"equipo = txt({q(b.get('subtexto', 'Grupo Lambda  ·  Ingeniería Aplicada'))}, "
             "28, VERDE)")
    L.append("todo = VGroup(gracias, equipo).arrange(DOWN, buff=0.35)")
    L.append("self.play(GrowFromCenter(globo), FadeIn(todo, shift=UP * 0.25), run_time=0.8)")
    L.append(f"self.wait({float(b.get('espera', 2.4))})")
    return L


def emitir_linea_tiempo(b, i, siguiente):
    hitos = b.get("hitos") or []
    inicio = float(b.get("inicio", 0))
    L = []
    L.append(f"cab = self.cabecera({q(b.get('cabecera', 'Línea de tiempo'))})")
    L.append("self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.4)")
    L.append("hitos = " + _json(hitos).replace("\n", "\n"))
    L.append("eje = Line(LEFT * 5.4, RIGHT * 5.4, color=GRIS, stroke_width=5).move_to([0, -1.0, 0])")
    L.append("self.play(Create(eje), run_time=0.5)")
    L.append("for k, hito in enumerate(hitos):")
    L.append(f"    t.wait_until(float(hito.get('en', {inicio:.3f})) - 0.18)")
    L.append("    x = -5.4 + k * (10.8 / max(1, len(hitos) - 1))")
    L.append("    punto = Dot(point=[x, -1.0, 0], radius=0.12, color=ManimColor(hito.get('color', '#7FD4FF')))")
    L.append("    etiqueta = txt(str(hito.get('fecha', '')), 20, BLANCO).next_to(punto, UP, buff=0.25)")
    L.append("    nombre = txt(str(hito.get('etiqueta', '')), 19, GRIS).next_to(punto, DOWN, buff=0.25)")
    L.append("    self.play(GrowFromCenter(punto), FadeIn(etiqueta), FadeIn(nombre), run_time=0.45)")
    L.append("    self.play(Indicate(punto, color=ManimColor(hito.get('color', '#7FD4FF')), scale_factor=1.6), run_time=0.35)")
    return L


def emitir_codigo(b, i, siguiente):
    codigo = str(b.get("codigo", "")).replace("\r\n", "\n")
    rangos = b.get("rangos") or []
    inicio = float(b.get("inicio", 0))
    L = []
    L.append(f"cab = self.cabecera({q(b.get('cabecera', 'Código'))})")
    L.append("self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.4)")
    L.append("codigo = " + q(codigo))
    L.append("lineas = codigo.split('\\n')")
    L.append("bloque = VGroup(*[Text(linea if linea else ' ', font='Consolas', font_size=22, color=BLANCO).scale(0.78) for linea in lineas]).arrange(DOWN, aligned_edge=LEFT, buff=0.16).move_to([-0.8, -0.35, 0])")
    L.append("fondo = SurroundingRectangle(bloque, buff=0.32, color=GRIS_OSC, fill_color=GRIS_OSC, fill_opacity=1, stroke_width=2)")
    L.append("self.play(FadeIn(fondo), FadeIn(bloque, shift=RIGHT * 0.2), run_time=0.55)")
    L.append("rangos = " + _json(rangos).replace("\n", "\n"))
    L.append("for rango in rangos:")
    L.append(f"    t.wait_until(float(rango.get('en', {inicio:.3f})) - 0.15)")
    L.append("    desde = max(0, int(rango.get('desde', 1)) - 1)")
    L.append("    hasta = min(len(bloque), int(rango.get('hasta', desde + 1)))")
    L.append("    resaltado = VGroup(*bloque[desde:hasta])")
    L.append("    rect = SurroundingRectangle(resaltado, buff=0.12, color=ManimColor(rango.get('color', '#FFD93D')), stroke_width=5)")
    L.append("    self.play(Create(rect), Indicate(resaltado, color=ManimColor(rango.get('color', '#FFD93D'))), run_time=0.45)")
    L.append("    self.play(FadeOut(rect), run_time=0.20)")
    return L


def emitir_grafica(b, i, siguiente):
    valores = b.get("valores") or b.get("datos") or []
    inicio = float(b.get("inicio", 0))
    L = []
    L.append(f"cab = self.cabecera({q(b.get('cabecera', 'Comparativa'))})")
    L.append("self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.4)")
    L.append("datos = " + _json(valores).replace("\n", "\n"))
    L.append("maximo = max([float(d['valor']) for d in datos] or [1])")
    L.append("n_barras = max(1, len(datos))")
    L.append("ancho_disp = min(2.2, 9.6 / n_barras)")
    L.append("ancho_barra = min(1.15, ancho_disp * 0.65)")
    L.append("barras = VGroup()")
    L.append("for i, dato in enumerate(datos):")
    L.append("    x = (i - (n_barras - 1) / 2.0) * ancho_disp")
    L.append("    altura = 4.5 * float(dato['valor']) / maximo")
    L.append("    barra = Rectangle(width=ancho_barra, height=max(0.08, altura),")
    L.append("                       color=ManimColor(dato.get('color', '#7FD4FF')),")
    L.append("                       fill_color=ManimColor(dato.get('color', '#7FD4FF')), fill_opacity=0.75,")
    L.append("                       stroke_width=2).move_to([x, -2.8 + altura / 2.0, 0])")
    L.append("    etiqueta = txt(str(dato.get('etiqueta', dato.get('label', ''))), 18, BLANCO).next_to(barra, DOWN, buff=0.18)")
    L.append("    valor = txt(str(dato['valor']), 20, BLANCO).next_to(barra, UP, buff=0.12)")
    L.append("    barr = VGroup(barra, etiqueta, valor)")
    L.append("    barras.add(barr)")
    L.append(f"    t.wait_until(float(dato.get('en', {inicio:.3f})) - 0.15)")
    L.append("    self.play(GrowFromEdge(barra, DOWN), FadeIn(etiqueta), FadeIn(valor), run_time=0.55)")
    return L


def emitir_diagrama(b, i, siguiente):
    nodos = b.get("nodos") or []
    flechas = b.get("flechas") or b.get("edges") or []
    inicio = float(b.get("inicio", 0))
    L = []
    L.append(f"cab = self.cabecera({q(b.get('cabecera', 'Diagrama'))})")
    L.append("self.play(FadeIn(cab, shift=DOWN * 0.2), run_time=0.4)")
    L.append("nodos = " + _json(nodos).replace("\n", "\n"))
    L.append("objetos = {}")
    L.append("for nodo in nodos:")
    L.append("    ancho_n = float(nodo.get('ancho', 2.5))")
    L.append("    caja = RoundedRectangle(corner_radius=0.14, width=ancho_n, height=float(nodo.get('alto', 0.75)),")
    L.append("                             color=ManimColor(nodo.get('color', '#7FD4FF')),")
    L.append("                             fill_color=ManimColor(nodo.get('color', '#7FD4FF')), fill_opacity=0.12, stroke_width=3)")
    L.append("    caja.move_to([float(nodo.get('x', 0)), float(nodo.get('y', 0)), 0])")
    L.append("    texto = txt(str(nodo.get('etiqueta', nodo.get('id', 'Nodo'))), 22, BLANCO)")
    L.append("    if texto.width > ancho_n - 0.25:")
    L.append("        texto.scale_to_fit_width(ancho_n - 0.25)")
    L.append("    texto.move_to(caja)")
    L.append("    grupo = VGroup(caja, texto)")
    L.append("    objetos[str(nodo['id'])] = grupo")
    L.append(f"    t.wait_until(float(nodo.get('en', {inicio:.3f})) - 0.15)")
    L.append("    self.play(FadeIn(grupo, scale=0.95), run_time=0.45)")
    L.append("flechas = " + _json(flechas).replace("\n", "\n"))
    L.append("for flecha in flechas:")
    L.append(f"    t.wait_until(float(flecha.get('en', {inicio:.3f})) - 0.15)")
    L.append("    origen = objetos[str(flecha['desde'])]")
    L.append("    destino = objetos[str(flecha['hacia'])]")
    L.append("    dx = destino.get_center()[0] - origen.get_center()[0]")
    L.append("    dy = destino.get_center()[1] - origen.get_center()[1]")
    L.append("    if abs(dx) >= abs(dy):")
    L.append("        p_ini = origen.get_right() if dx >= 0 else origen.get_left()")
    L.append("        p_fin = destino.get_left() if dx >= 0 else destino.get_right()")
    L.append("    else:")
    L.append("        p_ini = origen.get_top() if dy >= 0 else origen.get_bottom()")
    L.append("        p_fin = destino.get_bottom() if dy >= 0 else destino.get_top()")
    L.append("    flecha_m = Arrow(p_ini, p_fin, buff=0.12,")
    L.append("                     color=ManimColor(flecha.get('color', '#7FD4FF')), stroke_width=4,")
    L.append("                     max_tip_length_to_length_ratio=0.12)")
    L.append("    self.play(GrowArrow(flecha_m), run_time=0.45)")
    return L


EMISORES = {
    "titulo": emitir_titulo,
    "capas": emitir_capas,
    "dos_paneles": emitir_dos_paneles,
    "tarjetas": emitir_tarjetas,
    "checks": emitir_checks,
    "cierre": emitir_cierre,
    "linea_tiempo": emitir_linea_tiempo,
    "codigo": emitir_codigo,
    "grafica": emitir_grafica,
    "diagrama": emitir_diagrama,
}
