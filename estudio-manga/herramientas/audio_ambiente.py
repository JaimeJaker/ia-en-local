# -*- coding: utf-8 -*-
"""Sugiere y aplica música de fondo y SFX locales a un proyecto estudio-manga.

Lee `proyecto.json` y `build/timeline.json`, elige una pista de
`musica-fondo/catalogo.json` según las palabras del guion y reparte efectos de
`sfx-locales/catalogo.json` en escenas clave (una separación mínima entre
efectos). Sin --escribir solo imprime el JSON propuesto; con --escribir lo
añade a `proyecto.json` sin tocar los archivos de audio ni otras claves.

Uso:
    python herramientas/audio_ambiente.py --proyecto RUTA
    python herramientas/audio_ambiente.py --proyecto RUTA --escribir
    python herramientas/audio_ambiente.py --proyecto RUTA --escribir --forzar
"""
import argparse
import json
import os
import re
import unicodedata

from comun import cargar_json, cargar_proyecto, guardar_json

RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MUSICA_CATALOGO = os.path.join(RAIZ_REPO, "musica-fondo", "catalogo.json")
SFX_CATALOGO = os.path.join(RAIZ_REPO, "sfx-locales", "catalogo.json")
SFX_WAV = os.path.join(RAIZ_REPO, "sfx-locales", "wav")

# Palabras (sin acentos, en minúsculas) que orientan la música de fondo.
SITUACIONES = [
    ("accion", ("pele", "golp", "dispar", "atac", "luch", "corre", "huye",
                "escap", "arma", "espada", "sangre", "mata", "muere",
                "explot", "persigu", "punet", "cuchill")),
    ("suspense", ("miedo", "sombra", "secreto", "misteri", "silencio",
                  "extran", "raro", "acecha", "escond", "ocult", "terror",
                  "suspens", "amenaza")),
    ("tension", ("tension", "peligro", "alerta", "nervi", "ansiedad",
                 "grita", "grito", "tiembla", "temblor", "pulsa")),
    ("emotivo", ("llora", "llanto", "triste", "recuerdo", "madre", "padre",
                 "hijo", "hija", "amor", "adios", "duele", "dolor",
                 "corazon", "familia", "hermana", "hermano", "perdon")),
    ("nostalgia", ("recuerda", "infancia", "pasado", "escuela", "viejo",
                   "antiguo", "foto", "carta")),
    ("dramatico", ("capitulo", "historia", "destino", "verdad", "vida",
                   "muerte", "final", "decide", "decision", "jura", "promet")),
]

# Reglas de SFX por palabras del guion: (raíces, archivos en orden de preferencia).
SFX_REGLAS = [
    (("explot", "explosion", "detona", "bomba"),
     ("sci_explosion_001.wav", "sci_low_explosion_001.wav")),
    (("dispar", "balaz", "pistola", "rifle", "arma", "laser", "tiroteo"),
     ("sci_laser_retro_001.wav", "impact_punch_001.wav")),
    (("cristal", "vidrio", "ventana"), ("impact_glass_001.wav",)),
    (("metal", "hierro", "acero", "espada", "cuchill", "dag"),
     ("impact_metal_001.wav",)),
    (("golp", "punet", "bofet", "patada", "impact", "choca", "choque",
      "estrell", "romp"),
     ("impact_punch_001.wav", "impact_soft_001.wav", "impact_wood_001.wav")),
    (("puerta", "abre", "abrio", "cerr", "entra", "sale", "salio"),
     ("rpg_door_open_001.wav", "rpg_door_close_001.wav")),
    (("paso", "camin", "corre", "huye", "escap"),
     ("footstep_concrete_001.wav",)),
    (("noticia", "mensaj", "telefono", "movil", "celular", "aviso", "alerta",
      "llama", "suena", "timbre"),
     ("notificacion.wav",)),
    (("libro", "pagin", "leer", "lee", "diario", "carta"),
     ("rpg_book_flip_001.wav",)),
    (("moneda", "oro", "recompensa", "premio", "tesoro"),
     ("rpg_coins_001.wav",)),
    (("glitch", "error", "virus", "hack", "pantalla", "fallo"),
     ("glitch.wav",)),
    (("tension", "peligro", "silencio", "sorpres", "inesperad", "de repente",
      "gir", "vuelta", "aparec", "aparicion", "revela"),
     ("sub_drop.wav", "riser.wav", "whoosh.wav")),
    (("cae", "caida", "salt", "vuela", "rapid", "veloz"),
     ("whoosh.wav", "whoosh_corto.wav")),
]


