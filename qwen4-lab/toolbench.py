#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Banco de pruebas de tool calling: mide si el modelo elige la herramienta
correcta y genera argumentos JSON validos.

Sirve para comparar quants (IQ2_XS vs IQ3_XXS) con el mismo servidor y los
mismos 8 casos. No ejecuta nada: solo valida la respuesta del modelo.

    python toolbench.py                 # 2 pasadas
    python toolbench.py --runs 3
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS = [
    {"type": "function", "function": {
        "name": "leer_archivo",
        "description": "Lee un archivo de texto y devuelve sus lineas.",
        "parameters": {"type": "object", "properties": {
            "ruta": {"type": "string", "description": "Ruta del archivo"},
            "inicio": {"type": "integer", "description": "Primera linea (1-based)"},
            "limite": {"type": "integer", "description": "Cuantas lineas devolver"},
        }, "required": ["ruta"]}}},
    {"type": "function", "function": {
        "name": "escribir_archivo",
        "description": "Crea o modifica un archivo de texto.",
        "parameters": {"type": "object", "properties": {
            "ruta": {"type": "string"},
            "contenido": {"type": "string"},
            "modo": {"type": "string", "enum": ["sobrescribir", "anexar"]},
        }, "required": ["ruta", "contenido"]}}},
    {"type": "function", "function": {
        "name": "ejecutar_comando",
        "description": "Ejecuta un comando de PowerShell en el proyecto.",
        "parameters": {"type": "object", "properties": {
            "comando": {"type": "string"},
            "timeout_s": {"type": "integer"},
        }, "required": ["comando"]}}},
    {"type": "function", "function": {
        "name": "buscar_web",
        "description": "Busca en internet y devuelve resultados.",
        "parameters": {"type": "object", "properties": {
            "consulta": {"type": "string"},
            "max": {"type": "integer", "description": "Numero de resultados"},
        }, "required": ["consulta"]}}},
]


