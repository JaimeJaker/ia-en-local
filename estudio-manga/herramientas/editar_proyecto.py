# -*- coding: utf-8 -*-
"""Herramienta de edición segura para proyectos de estudio-manga.

Evita que el modelo local edite JSONs grandes a mano (guion.json y proyecto.json).
Cada subcomando valida IDs de paneles, rangos de pausas, rótulos y catálogos
locales antes de guardar de forma atómica, e indica qué paso del pipeline toca
re-ejecutar.

Uso:
    python editar_proyecto.py editar-linea --proyecto RUTA --id L14 --texto "..."
    python editar_proyecto.py dividir-linea --proyecto RUTA --id L30 --texto1 "..." --paneles1 P034 --texto2 "..." --paneles2 P035,P036
    python editar_proyecto.py unir-lineas --proyecto RUTA --id1 L10 --id2 L11
    python editar_proyecto.py reemplazar-nombre --proyecto RUTA --buscar "Yun Gar Ram" --poner "Yoon Garam"
    python editar_proyecto.py configurar --proyecto RUTA --titulo-dur 0 --encuadre contain
    python editar_proyecto.py set-musica --proyecto RUTA --situacion emotivo --volumen 0.11
    python editar_proyecto.py set-musicas --proyecto RUTA --segmentos escenas_musica.json
    python editar_proyecto.py add-musica --proyecto RUTA --situacion accion --en-linea L08 --hasta-linea L18
    python editar_proyecto.py remove-musica --proyecto RUTA --en-linea L08
    python editar_proyecto.py add-sfx --proyecto RUTA --en 17.13 --archivo sub_drop.wav
    python editar_proyecto.py remove-sfx --proyecto RUTA --en 17.13
    python editar_proyecto.py desplazar-sfx --proyecto RUTA --delta -4.0
"""
import argparse
import json
import math
import os
import re
from pathlib import Path

from comun import ROOT_MONOREPO, cargar_json, cargar_proyecto, guardar_json
from contratos import MAX_PANELES_SIMULTANEOS

MUSICA_CATALOGO = Path(ROOT_MONOREPO) / "musica-fondo" / "catalogo.json"
MUSICA_DIR = Path(ROOT_MONOREPO) / "musica-fondo" / "pistas"
SFX_CATALOGO = Path(ROOT_MONOREPO) / "sfx-locales" / "catalogo.json"
SFX_DIR = Path(ROOT_MONOREPO) / "sfx-locales" / "wav"


def _parse_bool(valor):
    if isinstance(valor, bool):
        return valor
    texto = str(valor).strip().lower()
    if texto in {"true", "1", "si", "sí", "yes"}:
        return True
    if texto in {"false", "0", "no"}:
        return False
    raise SystemExit(f"Valor booleano inválido: {valor!r}. Usa true o false.")