def _plano(texto):
    """Minúsculas y sin acentos para comparar palabras."""
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def cargar_catalogo_musica(ruta=MUSICA_CATALOGO):
    datos = cargar_json(ruta)
    pistas = datos.get("pistas") if isinstance(datos, dict) else None
    if not isinstance(pistas, list) or not pistas:
        raise SystemExit(f"Catálogo de música inválido: {ruta}")
    return pistas


def cargar_catalogo_sfx(ruta=SFX_CATALOGO):
    datos = cargar_json(ruta)
    efectos = datos.get("efectos") if isinstance(datos, dict) else None
    if not isinstance(efectos, list) or not efectos:
        raise SystemExit(f"Catálogo de SFX inválido: {ruta}")
    return efectos


def elegir_musica(textos, pistas, situacion=None):
    """Devuelve la clave `musica` para proyecto.json y la situación elegida."""
    if situacion:
        situacion = str(situacion).lower()
    else:
        texto = _plano(" ".join(str(t) for t in textos if t))
        puntajes = []
        for nombre, raices in SITUACIONES:
            patron = r"\b(?:" + "|".join(raices) + ")"
            puntajes.append((len(re.findall(patron, texto)), nombre))
        mejor = max(peso for peso, _ in puntajes)
        situacion = (next(s for peso, s in puntajes if peso == mejor)
                     if mejor else "dramatico")

    candidatas = [p for p in pistas if situacion in (p.get("situaciones") or [])]
    if not candidatas:
        raise SystemExit(f"El catálogo de música no tiene pistas para '{situacion}'.")
    # Más energía desempata; el orden del catálogo decide si persiste el empate.
    pista = max(candidatas, key=lambda p: float(p.get("energia") or 0))
    volumen = pista.get("volumen_con_voz", 0.11)
    try:
        volumen = float(volumen)
    except (TypeError, ValueError):
        volumen = 0.11
    volumen = min(0.14, max(0.10, volumen))
    musica = {
        "archivo": pista["archivo"],
        "volumen": round(volumen, 2),
        "entrada": 1.0,
        "salida": 1.5,
        "bucle": True,
    }
    return musica, situacion


def _primer_sfx_valido(archivos, disponibles, permitir_remotion, usos):
    opciones = []
    for nombre in archivos:
        if nombre not in disponibles:
            continue
        if not permitir_remotion and nombre.lower().startswith("remotion_"):
            continue
        if os.path.exists(os.path.join(SFX_WAV, nombre)):
            opciones.append(nombre)
    if not opciones:
        return None
    # Reparte variantes: primero la menos usada; el orden de la regla desempata.
    return min(opciones, key=lambda n: usos.get(n, 0))


def elegir_sfx(timeline, efectos, max_sfx=16, separacion=12.0,
               permitir_remotion=False, margen=3.0):
    """Reparte SFX locales en líneas clave, sin amontonarlos."""
    lineas = timeline.get("lineas") if isinstance(timeline, dict) else None
    if not isinstance(lineas, list):
        raise SystemExit("La timeline no incluye 'lineas'; ejecuta audio.py primero.")
    total = float(timeline.get("total", 0))
    cierre = float(timeline.get("cierre", 0))
    disponibles = {e["archivo"]: e for e in efectos if e.get("archivo")}
    desde = max(margen, 0.0)
    hasta = max(desde, total - cierre - 1.0)

    candidatos = []
    usos = {}
    anterior_fin = 0.0
    for i, ln in enumerate(lineas):
        if not isinstance(ln, dict):
            continue
        try:
            inicio = float(ln["inicio"])
            fin = float(ln.get("fin", inicio))
        except (KeyError, TypeError, ValueError):
            continue
        texto = _plano(ln.get("texto", ""))
        archivo = None
        for raices, opciones in SFX_REGLAS:
            if re.search(r"\b(?:" + "|".join(raices) + ")", texto):
                archivo = _primer_sfx_valido(opciones, disponibles,
                                             permitir_remotion, usos)
                if archivo:
                    break
        if archivo:
            usos[archivo] = usos.get(archivo, 0) + 1
            candidatos.append((1, inicio, archivo))
        else:
            hueco = inicio - anterior_fin
            if hueco >= 0.5:
                opcion = ("whoosh_corto.wav", "pop.wav")[i % 2]
                archivo = _primer_sfx_valido((opcion,), disponibles,
                                             permitir_remotion, usos)
                if archivo:
                    usos[archivo] = usos.get(archivo, 0) + 1
                    candidatos.append((2, inicio, archivo))
            if i % 8 == 4:
                opcion = ("whoosh_corto.wav", "impact_soft_001.wav")[i % 2]
                archivo = _primer_sfx_valido((opcion,), disponibles,
                                             permitir_remotion, usos)
                if archivo:
                    usos[archivo] = usos.get(archivo, 0) + 1
                    candidatos.append((3, inicio, archivo))
        anterior_fin = max(anterior_fin, fin)

    candidatos.sort(key=lambda c: (c[0], c[1]))
    elegidos_t = []
    seleccion = []
    for prioridad, inicio, archivo in candidatos:
        if inicio < desde or inicio > hasta:
            continue
        if any(abs(inicio - t) < separacion for t in elegidos_t):
            continue
        elegidos_t.append(inicio)
        datos = disponibles.get(archivo) or {}
        try:
            volumen = float(datos.get("volumen_sugerido", 0.24))
        except (TypeError, ValueError):
            volumen = 0.24
        if prioridad == 2:
            volumen -= 0.04
        volumen = min(0.26, max(0.18, volumen))
        seleccion.append({
            "en": round(inicio, 2),
            "archivo": archivo,
            "volumen": round(volumen, 2),
        })
        if len(seleccion) >= max_sfx:
            break
    seleccion.sort(key=lambda s: s["en"])
    return seleccion


