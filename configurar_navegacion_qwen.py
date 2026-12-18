# -*- coding: utf-8 -*-
"""
Restringe la navegacion de Qwen/OpenCode a los enlaces de una lista blanca.

Lee `enlaces-permitidos.txt` (una URL o patron por linea) y escribe las reglas
de permisos V2 en:
  - la config global de OpenCode (~/.config/opencode/opencode.jsonc)
  - la config del proyecto (opencode.jsonc)
  - la plantilla V2 (opencode.v2.jsonc)

Reglas generadas (la ultima regla que coincide gana):
  - websearch:* -> deny (busqueda abierta siempre bloqueada)
  - webfetch:*  -> deny
  - webfetch:<enlace permitido> -> allow (una regla por enlace)
  - edit de la lista y de las configs -> deny (proteccion contra autoedicion)

Uso:
  python configurar_navegacion_qwen.py
  python configurar_navegacion_qwen.py --verificar
  python configurar_navegacion_qwen.py --lista otra-lista.txt
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
LISTA_DEFECTO = ROOT / "enlaces-permitidos.txt"
CONFIGS_DEFECTO = [
    Path.home() / ".config" / "opencode" / "opencode.jsonc",
    ROOT / "opencode.jsonc",
    ROOT / "opencode.v2.jsonc",
]
MARK_INI = "// INICIO reglas_navegacion_qwen"
MARK_FIN = "// FIN reglas_navegacion_qwen"
RECURSOS_PROTEGIDOS = [
    "*/enlaces-permitidos.txt",
    "*/configurar_navegacion_qwen.py",
    "*/IA en local/opencode.jsonc",
    "*/IA en local/opencode.v2.jsonc",
    "*/.config/opencode/opencode.jsonc",
]


def leer_enlaces(ruta: Path) -> list[str]:
    if not ruta.is_file():
        raise ValueError(f"No existe la lista de enlaces: {ruta}")
    enlaces: list[str] = []
    vistos: set[str] = set()
    for numero, linea in enumerate(ruta.read_text(encoding="utf-8-sig").splitlines(), 1):
        texto = linea.strip()
        if not texto or texto.startswith("#"):
            continue
        if any(c.isspace() for c in texto):
            raise ValueError(f"Linea {numero}: el enlace no puede contener espacios: {texto!r}")
        if not re.match(r"^https?://", texto, re.IGNORECASE):
            raise ValueError(
                f"Linea {numero}: debe empezar por http:// o https://: {texto!r}"
            )
        if texto not in vistos:
            vistos.add(texto)
            enlaces.append(texto)
    return enlaces


def bloque_reglas(enlaces: list[str]) -> str:
    reglas = [
        f"    {MARK_INI} (generado por configurar_navegacion_qwen.py; no editar a mano)",
        "    // La ultima regla que coincide gana: websearch bloqueado y webfetch solo abre los enlaces permitidos.",
        '    { "action": "websearch", "resource": "*", "effect": "deny" },',
        '    { "action": "webfetch", "resource": "*", "effect": "deny" },',
    ]
    for enlace in enlaces:
        recurso = json.dumps(enlace, ensure_ascii=False)
        reglas.append(
            f'    {{ "action": "webfetch", "resource": {recurso}, "effect": "allow" }},'
        )
    reglas.extend(
        [
            "    // Proteccion: el agente no puede reescribir la lista de enlaces ni estas configuraciones.",
        ]
    )
    for recurso in RECURSOS_PROTEGIDOS:
        reglas.append(
            f'    {{ "action": "edit", "resource": {json.dumps(recurso)}, "effect": "deny" }},'
        )
    reglas.append(f"    {MARK_FIN}")
    return "\n".join(reglas)


def _fin_array(texto: str, inicio: int) -> int:
    """Devuelve el indice del ']' que cierra el array abierto en `inicio`."""
    profundidad = 0
    en_cadena = False
    escape = False
    comentario_linea = False
    comentario_bloque = False
    i = inicio
    while i < len(texto):
        c = texto[i]
        siguiente = texto[i + 1] if i + 1 < len(texto) else ""
        if comentario_linea:
            if c == "\n":
                comentario_linea = False
            i += 1
            continue
        if comentario_bloque:
            if c == "*" and siguiente == "/":
                comentario_bloque = False
                i += 2
            else:
                i += 1
            continue
        if en_cadena:
            if escape:
                escape = False
            elif c == "\\":
                escape = True
            elif c == '"':
                en_cadena = False
            i += 1
            continue
        if c == '"':
            en_cadena = True
            i += 1
            continue
        if c == "/" and siguiente == "/":
            comentario_linea = True
            i += 2
            continue
        if c == "/" and siguiente == "*":
            comentario_bloque = True
            i += 2
            continue
        if c == "[":
            profundidad += 1
        elif c == "]":
            profundidad -= 1
            if profundidad == 0:
                return i
        i += 1
    raise ValueError("No se encontro el cierre del array 'permissions'.")


def jsonc_a_json(texto: str) -> Any:
    """Quita comentarios y comas finales para validar el JSONC."""
    salida: list[str] = []
    i = 0
    en_cadena = False
    escape = False
    comentario_linea = False
    comentario_bloque = False
    while i < len(texto):
        c = texto[i]
        siguiente = texto[i + 1] if i + 1 < len(texto) else ""
        if comentario_linea:
            if c == "\n":
                comentario_linea = False
                salida.append(c)
            i += 1
            continue
        if comentario_bloque:
            if c == "*" and siguiente == "/":
                comentario_bloque = False
                i += 2
            else:
                i += 1
            continue
        if en_cadena:
            salida.append(c)
            if escape:
                escape = False
            elif c == "\\":
                escape = True
            elif c == '"':
                en_cadena = False
            i += 1
            continue
        if c == '"':
            en_cadena = True
            salida.append(c)
            i += 1
            continue
        if c == "/" and siguiente == "/":
            comentario_linea = True
            i += 2
            continue
        if c == "/" and siguiente == "*":
            comentario_bloque = True
            i += 2
            continue
        salida.append(c)
        i += 1
    limpio = "".join(salida)
    limpio = re.sub(r",(\s*[}\]])", r"\1", limpio)
    return json.loads(limpio)


def actualizar_config(texto: str, enlaces: list[str]) -> str:
    bloque = bloque_reglas(enlaces)
    encontrado = re.search(r'"permissions"\s*:\s*\[', texto)
    if encontrado:
        inicio = texto.index("[", encontrado.start())
        fin = _fin_array(texto, inicio)
        interior = texto[inicio + 1 : fin]
        patron = re.compile(
            r",?\s*" + re.escape(MARK_INI) + r".*?" + re.escape(MARK_FIN) + r"\s*",
            re.DOTALL,
        )
        interior = patron.sub("", interior)
        interior = interior.rstrip().rstrip(",").rstrip()
        if interior:
            nuevo_interior = interior + ",\n\n" + bloque + "\n  "
        else:
            nuevo_interior = "\n" + bloque + "\n  "
        return texto[: inicio + 1] + nuevo_interior + texto[fin:]

    cierre = texto.rfind("}")
    if cierre == -1:
        raise ValueError("La config no parece un objeto JSONC.")
    antes = texto[:cierre].rstrip()
    if antes.endswith(","):
        antes = antes[:-1].rstrip()
    nuevo = (
        antes
        + ',\n\n  "permissions": [\n'
        + bloque
        + "\n  ]\n"
        + texto[cierre:]
    )
    return nuevo


def verificar_config(texto: str, enlaces: list[str]) -> list[str]:
    problemas: list[str] = []
    try:
        datos = jsonc_a_json(texto)
    except Exception as exc:
        return [f"JSONC invalido: {exc}"]
    reglas = datos.get("permissions")
    if not isinstance(reglas, list):
        return ["no existe el array 'permissions'"]
    reglas_limpias = [r for r in reglas if isinstance(r, dict)]
    if {"action": "websearch", "resource": "*", "effect": "deny"} not in reglas_limpias:
        problemas.append("falta bloquear websearch")
    if {"action": "webfetch", "resource": "*", "effect": "deny"} not in reglas_limpias:
        problemas.append("falta bloquear webfetch por defecto")
    for enlace in enlaces:
        if {
            "action": "webfetch",
            "resource": enlace,
            "effect": "allow",
        } not in reglas_limpias:
            problemas.append(f"falta permitir {enlace}")
    # Las reglas allow de webfetch deben ir despues del deny general (gana la ultima).
    deny_idx = next(
        (
            i
            for i, r in enumerate(reglas_limpias)
            if r.get("action") == "webfetch"
            and r.get("resource") == "*"
            and r.get("effect") == "deny"
        ),
        -1,
    )
    if deny_idx >= 0:
        for i, r in enumerate(reglas_limpias):
            if r.get("action") == "webfetch" and r.get("effect") == "allow":
                if i < deny_idx:
                    problemas.append(
                        f"regla allow anterior al deny general: {r.get('resource')}"
                    )
    for recurso in RECURSOS_PROTEGIDOS:
        if {
            "action": "edit",
            "resource": recurso,
            "effect": "deny",
        } not in reglas_limpias:
            problemas.append(f"falta proteger {recurso}")
    return problemas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Aplica la lista blanca de navegacion de Qwen a las configs de OpenCode."
    )
    parser.add_argument("--lista", type=Path, default=LISTA_DEFECTO)
    parser.add_argument(
        "--verificar",
        action="store_true",
        help="Solo comprueba las configs sin escribir cambios.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        action="append",
        dest="configs",
        help="Config a actualizar (repetible). Por defecto: global, proyecto y plantilla V2.",
    )
    args = parser.parse_args(argv)

    try:
        enlaces = leer_enlaces(args.lista.resolve())
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    configs = [p.expanduser() for p in (args.configs or CONFIGS_DEFECTO)]
    errores = False
    for config in configs:
        ruta = config.resolve() if config.exists() else config
        if not ruta.is_file():
            print(f"AVISO: no existe {ruta}; se omite.")
            continue
        texto = ruta.read_text(encoding="utf-8")
        if args.verificar:
            problemas = verificar_config(texto, enlaces)
            if problemas:
                errores = True
                print(f"FALLO {ruta}: " + "; ".join(problemas))
            else:
                print(f"OK    {ruta}")
            continue
        try:
            nuevo = actualizar_config(texto, enlaces)
            jsonc_a_json(nuevo)
        except Exception as exc:
            errores = True
            print(f"ERROR {ruta}: {exc}", file=sys.stderr)
            continue
        if nuevo != texto:
            ruta.write_text(nuevo, encoding="utf-8", newline="\n")
            print(f"ACTUALIZADO {ruta}")
        else:
            print(f"SIN CAMBIOS {ruta}")
        problemas = verificar_config(nuevo, enlaces)
        if problemas:
            errores = True
            print(f"FALLO {ruta}: " + "; ".join(problemas), file=sys.stderr)

    if not args.verificar:
        print("\nEnlaces permitidos para webfetch:")
        if enlaces:
            for enlace in enlaces:
                print(f"  - {enlace}")
        else:
            print("  (ninguno: webfetch bloqueado por completo)")
        print("websearch: bloqueado siempre.")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