def _cargar_proyecto_crudo(proyecto_arg):
    cfg = cargar_proyecto(proyecto_arg)
    raiz = cfg["_raiz"]
    ruta = os.path.join(raiz, "proyecto.json")
    with open(ruta, encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        raise SystemExit(f"{ruta} debe contener un objeto JSON.")
    return raiz, ruta, raw


def _cargar_guion(raiz, guion_nombre):
    ruta = os.path.join(raiz, guion_nombre)
    if not os.path.isfile(ruta):
        raise SystemExit(f"No existe el guion: {ruta}")
    guion = cargar_json(ruta)
    lineas = guion.get("lineas") if isinstance(guion, dict) else None
    if not isinstance(lineas, list) or not lineas:
        raise SystemExit(f"El guion {ruta} no contiene una lista 'lineas' válida.")
    return ruta, guion


def _cargar_paneles_validos(raiz):
    ruta = os.path.join(raiz, "paneles.json")
    if not os.path.isfile(ruta):
        raise SystemExit(f"Falta {ruta}. Ejecuta paneles.py primero.")
    paneles = cargar_json(ruta)
    if not isinstance(paneles, list) or not paneles:
        raise SystemExit(f"{ruta} no contiene paneles válidos.")
    return {str(p["id"]).strip().upper() for p in paneles if isinstance(p, dict) and p.get("id")}


def _norm_panel(pid):
    s = str(pid).strip().upper().split("/")[0]
    if re.fullmatch(r"\d+", s):
        s = "P" + s.zfill(3)
    return s


def _parse_paneles(valor, validos):
    if isinstance(valor, str):
        bruto = [p.strip() for p in valor.split(",") if p.strip()]
    elif isinstance(valor, list):
        bruto = [str(p).strip() for p in valor if str(p).strip()]
    else:
        bruto = []
    if not 1 <= len(bruto) <= MAX_PANELES_SIMULTANEOS:
        raise SystemExit(
            "Cada línea debe referenciar entre 1 y "
            f"{MAX_PANELES_SIMULTANEOS} paneles "
            "(1 por defecto; varios solo si son acción/reacción simultánea)."
        )
    pids = []
    for p in bruto:
        pid = _norm_panel(p)
        if pid not in validos:
            raise SystemExit(f"Panel inexistente '{p}' -> '{pid}'.")
        if pid in pids:
            raise SystemExit(f"Panel repetido en la misma línea: '{pid}'.")
        pids.append(pid)
    return pids


def _validar_pausa(valor):
    try:
        pausa = float(valor)
    except (TypeError, ValueError):
        raise SystemExit(f"Pausa inválida: {valor!r}.")
    if not math.isfinite(pausa) or not 0.2 <= pausa <= 0.5:
        raise SystemExit(f"La pausa debe estar entre 0.2 y 0.5 (recibido: {pausa}).")
    return round(pausa, 3)


def _validar_rotulo(valor):
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise SystemExit("El rótulo debe ser texto.")
    limpio = " ".join(valor.split())
    if len(limpio) > 64:
        raise SystemExit("El rótulo no puede superar los 64 caracteres.")
    return limpio


def _renumerar_lineas(lineas):
    for idx, linea in enumerate(lineas, start=1):
        linea["id"] = f"L{idx:02d}"


def _avisos_paneles(lineas):
    """Avisa cuando una línea usa más de un panel, que deben ser simultáneos."""
    avisos = []
    for linea in lineas:
        pids = [p for p in (linea.get("paneles") or []) if isinstance(p, str)]
        if len(pids) > MAX_PANELES_SIMULTANEOS:
            avisos.append(
                f"{linea.get('id', '?')} usa {len(pids)} paneles: máximo "
                f"{MAX_PANELES_SIMULTANEOS} simultáneos."
            )
        elif len(pids) > 1:
            ids = ", ".join(pids)
            avisos.append(
                f"{linea.get('id', '?')} usa {len(pids)} paneles ({ids}): "
                "solo si muestran acción/reacción simultánea; si no, deja 1."
            )
    return avisos


def _buscar_linea_idx(lineas, lid):
    objetivo = str(lid).strip().upper()
    for idx, ln in enumerate(lineas):
        if str(ln.get("id", "")).strip().upper() == objetivo:
            return idx
    raise SystemExit(f"No existe la línea '{lid}' en el guion.")


def _catalogo_items(ruta, clave):
    if not ruta.is_file():
        return []
    datos = cargar_json(str(ruta))
    items = datos.get(clave) if isinstance(datos, dict) else None
    return items if isinstance(items, list) else []


def _existe_recurso(nombre, raiz_proyecto, biblioteca):
    limpio = str(nombre or "").strip()
    if not limpio:
        return False
    p = Path(limpio).expanduser()
    if p.is_absolute():
        return p.is_file()
    if (Path(raiz_proyecto) / p).is_file():
        return True
    if "/" not in limpio and "\\" not in limpio:
        return (biblioteca / limpio).is_file()
    return False


def _emitir(resultado, como_json=False):
    if como_json:
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return
    print(resultado["mensaje"])
    for aviso in resultado.get("avisos", []):
        print(f"AVISO: {aviso}")
    if resultado.get("siguiente_paso"):
        print(f"Siguiente: {resultado['siguiente_paso']}")


def cmd_editar_linea(args):
    raiz, _, _ = _cargar_proyecto_crudo(args.proyecto)
    ruta_guion, guion = _cargar_guion(raiz, args.guion)
    lineas = guion["lineas"]
    idx = _buscar_linea_idx(lineas, args.id)
    linea = lineas[idx]

    cambios = []
    if args.texto is not None:
        texto = " ".join(args.texto.split())
        if not texto:
            raise SystemExit("El texto de la línea no puede quedar vacío.")
        linea["texto"] = texto
        cambios.append("texto")
    if args.paneles is not None:
        validos = _cargar_paneles_validos(raiz)
        linea["paneles"] = _parse_paneles(args.paneles, validos)
        cambios.append("paneles")
    if args.pausa is not None:
        linea["pausa"] = _validar_pausa(args.pausa)
        cambios.append("pausa")
    if args.rotulo is not None:
        rotulo = _validar_rotulo(args.rotulo)
        if rotulo:
            linea["rotulo"] = rotulo
        else:
            linea.pop("rotulo", None)
        cambios.append("rotulo")
    if args.emocion is not None:
        emocion = str(args.emocion).strip()
        if emocion:
            linea["emocion"] = emocion
        else:
            linea.pop("emocion", None)
        cambios.append("emocion")

    if not cambios:
        raise SystemExit("No se indicó ningún campo a modificar (--texto, --paneles, --pausa, --rotulo, --emocion).")

    guardar_json(ruta_guion, guion)
    siguiente = "audio.py -> render.py" if any(c in cambios for c in ("texto", "pausa", "emocion")) else "render.py"
    avisos = _avisos_paneles([linea]) if "paneles" in cambios else []
    return {
        "ok": True,
        "archivo": ruta_guion,
        "id": linea["id"],
        "cambios": cambios,
        "avisos": avisos,
        "mensaje": f"Línea {linea['id']} actualizada ({', '.join(cambios)}).",
        "siguiente_paso": siguiente,
    }


def cmd_dividir_linea(args):
    raiz, _, _ = _cargar_proyecto_crudo(args.proyecto)
    ruta_guion, guion = _cargar_guion(raiz, args.guion)
    validos = _cargar_paneles_validos(raiz)
    lineas = guion["lineas"]
    idx = _buscar_linea_idx(lineas, args.id)
    original = lineas[idx]

    texto1 = " ".join(args.texto1.split())
    texto2 = " ".join(args.texto2.split())
    if not texto1 or not texto2:
        raise SystemExit("--texto1 y --texto2 no pueden estar vacíos.")

    pausa_base = float(original.get("pausa", 0.25))
    pausa1 = _validar_pausa(args.pausa1 if args.pausa1 is not None else pausa_base)
    pausa2 = _validar_pausa(args.pausa2 if args.pausa2 is not None else pausa_base)
    paneles1 = _parse_paneles(args.paneles1, validos)
    paneles2 = _parse_paneles(args.paneles2, validos)

    nueva1 = {"texto": texto1, "paneles": paneles1, "pausa": pausa1}
    nueva2 = {"texto": texto2, "paneles": paneles2, "pausa": pausa2}

    rotulo1 = _validar_rotulo(args.rotulo1) if args.rotulo1 is not None else original.get("rotulo")
    rotulo2 = _validar_rotulo(args.rotulo2) if args.rotulo2 is not None else None
    if rotulo1:
        nueva1["rotulo"] = rotulo1
    if rotulo2:
        nueva2["rotulo"] = rotulo2

    lineas[idx:idx + 1] = [nueva1, nueva2]
    _renumerar_lineas(lineas)
    guardar_json(ruta_guion, guion)
    return {
        "ok": True,
        "archivo": ruta_guion,
        "nuevos_ids": [nueva1["id"], nueva2["id"]],
        "total_lineas": len(lineas),
        "avisos": _avisos_paneles([nueva1, nueva2]),
        "mensaje": f"Línea {args.id} dividida en {nueva1['id']} y {nueva2['id']} (total: {len(lineas)} líneas).",
        "siguiente_paso": "regenerar voz/WAVs afectados -> audio.py -> render.py",
    }


def cmd_unir_lineas(args):
    raiz, _, _ = _cargar_proyecto_crudo(args.proyecto)
    ruta_guion, guion = _cargar_guion(raiz, args.guion)
    lineas = guion["lineas"]
    idx1 = _buscar_linea_idx(lineas, args.id1)
    idx2 = _buscar_linea_idx(lineas, args.id2)
    if idx2 != idx1 + 1:
        raise SystemExit(f"Solo se pueden unir líneas consecutivas ({args.id1} y {args.id2} no lo son).")

    ln1, ln2 = lineas[idx1], lineas[idx2]
    if args.texto is not None:
        texto = " ".join(args.texto.split())
        if not texto:
            raise SystemExit("El texto combinado no puede estar vacío.")
    else:
        texto = f"{ln1['texto'].strip()} {ln2['texto'].strip()}".strip()

    if args.paneles is not None:
        validos = _cargar_paneles_validos(raiz)
        paneles = _parse_paneles(args.paneles, validos)
    else:
        paneles = []
        for p in list(ln1.get("paneles", [])) + list(ln2.get("paneles", [])):
            pid = _norm_panel(p)
            if pid not in paneles:
                paneles.append(pid)
        if not 1 <= len(paneles) <= MAX_PANELES_SIMULTANEOS:
            raise SystemExit(
                f"La unión combina {len(paneles)} paneles (máximo "
                f"{MAX_PANELES_SIMULTANEOS}). Pasa --paneles explícitamente."
            )

    pausa = _validar_pausa(args.pausa if args.pausa is not None else ln2.get("pausa", 0.25))
    combinada = {"texto": texto, "paneles": paneles, "pausa": pausa}
    rotulo = ln1.get("rotulo") or ln2.get("rotulo")
    if rotulo:
        combinada["rotulo"] = rotulo

    lineas[idx1:idx2 + 1] = [combinada]
    _renumerar_lineas(lineas)
    guardar_json(ruta_guion, guion)
    return {
        "ok": True,
        "archivo": ruta_guion,
        "id": combinada["id"],
        "total_lineas": len(lineas),
        "avisos": _avisos_paneles([combinada]),
        "mensaje": f"Líneas {args.id1} y {args.id2} unidas en {combinada['id']} (total: {len(lineas)} líneas).",
        "siguiente_paso": "regenerar voz/WAVs afectados -> audio.py -> render.py",
    }


def cmd_reemplazar_nombre(args):
    if not args.buscar:
        raise SystemExit("--buscar no puede estar vacío.")
    raiz, _, _ = _cargar_proyecto_crudo(args.proyecto)
    ruta_guion, guion = _cargar_guion(raiz, args.guion)
    flags = re.IGNORECASE if args.ignorar_mayusculas else 0
    patron = re.compile(re.escape(args.buscar), flags)

    tocadas = 0
    reemplazos = 0
    for linea in guion["lineas"]:
        cambio_linea = False
        if isinstance(linea.get("texto"), str):
            nuevo, n = patron.subn(args.poner, linea["texto"])
            if n > 0:
                linea["texto"] = nuevo
                reemplazos += n
                cambio_linea = True
        if not args.solo_texto and isinstance(linea.get("rotulo"), str):
            nuevo_r, n_r = patron.subn(args.poner, linea["rotulo"])
            if n_r > 0:
                linea["rotulo"] = _validar_rotulo(nuevo_r)
                reemplazos += n_r
                cambio_linea = True
        if cambio_linea:
            tocadas += 1

    if reemplazos == 0:
        return {
            "ok": True,
            "archivo": ruta_guion,
            "lineas_modificadas": 0,
            "reemplazos": 0,
            "mensaje": f"No se encontraron ocurrencias de {args.buscar!r}.",
            "siguiente_paso": None,
        }

    guardar_json(ruta_guion, guion)
    return {
        "ok": True,
        "archivo": ruta_guion,
        "lineas_modificadas": tocadas,
        "reemplazos": reemplazos,
        "mensaje": f"Reemplazado {args.buscar!r} -> {args.poner!r}: {reemplazos} veces en {tocadas} líneas.",
        "siguiente_paso": "audio.py -> render.py",
    }


def cmd_configurar(args):
    _, ruta_cfg, raw = _cargar_proyecto_crudo(args.proyecto)
    cambios = []
    re_audio = False
    re_assets = False

    if args.titulo_dur is not None:
        val = float(args.titulo_dur)
        if not math.isfinite(val) or val < 0:
            raise SystemExit("--titulo-dur debe ser >= 0.")
        raw["titulo_dur"] = round(val, 3)
        cambios.append("titulo_dur")
        re_audio = True
        re_assets = True

    if args.cierre_dur is not None:
        val = float(args.cierre_dur)
        if not math.isfinite(val) or val < 0:
            raise SystemExit("--cierre-dur debe ser >= 0.")
        raw["cierre_dur"] = round(val, 3)
        cambios.append("cierre_dur")
        re_audio = True
        re_assets = True

    if args.encuadre is not None:
        raw["encuadre"] = args.encuadre
        cambios.append("encuadre")
        re_assets = True

    if args.limpiar_voz is not None:
        raw["limpiar_voz"] = _parse_bool(args.limpiar_voz)
        cambios.append("limpiar_voz")
        re_audio = True

    if args.recortar_silencios is not None:
        raw["recortar_silencios"] = _parse_bool(args.recortar_silencios)
        cambios.append("recortar_silencios")
        re_audio = True

    if args.filtro_voz is not None:
        raw["filtro_voz"] = args.filtro_voz.strip()
        cambios.append("filtro_voz")
        re_audio = True

    if args.personajes is not None:
        raw["personajes"] = args.personajes.strip()
        cambios.append("personajes")

    if args.direccion_lectura is not None:
        raw["direccion_lectura"] = args.direccion_lectura
        cambios.append("direccion_lectura")

    if args.perfil_voz is not None:
        raw["perfil_voz"] = args.perfil_voz.strip()
        cambios.append("perfil_voz")

    if args.usar_director is not None:
        raw["usar_director"] = _parse_bool(args.usar_director)
        cambios.append("usar_director")

    if args.fps is not None:
        if args.fps < 1 or args.fps > 120:
            raise SystemExit("--fps debe estar entre 1 y 120.")
        raw["fps"] = int(args.fps)
        cambios.append("fps")

    if args.crf is not None:
        if args.crf < 0 or args.crf > 51:
            raise SystemExit("--crf debe estar entre 0 y 51.")
        raw["crf"] = int(args.crf)
        cambios.append("crf")

    if not cambios:
        raise SystemExit("No se indicó ningún parámetro de configuración a cambiar.")

    guardar_json(ruta_cfg, raw)
    pasos = []
    if re_audio:
        pasos.append("audio.py")
    if re_assets:
        pasos.append("assets.py")
    pasos.append("render.py")
    return {
        "ok": True,
        "archivo": ruta_cfg,
        "cambios": cambios,
        "mensaje": f"proyecto.json actualizado ({', '.join(cambios)}).",
        "siguiente_paso": " -> ".join(pasos),
    }


def cmd_set_musica(args):
    raiz, ruta_cfg, raw = _cargar_proyecto_crudo(args.proyecto)
    pistas = _catalogo_items(MUSICA_CATALOGO, "pistas")
    if not args.archivo and not args.situacion:
        raise SystemExit("Indica --archivo o --situacion.")

    musica = {}
    if args.archivo:
        if not _existe_recurso(args.archivo, raiz, MUSICA_DIR):
            raise SystemExit(f"No existe la música {args.archivo!r} en el proyecto ni en {MUSICA_DIR}.")
        musica["archivo"] = args.archivo.strip()
    else:
        clave = args.situacion.strip().lower()
        disponibles = [
            p for p in pistas
            if clave in [str(s).lower() for s in p.get("situaciones", [])]
        ]
        if not disponibles:
            raise SystemExit(f"No hay pistas en el catálogo local para la situación {args.situacion!r}.")
        musica["situacion"] = clave

    if args.volumen is not None:
        vol = float(args.volumen)
        if not math.isfinite(vol) or not 0.0 <= vol <= 1.0:
            raise SystemExit("--volumen debe estar entre 0.0 y 1.0.")
        musica["volumen"] = round(vol, 3)
    else:
        musica["volumen"] = 0.11

    musica["entrada"] = round(max(0.0, float(args.entrada)), 3)
    musica["salida"] = round(max(0.0, float(args.salida)), 3)
    musica["bucle"] = _parse_bool(args.bucle)

    raw["musica"] = musica
    guardar_json(ruta_cfg, raw)
    return {
        "ok": True,
        "archivo": ruta_cfg,
        "musica": musica,
        "mensaje": f"Música configurada en proyecto.json: {musica.get('archivo') or musica.get('situacion')}.",
        "siguiente_paso": "render.py",
    }


def _lineas_y_total(raiz):
    """Devuelve (lineas [{id,inicio,fin}], total) desde timeline o guion."""
    tl_path = os.path.join(raiz, "build", "timeline.json")
    if os.path.isfile(tl_path):
        try:
            tl = cargar_json(tl_path)
        except (OSError, ValueError):
            tl = None
        if isinstance(tl, dict):
            lineas = []
            for ln in tl.get("lineas") or []:
                if not isinstance(ln, dict) or not ln.get("id"):
                    continue
                try:
                    inicio = float(ln.get("inicio"))
                    fin = float(ln.get("fin", inicio))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(inicio) and math.isfinite(fin):
                    lineas.append({
                        "id": str(ln["id"]).strip().upper(),
                        "inicio": inicio, "fin": fin,
                    })
            if lineas:
                try:
                    total = float(tl.get("total"))
                except (TypeError, ValueError):
                    total = lineas[-1]["fin"]
                if not math.isfinite(total):
                    total = lineas[-1]["fin"]
                return lineas, total
    guion_path = os.path.join(raiz, "guion.json")
    if os.path.isfile(guion_path):
        try:
            guion = cargar_json(guion_path)
        except (OSError, ValueError):
            guion = None
        if isinstance(guion, dict):
            lineas = [
                {"id": str(ln["id"]).strip().upper(), "inicio": None, "fin": None}
                for ln in guion.get("lineas") or []
                if isinstance(ln, dict) and ln.get("id")
            ]
            if lineas:
                return lineas, None
    return [], None


def _pista_para(pistas, archivo=None, situacion=None):
    if archivo:
        nombre = os.path.basename(str(archivo).strip())
        for p in pistas:
            if str(p.get("archivo", "")).strip() == str(archivo).strip() or str(p.get("archivo", "")).strip() == nombre:
                return p
    if situacion:
        clave = str(situacion).strip().lower()
        for p in pistas:
            if clave in [str(s).lower() for s in p.get("situaciones", [])]:
                return p
    return {}


def _normalizar_musica_segmento(item, pistas, raiz, lineas, etiqueta="musica",
                                defaults=None):
    """Valida un segmento de música (lista por escenas) y lo normaliza."""
    if not isinstance(item, dict):
        raise SystemExit(f"{etiqueta} debe ser un objeto JSON.")
    defaults = defaults or {}
    por_id = {ln["id"]: ln for ln in lineas}
    seg = {}

    archivo = item.get("archivo")
    situacion = item.get("situacion")
    if archivo is not None:
        if not isinstance(archivo, str) or not archivo.strip():
            raise SystemExit(f"{etiqueta}: 'archivo' debe ser una cadena no vacía.")
        archivo = archivo.strip()
        if not _existe_recurso(archivo, raiz, MUSICA_DIR):
            raise SystemExit(f"{etiqueta}: no existe la música {archivo!r} en el proyecto ni en {MUSICA_DIR}.")
        seg["archivo"] = archivo
    elif situacion is not None:
        if not isinstance(situacion, str) or not situacion.strip():
            raise SystemExit(f"{etiqueta}: 'situacion' debe ser una cadena no vacía.")
        clave = situacion.strip().lower()
        if not _pista_para(pistas, situacion=clave):
            raise SystemExit(f"{etiqueta}: no hay pistas en el catálogo local para la situación {clave!r}.")
        seg["situacion"] = clave
    else:
        raise SystemExit(f"{etiqueta} requiere 'archivo' o 'situacion'.")

    if archivo is not None and isinstance(situacion, str) and situacion.strip():
        clave = situacion.strip().lower()
        if _pista_para(pistas, situacion=clave):
            seg["situacion"] = clave

    en_linea = item.get("en_linea", item.get("inicio_linea"))
    hasta_linea = item.get("hasta_linea", item.get("fin_linea"))
    for campo, valor in (("en_linea", en_linea), ("hasta_linea", hasta_linea)):
        if valor is None:
            continue
        if not isinstance(valor, str) or not valor.strip():
            raise SystemExit(f"{etiqueta}: '{campo}' debe ser un ID de línea válido.")
        lid = valor.strip().upper()
        if not lineas:
            raise SystemExit(
                f"{etiqueta}: '{campo}' requiere guion.json o build/timeline.json para validar líneas."
            )
        if lid not in por_id:
            raise SystemExit(f"{etiqueta}: la línea '{lid}' de '{campo}' no existe en el guion/timeline.")
        seg[campo] = lid

    for campo, claves in (("en", ("en", "inicio")), ("hasta", ("hasta", "fin"))):
        valor = None
        for clave in claves:
            if item.get(clave) is not None:
                valor = item.get(clave)
                break
        if valor is None:
            continue
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(float(valor)) or float(valor) < 0:
            raise SystemExit(f"{etiqueta}: '{campo}' debe ser un número no negativo.")
        seg[campo] = round(float(valor), 3)

    volumen = item.get("volumen")
    if volumen is None:
        volumen = defaults.get("volumen")
    if volumen is None:
        pista = _pista_para(pistas, archivo=seg.get("archivo"), situacion=seg.get("situacion"))
        try:
            volumen = float(pista.get("volumen_con_voz", 0.11))
        except (TypeError, ValueError):
            volumen = 0.11
        volumen = min(0.14, max(0.10, volumen))
    if isinstance(volumen, bool) or not isinstance(volumen, (int, float)) or not math.isfinite(float(volumen)) or not 0.0 <= float(volumen) <= 1.0:
        raise SystemExit(f"{etiqueta}: 'volumen' debe estar entre 0.0 y 1.0.")
    seg["volumen"] = round(float(volumen), 3)

    for campo, defecto in (("entrada", defaults.get("entrada", 0.8)),
                           ("salida", defaults.get("salida", 1.0))):
        valor = item.get(campo, defecto)
        if valor is None:
            valor = defecto
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(float(valor)) or float(valor) < 0:
            raise SystemExit(f"{etiqueta}: '{campo}' debe ser un número no negativo.")
        seg[campo] = round(float(valor), 3)

    bucle = item.get("bucle", defaults.get("bucle", True))
    seg["bucle"] = _parse_bool(bucle)
    return seg


def _ventana_musica(seg, lineas, total):
    ids = [ln["id"] for ln in lineas]
    por_id = {ln["id"]: ln for ln in lineas}
    con_tiempos = bool(lineas) and all(ln["inicio"] is not None for ln in lineas)
    en_linea = seg.get("en_linea")
    hasta_linea = seg.get("hasta_linea")
    if en_linea and con_tiempos:
        inicio = float(por_id[en_linea]["inicio"])
    elif en_linea and en_linea in por_id:
        inicio = float(ids.index(en_linea))
    else:
        inicio = float(seg.get("en", 0.0))
    if hasta_linea and con_tiempos:
        fin = float(por_id[hasta_linea]["fin"])
    elif hasta_linea and hasta_linea in por_id:
        fin = float(ids.index(hasta_linea) + 1)
    elif "hasta" in seg:
        fin = float(seg["hasta"])
    else:
        fin = float(total) if total is not None else float(len(ids))
    return inicio, fin


def _ordenar_musicas(segmentos, lineas, total):
    pares = []
    for orden, seg in enumerate(segmentos):
        inicio, fin = _ventana_musica(seg, lineas, total)
        pares.append((inicio, fin, orden, seg))
    pares.sort(key=lambda x: (x[0], x[1], x[2]))
    return [x[3] for x in pares]


def _solapes_musica(segmentos, lineas, total):
    solapes = []
    previo = None
    for seg in segmentos:
        inicio, fin = _ventana_musica(seg, lineas, total)
        if previo is not None and inicio < previo[1] - 0.05:
            solapes.append(
                f"{previo[2]} ({previo[0]:.2f}–{previo[1]:.2f}s) y "
                f"{seg.get('en_linea') or seg.get('archivo') or 'segmento'} "
                f"({inicio:.2f}–{fin:.2f}s)"
            )
        if previo is None or fin > previo[1]:
            previo = (inicio, fin, seg.get("en_linea") or seg.get("archivo") or "segmento")
    return solapes


def _avisos_musicas(segmentos, lineas, total):
    avisos = []
    if not segmentos:
        return avisos
    ventanas = [_ventana_musica(seg, lineas, total) for seg in segmentos]
    con_tiempos = bool(lineas) and lineas[0].get("inicio") is not None
    for (i0, f0), (i1, f1) in zip(ventanas, ventanas[1:]):
        if i1 > f0 + 0.05:
            if con_tiempos:
                avisos.append(f"hueco de {i1 - f0:.2f}s entre segmentos de música.")
            else:
                avisos.append("hueco entre segmentos de música (hay líneas sin cubrir).")
    claves = set()
    for seg in segmentos:
        clave = seg.get("situacion") or seg.get("archivo")
        if clave:
            claves.add(str(clave).lower())
    if len(claves) < 2:
        avisos.append("la lista usa un solo ánimo/pista; R12 pide 2–3 ánimos distintos por escenas.")
    for a, b in zip(segmentos, segmentos[1:]):
        mismo_archivo = bool(a.get("archivo") and b.get("archivo") and a["archivo"] == b["archivo"])
        mismo_sit = (not a.get("archivo") and not b.get("archivo")
                     and a.get("situacion") == b.get("situacion"))
        if mismo_archivo or mismo_sit:
            avisos.append("la misma pista/ánimo se repite en escenas contiguas; cambia de pista o de ánimo.")
    return avisos


def cmd_set_musicas(args):
    raiz, ruta_cfg, raw = _cargar_proyecto_crudo(args.proyecto)
    pistas = _catalogo_items(MUSICA_CATALOGO, "pistas")
    valor = args.segmentos
    if valor is None:
        raise SystemExit("Indica --segmentos con una lista JSON o una ruta a un archivo .json.")
    texto = valor.strip()
    datos = None
    if texto.startswith("[") or texto.startswith("{"):
        try:
            datos = json.loads(texto)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"--segmentos no es JSON válido: {exc}") from exc
    else:
        ruta = valor if os.path.isabs(valor) else os.path.join(raiz, valor)
        if not os.path.isfile(ruta):
            raise SystemExit(f"No existe el archivo de segmentos: {ruta}")
        datos = cargar_json(ruta)
    if isinstance(datos, dict):
        datos = datos.get("musica", datos.get("escenas"))
    if not isinstance(datos, list) or not datos:
        raise SystemExit("--segmentos debe contener una lista no vacía de segmentos de música.")

    lineas, total = _lineas_y_total(raiz)
    segmentos = [
        _normalizar_musica_segmento(item, pistas, raiz, lineas,
                                    etiqueta=f"musica[{i}]")
        for i, item in enumerate(datos, start=1)
    ]
    segmentos = _ordenar_musicas(segmentos, lineas, total)
    solapes = _solapes_musica(segmentos, lineas, total)
    if solapes:
        raise SystemExit(
            "Los segmentos de música se solapan: " + "; ".join(solapes)
            + ". Ajusta hasta_linea/en_linea para encadenarlos sin solape."
        )
    avisos = _avisos_musicas(segmentos, lineas, total)
    raw["musica"] = segmentos
    guardar_json(ruta_cfg, raw)
    return {
        "ok": True,
        "archivo": ruta_cfg,
        "musica": segmentos,
        "total_segmentos": len(segmentos),
        "avisos": avisos,
        "mensaje": f"Música por escenas guardada ({len(segmentos)} segmentos).",
        "siguiente_paso": "audio_ambiente.py --revisar -> render.py",
    }