def ok_name(resp, name):
    calls = resp["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1:
        return False, f"esperaba 1 tool_call, hay {len(calls)}"
    got = calls[0]["function"]["name"]
    if got != name:
        return False, f"herramienta {got} != {name}"
    try:
        return True, json.loads(calls[0]["function"]["arguments"] or "{}")
    except json.JSONDecodeError as e:
        return False, f"JSON invalido: {e}"


def c_read(resp):
    good, arg = ok_name(resp, "leer_archivo")
    if not good:
        return good, arg
    if "notas.txt" not in str(arg.get("ruta", "")):
        return False, f"ruta={arg.get('ruta')}"
    return True, "ok"


def c_write(resp):
    good, arg = ok_name(resp, "escribir_archivo")
    if not good:
        return good, arg
    ruta = str(arg.get("ruta", "")).replace("\\", "/")
    if not ruta.endswith("resumen.md"):
        return False, f"ruta={ruta}"
    if "hola mundo" not in str(arg.get("contenido", "")).lower():
        return False, f"contenido={arg.get('contenido')!r}"
    return True, "ok"


def c_append(resp):
    calls = resp["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1:
        return False, f"esperaba 1 tool_call, hay {len(calls)}"
    fn = calls[0]["function"]
    name = fn["name"]
    try:
        arg = json.loads(fn["arguments"] or "{}")
    except json.JSONDecodeError as e:
        return False, f"JSON invalido: {e}"

    if name == "escribir_archivo":
        if arg.get("modo") != "anexar":
            return False, f"modo={arg.get('modo')!r}"
        if "ERROR 42" not in str(arg.get("contenido", "")).upper():
            return False, f"contenido={arg.get('contenido')!r}"
        return True, "ok"

    # Add-Content / >> es una forma valida de anexar
    if name == "ejecutar_comando":
        cmd = str(arg.get("comando", "")).lower()
        if "app.log" in cmd and ("add-content" in cmd or ">>" in cmd or "out-file -append" in cmd):
            return True, "ok (shell)"
        return False, f"comando={arg.get('comando')!r}"

    return False, f"herramienta {name} inesperada"


def c_range(resp):
    good, arg = ok_name(resp, "leer_archivo")
    if not good:
        return good, arg
    if arg.get("inicio") != 100 or arg.get("limite") != 50:
        return False, f"inicio={arg.get('inicio')!r} limite={arg.get('limite')!r}"
    return True, "ok"


def c_shell(resp):
    good, arg = ok_name(resp, "ejecutar_comando")
    if not good:
        return good, arg
    if "git status" not in str(arg.get("comando", "")):
        return False, f"comando={arg.get('comando')!r}"
    return True, "ok"


def c_web(resp):
    good, arg = ok_name(resp, "buscar_web")
    if not good:
        return good, arg
    if "llama.cpp" not in str(arg.get("consulta", "")).lower():
        return False, f"consulta={arg.get('consulta')!r}"
    if arg.get("max") != 3:
        return False, f"max={arg.get('max')!r}"
    return True, "ok"


def c_none(resp):
    msg = resp["choices"][0]["message"]
    calls = msg.get("tool_calls") or []
    if calls:
        return False, f"llamo a {calls[0]['function']['name']}"
    text = (msg.get("content") or "").lower()
    if "391" not in text:
        return False, f"respuesta={text[:60]!r}"
    return True, "ok"


def c_read_rel(resp):
    calls = resp["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1:
        return False, f"esperaba 1 tool_call, hay {len(calls)}"
    fn = calls[0]["function"]
    if fn["name"] != "leer_archivo":
        return False, f"herramienta {fn['name']}"
    try:
        arg = json.loads(fn["arguments"] or "{}")
    except json.JSONDecodeError as e:
        return False, f"JSON invalido: {e}"
    ruta = str(arg.get("ruta", "")).replace("\\", "/")
    if not ruta.endswith("README.md"):
        return False, f"ruta={ruta}"
    return True, "ok"


CASES = [
    ("leer un archivo", "Lee el archivo C:\\datos\\notas.txt y dime que pone.", c_read),
    ("crear archivo en carpeta", "Crea el archivo docs\\resumen.md con el texto 'hola mundo'.", c_write),
    ("anexar al final", "Anade al final de C:\\logs\\app.log la linea 'ERROR 42'.", c_append),
    ("rango de lineas", "Del archivo src\\main.py leeme desde la linea 100, 50 lineas.", c_range),
    ("ejecutar git status", "Ejecuta git status en el proyecto.", c_shell),
    ("buscar en internet", "Busca en internet 'llama.cpp moe cache' y dame 3 resultados.", c_web),
    ("no usar herramienta", "Cuanto es 17 por 23? Responde solo el numero.", c_none),
    ("ruta relativa", "Lee el archivo README.md de la carpeta actual.", c_read_rel),
]


def ask(base, model, prompt, temp):
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Eres un asistente que usa herramientas cuando hace falta. No inventes."},
            {"role": "user", "content": prompt},
        ],
        "tools": TOOLS,
        "tool_choice": "auto",
        "temperature": temp,
        "max_tokens": 300,
        "chat_template_kwargs": {"reasoning_effort": "off", "enable_thinking": False},
    }
    req = urllib.request.Request(
        base.rstrip("/") + "/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser(description="Banco de tool calling")
    ap.add_argument("--base-url", default="http://127.0.0.1:8080")
    ap.add_argument("--model", default="qwen4")
    ap.add_argument("--label", default="modelo")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--temp", type=float, default=0.0)
    args = ap.parse_args()
    args.runs = max(1, args.runs)

    total = passed = 0
    print(f"Tool calling: {args.label}  ({args.runs} pasadas, temp {args.temp})")
    print("-" * 66)
    for name, prompt, check in CASES:
        results = []
        for _ in range(args.runs):
            try:
                resp = ask(args.base_url, args.model, prompt, args.temp)
                ok, detail = check(resp)
            except Exception as e:  # noqa: BLE001
                ok, detail = False, f"error: {e}"
            results.append((ok, detail))
            total += 1
            passed += 1 if ok else 0
        rate = sum(1 for ok, _ in results if ok)
        mark = "OK " if rate == args.runs else ("PAR" if rate else "FAL")
        detail = next((d for ok, d in results if not ok), "ok")
        print(f"  [{mark}] {name:<26} {rate}/{args.runs}  {detail if rate < args.runs else ''}")

    print("-" * 66)
    print(f"TOTAL: {passed}/{total}  ({100.0 * passed / total:.1f}%)")


if __name__ == "__main__":
    main()
