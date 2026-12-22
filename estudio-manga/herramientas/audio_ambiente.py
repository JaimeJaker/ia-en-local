# -*- coding: utf-8 -*-
"""Sugiere y aplica música de fondo y SFX locales a un proyecto estudio-manga.

Lee `proyecto.json` y `build/timeline.json`, elige pistas de
`musica-fondo/catalogo.json` y reparte efectos de
`sfx-locales/catalogo.json` en escenas clave (una separación mínima entre
efectos). Sin --escribir solo imprime el JSON propuesto; con --escribir lo
añade a `proyecto.json` sin tocar los archivos de audio ni otras claves.

Con --por-escenas propone `musica` como **lista de segmentos** con
`en_linea`/`hasta_linea`, cubriendo el capítulo sin huecos y con 2–3 ánimos
distintos (R12): lee `escenas.json` del proyecto, las escenas marcadas en
`plan.md` (líneas con «Escena» y un rango Lxx–Lyy) o las deduce del guion.
Con --revisar comprueba la cobertura de la música, el anclaje de SFX/música y
la separación mínima de efectos sin modificar nada.

Uso:
    python herramientas/audio_ambiente.py --proyecto RUTA
    python herramientas/audio_ambiente.py --proyecto RUTA --por-escenas --escribir
    python herramientas/audio_ambiente.py --proyecto RUTA --escribir --forzar
    python herramientas/audio_ambiente.py --proyecto RUTA --revisar
    python herramientas/audio_ambiente.py --proyecto RUTA --revisar --json
"""
import argparse
import json
import math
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
    ("accion", ("pele", "golp", "golpe", "cristal", "ventana", "estall",
                "romp", "cae", "moneda", "paso", "puerta", "libro",
                "dispar", "atac", "luch", "corre", "huye",
                "escap", "arma", "espada", "sangre", "sangr", "mata", "muere",
                "muert", "explot", "persigu", "punet", "cuchill", "asesin",
                "violencia", "agres", "patada", "forcej", "arana", "muerd",
                "crimen", "vandal", "bomba", "detona", "balaz", "pistola")),
    ("suspense", ("miedo", "sombra", "secreto", "misteri", "silencio",
                  "extran", "raro", "acecha", "escond", "ocult", "terror",
                  "suspens", "amenaza", "sospech", "peligro", "escalofrio",
                  "psicopat", "parricidio", "matar")),
    ("tension", ("tension", "peligro", "alerta", "nervi", "ansiedad", "ansied",
                 "grita", "grito", "grit", "tiembla", "temblor", "tembl",
                 "pulsa", "estalla", "estall", "reproch", "indigna", "discut",
                 "pregunt", "exig", "protest", "escandalo")),
    ("emotivo", ("llora", "llor", "llanto", "triste", "recuerdo", "madre",
                 "padre", "papa", "mama", "hijo", "hija", "amor", "adios",
                 "duele", "dolor", "corazon", "familia", "hermana", "hermano",
                 "perdon", "lagrim", "solloz", "sufr", "abraza")),
    ("nostalgia", ("recuerda", "recuerdo", "infancia", "pasado", "escuela",
                   "colegio", "viejo", "vieja", "antiguo", "foto", "carta",
                   "atardecer", "zapatos", "tarde", "naranja", "cielo",
                   "lluvia", "manana")),
    ("dramatico", ("capitulo", "historia", "destino", "verdad", "vida",
                   "muerte", "final", "decide", "decision", "jura", "promet",
                   "crimen", "corte", "juez", "juicio", "polic", "acus",
                   "culpab", "declara", "noticia", "caso", "expediente",
                   "vandal", "justicia", "sentencia", "fiscal", "abogad")),
]

# Inicios de frase que suelen abrir una escena nueva (texto ya normalizado).
MARCADORES_ESCENA = re.compile(
    r"^(?:[¿¡«\"'(\-]\s*)*(?:"
    r"esa noche|aquella noche|a finales de|a principios de|en (?:19|20)\d\d\b|"
    r"al dia siguiente|al poco tiempo|mientras tanto|mas tarde|poco despues|"
    r"de vuelta|de regreso|en la escuela|en el aula|en casa|en el hospital|"
    r"horas despues|dias despues|semanas despues|meses despues|anos despues|"
    r"a la manana siguiente|por la manana|por la tarde|por la noche|"
    r"al amanecer|al atardecer|en las noticias|los reporteros|el expediente|"
    r"entrada la noche|tiempo despues)"
)

