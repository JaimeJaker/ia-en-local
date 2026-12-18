#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Chat minimalista contra llama-server (streaming).

Comandos:
    /exit, /salir     terminar
    /reset            borrar historial
    /effort off|low|high|xhigh
    /temp 0.7
    /img <ruta>       adjunta una imagen al siguiente mensaje (requiere --mmproj)
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import sys
import urllib.request
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Presupuesto aproximado del historial, en caracteres JSON. Deja margen para
# la respuesta y evita desbordar el contexto del servidor en charlas largas.
MAX_HISTORY_CHARS = 240_000


def trim_history(history, budget=MAX_HISTORY_CHARS):
    """Borra los pares usuario/asistente mas antiguos si el historial crece."""
    removed = 0
    while len(history) > 2:
        size = sum(len(json.dumps(m, ensure_ascii=False)) for m in history)
        if size <= budget:
            break
        del history[0:2]
        removed += 2
    return removed


def open_stream(base, payload):
    req = urllib.request.Request(
        base + "/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(req, timeout=1800)


def main():
    ap = argparse.ArgumentParser(description="Chat con Qwen4 local")
    ap.add_argument("--base-url", default="http://127.0.0.1:8080")
    ap.add_argument("--model", default="qwen4")
    ap.add_argument("--effort", default="off",
                    choices=["off", "low", "high", "xhigh"])
    ap.add_argument("--temp", type=float, default=1.0)
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--image", default=None, help="adjunta una imagen al primer mensaje")
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    history = []
    pending_image = args.image

    def image_part(path):
        p = Path(path)
        mime = mimetypes.guess_type(p.name)[0] or "image/png"
        data = base64.b64encode(p.read_bytes()).decode("ascii")
        return {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mime, data)}}

    print("Qwen4 local en %s" % base)
    print("Comandos: /exit  /reset  /effort off|low|high|xhigh  /temp 0.8  /img <ruta>")
    print("-" * 60)

    while True:
        try:
            line = input("\nTu> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        low = line.lower()
        if low in ("/exit", "/salir", "/quit"):
            break
        if low == "/reset":
            history.clear()
            print("(historial borrado)")
            continue
        if low.startswith("/effort"):
            parts = line.split()
            if len(parts) == 2 and parts[1] in ("off", "low", "high", "xhigh"):
                args.effort = parts[1]
                print("(reasoning_effort = %s)" % args.effort)
            else:
                print("uso: /effort off|low|high|xhigh")
            continue
        if low.startswith("/temp"):
            parts = line.split()
            try:
                args.temp = float(parts[1])
                print("(temperature = %s)" % args.temp)
            except (IndexError, ValueError):
                print("uso: /temp 0.8")
            continue
        if low.startswith("/img"):
            parts = line.split(maxsplit=1)
            if len(parts) != 2:
                print("uso: /img C:\\ruta\\captura.png")
                continue
            try:
                pending_image = parts[1].strip().strip('"')
                if not Path(pending_image).exists():
                    raise FileNotFoundError(pending_image)
                print("(imagen adjunta al proximo mensaje: %s)" % pending_image)
            except OSError as exc:
                pending_image = None
                print("(no existe: %s)" % exc)
            continue

        image_path = pending_image
        if pending_image:
            content = [{"type": "text", "text": line}, image_part(pending_image)]
            # La imagen se adjunta solo al mensaje actual; si no se limpia,
            # viajaria otra vez en cada turno y engordaria el contexto.
            pending_image = None
        else:
            content = line
        history.append({"role": "user", "content": content})
        removed = trim_history(history)
        if removed:
            print("(historial recortado: %d mensajes antiguos)" % removed)
        payload = {
            "model": args.model,
            "messages": history,
            "max_tokens": args.max_tokens,
            "stream": True,
            "temperature": args.temp,
            "top_p": 0.95,
            "top_k": 20,
            "min_p": 0.0,
            "presence_penalty": 1.5 if args.effort == "off" else 0.0,
            "repeat_penalty": 1.0,
            "reasoning_effort": args.effort,
            "chat_template_kwargs": {
                "reasoning_effort": args.effort,
                "preserve_thinking": False,
                "enable_thinking": args.effort != "off",
            },
        }

        print("\nQwen> ", end="", flush=True)
        answer = []
        reasoning = []
        mode = None
        try:
            with open_stream(base, payload) as resp:
                for raw in resp:
                    text = raw.decode("utf-8", "replace").strip()
                    if not text.startswith("data:"):
                        continue
                    data = text[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    r = delta.get("reasoning_content") or delta.get("reasoning")
                    c = delta.get("content")
                    if r:
                        if mode != "r":
                            print("\n[pensando] ", end="", flush=True)
                            mode = "r"
                        reasoning.append(r)
                        print(r, end="", flush=True)
                    if c:
                        if mode != "c":
                            print("\n[respuesta] ", end="", flush=True)
                            mode = "c"
                        answer.append(c)
                        print(c, end="", flush=True)
        except Exception as exc:
            print("\n[error] %s" % exc)
            history.pop()
            # Si fallo el envio, conserva la imagen para el siguiente intento.
            pending_image = image_path
            continue

        print()
        history.append({"role": "assistant", "content": "".join(answer)})


if __name__ == "__main__":
    main()
