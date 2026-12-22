# -*- coding: utf-8 -*-
"""Crea un proyecto de resumen de manhwa en cualquier carpeta.

Uso:
    python nuevo_proyecto.py --destino "D:\\videos\\Player 12" --cbz "C:\\...\\cap12.cbz" \
        --serie Player --capitulo 12

Por defecto titulo_dur y cierre_dur son 0 (sin intro ni cierre); si el usuario
pide cierre se activa con `editar_proyecto.py configurar --cierre-dur ...`.

Crea la estructura, escribe proyecto.json y, si se indica --cbz, extrae las
páginas. No copia el toolkit: los scripts viven en la carpeta estudio-manga del repositorio.
"""
import argparse
import os

from comun import DEFAULTS, dirs, guardar_json
from extraer_cbz import extraer


def crear_plan(raiz, serie, capitulo, cbz=None, premisa=None):
    """Crea el plan concreto del proyecto antes de proyecto.json."""
    ruta = os.path.join(raiz, "plan.md")
    if os.path.exists(ruta):
        return ruta

    fuente = os.path.basename(cbz) if cbz else "No indicada"
    serie_texto = serie or "Serie"
    capitulo_texto = str(capitulo or 1)
    premisa_texto = premisa or "Pendiente de leer"
    contenido = f"""# Plan de proyecto — {serie_texto} · Capítulo {capitulo_texto}

- **Tipo de vídeo:** manga / manhwa / webtoon (estudio-manga)
- **Carpeta activa (única con escritura):** `{raiz}`
- **Fuente:** `{fuente}`
- **Premisa:** `{premisa_texto}`
- **Reglas:** solo lectura fuera de esta carpeta; prohibido «Parte 1» (usar «Capítulo {int(capitulo_texto) + 1}»); todo en la raíz; 1 panel por línea (máx. 2 simultáneos, nunca 3); guion estilo manual; música por escenas; SFX anclados; voz la genera el usuario.

## Escenas (para música y ritmo)
| Escena | Líneas | Ánimo | Notas |
|---|---|---|---|
| 1 | L01–L… | pendiente | … |

## Estado
- [ ] Fase A · Proyecto, cortes, paneles (conservar paneles de solo texto/onomatopeya/blanco para el guion)
- [ ] Fase B · Guion (guion_lotes + fusionar + revisión de estilo); al terminar, filtrar paneles sin arte antes de assets/render
- [ ] Fase C · guion_chatterbox + pregunta de parámetros y comando Chatterbox (PAUSA)
- [ ] Fase D · audio.py + timeline
- [ ] Fase E · música por escenas + SFX
- [ ] Fase F · assets.py
- [ ] Fase G · borrador 540p + QA profundo + revisión visual humana
- [ ] Fase H · aprobar borrador + final 1080p + QA final + resumen

## Parámetros de voz (respuestas del usuario)
- voz: voz_de_narrador / perfil: Narrador de cuentos / dispositivo: GPU / seed: / normalizar: sí / reanudar: sí / director: no
- Comando entregado: pendiente

## Música / SFX
- Escenas y ánimos: pendientes
- SFX clave: pendientes

## QA
- Borrador: pendiente
- Revisión visual humana del borrador: pendiente
- Final: pendiente
- Resumen QA final: pendiente
"""
    with open(ruta, "w", encoding="utf-8") as handle:
        handle.write(contenido)
    return ruta