# Cada regla exige el objeto/acción (cuando aplica) y una acción acústica real.
# Así una mera mención de una puerta, un libro o una emoción no añade un SFX.
SFX_REGLAS = [
    (("bomba", "granada", "explos"), ("explot", "deton", "estall"),
     ("sci_explosion_001.wav", "sci_low_explosion_001.wav")),
    (("arma", "pistola", "rifle", "laser", "tiroteo", "disparo", "balaz"),
     ("dispar", "tirote", "balaz"),
     ("sci_laser_retro_001.wav", "impact_punch_001.wav")),
    (("cristal", "vidrio", "ventana"), ("romp", "quebr", "estall"),
     ("impact_glass_001.wav",)),
    (("metal", "hierro", "acero", "espada", "cuchill", "dag"),
     ("golp", "choc", "impact", "cort", "atraves"),
     ("impact_metal_001.wav",)),
    ((), ("golp", "punet", "bofet", "patad", "impact", "choc", "estrell"),
     ("impact_punch_001.wav", "impact_soft_001.wav", "impact_wood_001.wav")),
    (("puerta",), ("abr", "cerr", "azot", "golp"),
     ("rpg_door_open_001.wav", "rpg_door_close_001.wav")),
    (("paso",), ("acerc", "alej", "camin", "corr", "huye", "escap"),
     ("footstep_concrete_001.wav",)),
    ((), ("camin", "corr", "huye", "escap"),
     ("footstep_concrete_001.wav",)),
    (("noticia", "mensaj", "telefono", "movil", "celular", "aviso", "alerta",
      "timbre"), ("recib", "son", "vibr", "avis", "timbr", "llam"),
     ("notificacion.wav",)),
    (("libro", "pagin", "diario", "carta"), ("hoje", "pas", "volte", "abr"),
     ("rpg_book_flip_001.wav",)),
    (("moneda", "oro", "recompensa", "premio", "tesoro"),
     ("cae", "cay", "rod", "choc", "tintine"),
     ("rpg_coins_001.wav",)),
    (("glitch", "error", "virus", "hack", "pantalla", "sistema"),
     ("fall", "distors", "glitch", "infect", "corromp"),
     ("glitch.wav",)),
    ((), ("cae", "cay", "salt", "vuela", "se precipita"),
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


def _inferir_situacion(textos):
    """Deduce el ánimo musical de un texto con las raíces de SITUACIONES."""
    texto = _plano(" ".join(str(t) for t in textos if t))
    puntajes = []
    for nombre, raices in SITUACIONES:
        patron = r"\b(?:" + "|".join(raices) + ")"
        puntajes.append((len(re.findall(patron, texto)), nombre))
    mejor = max(peso for peso, _ in puntajes)
    return (next(s for peso, s in puntajes if peso == mejor)
            if mejor else "dramatico")


def elegir_musica(textos, pistas, situacion=None):
    """Devuelve la clave `musica` para proyecto.json y la situación elegida."""
    if situacion:
        situacion = str(situacion).lower()
    else:
        situacion = _inferir_situacion(textos)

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


def _coincide_sfx(texto, objetos, acciones):
    """Exige la acción, y también el objeto cuando la regla lo especifica."""
    patron = lambda raices: re.compile(
        r"\b(?:" + "|".join(re.escape(raiz) for raiz in raices) + r")\w*\b"
    )
    return (
        (not objetos or patron(objetos).search(texto) is not None)
        and patron(acciones).search(texto) is not None
    )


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
    hasta = max(desde, total - cierre - 2.0)

    candidatos = []
    usos = {}
    if max_sfx <= 0:
        return []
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
        for objetos, acciones, opciones in SFX_REGLAS:
            if _coincide_sfx(texto, objetos, acciones):
                archivo = _primer_sfx_valido(opciones, disponibles,
                                             permitir_remotion, usos)
                if archivo:
                    break
        lid = str(ln.get("id") or "").strip()
        if archivo:
            usos[archivo] = usos.get(archivo, 0) + 1
            candidatos.append((inicio, archivo, lid))

    candidatos.sort(key=lambda c: c[0])
    elegidos_t = []
    seleccion = []
    for inicio, archivo, lid in candidatos:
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
        volumen = min(0.18, max(0.12, volumen))
        entrada = {
            "en": round(inicio, 2),
            "archivo": archivo,
            "volumen": round(volumen, 2),
        }
        if lid:
            entrada["en_linea"] = lid
        seleccion.append(entrada)
        if len(seleccion) >= max_sfx:
            break
    seleccion.sort(key=lambda s: s["en"])
    return seleccion


# Sinónimos de ánimo (ya sin acentos) hacia etiquetas del catálogo local.
SINONIMOS_ANIMO = {
    "accion": "accion", "pelea": "accion", "peleas": "accion",
    "combate": "accion", "lucha": "accion",
    "tension": "tension", "tenso": "tension", "tensa": "tension",
    "suspense": "suspense", "suspenso": "suspense", "misterio": "suspense",
    "misterioso": "suspense", "misteriosa": "suspense", "terror": "suspense",
    "dramatico": "dramatico", "drama": "dramatico",
    "emotivo": "emotivo", "emocional": "emotivo", "triste": "emotivo",
    "tristeza": "emotivo",
    "nostalgia": "nostalgia", "nostalgico": "nostalgia",
    "nostalgica": "nostalgia",
    "cierre": "cierre", "final": "cierre",
    "epico": "epico", "epica": "epico",
    "romantico": "romantico", "romance": "romantico",
    "relajado": "relajado", "calma": "calma", "tranquilo": "calma",
    "manga": "manga", "asiatico": "asiatico",
}


def _pistas_para_situacion(pistas, situacion):
    clave = str(situacion or "").strip().lower()
    return [p for p in pistas
            if clave in [str(s).lower() for s in p.get("situaciones", [])]]


def _situacion_de(valor, pistas):
    """Normaliza un ánimo escrito por el usuario al de una etiqueta disponible."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    disponible = {
        str(s).lower()
        for p in pistas for s in (p.get("situaciones") or [])
    }
    clave = _plano(valor).strip().strip(".,;:()[]")
    if clave in disponible:
        return clave
    sinonimo = SINONIMOS_ANIMO.get(clave)
    if sinonimo and sinonimo in disponible:
        return sinonimo
    return None


def _situacion_respaldo(pistas):
    for candidata in ("dramatico", "suspense", "accion", "tension",
                      "emotivo", "nostalgia", "cierre"):
        if _pistas_para_situacion(pistas, candidata):
            return candidata
    return str(pistas[0].get("situaciones", ["dramatico"])[0]).lower()


def _escenas_de_archivo(raiz, pistas):
    """Lee escenas.json (lista o {'escenas': [...]}) si existe."""
    ruta = os.path.join(raiz, "escenas.json") if raiz else ""
    if not ruta or not os.path.isfile(ruta):
        return None
    datos = cargar_json(ruta)
    lista = datos.get("escenas") if isinstance(datos, dict) else datos
    if not isinstance(lista, list) or not lista:
        return None
    escenas = []
    for i, item in enumerate(lista, 1):
        if not isinstance(item, dict):
            raise SystemExit(f"escenas.json: la escena {i} debe ser un objeto.")
        ini = item.get("en_linea") or item.get("desde_linea") or item.get("inicio_linea")
        fin = item.get("hasta_linea") or item.get("fin_linea") or ini
        if not isinstance(ini, str) or not ini.strip():
            raise SystemExit(f"escenas.json: la escena {i} requiere 'en_linea'.")
        sit = _situacion_de(item.get("situacion") or item.get("animo")
                            or item.get("mood"), pistas)
        escenas.append({
            "en_linea": ini.strip().upper(),
            "hasta_linea": str(fin or ini).strip().upper(),
            "situacion": sit,
        })
    return escenas


def _escenas_de_plan(raiz, pistas):
    """Lee líneas de plan.md tipo «Escena 1: L01–L06 · suspense»."""
    ruta = os.path.join(raiz, "plan.md") if raiz else ""
    if not ruta or not os.path.isfile(ruta):
        return None
    try:
        with open(ruta, encoding="utf-8", errors="ignore") as handle:
            texto = handle.read()
    except OSError:
        return None
    escenas = []
    for linea in texto.splitlines():
        plano = _plano(linea)
        if "escena" not in plano:
            continue
        ids = [m.upper() for m in re.findall(r"\bL\d+\b", linea, flags=re.I)]
        if not ids:
            continue
        sit = None
        for token in re.findall(r"[a-z]+", plano):
            cand = _situacion_de(token, pistas)
            if cand:
                sit = cand
                break
        escenas.append({
            "en_linea": ids[0],
            "hasta_linea": ids[-1] if len(ids) > 1 else ids[0],
            "situacion": sit,
        })
    return escenas or None


def _escenas_automaticas(timeline, pistas):
    """Divide el guion en escenas por marcadores o en bloques de 2–4."""
    lineas = [ln for ln in timeline.get("lineas") or []
              if isinstance(ln, dict) and ln.get("id")]
    n = len(lineas)
    if n == 0:
        return []
    ids = [str(ln["id"]).strip().upper() for ln in lineas]
    cortes = [0]
    for i, ln in enumerate(lineas):
        if i == 0 or i - cortes[-1] < 2:
            continue
        texto = _plano(ln.get("texto", "")).strip()
        if MARCADORES_ESCENA.match(texto):
            cortes.append(i)
    if len(cortes) < 2 and n >= 4:
        k = max(2, min(4, math.ceil(n / 8)))
        cortes = sorted({round(i * n / k) for i in range(k)})
        if 0 not in cortes:
            cortes.insert(0, 0)
        cortes = [c for c in sorted(set(cortes)) if c < n]
    cortes = sorted(set(cortes))
    escenas = []
    for a, b in zip(cortes, cortes[1:] + [n]):
        if b <= a:
            continue
        textos = [ln.get("texto", "") for ln in lineas[a:b]]
        escenas.append({
            "en_linea": ids[a],
            "hasta_linea": ids[b - 1],
            "situacion": _inferir_situacion(textos),
        })
    return escenas


def _ordenar_escenas(escenas, ids):
    indice = {lid: i for i, lid in enumerate(ids)}
    resueltas = []
    for i, esc in enumerate(escenas, 1):
        if not isinstance(esc, dict):
            raise SystemExit(f"Escena {i}: debe ser un objeto.")
        ini = str(esc.get("en_linea") or "").strip().upper()
        fin = str(esc.get("hasta_linea") or ini).strip().upper()
        if ini not in indice or fin not in indice:
            raise SystemExit(
                f"Escena {i}: líneas inexistentes en la timeline ({ini}–{fin})."
            )
        a, b = indice[ini], indice[fin]
        if a > b:
            a, b = b, a
        resueltas.append((a, b, esc.get("situacion")))
    resueltas.sort(key=lambda x: (x[0], x[1]))
    return resueltas


def _encadenar_escenas(resueltas, lineas, pistas):
    """Ajusta las escenas para cubrir todas las líneas sin huecos ni solapes."""
    n = len(lineas)
    ajustadas = []
    for a, b, sit in resueltas:
        if a >= n:
            continue
        b = min(b, n - 1)
        if a > b:
            continue
        while ajustadas and a <= ajustadas[-1][1]:
            if a <= ajustadas[-1][0]:
                ajustadas.pop()
            else:
                prev = ajustadas[-1]
                ajustadas[-1] = (prev[0], a - 1, prev[2])
        ajustadas.append((a, b, sit))
    if not ajustadas:
        raise SystemExit("No hay escenas válidas para la música.")
    if ajustadas[0][0] > 0:
        a, b, sit = ajustadas[0]
        ajustadas[0] = (0, b, sit)
    if ajustadas[-1][1] < n - 1:
        a, b, sit = ajustadas[-1]
        ajustadas[-1] = (a, n - 1, sit)
    for i in range(len(ajustadas) - 1):
        a, b, sit = ajustadas[i]
        sig_a = ajustadas[i + 1][0]
        if sig_a > b + 1:
            ajustadas[i] = (a, sig_a - 1, sit)
    salida = []
    for a, b, sit in ajustadas:
        valida = _situacion_de(sit, pistas)
        if not valida:
            textos = [ln.get("texto", "") for ln in lineas[a:b + 1]]
            valida = _inferir_situacion(textos)
        if not _pistas_para_situacion(pistas, valida):
            valida = _situacion_respaldo(pistas)
        salida.append((a, b, valida))
    return salida


def _variar_animos(escenas, lineas, pistas):
    """Garantiza al menos 2 ánimos distintos si hay 2 o más escenas (R12)."""
    if len(escenas) < 2:
        return escenas
    if len({sit for _, _, sit in escenas}) >= 2:
        return escenas
    actual = escenas[0][2]
    for i in range(len(escenas) - 1, -1, -1):
        a, b, _ = escenas[i]
        textos = [ln.get("texto", "") for ln in lineas[a:b + 1]]
        inferida = _inferir_situacion(textos)
        if inferida != actual and _pistas_para_situacion(pistas, inferida):
            escenas[i] = (a, b, inferida)
            return escenas
    for candidata in ("suspense", "accion", "emotivo", "tension",
                      "dramatico", "nostalgia", "cierre"):
        if candidata != actual and _pistas_para_situacion(pistas, candidata):
            a, b, _ = escenas[-1]
            escenas[-1] = (a, b, candidata)
            break
    return escenas


def proponer_musicas_por_escenas(timeline, pistas, escenas=None, raiz=None):
    """Propone una lista de segmentos de música encadenados por escenas."""
    lineas = [ln for ln in timeline.get("lineas") or []
              if isinstance(ln, dict) and ln.get("id")]
    if not lineas:
        raise SystemExit("La timeline no incluye 'lineas'; ejecuta audio.py primero.")
    ids = [str(ln["id"]).strip().upper() for ln in lineas]
    if escenas is None and raiz:
        escenas = _escenas_de_archivo(raiz, pistas) or _escenas_de_plan(raiz, pistas)
    if not escenas:
        escenas = _escenas_automaticas(timeline, pistas)
    resueltas = _ordenar_escenas(escenas, ids)
    encadenadas = _encadenar_escenas(resueltas, lineas, pistas)
    encadenadas = _variar_animos(encadenadas, lineas, pistas)

    usos = {}
    evitar = None
    segmentos = []
    for a, b, sit in encadenadas:
        candidatas = _pistas_para_situacion(pistas, sit)
        if not candidatas:
            sit = _situacion_respaldo(pistas)
            candidatas = _pistas_para_situacion(pistas, sit)
        candidatas.sort(key=lambda p: (
            usos.get(p.get("archivo"), 0),
            p.get("archivo") == evitar,
            -float(p.get("energia") or 0),
        ))
        pista = candidatas[0]
        usos[pista["archivo"]] = usos.get(pista["archivo"], 0) + 1
        evitar = pista["archivo"]
        try:
            volumen = float(pista.get("volumen_con_voz", 0.12))
        except (TypeError, ValueError):
            volumen = 0.12
        volumen = min(0.14, max(0.10, volumen))
        segmentos.append({
            "en_linea": ids[a],
            "hasta_linea": ids[b],
            "situacion": sit,
            "archivo": pista["archivo"],
            "volumen": round(volumen, 2),
            "entrada": 0.8,
            "salida": 1.0,
            "bucle": True,
        })
    return segmentos


def proponer(timeline, pistas, efectos, max_sfx=16,
             permitir_remotion=False, situacion=None,
             por_escenas=False, escenas=None, raiz=None):
    lineas = timeline.get("lineas") if isinstance(timeline, dict) else []
    textos = [ln.get("texto", "") for ln in lineas if isinstance(ln, dict)]
    sfx = elegir_sfx(timeline, efectos, max_sfx=max_sfx,
                     permitir_remotion=permitir_remotion)
    if por_escenas:
        segmentos = proponer_musicas_por_escenas(
            timeline, pistas, escenas=escenas, raiz=raiz)
        animos = [seg["situacion"] for seg in segmentos]
        return {"musica": segmentos, "sfx": sfx}, animos
    musica, situacion = elegir_musica(textos, pistas, situacion=situacion)
    return {"musica": musica, "sfx": sfx}, situacion


def revisar_audio(cfg, timeline, pistas, efectos, raiz=None):
    """Revisa cobertura de música, ánimos, anclaje y separación de SFX."""
    errores, avisos = [], []
    raiz = raiz or cfg.get("_raiz") or ""
    lineas = [ln for ln in timeline.get("lineas") or []
              if isinstance(ln, dict) and ln.get("id")]
    por_id = {str(ln["id"]).strip().upper(): ln for ln in lineas}
    total = float(timeline.get("total", 0) or 0)
    cierre = float(timeline.get("cierre", 0) or 0)
    disponibles_musica = {p["archivo"] for p in pistas if p.get("archivo")}
    disponibles_sfx = {e["archivo"] for e in efectos if e.get("archivo")}
    catalogo_sfx = {e["archivo"]: e for e in efectos if e.get("archivo")}

    def _existe_archivo(archivo, disponibles, subdir):
        if archivo in disponibles:
            return True
        if raiz and os.path.isfile(os.path.join(raiz, archivo)):
            return True
        if os.path.isfile(archivo):
            return True
        return False

    resumen_musica = {"tipo": None, "segmentos": 0, "animos": [], "pistas": []}
    valor = cfg.get("musica")
    if not valor:
        errores.append("Sin música de fondo configurada (R12).")
    elif isinstance(valor, (str, dict)):
        resumen_musica["tipo"] = "unica"
        avisos.append(
            "La música es una pista única; R12 pide 2–3 ánimos por escenas "
            "(usa audio_ambiente.py --por-escenas)."
        )
        if isinstance(valor, dict):
            arch = valor.get("archivo")
            if isinstance(arch, str) and arch.strip():
                if not _existe_archivo(arch.strip(), disponibles_musica, "pistas"):
                    errores.append(f"musica: archivo inexistente: {arch}")
                resumen_musica["pistas"].append(arch)
    elif isinstance(valor, list):
        resumen_musica["tipo"] = "escenas"
        if not valor:
            errores.append("La lista de música está vacía (R12).")
        ventanas = []
        for i, item in enumerate(valor, 1):
            if not isinstance(item, dict):
                errores.append(f"musica[{i}]: debe ser un objeto.")
                continue
            arch = item.get("archivo")
            sit = item.get("situacion")
            if isinstance(arch, str) and arch.strip():
                arch = arch.strip()
                if not _existe_archivo(arch, disponibles_musica, "pistas"):
                    errores.append(f"musica[{i}]: archivo inexistente en la biblioteca local: {arch}")
            elif isinstance(sit, str) and sit.strip():
                if not _pistas_para_situacion(pistas, sit):
                    errores.append(f"musica[{i}]: situación sin pistas en el catálogo: {sit}")
            else:
                errores.append(f"musica[{i}]: requiere archivo o situacion.")
            en_linea = item.get("en_linea", item.get("inicio_linea"))
            hasta_linea = item.get("hasta_linea", item.get("fin_linea"))
            if en_linea is not None:
                lid = str(en_linea).strip().upper()
                if lid not in por_id:
                    errores.append(f"musica[{i}]: en_linea '{lid}' no existe en la timeline (huérfano).")
                    continue
                inicio = float(por_id[lid]["inicio"])
            else:
                try:
                    inicio = float(item.get("en", item.get("inicio", 0.0)))
                except (TypeError, ValueError):
                    errores.append(f"musica[{i}]: 'en' inválido.")
                    continue
            if hasta_linea is not None:
                lid_fin = str(hasta_linea).strip().upper()
                if lid_fin not in por_id:
                    errores.append(f"musica[{i}]: hasta_linea '{lid_fin}' no existe en la timeline (huérfano).")
                    continue
                fin = float(por_id[lid_fin]["fin"])
            else:
                try:
                    fin = float(item.get("hasta", item.get("fin", total)))
                except (TypeError, ValueError):
                    errores.append(f"musica[{i}]: 'hasta' inválido.")
                    continue
            if fin <= inicio:
                errores.append(f"musica[{i}]: termina antes de empezar ({inicio:.2f}–{fin:.2f}s).")
            try:
                if float(item.get("volumen", 0.12)) > 0.14:
                    avisos.append(
                        f"musica[{i}]: volumen {item.get('volumen')} supera 0.14 "
                        "con voz; puede tapar la narración."
                    )
            except (TypeError, ValueError):
                pass
            ventanas.append((inicio, fin, i))
            resumen_musica["segmentos"] += 1
            if isinstance(sit, str) and sit.strip():
                resumen_musica["animos"].append(sit.strip().lower())
            if isinstance(arch, str) and arch.strip():
                resumen_musica["pistas"].append(arch)
        ventanas.sort()
        for (i0, f0, n0), (i1, f1, n1) in zip(ventanas, ventanas[1:]):
            if i1 < f0 - 0.05:
                errores.append(
                    f"musica[{n0}] y musica[{n1}] se solapan {f0 - i1:.2f}s."
                )
            elif i1 > f0 + 0.05:
                errores.append(
                    f"hueco de música de {i1 - f0:.2f}s entre musica[{n0}] y "
                    f"musica[{n1}]; la cobertura debe ser continua (R12)."
                )
        if ventanas:
            if ventanas[0][0] > 1.0:
                errores.append(
                    f"la música empieza en {ventanas[0][0]:.2f}s; deja sin cubrir el arranque (R12)."
                )
            fin_esperado = max(0.0, total - cierre)
            if ventanas[-1][1] < fin_esperado - 1.0:
                errores.append(
                    f"la música acaba en {ventanas[-1][1]:.2f}s y deja sin cubrir "
                    f"hasta {fin_esperado:.2f}s (R12)."
                )
            distintos = set(resumen_musica["animos"]) or set(resumen_musica["pistas"])
            if len(ventanas) >= 1 and len(distintos) < 2:
                errores.append(
                    "la música no tiene 2–3 ánimos distintos por escenas (R12)."
                )
            pistas_seq = [item.get("archivo") for item in valor
                          if isinstance(item, dict)]
            for a, b in zip(pistas_seq, pistas_seq[1:]):
                if a and a == b:
                    avisos.append(
                        f"la pista '{a}' se repite en escenas contiguas; "
                        "cambia de pista o de ánimo."
                    )
    else:
        errores.append("'musica' debe ser un objeto o una lista de segmentos.")

    resumen_sfx = {"total": 0, "tiempos": []}
    sfx_valor = cfg.get("sfx")
    if sfx_valor is None or sfx_valor == []:
        avisos.append("Sin SFX configurados; R12 pide 1–3 efectos en escenas clave.")
    elif not isinstance(sfx_valor, list):
        errores.append("'sfx' debe ser una lista.")
    else:
        tiempos = []
        for i, item in enumerate(sfx_valor, 1):
            if not isinstance(item, dict):
                errores.append(f"sfx[{i}]: debe ser un objeto.")
                continue
            arch = str(item.get("archivo") or "").strip()
            if not arch:
                errores.append(f"sfx[{i}]: falta archivo.")
                continue
            if not _existe_archivo(arch, disponibles_sfx, "wav"):
                errores.append(f"sfx[{i}]: archivo inexistente en la biblioteca local: {arch}")
            en_linea = item.get("en_linea")
            if en_linea is not None:
                lid = str(en_linea).strip().upper()
                if lid not in por_id:
                    errores.append(f"sfx[{i}]: en_linea '{lid}' no existe en la timeline (huérfano).")
                    continue
                try:
                    t = float(por_id[lid]["inicio"]) + float(item.get("offset", 0.0))
                except (TypeError, ValueError):
                    errores.append(f"sfx[{i}]: offset inválido.")
                    continue
            elif "en" in item:
                try:
                    t = float(item["en"])
                except (TypeError, ValueError):
                    errores.append(f"sfx[{i}]: 'en' inválido.")
                    continue
            elif "frame" in item:
                try:
                    t = float(item["frame"]) / max(1, int(cfg.get("fps", 30)))
                except (TypeError, ValueError):
                    errores.append(f"sfx[{i}]: 'frame' inválido.")
                    continue
            else:
                errores.append(f"sfx[{i}]: requiere en_linea, en o frame.")
                continue
            if t < 0 or t >= total:
                errores.append(
                    f"sfx[{i}] ({arch}): en {t:.2f}s cae fuera del vídeo (0..{total:.2f}s)."
                )
                continue
            datos_sfx = catalogo_sfx.get(arch, {})
            try:
                volumen = float(item.get(
                    "volumen", datos_sfx.get("volumen_sugerido", 0.25)
                ))
            except (TypeError, ValueError):
                errores.append(f"sfx[{i}] ({arch}): volumen inválido.")
                volumen = None
            try:
                duracion_sfx = max(0.0, float(datos_sfx.get("duracion_s", 0.35)))
            except (TypeError, ValueError):
                duracion_sfx = 0.35
            durante_voz = any(
                t < float(linea.get("fin", linea.get("inicio", 0)))
                and t + duracion_sfx > float(linea.get("inicio", 0))
                for linea in lineas
            )
            if volumen is not None:
                minimo, maximo = (0.12, 0.18) if durante_voz else (0.20, 0.30)
                if not minimo <= volumen <= maximo:
                    contexto = "con voz" if durante_voz else "sin voz"
                    avisos.append(
                        f"sfx[{i}] ({arch}): volumen {volumen} fuera del rango "
                        f"recomendado {minimo:.2f}–{maximo:.2f} {contexto}."
                    )
            if t < 2.0 or t > total - cierre - 2.0:
                avisos.append(
                    f"sfx[{i}] ({arch}) en {t:.2f}s cae en los primeros/últimos 2 s."
                )
            tiempos.append((t, arch, i))
        tiempos.sort()
        resumen_sfx["total"] = len(tiempos)
        resumen_sfx["tiempos"] = [round(t, 2) for t, _, _ in tiempos]
        for (t0, a0, _), (t1, a1, _) in zip(tiempos, tiempos[1:]):
            if t1 - t0 < 10.0:
                errores.append(
                    f"SFX demasiado juntos ({t1 - t0:.2f}s < 10 s): {a0} y {a1}."
                )
    return {
        "ok": not errores,
        "errores": errores,
        "avisos": avisos,
        "musica": resumen_musica,
        "sfx": resumen_sfx,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--situacion", default=None,
                    help="Fuerza la situación de la música única (no se combina con --por-escenas).")
    ap.add_argument("--por-escenas", action="store_true",
                    help="Propone musica como lista de segmentos por escenas (escenas.json, plan.md o automático).")
    ap.add_argument("--escribir", action="store_true",
                    help="Guarda musica/sfx en proyecto.json (sin --forzar conserva lo existente).")
    ap.add_argument("--forzar", action="store_true",
                    help="Sustituye musica/sfx aunque ya existan en proyecto.json.")
    ap.add_argument("--revisar", action="store_true",
                    help="Revisa cobertura de música, ánimos, anclaje y separación de SFX sin modificar nada.")
    ap.add_argument("--json", action="store_true",
                    help="Con --revisar, imprime el informe en JSON.")
    ap.add_argument("--max-sfx", type=int, default=16)
    ap.add_argument("--sin-musica", action="store_true")
    ap.add_argument("--sin-sfx", action="store_true")
    ap.add_argument("--incluir-remotion", action="store_true",
                    help="Permite los SFX remotion_*.wav (licencia no explícita).")
    args = ap.parse_args()
    if args.max_sfx < 1:
        raise SystemExit("--max-sfx debe ser 1 o mayor.")
    if args.por_escenas and args.situacion:
        raise SystemExit("--situacion no se combina con --por-escenas; usa escenas.json o plan.md.")

    cfg = cargar_proyecto(args.proyecto)
    raiz = cfg["_raiz"]
    archivo = os.path.join(raiz, "proyecto.json")
    timeline = cargar_json(os.path.join(raiz, "build", "timeline.json"))
    pistas = cargar_catalogo_musica()
    efectos = cargar_catalogo_sfx()

    if args.revisar:
        resultado = revisar_audio(cfg, timeline, pistas, efectos, raiz=raiz)
        if args.json:
            print(json.dumps(resultado, ensure_ascii=False, indent=2))
        else:
            print("Revisión de audio:", "OK" if resultado["ok"] else "CON ERRORES")
            for error in resultado["errores"]:
                print(f"  ERROR: {error}")
            for aviso in resultado["avisos"]:
                print(f"  aviso: {aviso}")
            musica = resultado["musica"]
            sfx = resultado["sfx"]
            print(f"  música: tipo={musica['tipo']} segmentos={musica['segmentos']} "
                  f"ánimos={musica['animos']}")
            print(f"  sfx: total={sfx['total']} tiempos={sfx['tiempos']}")
        if not resultado["ok"]:
            raise SystemExit(1)
        return

    propuesta, situacion = proponer(
        timeline, pistas, efectos,
        max_sfx=args.max_sfx,
        permitir_remotion=args.incluir_remotion,
        situacion=args.situacion,
        por_escenas=args.por_escenas,
        raiz=raiz,
    )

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
            musica = cambios["musica"]
            if isinstance(musica, list):
                print(f"  musica: {len(musica)} escenas "
                      f"({', '.join(str(seg.get('situacion')) for seg in musica)})")
                for seg in musica:
                    print(f"    {seg.get('en_linea')}–{seg.get('hasta_linea')}  "
                          f"{seg.get('archivo')}  vol {seg.get('volumen')}  "
                          f"[{seg.get('situacion')}]")
            else:
                print(f"  musica: {musica['archivo']} "
                      f"(situacion {situacion}, volumen {musica['volumen']})")
        if "sfx" in cambios:
            print(f"  sfx: {len(cambios['sfx'])} efectos")
            for cue in cambios["sfx"]:
                print(f"    {cue['en']:7.2f}s  {cue['archivo']}  vol {cue['volumen']}")
        if not cambios:
            print("  nada que cambiar (ya habia musica y sfx; usa --forzar).")
    else:
        print(json.dumps({"musica": propuesta["musica"],
                          "situacion": situacion,
                          "sfx": propuesta["sfx"]},
                         ensure_ascii=False, indent=2))
        print("Sin --escribir no se ha modificado proyecto.json.")
        print("Siguiente: python herramientas/audio_ambiente.py --proyecto RUTA --revisar")


if __name__ == "__main__":
    main()
