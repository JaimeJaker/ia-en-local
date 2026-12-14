# -*- coding: utf-8 -*-
"""
Comprueba audios/alineacion.json: orden, solapes, duracion y tabla de cues.

Uso:
    python comprobar_alineacion.py
    python comprobar_alineacion.py ruta/alineacion.json

Sale con codigo 1 si encuentra un problema grave.
"""
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main():
    ruta = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "audios", "alineacion.json")
    if not os.path.exists(ruta):
        print(f"FALLO: no existe {ruta}")
        return 1

    with open(ruta, encoding="utf-8") as f:
        datos = json.load(f)

    segs = datos.get("segmentos", [])
    dur = datos.get("duracion", 0)
    print(f"Audio: {datos.get('audio', '?')}   duracion: {dur:.2f} s   segmentos: {len(segs)}\n")

    print(f"{'#':>3}  {'inicio':>7}  {'fin':>7}  {'dur':>5}  texto")
    print("-" * 78)
    fallos = []
    anterior_fin = 0.0
    for i, s in enumerate(segs, 1):
        ini, fin = s.get("inicio", 0), s.get("fin", 0)
        texto = s.get("texto", "").replace("\n", " ")
        if len(texto) > 46:
            texto = texto[:43] + "..."
        print(f"{i:>3}  {ini:7.2f}  {fin:7.2f}  {fin - ini:5.2f}  {texto}")

        if ini < anterior_fin - 0.05:
            fallos.append(f"segmento {i}: se solapa con el anterior")
        if fin <= ini:
            fallos.append(f"segmento {i}: fin <= inicio")
        anterior_fin = max(anterior_fin, fin)

    if segs and anterior_fin > dur + 0.5:
        fallos.append(f"el ultimo segmento termina en {anterior_fin:.2f} s "
                      f"pero el audio dura {dur:.2f} s")

    if not segs:
        fallos.append("no hay segmentos")

    if fallos:
        print("\nFALLOS:")
        for f in fallos:
            print(f"  - {f}")
        return 1

    print("\nRESULTADO: alineacion valida.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