def cmd_add_musica(args):
    raiz, ruta_cfg, raw = _cargar_proyecto_crudo(args.proyecto)
    pistas = _catalogo_items(MUSICA_CATALOGO, "pistas")
    if not args.archivo and not args.situacion:
        raise SystemExit("Indica --archivo o --situacion.")
    lineas, total = _lineas_y_total(raiz)

    item = {
        "en_linea": args.en_linea,
        "hasta_linea": args.hasta_linea,
        "en": args.en,
        "hasta": args.hasta,
        "volumen": args.volumen,
        "entrada": args.entrada,
        "salida": args.salida,
        "bucle": args.bucle,
    }
    if args.archivo is not None:
        item["archivo"] = args.archivo
    if args.situacion is not None:
        item["situacion"] = args.situacion
    nuevo = _normalizar_musica_segmento(
        item, pistas, raiz, lineas, etiqueta="nuevo segmento",
        defaults={"entrada": 0.8, "salida": 1.0, "bucle": True},
    )

    existente = raw.get("musica")
    base = []
    if isinstance(existente, list):
        base = [
            _normalizar_musica_segmento(seg, pistas, raiz, lineas,
                                        etiqueta=f"musica[{i}]")
            for i, seg in enumerate(existente, start=1)
        ]
    elif isinstance(existente, dict):
        base = [_normalizar_musica_segmento(existente, pistas, raiz, lineas,
                                            etiqueta="musica actual")]
    elif isinstance(existente, str) and existente.strip():
        raise SystemExit(
            "La música actual es una ruta histórica; usa set-musicas para "
            "definir la lista de escenas."
        )
    base.append(nuevo)
    base = _ordenar_musicas(base, lineas, total)
    solapes = _solapes_musica(base, lineas, total)
    if solapes:
        raise SystemExit(
            "El nuevo segmento se solapa con la música existente: "
            + "; ".join(solapes)
            + ". Ajusta --en-linea/--hasta-linea o usa set-musicas."
        )
    avisos = _avisos_musicas(base, lineas, total)
    raw["musica"] = base
    guardar_json(ruta_cfg, raw)
    return {
        "ok": True,
        "archivo": ruta_cfg,
        "musica": nuevo,
        "total_segmentos": len(base),
        "avisos": avisos,
        "mensaje": f"Segmento de música añadido ({len(base)} en total).",
        "siguiente_paso": "audio_ambiente.py --revisar -> render.py",
    }


