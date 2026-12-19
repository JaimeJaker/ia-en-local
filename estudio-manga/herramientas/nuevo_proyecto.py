# -*- coding: utf-8 -*-
"""Crea un proyecto de resumen de manhwa en cualquier carpeta.

Uso:
    python nuevo_proyecto.py --destino "D:\\videos\\Player 12" --cbz "C:\\...\\cap12.cbz" \
        --serie Player --capitulo 12 --parte 1

Crea la estructura, escribe proyecto.json y, si se indica --cbz, extrae las
páginas. No copia el toolkit: los scripts viven en la carpeta estudio-manga del repositorio.
"""
import argparse
import os

from comun import DEFAULTS, dirs, guardar_json
from extraer_cbz import extraer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--destino", required=True)
    ap.add_argument("--cbz", default=None)
    ap.add_argument("--serie", default=None)
    ap.add_argument("--capitulo", type=int, default=None)
    ap.add_argument("--parte", type=int, default=None)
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
    if args.parte:
        cfg["parte"] = args.parte
    cfg["titulo"] = args.titulo or (
        f"RESUMEN  ·  CAPÍTULO {cfg['capitulo']}")
    cfg["subtitulo"] = args.subtitulo or (
        f"PARTE {cfg['parte']}" if cfg["parte"] > 1 else
        f"{cfg['serie'].upper()}  ·  CAPÍTULO {cfg['capitulo']}")
    cfg["siguiente"] = args.siguiente or (
        f"CAPÍTULO {cfg['capitulo'] + 1}" if cfg["capitulo"] else "")
    if args.personajes:
        cfg["personajes"] = args.personajes
    if args.direccion_lectura:
        cfg["direccion_lectura"] = args.direccion_lectura

    guardar_json(os.path.join(raiz, "proyecto.json"), cfg)
    cfg["_raiz"] = raiz
    d = dirs(cfg)
    print(f"Proyecto creado en: {raiz}")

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
