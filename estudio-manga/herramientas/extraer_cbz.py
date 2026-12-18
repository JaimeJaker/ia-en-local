# -*- coding: utf-8 -*-
"""Extrae las páginas de un CBZ (zip) a paginas/ dentro del proyecto.

Uso:
    python extraer_cbz.py --cbz "C:\\ruta\\Capitulo 12.cbz"
    python extraer_cbz.py --cbz ... --proyecto "D:\\videos\\Player 12"

Solo acepta CBZ/ZIP. Para CBR/RAR, conviértelo antes a CBZ.
"""
import argparse
import os
import shutil
import sys
import tempfile
import zipfile

from comun import cargar_proyecto, dirs, imagenes, natural_key

EXT = (".jpg", ".jpeg", ".png", ".webp")


def extraer(cbz, destino, limpiar=False, max_uncompressed_bytes=2 * 1024 ** 3, max_pages=10000):
    if not os.path.exists(cbz):
        raise SystemExit(f"No existe el CBZ: {cbz}")
    if not zipfile.is_zipfile(cbz):
        raise SystemExit(
            f"{cbz} no es un ZIP/CBZ válido. Si es CBR/RAR, conviértelo a CBZ.")
    if max_uncompressed_bytes < 1 or max_pages < 1:
        raise ValueError("Los límites de extracción deben ser positivos.")
    os.makedirs(destino, exist_ok=True)
    staging = tempfile.mkdtemp(prefix=".cbz-extract-", dir=destino)
    try:
        with zipfile.ZipFile(cbz) as z:
            entries = [
                info for info in z.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith(EXT)
                and not info.filename.replace("\\", "/").lower().startswith("__macosx/")
            ]
            if not entries:
                raise SystemExit("El CBZ no contiene imágenes jpg/png/webp.")
            if len(entries) > max_pages:
                raise SystemExit(f"El CBZ supera el máximo de {max_pages} páginas.")
            declared_total = sum(info.file_size for info in entries)
            if declared_total > max_uncompressed_bytes:
                raise SystemExit(
                    f"El CBZ descomprimiría {declared_total} bytes; el límite es {max_uncompressed_bytes}."
                )
            entries.sort(key=lambda info: natural_key(info.filename))
            written = []
            total_written = 0
            for index, info in enumerate(entries, 1):
                ext = os.path.splitext(info.filename)[1].lower()
                name = f"{index:03d}{ext}"
                target = os.path.join(staging, name)
                page_bytes = 0
                with z.open(info) as src, open(target, "wb") as dst:
                    while True:
                        chunk = src.read(1024 * 1024)
                        if not chunk:
                            break
                        page_bytes += len(chunk)
                        total_written += len(chunk)
                        if page_bytes > info.file_size or total_written > max_uncompressed_bytes:
                            raise SystemExit("El CBZ excedió el tamaño declarado o el límite de extracción.")
                        dst.write(chunk)
                if page_bytes != info.file_size:
                    raise SystemExit(f"Imagen incompleta o corrupta dentro del CBZ: {info.filename}")
                written.append(name)
        if limpiar:
            for filename in imagenes(destino):
                os.remove(os.path.join(destino, filename))
        for name in written:
            os.replace(os.path.join(staging, name), os.path.join(destino, name))
        return len(written)
    finally:
        shutil.rmtree(staging)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cbz", required=True)
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--limpiar", action="store_true")
    ap.add_argument("--max-uncompressed-mb", type=int, default=2048)
    ap.add_argument("--max-paginas", type=int, default=10000)
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    n = extraer(args.cbz, d["paginas"], args.limpiar,
                 max_uncompressed_bytes=args.max_uncompressed_mb * 1024 ** 2,
                 max_pages=args.max_paginas)
    print(f"Páginas extraídas: {n} -> {d['paginas']}")
    print("Siguiente: python cortar.py --proyecto \"%s\"" % cfg["_raiz"])


if __name__ == "__main__":
    main()