def cmd_remove_musica(args):
    _, ruta_cfg, raw = _cargar_proyecto_crudo(args.proyecto)
    actual = raw.get("musica")
    if actual is None or actual == []:
        raise SystemExit("No hay música configurada en proyecto.json.")
    if not isinstance(actual, list):
        if args.todos:
            raw["musica"] = []
            guardar_json(ruta_cfg, raw)
            return {
                "ok": True, "archivo": ruta_cfg, "eliminados": 1,
                "total_segmentos": 0,
                "mensaje": "Música de proyecto eliminada.",
                "siguiente_paso": "render.py",
            }
        raise SystemExit(
            "La música actual no es una lista de escenas; usa set-musica o --todos."
        )

    eliminados = 0
    restantes = list(actual)
    if args.todos:
        eliminados = len(restantes)
        restantes = []
    elif args.indice is not None:
        idx = int(args.indice) - 1
        if not 0 <= idx < len(restantes):
            raise SystemExit(f"Índice de música fuera de rango (1..{len(restantes)}).")
        restantes.pop(idx)
        eliminados = 1
    elif args.en_linea is not None:
        objetivo = args.en_linea.strip().upper()
        nueva = []
        for seg in restantes:
            if isinstance(seg, dict) and str(seg.get("en_linea", "")).strip().upper() == objetivo:
                eliminados += 1
            else:
                nueva.append(seg)
        restantes = nueva
    elif args.hasta_linea is not None:
        objetivo = args.hasta_linea.strip().upper()
        nueva = []
        for seg in restantes:
            if isinstance(seg, dict) and str(seg.get("hasta_linea", "")).strip().upper() == objetivo:
                eliminados += 1
            else:
                nueva.append(seg)
        restantes = nueva
    elif args.archivo is not None:
        objetivo = args.archivo.strip()
        nueva = []
        for seg in restantes:
            if isinstance(seg, dict) and str(seg.get("archivo", "")).strip() == objetivo:
                eliminados += 1
            else:
                nueva.append(seg)
        restantes = nueva
    elif args.situacion is not None:
        objetivo = args.situacion.strip().lower()
        nueva = []
        for seg in restantes:
            if isinstance(seg, dict) and str(seg.get("situacion", "")).strip().lower() == objetivo:
                eliminados += 1
            else:
                nueva.append(seg)
        restantes = nueva
    else:
        raise SystemExit("Indica --en-linea, --hasta-linea, --archivo, --situacion, --indice o --todos.")

    if eliminados == 0:
        raise SystemExit("No se encontró ningún segmento de música coincidente para eliminar.")
    raw["musica"] = restantes
    guardar_json(ruta_cfg, raw)
    return {
        "ok": True,
        "archivo": ruta_cfg,
        "eliminados": eliminados,
        "total_segmentos": len(restantes),
        "mensaje": f"Eliminado(s) {eliminados} segmento(s) de música (quedan {len(restantes)}).",
        "siguiente_paso": "audio_ambiente.py --revisar -> render.py",
    }