def crear_contratos(raiz, serie, capitulo, personajes=None):
    """Crea los contratos base sin sobrescribir archivos existentes."""
    nombres = []
    if personajes:
        nombres = [
            nombre.strip()
            for nombre in str(personajes).split(",")
            if nombre.strip()
        ]

    documentos = {
        "serie.json": {
            "schema": "manga-serie/v1",
            "serie": serie,
            "personajes": [
                {"nombre": nombre, "aliases": [], "hechos": [], "habilidades": []}
                for nombre in nombres
            ],
            "relaciones": [],
            "lugares": [],
            "habilidades": [],
            "hechos_confirmados": [],
            "hilos_abiertos": [],
            "estilo": {
                "persona": "tercera",
                "tiempo": "pasado",
                "idioma": "español neutro",
            },
            "configuracion": {
                "panel_por_linea": True,
                "max_paneles_simultaneos": 2,
                "musica_por_escenas": True,
                "sfx_anclados": True,
            },
        },
        "capitulo.json": {
            "schema": "manga-capitulo/v1",
            "serie": serie,
            "numero": int(capitulo),
            "personajes_activos": [],
            "sucesos": [],
            "revelaciones": [],
            "hilos_abiertos": [],
            "escenas": [],
            "estado": "pendiente",
        },
        "memoria.json": {
            "schema": "manga-memoria/v1",
            "serie": serie,
            "memoria_corta": {
                "ultimas_lineas": [],
                "personaje_activo": None,
                "lugar": None,
                "conflicto": None,
            },
            "memoria_capitulo": {
                "personajes": [],
                "relaciones": [],
                "decisiones": [],
                "revelaciones": [],
                "amenazas": [],
                "estado_final": {},
            },
            "memoria_serie": {
                "hechos_confirmados": [],
                "hilos_abiertos": [],
                "arcos": [],
            },
            "hilos_abiertos": [],
        },
        "manifiesto.json": {
            "schema": "manga-manifiesto/v1",
            "serie": serie,
            "capitulo": int(capitulo),
            "etapas": {
                "entrada": {"estado": "pendiente"},
                "paneles": {"estado": "pendiente"},
                "guion": {"estado": "pendiente"},
                "aprobacion_guion": {"estado": "pendiente"},
                "voz": {"estado": "pendiente"},
                "timeline": {"estado": "pendiente"},
                "montaje": {"estado": "pendiente"},
                "borrador": {"estado": "pendiente"},
                "qa": {"estado": "pendiente"},
                "final": {"estado": "pendiente"},
            },
        },
    }
    creados = []
    for nombre, documento in documentos.items():
        ruta = os.path.join(raiz, nombre)
        if os.path.exists(ruta):
            continue
        guardar_json(ruta, documento)
        creados.append(nombre)
    return creados


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--destino", required=True)
    ap.add_argument("--cbz", default=None)
    ap.add_argument("--serie", default=None)
    ap.add_argument("--capitulo", type=int, default=None)
    ap.add_argument("--titulo", default=None)
    ap.add_argument("--subtitulo", default=None)
    ap.add_argument("--siguiente", default=None)
    ap.add_argument("--personajes", default=None)
    ap.add_argument("--direccion-lectura", choices=("rtl", "ltr"), default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    raiz = os.path.abspath(args.destino)
    archivo = os.path.join(raiz, "proyecto.json")
    if os.path.exists(archivo) and not args.force:
        raise SystemExit(f"Ya existe {archivo}. Usa --force para sobrescribir.")
    os.makedirs(raiz, exist_ok=True)

    cfg = dict(DEFAULTS)
    if args.serie:
        cfg["serie"] = args.serie
    if args.capitulo:
        cfg["capitulo"] = args.capitulo
    cfg["titulo"] = args.titulo or (
        f"RESUMEN  ·  CAPÍTULO {cfg['capitulo']}")
    cfg["subtitulo"] = args.subtitulo or (
        f"{cfg['serie'].upper()}  ·  CAPÍTULO {cfg['capitulo']}")
    cfg["siguiente"] = args.siguiente or (
        f"CAPÍTULO {cfg['capitulo'] + 1}" if cfg["capitulo"] else "")
    if args.personajes:
        cfg["personajes"] = args.personajes
    if args.direccion_lectura:
        cfg["direccion_lectura"] = args.direccion_lectura

    # R4: el plan concreto existe antes de proyecto.json y se conserva en force.
    crear_plan(
        raiz,
        serie=args.serie or cfg["serie"],
        capitulo=args.capitulo or cfg["capitulo"],
        cbz=args.cbz,
    )
    contratos_creados = crear_contratos(
        raiz,
        serie=cfg["serie"],
        capitulo=cfg["capitulo"],
        personajes=args.personajes,
    )
    guardar_json(os.path.join(raiz, "proyecto.json"), cfg)
    cfg["_raiz"] = raiz
    d = dirs(cfg)
    print(f"Proyecto creado en: {raiz}")
    if contratos_creados:
        print("Contratos creados: " + ", ".join(contratos_creados))

    if args.cbz:
        n = extraer(args.cbz, d["paginas"], limpiar=True)
        print(f"Páginas extraídas: {n}")

    print("\nSiguiente:")
    print(f'  1. python cortar.py --proyecto "{raiz}"')
    print(f'  2. python paneles.py --proyecto "{raiz}"')
    print('  3. El agente lee hojas/ por lotes y escribe lotes/*.json')
    print(f'  4. python fusionar_guion.py --proyecto "{raiz}"')
    print('  5. Copia los audios a voz/ (L01.wav, L02.wav, ...) o usa audio.py --modo chatterbox')
    print(f'  6. python audio.py --proyecto "{raiz}"')
    print(f'  7. python assets.py --proyecto "{raiz}"')
    print(f'  8. python render.py --proyecto "{raiz}" --escala 0.5')


if __name__ == "__main__":
    main()
