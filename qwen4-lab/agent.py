#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agente local con herramientas contra llama-server (Qwen4-35B-A3B).

El modelo solo propone acciones; este programa las ejecuta. Permisos por defecto:

    leer / listar / buscar / web   -> permitido
    escribir archivos              -> confirmar
    ejecutar comandos              -> confirmar

Comandos dentro del chat:

    /exit, /salir        terminar
    /reset               borrar historial
    /allow               permitir TODO durante esta sesion (incluida la web)
    /allow shell         permitir solo comandos durante esta sesion
    /allow write         permitir solo escrituras durante esta sesion
    /allow web           habilitar acceso externo durante esta sesion
    /ask                 volver a pedir confirmacion
    /tools               ver herramientas y estado de permisos
    /effort off|low|high|xhigh
    /temp 0.8
    /img <ruta>          adjunta una imagen al siguiente mensaje (requiere --mmproj)

Ejemplos:

    python agent.py
    python agent.py --root "F:\\proyectos\\miapp"
    python agent.py --task "Lista los .py y dime cuantos hay"
    python agent.py --image "C:\\ruta\\captura.png"
    python agent.py --allow all
"""
from __future__ import annotations

import argparse
import base64
import fnmatch
import json
import mimetypes
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MAX_TOOL_CHARS = 6000
MAX_READ_BYTES = 50 * 1024 * 1024
MAX_FETCH_BYTES = 5 * 1024 * 1024
MAX_STEPS = 12
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".idea", ".vscode", "logs", "results"}
IGNORED = object()  # marca de "no ejecutado"


# --------------------------------------------------------------------------- #
# Herramientas
# --------------------------------------------------------------------------- #

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "listar_directorio",
            "description": "Lista archivos y carpetas de una ruta. Devuelve nombre, tipo y tamano.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {"type": "string", "description": "Ruta a listar. Por defecto '.'"},
                    "recursivo": {"type": "boolean", "description": "Si es true recorre subcarpetas"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "leer_archivo",
            "description": "Lee un archivo de texto. Devuelve las lineas numeradas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {"type": "string", "description": "Ruta del archivo"},
                    "inicio": {"type": "integer", "description": "Primera linea (1-based)"},
                    "limite": {"type": "integer", "description": "Cuantas lineas devolver (max 500)"},
                },
                "required": ["ruta"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "escribir_archivo",
            "description": "Crea o modifica un archivo de texto. Requiere confirmacion del usuario.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ruta": {"type": "string", "description": "Ruta del archivo"},
                    "contenido": {"type": "string", "description": "Contenido completo a escribir"},
                    "modo": {
                        "type": "string",
                        "enum": ["sobrescribir", "anexar"],
                        "description": "sobrescribir (por defecto) o anexar al final",
                    },
                },
                "required": ["ruta", "contenido"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_texto",
            "description": "Busca una expresion regular en archivos de texto de una carpeta.",
            "parameters": {
                "type": "object",
                "properties": {
                    "patron": {"type": "string", "description": "Expresion regular a buscar"},
                    "ruta": {"type": "string", "description": "Carpeta donde buscar. Por defecto '.'"},
                    "include": {"type": "string", "description": "Filtro glob, por ejemplo '*.py'"},
                },
                "required": ["patron"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ejecutar_comando",
            "description": (
                "Ejecuta un comando de PowerShell y devuelve stdout, stderr y codigo de salida. "
                "Requiere confirmacion del usuario salvo que la permita para la sesion."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "comando": {"type": "string", "description": "Comando a ejecutar"},
                    "timeout_s": {"type": "integer", "description": "Timeout en segundos (max 600)"},
                },
                "required": ["comando"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_web",
            "description": "Busca en internet (DuckDuckGo) y devuelve titulo, URL y resumen de los resultados.",
            "parameters": {
                "type": "object",
                "properties": {
                    "consulta": {"type": "string", "description": "Texto a buscar"},
                    "max": {"type": "integer", "description": "Numero de resultados (max 10)"},
                },
                "required": ["consulta"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clima",
            "description": (
                "Tiempo actual y prevision de un lugar, con datos en vivo de Open-Meteo. "
                "Usalo para cualquier pregunta sobre temperatura, lluvia, viento o pronostico."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "lugar": {"type": "string", "description": "Ciudad o lugar, por ejemplo 'Bogota'"},
                    "dias": {"type": "integer", "description": "Dias de pronostico (0 = solo ahora, max 7)"},
                },
                "required": ["lugar"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "abrir_url",
            "description": "Descarga una URL. Por defecto devuelve texto sin HTML; con crudo=true devuelve el cuerpo tal cual (JSON, XML, APIs).",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "URL http(s) a leer"},
                    "max_chars": {"type": "integer", "description": "Limite de caracteres (max 20000)"},
                    "crudo": {"type": "boolean", "description": "true para APIs/JSON, sin quitar etiquetas"},
                },
                "required": ["url"],
            },
        },
    },
]

TOOL_KIND = {
    "leer_archivo": "read",
    "listar_directorio": "read",
    "buscar_texto": "read",
    "escribir_archivo": "write",
    "ejecutar_comando": "shell",
    "buscar_web": "web",
    "abrir_url": "web",
    "clima": "web",
}

WEATHER_CODES = {
    0: "despejado", 1: "mayormente despejado", 2: "parcialmente nublado", 3: "nublado",
    45: "niebla", 48: "niebla con escarcha",
    51: "llovizna ligera", 53: "llovizna moderada", 55: "llovizna densa",
    56: "llovizna helada ligera", 57: "llovizna helada densa",
    61: "lluvia ligera", 63: "lluvia moderada", 65: "lluvia fuerte",
    66: "lluvia helada ligera", 67: "lluvia helada fuerte",
    71: "nieve ligera", 73: "nieve moderada", 75: "nieve fuerte", 77: "granos de nieve",
    80: "chubascos ligeros", 81: "chubascos moderados", 82: "chubascos fuertes",
    85: "chubascos de nieve ligeros", 86: "chubascos de nieve fuertes",
    95: "tormenta", 96: "tormenta con granizo ligero", 99: "tormenta con granizo fuerte",
}

DEFAULT_POLICY = {"read": "allow", "write": "ask", "shell": "ask", "web": "deny"}


# --------------------------------------------------------------------------- #
# Utilidades de red
# --------------------------------------------------------------------------- #

def _open(req: urllib.request.Request, timeout: int, attempts: int = 3):
    """urlopen con reintentos: el DNS de Windows falla de forma intermitente."""
    last: Exception | None = None
    for i in range(attempts):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError) as e:  # noqa: PERF203
            last = e
            if i + 1 < attempts:
                time.sleep(0.5 * (i + 1))
    raise last  # type: ignore[misc]


def http_json(url: str, payload: dict | None = None, timeout: int = 1800) -> dict:
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers)
    with _open(req, timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def http_text(url: str, timeout: int = 60, max_bytes: int | None = None) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Accept-Language": "es,en;q=0.8",
    })
    with _open(req, timeout) as r:
        charset = r.headers.get_content_charset() or "utf-8"
        data = r.read(max_bytes) if max_bytes else r.read()
        return data.decode(charset, errors="replace")


DIAS_SEMANA = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def local_now_label() -> str:
    """Fecha/hora local en espanol y con desplazamiento UTC explicito."""
    now = datetime.now().astimezone()
    total = int((now.utcoffset() or 0).total_seconds())
    sign = "-" if total < 0 else "+"
    total = abs(total)
    tz = "UTC%s%02d:%02d" % (sign, total // 3600, (total % 3600) // 60)
    return "%s %d de %s de %d, %s (%s)" % (
        DIAS_SEMANA[now.weekday()], now.day, MESES[now.month - 1],
        now.year, now.strftime("%H:%M"), tz)


def image_part(path: str) -> dict:
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    data = base64.b64encode(p.read_bytes()).decode("ascii")
    return {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mime, data)}}


def strip_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?is)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    text = (text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<")
                .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


# --------------------------------------------------------------------------- #
# Agente
# --------------------------------------------------------------------------- #

class Agent:
    def __init__(self, base_url: str, model: str, root: Path, effort: str,
                 temp: float, max_tokens: int, quiet: bool = False):
        self.base = base_url.rstrip("/")
        self.model = model
        self.root = root.resolve()
        self.effort = effort
        self.temp = temp
        self.max_tokens = max_tokens
        self.quiet = quiet
        self.initial_image: str | None = None

        self.policy = dict(DEFAULT_POLICY)
        self.session_allowed: set[str] = set()

        self.messages: list[dict] = [{
            "role": "system",
            "content": (
                "Eres un agente local con herramientas reales sobre el equipo del usuario.\n"
                f"Tu directorio de trabajo es: {self.root}\n"
                f"Fecha y hora del sistema: {local_now_label()}.\n"
                "Reglas:\n"
                "- Usa las herramientas en vez de suponer. Nunca inventes contenido de archivos ni datos en vivo.\n"
                "- La fecha y hora ya estan en este mensaje: no uses ejecutar_comando para eso. Para el clima usa la herramienta clima.\n"
                "- Para leer varias lineas usa leer_archivo con inicio y limite.\n"
                "- Rutas relativas se resuelven contra el directorio de trabajo.\n"
                "- Antes de escribir o ejecutar, explica en una frase que vas a hacer.\n"
                "- Si una herramienta falla, lee el error y corrige; no repitas el mismo comando tal cual.\n"
                "- Cuando termines, responde en espanol, breve y con el resultado concreto.\n"
                "- No uses emojis."
            ),
        }]

    # -- consola ------------------------------------------------------------ #

    def say(self, text: str = "") -> None:
        if not self.quiet:
            print(text, flush=True)

    def confirm(self, kind: str, title: str, detail: str) -> bool:
        if kind in self.session_allowed:
            return True
        policy = self.policy.get(kind, "ask")
        if policy == "deny":
            self.say(
                "  Acceso externo deshabilitado. Habilítalo solo para esta sesión "
                "con /allow web o --allow web."
            )
            return False
        if policy == "allow":
            return True

        self.say("")
        self.say("  " + "-" * 62)
        self.say(f"  PERMISO: {title}")
        for line in detail.rstrip().splitlines()[:20]:
            self.say("    " + line)
        self.say("  " + "-" * 62)
        try:
            ans = input("  Permitir? [s/N/t = todo esta sesion] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        if ans in ("t", "todo", "a", "all"):
            self.session_allowed.add(kind)
            self.say(f"  (permitido '{kind}' durante esta sesion)")
            return True
        return ans in ("s", "si", "sí", "y", "yes")

    # -- herramientas ------------------------------------------------------- #

    def resolve(self, raw: str) -> Path:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = self.root / p
        return p.resolve()

    def inside_root(self, p: Path) -> bool:
        try:
            p.relative_to(self.root)
            return True
        except ValueError:
            return False

    def run(self, name: str, args: dict) -> str:
        try:
            if name == "listar_directorio":
                return self.t_list(args)
            if name == "leer_archivo":
                return self.t_read(args)
            if name == "buscar_texto":
                return self.t_grep(args)
            if name == "escribir_archivo":
                return self.t_write(args)
            if name == "ejecutar_comando":
                return self.t_shell(args)
            if name in ("buscar_web", "abrir_url", "clima") and not self.confirm(
                "web", "acceso externo a Internet", f"herramienta: {name}"
            ):
                return "ACCESO EXTERNO DESHABILITADO. Habilítalo con /allow web o --allow web."
            if name == "buscar_web":
                return self.t_web(args)
            if name == "abrir_url":
                return self.t_url(args)
            if name == "clima":
                return self.t_clima(args)
            return f"ERROR: herramienta desconocida '{name}'"
        except Exception as e:  # noqa: BLE001 - se devuelve al modelo
            return f"ERROR: {type(e).__name__}: {e}"

    # listar ---------------------------------------------------------------- #

    def t_list(self, args: dict) -> str:
        raw = args.get("ruta") or "."
        p = self.resolve(raw)
        if not self.inside_root(p) and not self.confirm("read_out", "listar fuera del proyecto", str(p)):
            return "CANCELADO por el usuario."
        if not p.exists():
            return f"ERROR: no existe '{p}'"
        if p.is_file():
            st = p.stat()
            return f"{p.name}\tarchivo\t{st.st_size} bytes"

        lines = []
        if args.get("recursivo"):
            for cur, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                rel = Path(cur).relative_to(p)
                for f in files:
                    fp = Path(cur) / f
                    try:
                        size = fp.stat().st_size
                    except OSError:
                        size = -1
                    lines.append(f"{(rel / f).as_posix()}\t{size} bytes")
                if len(lines) > 400:
                    lines.append("... (truncado, usa un filtro)")
                    break
        else:
            for entry in sorted(p.iterdir(), key=lambda e: (e.is_file(), e.name.lower())):
                try:
                    if entry.is_dir():
                        lines.append(f"{entry.name}/")
                    else:
                        lines.append(f"{entry.name}\t{entry.stat().st_size} bytes")
                except OSError:
                    lines.append(f"{entry.name}\t(?)")
        return f"Contenido de {p} ({len(lines)} entradas):\n" + "\n".join(lines)

    # leer ------------------------------------------------------------------ #

    def t_read(self, args: dict) -> str:
        p = self.resolve(args["ruta"])
        if not self.inside_root(p) and not self.confirm("read_out", "leer fuera del proyecto", str(p)):
            return "CANCELADO por el usuario."
        if not p.exists():
            return f"ERROR: no existe '{p}'"
        if p.is_dir():
            return f"ERROR: '{p}' es un directorio; usa listar_directorio."
        start = max(1, int(args.get("inicio") or 1))
        limit = min(500, max(1, int(args.get("limite") or 200)))

        size = p.stat().st_size
        if size > MAX_READ_BYTES:
            return (
                f"ERROR: '{p.name}' es demasiado grande ({size} bytes; "
                f"limite {MAX_READ_BYTES}). Usa buscar_texto o un rango."
            )
        with p.open("rb") as fh:
            if b"\x00" in fh.read(4096):
                return f"ERROR: '{p.name}' parece binario ({size} bytes)."

        chunk: list[tuple[int, str]] = []
        total = 0
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            for n, line in enumerate(fh, 1):
                total = n
                if n >= start and len(chunk) < limit:
                    chunk.append((n, line.rstrip("\n")))
        if not chunk:
            return f"(sin lineas en {p.name} desde la {start}; el archivo tiene {total})"
        out = "\n".join(f"{n:>5}: {ln}" for n, ln in chunk)
        tail = ""
        if start - 1 + limit < total:
            tail = f"\n... (quedan {total - (start - 1 + limit)} lineas)"
        return f"{p} ({total} lineas):\n{out}{tail}"

    # grep ------------------------------------------------------------------ #

    def t_grep(self, args: dict) -> str:
        pattern = args["patron"]
        p = self.resolve(args.get("ruta") or ".")
        include = args.get("include") or "*"
        if not self.inside_root(p) and not self.confirm("read_out", "buscar fuera del proyecto", str(p)):
            return "CANCELADO por el usuario."
        try:
            rx = re.compile(pattern)
        except re.error as e:
            return f"ERROR: regex invalida: {e}"

        hits, scanned = [], 0
        for cur, dirs, files in os.walk(p):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                if not fnmatch.fnmatch(f, include):
                    continue
                fp = Path(cur) / f
                try:
                    if fp.stat().st_size > 2_000_000:
                        continue
                    raw = fp.read_bytes()
                    if b"\x00" in raw[:2048]:
                        continue
                    scanned += 1
                    for n, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
                        if rx.search(line):
                            rel = fp.relative_to(p).as_posix()
                            hits.append(f"{rel}:{n}: {line.strip()[:200]}")
                            if len(hits) >= 120:
                                raise StopIteration
                except StopIteration:
                    break
                except OSError:
                    continue
            if len(hits) >= 120:
                break

        if not hits:
            return f"Sin coincidencias de /{pattern}/ en {scanned} archivos."
        extra = "\n... (truncado a 120)" if len(hits) >= 120 else ""
        return f"{len(hits)} coincidencias:\n" + "\n".join(hits) + extra

    # escribir -------------------------------------------------------------- #

    def t_write(self, args: dict) -> str:
        p = self.resolve(args["ruta"])
        content = args.get("contenido") or ""
        mode = args.get("modo") or "sobrescribir"
        exists = p.exists()
        head = "\n".join(content.splitlines()[:15])
        detail = f"{p}\nmodo: {mode}  ({'existe' if exists else 'nuevo'}, {len(content)} chars)\n---\n{head}"
        if not self.confirm("write", "escribir archivo", detail):
            return "CANCELADO por el usuario."
        p.parent.mkdir(parents=True, exist_ok=True)
        if mode == "anexar":
            with p.open("a", encoding="utf-8", newline="\n") as f:
                f.write(content)
        else:
            p.write_text(content, encoding="utf-8", newline="\n")
        return f"OK: {'anexado' if mode == 'anexar' else 'escrito'} {p} ({len(content)} chars)"

    # shell ----------------------------------------------------------------- #

    def t_shell(self, args: dict) -> str:
        cmd = args["comando"]
        timeout_s = min(600, max(5, int(args.get("timeout_s") or 120)))
        if not self.confirm("shell", f"ejecutar comando en {self.root}", cmd):
            return "CANCELADO por el usuario."
        t0 = time.time()
        full = "$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", full],
            cwd=str(self.root), capture_output=True, timeout=timeout_s,
        )
        out = proc.stdout.decode("utf-8", errors="replace").strip()
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        parts = [f"comando: {cmd}", f"cwd: {self.root}", f"exit: {proc.returncode}",
                 f"duracion: {time.time() - t0:.1f} s"]
        if out:
            parts.append("--- stdout ---\n" + out)
        if err:
            parts.append("--- stderr ---\n" + err)
        if not out and not err:
            parts.append("(sin salida)")
        return "\n".join(parts)

    # web ------------------------------------------------------------------- #

    def t_web(self, args: dict) -> str:
        q = args["consulta"]
        n = min(10, max(1, int(args.get("max") or 5)))
        last_err = None
        for base in ("https://html.duckduckgo.com/html/?q=",
                     "https://lite.duckduckgo.com/lite/?q="):
            try:
                html = http_text(base + urllib.parse.quote(q), timeout=30,
                                 max_bytes=2_000_000)
            except Exception as e:  # noqa: BLE001
                last_err = e
                continue
            results = []
            for m in re.finditer(r'(?is)<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html):
                url = m.group(1)
                title = strip_html(m.group(2))
                if "uddg=" in url:
                    url = urllib.parse.unquote(re.search(r"uddg=([^&]+)", url).group(1))
                results.append((title, url))
            if not results:
                for m in re.finditer(r'(?is)<a[^>]+rel="nofollow"[^>]+href="(http[^"]+)"[^>]*>(.*?)</a>', html):
                    results.append((strip_html(m.group(2)), m.group(1)))
            if results:
                out = [f"Resultados para: {q}"]
                for i, (title, url) in enumerate(results[:n], 1):
                    out.append(f"{i}. {title}\n   {url}")
                return "\n".join(out)

        # Respaldo: Bing en formato RSS (mas estable frente a bloqueos)
        try:
            xml = http_text("https://www.bing.com/search?format=rss&q=" + urllib.parse.quote(q),
                            timeout=30, max_bytes=2_000_000)
            items = re.findall(r"(?is)<item>(.*?)</item>", xml)
            if items:
                out = [f"Resultados para: {q}"]
                for i, item in enumerate(items[:n], 1):
                    mt = re.search(r"(?is)<title>(.*?)</title>", item)
                    ml = re.search(r"(?is)<link>(.*?)</link>", item)
                    md = re.search(r"(?is)<description>(.*?)</description>", item)
                    title = strip_html(mt.group(1)) if mt else "(sin titulo)"
                    url = ml.group(1).strip() if ml else ""
                    desc = strip_html(md.group(1)) if md else ""
                    out.append(f"{i}. {title}\n   {url}\n   {desc[:200]}")
                return "\n".join(out)
        except Exception as e:  # noqa: BLE001
            last_err = e

        return f"ERROR: no se pudo buscar en internet ({last_err})"

    def t_url(self, args: dict) -> str:
        url = args["url"].strip()
        if not url.lower().startswith(("http://", "https://")):
            return "ERROR: solo se permiten URLs http(s)."
        # Escapa acentos, espacios y otros caracteres que urllib no acepta tal cual.
        parts = urllib.parse.urlsplit(url)
        safe_path = "/%:@!$&'()*+,;=~-._"
        url = urllib.parse.urlunsplit((
            parts.scheme, parts.netloc,
            urllib.parse.quote(parts.path, safe=safe_path),
            urllib.parse.quote(parts.query, safe="=&%+"),
            parts.fragment,
        ))
        limit = min(20000, max(500, int(args.get("max_chars") or 8000)))
        raw = http_text(url, timeout=60, max_bytes=MAX_FETCH_BYTES)
        if args.get("crudo"):
            body = raw
        else:
            body = strip_html(raw)
        if len(body) > limit:
            body = body[:limit] + "\n... (truncado)"
        return f"Contenido de {url}:\n{body}"

    def t_clima(self, args: dict) -> str:
        lugar = (args.get("lugar") or "").strip()
        if not lugar:
            return "ERROR: falta 'lugar'."
        dias = min(7, max(0, int(args.get("dias") or 0)))

        geo = http_json(
            "https://geocoding-api.open-meteo.com/v1/search?name="
            + urllib.parse.quote(lugar) + "&count=1&language=es&format=json",
            timeout=30,
        )
        hits = geo.get("results") or []
        if not hits:
            return f"ERROR: no encontre '{lugar}'. Prueba con otro nombre o anade el pais."
        g = hits[0]
        nombre = ", ".join(x for x in (g.get("name"), g.get("admin1"), g.get("country")) if x)

        api = (
            "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
            "&current=temperature_2m,relative_humidity_2m,apparent_temperature,"
            "precipitation,weather_code,wind_speed_10m&timezone=auto"
        ) % (g["latitude"], g["longitude"])
        if dias:
            api += ("&daily=weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max&forecast_days=%d") % (dias + 1)
        data = http_json(api, timeout=30)

        cur = data.get("current") or {}
        code = cur.get("weather_code")
        desc = WEATHER_CODES.get(code, f"codigo {code}") if code is not None else "desconocido"
        out = [
            f"Clima en {nombre} (hora local {cur.get('time', '?')}):",
            f"- Estado: {desc}",
            f"- Temperatura: {cur.get('temperature_2m')} C (sensacion {cur.get('apparent_temperature')} C)",
            f"- Humedad: {cur.get('relative_humidity_2m')} %",
            f"- Viento: {cur.get('wind_speed_10m')} km/h",
            f"- Precipitacion ahora: {cur.get('precipitation')} mm",
        ]
        daily = data.get("daily") or {}
        if dias and daily.get("time"):
            out.append("Prevision:")
            for i, day in enumerate(daily["time"][:dias + 1]):
                dcode = (daily.get("weather_code") or [None])[i]
                ddesc = WEATHER_CODES.get(dcode, f"codigo {dcode}")
                tmax = (daily.get("temperature_2m_max") or [None])[i]
                tmin = (daily.get("temperature_2m_min") or [None])[i]
                prob = (daily.get("precipitation_probability_max") or [None])[i]
                out.append(f"  {day}: {ddesc}, {tmin}..{tmax} C, lluvia {prob} %")
        out.append("Fuente: Open-Meteo (datos en vivo).")
        return "\n".join(out)

    # -- bucle -------------------------------------------------------------- #

    def call_model(self) -> dict:
        payload = {
            "model": self.model,
            "messages": self.messages,
            "tools": TOOLS,
            "tool_choice": "auto",
            "temperature": self.temp,
            "max_tokens": self.max_tokens,
            "chat_template_kwargs": {"reasoning_effort": self.effort, "enable_thinking": False},
        }
        return http_json(self.base + "/v1/chat/completions", payload)

    def trim(self, budget_chars: int = 260_000) -> None:
        """Recorta los intercambios mas antiguos si el historial crece demasiado."""
        while len(self.messages) > 3:
            size = sum(len(json.dumps(m, ensure_ascii=False)) for m in self.messages)
            if size <= budget_chars:
                return
            # borra hasta el siguiente mensaje de usuario, conservando system
            del self.messages[1]
            while len(self.messages) > 3 and self.messages[1].get("role") != "user":
                del self.messages[1]

    def turn(self, user_text: str) -> None:
        content: object = user_text
        if self.initial_image:
            content = [{"type": "text", "text": user_text},
                       image_part(self.initial_image)]
            self.initial_image = None
        self.messages.append({"role": "user", "content": content})
        self.trim()

        for step in range(1, MAX_STEPS + 1):
            try:
                resp = self.call_model()
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="replace")[:800]
                self.say(f"[error HTTP {e.code}] {body}")
                return
            except Exception as e:  # noqa: BLE001
                self.say(f"[error de red] {e}")
                return

            choice = resp["choices"][0]
            msg = choice.get("message") or {}
            calls = msg.get("tool_calls") or []
            content = (msg.get("content") or "").strip()

            if content and not calls:
                self.say("")
                self.say(content)
                self.messages.append({"role": "assistant", "content": content})
                return

            if not calls:
                self.say("(respuesta vacia del modelo)")
                return

            # guarda el turno del asistente (sin reasoning, para ahorrar contexto)
            self.messages.append({
                "role": "assistant",
                "content": content or "",
                "tool_calls": calls,
            })

            for call in calls:
                fn = call.get("function") or {}
                name = fn.get("name") or "?"
                raw_args = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except json.JSONDecodeError:
                    result = f"ERROR: argumentos no son JSON valido: {raw_args[:200]}"
                    args = None

                if args is not None:
                    icon = "=" if name != "ejecutar_comando" else "$"
                    self.say(f"[{step}] {icon} {name} {summarize(args)}")
                    result = self.run(name, args)

                shown = result if len(result) <= 700 else result[:700] + " ..."
                self.say("    " + shown.replace("\n", "\n    "))

                self.messages.append({
                    "role": "tool",
                    "tool_call_id": call.get("id") or name,
                    "name": name,
                    "content": result[:MAX_TOOL_CHARS],
                })

        self.say(f"(limite de {MAX_STEPS} pasos alcanzado)")


def summarize(args: dict) -> str:
    bits = []
    for k, v in args.items():
        s = str(v).replace("\n", " ")
        bits.append(f"{k}={s[:60]}")
    return " ".join(bits)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main() -> None:
    ap = argparse.ArgumentParser(description="Agente local con herramientas (llama-server)")
    ap.add_argument("--base-url", default="http://127.0.0.1:8080")
    ap.add_argument("--model", default="qwen4")
    ap.add_argument("--root", default=".", help="directorio de trabajo del agente")
    ap.add_argument("--effort", default="off", choices=["off", "low", "high", "xhigh"])
    ap.add_argument("--temp", type=float, default=0.7)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--task", default=None, help="ejecuta una sola tarea y termina")
    ap.add_argument("--image", default=None, help="adjunta una imagen al primer mensaje (requiere mmproj)")
    ap.add_argument(
        "--allow",
        default="",
        help="permisos iniciales por sesión: all, shell, write, web (separados por coma)",
    )
    args = ap.parse_args()

    root = Path(args.root).expanduser().resolve()
    if not root.exists():
        sys.exit(f"No existe el directorio: {root}")

    agent = Agent(args.base_url, args.model, root, args.effort, args.temp, args.max_tokens,
                  quiet=bool(args.task))
    permissions = [x.strip().lower() for x in args.allow.split(",") if x.strip()]
    valid_permissions = {"all", "read", "write", "shell", "web"}
    invalid_permissions = set(permissions) - valid_permissions
    if invalid_permissions:
        sys.exit("Permisos desconocidos: " + ", ".join(sorted(invalid_permissions)))
    for item in permissions:
        if item == "all":
            agent.session_allowed.update({"read", "write", "shell", "web"})
        else:
            agent.session_allowed.add(item)

    if args.image:
        if not Path(args.image).exists():
            sys.exit(f"No existe la imagen: {args.image}")
        agent.initial_image = args.image

    if args.task:
        agent.quiet = False
        agent.turn(args.task)
        return

    print("Agente local Qwen4  ->  %s" % agent.base)
    print("Raiz: %s" % root)
    print("Herramientas: leer, listar, buscar, escribir, ejecutar; web requiere /allow web")
    print("Comandos: /exit  /reset  /allow [shell|write|web]  /ask  /tools  /effort  /temp")
    print("-" * 64)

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
            agent.messages = agent.messages[:1]
            print("(historial borrado)")
            continue
        if low.startswith("/allow"):
            parts = line.split()[1:]
            if not parts or parts[0] in ("all", "todo", "*"):
                agent.session_allowed.update({"read", "write", "shell", "web"})
                print("(permitido TODO durante esta sesion)")
            else:
                permissions = [p.lower() for p in parts]
                valid_permissions = {"read", "write", "shell", "web"}
                invalid_permissions = set(permissions) - valid_permissions
                if invalid_permissions:
                    print("Permisos desconocidos: " + ", ".join(sorted(invalid_permissions)))
                else:
                    agent.session_allowed.update(permissions)
                    print(f"(permitido {', '.join(permissions)} durante esta sesion)")
            continue
        if low == "/ask":
            agent.session_allowed.clear()
            print("(vuelve a pedir confirmacion)")
            continue
        if low == "/tools":
            print("Herramientas:")
            for t in TOOLS:
                n = t["function"]["name"]
                kind = TOOL_KIND[n]
                state = "SESION" if kind in agent.session_allowed else agent.policy.get(kind, "ask")
                print(f"  {n:<18} {kind:<6} {state}")
            continue
        if low.startswith("/effort"):
            parts = line.split()
            if len(parts) == 2 and parts[1] in ("off", "low", "high", "xhigh"):
                agent.effort = parts[1]
                print(f"(effort = {agent.effort})")
            else:
                print("uso: /effort off|low|high|xhigh")
            continue
        if low.startswith("/temp"):
            parts = line.split()
            try:
                agent.temp = float(parts[1])
                print(f"(temp = {agent.temp})")
            except (IndexError, ValueError):
                print("uso: /temp 0.8")
            continue
        if low in ("/help", "/ayuda"):
            print(__doc__)
            continue
        if low.startswith("/img"):
            parts = line.split(maxsplit=1)
            if len(parts) != 2 or not Path(parts[1].strip().strip('"')).exists():
                print("uso: /img C:\\ruta\\captura.png")
                continue
            agent.initial_image = parts[1].strip().strip('"')
            print(f"(imagen adjunta al proximo mensaje: {agent.initial_image})")
            continue

        agent.turn(line)


if __name__ == "__main__":
    main()
