"""Wrapper compatible: delega la verificación en compartido/media.py."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compartido.media import verificar_mp4


def validar_sin_parte(ruta_video, proyecto=None):
    """Rechaza nombres o metadatos de proyecto que contengan «parte»."""
    problemas = []
    nombre = os.path.basename(ruta_video)
    if "parte" in nombre.lower():
        problemas.append(f"nombre de archivo contiene «parte»: {nombre}")

    if proyecto:
        ruta_cfg = proyecto
        if not os.path.isabs(ruta_cfg):
            ruta_cfg = os.path.abspath(ruta_cfg)
        if os.path.isdir(ruta_cfg):
            ruta_cfg = os.path.join(ruta_cfg, "proyecto.json")
        if not os.path.isfile(ruta_cfg):
            problemas.append(f"no existe proyecto.json: {ruta_cfg}")
            return problemas
        try:
            with open(ruta_cfg, encoding="utf-8") as handle:
                cfg = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            problemas.append(f"proyecto.json no se pudo leer: {exc}")
            return problemas
        for clave in ("serie", "titulo", "subtitulo", "siguiente",
                      "nombre_salida", "slug", "archivo_salida"):
            valor = cfg.get(clave)
            if isinstance(valor, str) and "parte" in valor.lower():
                problemas.append(
                    f"{clave} contiene «parte»: {valor}"
                )
    return problemas


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("--ancho", type=int, default=1920)
    parser.add_argument("--alto", type=int, default=1080)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--sin-audio", action="store_true")
    parser.add_argument("--proyecto", default=None)
    args = parser.parse_args()
    resultado = verificar_mp4(
        args.video, args.ancho, args.alto, args.fps, args.sin_audio
    )
    problemas = validar_sin_parte(args.video, args.proyecto)
    if problemas:
        print("\nFALLOS DE NOMBRES:")
        for problema in problemas:
            print(f"  - {problema}")
        return 1
    return resultado


if __name__ == "__main__":
    raise SystemExit(main())