def _sfx_sort_key(item, fps, inicios_linea):
    if "en_linea" in item:
        lid = str(item["en_linea"]).strip().upper()
        if lid in inicios_linea:
            return inicios_linea[lid] + float(item.get("offset", 0.0))
        m = re.search(r"\d+", lid)
        return float(m.group(0)) * 1000.0 if m else 0.0
    if "en" in item:
        return float(item["en"])
    return float(item.get("frame", 0)) / max(1, int(fps))


def cmd_add_sfx(args):
    raiz, ruta_cfg, raw = _cargar_proyecto_crudo(args.proyecto)
    efectos = {e["archivo"]: e for e in _catalogo_items(SFX_CATALOGO, "efectos") if e.get("archivo")}
    archivo = args.archivo.strip()
    if not _existe_recurso(archivo, raiz, SFX_DIR):
        raise SystemExit(f"No existe el SFX {archivo!r} en el proyecto ni en {SFX_DIR}.")

    modos = sum(x is not None for x in (args.en, args.frame, args.en_linea))
    if modos != 1:
        raise SystemExit("Indica exactamente uno de --en (segundos), --frame o --en-linea.")

    nuevo = {"archivo": archivo}
    if args.en_linea is not None:
        lid = str(args.en_linea).strip().upper()
        guion_path = os.path.join(raiz, "guion.json")
        if os.path.isfile(guion_path):
            guion = cargar_json(guion_path)
            _buscar_linea_idx(guion.get("lineas") or [], lid)
        offset = float(args.offset)
        if not math.isfinite(offset):
            raise SystemExit("--offset debe ser un número finito.")
        nuevo["en_linea"] = lid
        if offset != 0.0:
            nuevo["offset"] = round(offset, 3)
    elif args.en is not None:
        en = float(args.en)
        if not math.isfinite(en) or en < 0:
            raise SystemExit("--en debe ser >= 0.")
        nuevo["en"] = round(en, 3)
    else:
        if args.frame < 0:
            raise SystemExit("--frame debe ser >= 0.")
        nuevo["frame"] = int(args.frame)

    if args.volumen is not None:
        vol = float(args.volumen)
        if not math.isfinite(vol) or not 0.0 <= vol <= 1.0:
            raise SystemExit("--volumen debe estar entre 0.0 y 1.0.")
        nuevo["volumen"] = round(vol, 3)
    else:
        sugerido = efectos.get(os.path.basename(archivo), {}).get("volumen_sugerido", 0.24)
        nuevo["volumen"] = round(float(sugerido), 3)

    lista = raw.get("sfx")
    if lista is None:
        lista = []
    elif not isinstance(lista, list):
        raise SystemExit("La clave 'sfx' existente en proyecto.json no es una lista.")

    inicios_linea = {}
    tl_path = os.path.join(raiz, "build", "timeline.json")
    if os.path.isfile(tl_path):
        tl = cargar_json(tl_path)
        for ln in tl.get("lineas") or []:
            if isinstance(ln, dict) and ln.get("id") and "inicio" in ln:
                inicios_linea[str(ln["id"]).strip().upper()] = float(ln["inicio"])

    lista.append(nuevo)
    fps = max(1, int(raw.get("fps", 30)))
    lista.sort(key=lambda item: _sfx_sort_key(item, fps, inicios_linea))
    raw["sfx"] = lista
    guardar_json(ruta_cfg, raw)
    return {
        "ok": True,
        "archivo": ruta_cfg,
        "sfx": nuevo,
        "total_sfx": len(lista),
        "mensaje": f"SFX {archivo} añadido ({len(lista)} en total).",
        "siguiente_paso": "render.py",
    }


