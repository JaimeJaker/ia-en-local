# -*- coding: utf-8 -*-
"""Extrae las páginas de un CBZ (zip) a paginas/ dentro del proyecto.

Uso:
    python extraer_cbz.py --cbz "C:\\ruta\\Capitulo 12.cbz"
    python extraer_cbz.py --cbz ... --proyecto "D:\\videos\\Player 12"

Solo acepta CBZ/ZIP. Para CBR/RAR, conviértelo antes a CBZ.
"""
import argparse
import os
import sys
import zipfile

from comun import cargar_proyecto, dirs, imagenes, natural_key

EXT = (".jpg", ".jpeg", ".png", ".webp")


def extraer(cbz, destino, limpiar=False):
    if not os.path.exists(cbz):
        raise SystemExit(f"No existe el CBZ: {cbz}")
    if not zipfile.is_zipfile(cbz):
        raise SystemExit(
            f"{cbz} no es un ZIP/CBZ válido. Si es CBR/RAR, conviértelo a CBZ.")
    os.makedirs(destino, exist_ok=True)
    with zipfile.ZipFile(cbz) as z:
        nombres = [n for n in z.namelist()
                   if n.lower().endswith(EXT) and not n.startswith("__MACOSX")]
        if not nombres:
            raise SystemExit("El CBZ no contiene imágenes jpg/png/webp.")
        nombres.sort(key=natural_key)
        if limpiar:
            for f in imagenes(destino):
                os.remove(os.path.join(destino, f))
        for i, nombre in enumerate(nombres, 1):
            ext = os.path.splitext(nombre)[1].lower()
            salida = os.path.join(destino, f"{i:03d}{ext}")
            with z.open(nombre) as src, open(salida, "wb") as dst:
                dst.write(src.read())
    return len(nombres)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cbz", required=True)
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--limpiar", action="store_true")
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    n = extraer(args.cbz, d["paginas"], args.limpiar)
    print(f"Páginas extraídas: {n} -> {d['paginas']}")
    print("Siguiente: python cortar.py --proyecto \"%s\"" % cfg["_raiz"])


if __name__ == "__main__":
    main()