def proponer(timeline, pistas, efectos, max_sfx=16,
             permitir_remotion=False, situacion=None):
    lineas = timeline.get("lineas") if isinstance(timeline, dict) else []
    textos = [ln.get("texto", "") for ln in lineas if isinstance(ln, dict)]
    musica, situacion = elegir_musica(textos, pistas, situacion=situacion)
    sfx = elegir_sfx(timeline, efectos, max_sfx=max_sfx,
                     permitir_remotion=permitir_remotion)
    return {"musica": musica, "sfx": sfx}, situacion


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--situacion", default=None,
                    help="Fuerza la situación de música (accion, suspense, tension, emotivo, nostalgia, dramatico u otra etiqueta del catálogo).")
    ap.add_argument("--escribir", action="store_true",
                    help="Guarda musica/sfx en proyecto.json (sin --forzar conserva lo existente).")
    ap.add_argument("--forzar", action="store_true",
                    help="Sustituye musica/sfx aunque ya existan en proyecto.json.")
    ap.add_argument("--max-sfx", type=int, default=16)
    ap.add_argument("--sin-musica", action="store_true")
    ap.add_argument("--sin-sfx", action="store_true")
    ap.add_argument("--incluir-remotion", action="store_true",
                    help="Permite los SFX remotion_*.wav (licencia no explícita).")
    args = ap.parse_args()
    if args.max_sfx < 1:
        raise SystemExit("--max-sfx debe ser 1 o mayor.")

    cfg = cargar_proyecto(args.proyecto)
    raiz = cfg["_raiz"]
    archivo = os.path.join(raiz, "proyecto.json")
    timeline = cargar_json(os.path.join(raiz, "build", "timeline.json"))
    pistas = cargar_catalogo_musica()
    efectos = cargar_catalogo_sfx()
    propuesta, situacion = proponer(timeline, pistas, efectos,
                                    max_sfx=args.max_sfx,
                                    permitir_remotion=args.incluir_remotion,
                                    situacion=args.situacion)

    with open(archivo, encoding="utf-8") as handle:
        datos = json.load(handle)
    cambios = {}
    if not args.sin_musica and (args.forzar or "musica" not in datos):
        cambios["musica"] = propuesta["musica"]
    if not args.sin_sfx and (args.forzar or "sfx" not in datos):
        cambios["sfx"] = propuesta["sfx"]

    if args.escribir:
        datos.update(cambios)
        guardar_json(archivo, datos)
        print(f"Actualizado: {archivo}")
        if "musica" in cambios:
            m = cambios["musica"]
            print(f"  musica: {m['archivo']} (situacion {situacion}, volumen {m['volumen']})")
        if "sfx" in cambios:
            print(f"  sfx: {len(cambios['sfx'])} efectos")
            for s in cambios["sfx"]:
                print(f"    {s['en']:7.2f}s  {s['archivo']}  vol {s['volumen']}")
        if not cambios:
            print("  nada que cambiar (ya habia musica y sfx; usa --forzar).")
    else:
        print(json.dumps({"musica": propuesta["musica"],
                          "situacion": situacion,
                          "sfx": propuesta["sfx"]},
                         ensure_ascii=False, indent=2))
        print("Sin --escribir no se ha modificado proyecto.json.")


if __name__ == "__main__":
    main()