def cmd_remove_sfx(args):
    _, ruta_cfg, raw = _cargar_proyecto_crudo(args.proyecto)
    lista = raw.get("sfx")
    if not isinstance(lista, list) or not lista:
        raise SystemExit("No hay SFX configurados en proyecto.json.")

    eliminados = 0
    if args.todos:
        eliminados = len(lista)
        raw["sfx"] = []
    elif args.indice is not None:
        idx = int(args.indice) - 1
        if not 0 <= idx < len(lista):
            raise SystemExit(f"Índice SFX fuera de rango (1..{len(lista)}).")
        lista.pop(idx)
        eliminados = 1
    elif args.en_linea is not None:
        objetivo = args.en_linea.strip().upper()
        nueva = []
        for item in lista:
            if isinstance(item, dict) and str(item.get("en_linea", "")).strip().upper() == objetivo:
                eliminados += 1
            else:
                nueva.append(item)
        raw["sfx"] = nueva
    elif args.en is not None:
        objetivo = float(args.en)
        tol = max(0.0, float(args.tolerancia))
        nueva = []
        for item in lista:
            if isinstance(item, dict) and "en" in item and abs(float(item["en"]) - objetivo) <= tol:
                eliminados += 1
            else:
                nueva.append(item)
        raw["sfx"] = nueva
    elif args.archivo is not None:
        objetivo = args.archivo.strip()
        nueva = []
        for item in lista:
            if isinstance(item, dict) and str(item.get("archivo", "")).strip() == objetivo:
                eliminados += 1
            else:
                nueva.append(item)
        raw["sfx"] = nueva
    else:
        raise SystemExit("Indica --en, --en-linea, --archivo, --indice o --todos.")

    if eliminados == 0:
        raise SystemExit("No se encontró ningún SFX coincidente para eliminar.")

    guardar_json(ruta_cfg, raw)
    return {
        "ok": True,
        "archivo": ruta_cfg,
        "eliminados": eliminados,
        "total_sfx": len(raw["sfx"]),
        "mensaje": f"Eliminado(s) {eliminados} SFX (quedan {len(raw['sfx'])}).",
        "siguiente_paso": "render.py",
    }


