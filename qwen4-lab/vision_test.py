#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prueba de vision contra llama-server con --mmproj.

Genera una imagen PNG con tres franjas verticales (rojo, verde, azul) sin
dependencias y pregunta al modelo por los colores. Si acierta el orden, la
vision funciona.

    python vision_test.py
    python vision_test.py --image C:\\ruta\\foto.jpg
"""
from __future__ import annotations

import argparse
import base64
import json
import struct
import sys
import urllib.error
import urllib.request
import zlib

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def make_png() -> bytes:
    w, h = 384, 192
    bands = [(210, 30, 30), (30, 170, 40), (30, 40, 210)]  # rojo, verde, azul
    rows = []
    for _ in range(h):
        row = bytearray()
        for x in range(w):
            row.extend(bands[min(2, x * 3 // w)])
        rows.append(bytes(row))
    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def main() -> None:
    ap = argparse.ArgumentParser(description="Test de vision")
    ap.add_argument("--base-url", default="http://127.0.0.1:8080")
    ap.add_argument("--model", default="qwen4")
    ap.add_argument("--image", default=None, help="usa una imagen existente")
    ap.add_argument("--prompt", default=(
        "Describe la imagen con precision: cuantas franjas verticales hay y de que "
        "color es cada una, de izquierda a derecha. Responde en una sola frase."))
    args = ap.parse_args()

    if args.image:
        with open(args.image, "rb") as f:
            data = f.read()
        name = args.image.lower()
        mime = "image/png" if name.endswith(".png") else ("image/jpeg" if name.endswith((".jpg", ".jpeg")) else "image/png")
    else:
        data = make_png()
        mime = "image/png"

    uri = "data:%s;base64,%s" % (mime, base64.b64encode(data).decode())
    payload = {
        "model": args.model,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": args.prompt},
                {"type": "image_url", "image_url": {"url": uri}},
            ],
        }],
        "max_tokens": 220,
        "temperature": 0.1,
        "chat_template_kwargs": {"reasoning_effort": "off", "enable_thinking": False},
    }

    req = urllib.request.Request(
        args.base_url.rstrip("/") + "/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            body = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:600]
        print("ERROR HTTP %s" % e.code)
        print(detail)
        if "mmproj" in detail.lower() or "vision" in detail.lower():
            print("\nPista: el servidor no tiene vision. Arrancalo con -Mmproj "
                  "(o quita -NoVision).")
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        print("ERROR:", e)
        sys.exit(1)

    msg = body["choices"][0]["message"]
    text = (msg.get("content") or "").strip()
    print("Respuesta del modelo:")
    print(text)

    low = text.lower()
    hits = [c for c in ("rojo", "verde", "azul") if c in low]
    order_ok = low.find("rojo") < low.find("verde") < low.find("azul") if len(hits) == 3 else False
    print()
    print("Colores detectados:", ", ".join(hits) if hits else "ninguno")
    print("ORDEN CORRECTO" if order_ok else "NO acierta el orden (o no ve la imagen)")


if __name__ == "__main__":
    main()