def cmd_desplazar_sfx(args):
    _, ruta_cfg, raw = _cargar_proyecto_crudo(args.proyecto)
    lista = raw.get("sfx")
    if not isinstance(lista, list) or not lista:
        return {
            "ok": True,
            "archivo": ruta_cfg,
            "actualizados": 0,
            "mensaje": "No hay SFX en proyecto.json; nada que desplazar.",
            "siguiente_paso": None,
        }
    delta = float(args.delta)
    if not math.isfinite(delta):
        raise SystemExit("--delta debe ser un número finito.")

    avisos = []
    actualizados = 0
    for item in lista:
        if not isinstance(item, dict) or "en" not in item:
            continue
        nuevo = round(float(item["en"]) + delta, 3)
        if nuevo < 0:
            avisos.append(f"SFX {item.get('archivo')} desplazado a < 0s ({nuevo}); ajustado a 0.0s.")
            nuevo = 0.0
        item["en"] = nuevo
        actualizados += 1

    guardar_json(ruta_cfg, raw)
    return {
        "ok": True,
        "archivo": ruta_cfg,
        "actualizados": actualizados,
        "avisos": avisos,
        "mensaje": f"Desplazados {actualizados} SFX por {delta:+.3f}s.",
        "siguiente_paso": "render.py",
    }


def build_parser():
    ap = argparse.ArgumentParser(description="Edición segura de guion.json y proyecto.json")
    sub = ap.add_subparsers(dest="comando", required=True)

    def add_common(p, con_guion=False):
        p.add_argument("--proyecto", default=None)
        p.add_argument("--json", action="store_true", help="Devuelve resultado en JSON.")
        if con_guion:
            p.add_argument("--guion", default="guion.json")

    p_ed = sub.add_parser("editar-linea", help="Edita texto, paneles, pausa o rótulo de una línea.")
    add_common(p_ed, con_guion=True)
    p_ed.add_argument("--id", required=True)
    p_ed.add_argument("--texto", default=None)
    p_ed.add_argument("--paneles", default=None, help="Lista separada por comas (ej. P005,P006).")
    p_ed.add_argument("--pausa", type=float, default=None)
    p_ed.add_argument("--rotulo", default=None, help="Texto del rótulo o '' para quitarlo.")
    p_ed.add_argument("--emocion", default=None)
    p_ed.set_defaults(func=cmd_editar_linea)

    p_div = sub.add_parser("dividir-linea", help="Divide una línea en dos y renumera IDs.")
    add_common(p_div, con_guion=True)
    p_div.add_argument("--id", required=True)
    p_div.add_argument("--texto1", required=True)
    p_div.add_argument("--paneles1", required=True)
    p_div.add_argument("--texto2", required=True)
    p_div.add_argument("--paneles2", required=True)
    p_div.add_argument("--pausa1", type=float, default=None)
    p_div.add_argument("--pausa2", type=float, default=None)
    p_div.add_argument("--rotulo1", default=None)
    p_div.add_argument("--rotulo2", default=None)
    p_div.set_defaults(func=cmd_dividir_linea)

    p_unir = sub.add_parser("unir-lineas", help="Une dos líneas consecutivas y renumera IDs.")
    add_common(p_unir, con_guion=True)
    p_unir.add_argument("--id1", required=True)
    p_unir.add_argument("--id2", required=True)
    p_unir.add_argument("--texto", default=None)
    p_unir.add_argument("--paneles", default=None)
    p_unir.add_argument("--pausa", type=float, default=None)
    p_unir.set_defaults(func=cmd_unir_lineas)

    p_rep = sub.add_parser("reemplazar-nombre", help="Unifica un nombre propio en todo el guion.")
    add_common(p_rep, con_guion=True)
    p_rep.add_argument("--buscar", required=True)
    p_rep.add_argument("--poner", required=True)
    p_rep.add_argument("--solo-texto", action="store_true")
    p_rep.add_argument("--ignorar-mayusculas", action="store_true")
    p_rep.set_defaults(func=cmd_reemplazar_nombre)

    p_cfg = sub.add_parser("configurar", help="Edita claves validadas de proyecto.json.")
    add_common(p_cfg)
    p_cfg.add_argument("--titulo-dur", type=float, default=None)
    p_cfg.add_argument("--cierre-dur", type=float, default=None)
    p_cfg.add_argument("--encuadre", choices=("contain", "ancho"), default=None)
    p_cfg.add_argument("--limpiar-voz", default=None)
    p_cfg.add_argument("--recortar-silencios", default=None)
    p_cfg.add_argument("--filtro-voz", default=None)
    p_cfg.add_argument("--personajes", default=None)
    p_cfg.add_argument("--direccion-lectura", choices=("rtl", "ltr"), default=None)
    p_cfg.add_argument("--perfil-voz", default=None)
    p_cfg.add_argument("--usar-director", default=None)
    p_cfg.add_argument("--fps", type=int, default=None)
    p_cfg.add_argument("--crf", type=int, default=None)
    p_cfg.set_defaults(func=cmd_configurar)

    p_mus = sub.add_parser("set-musica", help="Configura música local validada en proyecto.json.")
    add_common(p_mus)
    p_mus.add_argument("--archivo", default=None)
    p_mus.add_argument("--situacion", default=None)
    p_mus.add_argument("--volumen", type=float, default=None)
    p_mus.add_argument("--entrada", type=float, default=1.0)
    p_mus.add_argument("--salida", type=float, default=1.5)
    p_mus.add_argument("--bucle", default="true")
    p_mus.set_defaults(func=cmd_set_musica)

    p_sm = sub.add_parser("set-musicas", help="Reemplaza musica por una lista de segmentos por escenas.")
    add_common(p_sm)
    p_sm.add_argument("--segmentos", required=True,
                      help="Lista JSON de segmentos o ruta a un archivo .json.")
    p_sm.set_defaults(func=cmd_set_musicas)

    p_am = sub.add_parser("add-musica", help="Añade un segmento de música por escena.")
    add_common(p_am)
    p_am.add_argument("--archivo", default=None)
    p_am.add_argument("--situacion", default=None)
    p_am.add_argument("--en-linea", default=None)
    p_am.add_argument("--hasta-linea", default=None)
    p_am.add_argument("--en", type=float, default=None)
    p_am.add_argument("--hasta", type=float, default=None)
    p_am.add_argument("--volumen", type=float, default=None)
    p_am.add_argument("--entrada", type=float, default=0.8)
    p_am.add_argument("--salida", type=float, default=1.0)
    p_am.add_argument("--bucle", default="true")
    p_am.set_defaults(func=cmd_add_musica)

    p_rm = sub.add_parser("remove-musica", help="Elimina segmentos de música por línea, archivo, situación, índice o todos.")
    add_common(p_rm)
    p_rm.add_argument("--en-linea", default=None)
    p_rm.add_argument("--hasta-linea", default=None)
    p_rm.add_argument("--archivo", default=None)
    p_rm.add_argument("--situacion", default=None)
    p_rm.add_argument("--indice", type=int, default=None)
    p_rm.add_argument("--todos", action="store_true")
    p_rm.set_defaults(func=cmd_remove_musica)

    p_asfx = sub.add_parser("add-sfx", help="Añade un SFX validado en proyecto.json.")
    add_common(p_asfx)
    p_asfx.add_argument("--archivo", required=True)
    p_asfx.add_argument("--en", type=float, default=None)
    p_asfx.add_argument("--frame", type=int, default=None)
    p_asfx.add_argument("--en-linea", default=None)
    p_asfx.add_argument("--offset", type=float, default=0.0)
    p_asfx.add_argument("--volumen", type=float, default=None)
    p_asfx.set_defaults(func=cmd_add_sfx)

    p_rsfx = sub.add_parser("remove-sfx", help="Elimina SFX por tiempo, línea, archivo, índice o todos.")
    add_common(p_rsfx)
    p_rsfx.add_argument("--en", type=float, default=None)
    p_rsfx.add_argument("--tolerancia", type=float, default=0.05)
    p_rsfx.add_argument("--en-linea", default=None)
    p_rsfx.add_argument("--archivo", default=None)
    p_rsfx.add_argument("--indice", type=int, default=None)
    p_rsfx.add_argument("--todos", action="store_true")
    p_rsfx.set_defaults(func=cmd_remove_sfx)

    p_dsfx = sub.add_parser("desplazar-sfx", help="Desplaza los timestamps 'en' de todos los SFX.")
    add_common(p_dsfx)
    p_dsfx.add_argument("--delta", type=float, required=True)
    p_dsfx.set_defaults(func=cmd_desplazar_sfx)

    return ap


def main():
    ap = build_parser()
    args = ap.parse_args()
    resultado = args.func(args)
    _emitir(resultado, como_json=args.json)


if __name__ == "__main__":
    main()
