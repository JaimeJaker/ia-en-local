# -*- coding: utf-8 -*-
"""Muestra el estado y la velocidad del modelo local (Qwen4 + llama-server).

Uso:
    python estado_modelo.py                 # foto + velocidad durante 2 s
    python estado_modelo.py --muestreo 0    # solo foto, sin esperar
    python estado_modelo.py --seguir        # refresco continuo (Ctrl+C para salir)
    python estado_modelo.py --seguir --intervalo 1

No necesita dependencias externas: consulta los endpoints locales del proxy
(127.0.0.1:8082) y de llama-server (127.0.0.1:8080), y usa nvidia-smi si existe.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime


def _get_json(url: str, timeout: float = 2.0):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None


def _cmdline_llama() -> str:
    """Lee la linea de comandos del llama-server activo (solo una vez)."""
    if sys.platform != "win32":
        return ""
    script = (
        "(Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" "
        "| Select-Object -First 1 -ExpandProperty CommandLine)"
    )
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=6,
            shell=False,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip()


def _flags_arranque(cmdline: str) -> str:
    """Extrae los flags interesantes de llama-server para mostrarlos en consola."""
    import re

    if not cmdline:
        return ""
    tokens = [t.strip('"') for t in re.findall(r'"[^"]*"|\S+', cmdline)]
    claves = [
        "-c",
        "-ctk",
        "-ctv",
        "-t",
        "-b",
        "-ub",
        "-np",
        "--moe-cache-mib",
        "--moe-cache-cpu-share",
        "--spec-type",
        "--spec-draft-n-max",
        "--reasoning-effort",
        "--reasoning-budget",
        "--cache-reuse",
        "-fa",
        "-ngl",
    ]
    hallados: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in claves and i + 1 < len(tokens):
            valor = tokens[i + 1]
            hallados.append(f"{tok}={valor}")
            i += 2
            continue
        if tok.startswith("--") and "=" in tok:
            clave, valor = tok.split("=", 1)
            if clave in claves:
                hallados.append(f"{clave}={valor}")
        i += 1
    return " ".join(hallados)


def _perfil(ctx) -> str:
    try:
        n = int(ctx)
    except (TypeError, ValueError):
        return "?"
    return {32768: "fast", 65536: "work", 131072: "long"}.get(n, f"ctx {n}")


def _gpu_info() -> str:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return "nvidia-smi no disponible"
    try:
        out = subprocess.run(
            [
                exe,
                "--query-gpu=name,memory.used,memory.total,utilization.gpu,utilization.memory",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=4,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return "nvidia-smi fallo"
    lineas = [linea.strip() for linea in out.stdout.splitlines() if linea.strip()]
    if not lineas:
        return "sin GPU"
    partes = [p.strip() for p in lineas[0].split(",")]
    if len(partes) < 5:
        return lineas[0]
    return (
        f"{partes[0]}: VRAM {partes[1]}/{partes[2]} MiB, "
        f"GPU {partes[3]}%, mem {partes[4]}%"
    )


def _slot_activo(slots) -> dict | None:
    """Devuelve el slot ocupado. /slots devuelve una lista (o {"value": [...]} segun version)."""
    lista = slots.get("value") if isinstance(slots, dict) else slots
    if not isinstance(lista, list):
        return None
    for slot in lista:
        if isinstance(slot, dict) and slot.get("is_processing"):
            return slot
    return None


def _datos_slot(slot: dict) -> dict:
    nt = (slot.get("next_token") or [{}])[0]
    params = slot.get("params") or {}
    return {
        "task": slot.get("id_task"),
        "prompt": int(slot.get("n_prompt_tokens") or 0),
        "procesado": int(slot.get("n_prompt_tokens_processed") or 0),
        "cache": int(slot.get("n_prompt_tokens_cache") or 0),
        "decodificado": int(nt.get("n_decoded") or 0),
        "restante": int(nt.get("n_remain") or 0),
        "max_tokens": params.get("n_predict"),
        "temperature": params.get("temperature"),
        "top_p": params.get("top_p"),
        "top_k": params.get("top_k"),
        "min_p": params.get("min_p"),
        "spec": params.get("speculative.types"),
        "reasoning_format": params.get("reasoning_format"),
    }


def _foto(proxy_url: str, backend_url: str, con_cmdline: bool = False) -> dict:
    health = _get_json(proxy_url + "/health")
    props = _get_json(backend_url + "/props")
    slots = _get_json(backend_url + "/slots")
    gpu = _gpu_info()
    cmdline = _cmdline_llama() if (con_cmdline and props) else ""
    slot = _slot_activo(slots)
    datos = None
    if slot:
        datos = _datos_slot(slot)
    return {
        "health": health,
        "props": props,
        "slot": datos,
        "gpu": gpu,
        "backend_vivo": slots is not None,
        "flags": _flags_arranque(cmdline),
    }


def _parametros(props: dict) -> dict:
    gen = props.get("default_generation_settings") or {}
    params = gen.get("params") or {}
    return {
        "modelo": props.get("model_alias"),
        "cuantizacion": props.get("model_ftype"),
        "ruta": props.get("model_path"),
        "contexto": gen.get("n_ctx"),
        "slots": props.get("total_slots"),
        "temp": params.get("temperature"),
        "top_p": params.get("top_p"),
        "top_k": params.get("top_k"),
        "min_p": params.get("min_p"),
        "speculative": params.get("speculative.types"),
    }


def _imprimir_foto(foto: dict) -> None:
    health = foto["health"]
    if health:
        gpu_estado = health.get("gpu") or {}
        print(
            "Proxy: ok | peticiones activas: %s | vision: %s | gpu: %s%s"
            % (
                health.get("active_requests"),
                health.get("vision_mode"),
                gpu_estado.get("status"),
                f" ({gpu_estado.get('owner')})" if gpu_estado.get("owner") else "",
            )
        )
    else:
        print("Proxy: no responde en el puerto indicado (¿está arrancado Qwen4?)")
    props = foto["props"]
    if props:
        p = _parametros(props)
        print(
            "Modelo: %s | %s | perfil %s | contexto %s | slots %s"
            % (
                p["modelo"],
                p["cuantizacion"],
                _perfil(p["contexto"]),
                p["contexto"],
                p["slots"],
            )
        )
        spec = p["speculative"]
        if (not spec or spec == "none") and "--spec-type=" in (foto.get("flags") or ""):
            spec = foto["flags"].split("--spec-type=", 1)[1].split()[0]
        print(
            "Muestreo: temp %s, top_p %.2f, top_k %s, min_p %s | spec %s"
            % (p["temp"], float(p["top_p"] or 0), p["top_k"], p["min_p"], spec)
        )
        if foto.get("flags"):
            print("Arranque:", foto["flags"])
    else:
        print("Backend: apagado o aún cargando (se inicia al primer prompt).")
    print("GPU:", foto["gpu"])
    datos = foto["slot"]
    if datos:
        print(
            "Petición activa (task %s): prompt %s tokens (%s en caché, %s procesados), "
            "generados %s, quedan %s"
            % (
                datos["task"],
                datos["prompt"],
                datos["cache"],
                datos["procesado"],
                datos["decodificado"],
                datos["restante"],
            )
        )
        print(
            "Parámetros de la petición: temp %s, top_p %s, top_k %s, max_tokens %s"
            % (
                datos["temperature"],
                datos["top_p"],
                datos["top_k"],
                datos["max_tokens"],
            )
        )
    else:
        print("Petición activa: ninguna (modelo en reposo).")


def _velocidad(backend_url: str, segundos: float) -> None:
    """Muestrea /slots durante `segundos` para estimar tokens/s."""
    a = _get_json(backend_url + "/slots")
    slot_a = _slot_activo(a)
    if not slot_a:
        print("Sin petición activa: no hay velocidad de decodificación que medir.")
        return
    da = _datos_slot(slot_a)
    t0 = time.monotonic()
    time.sleep(segundos)
    b = _get_json(backend_url + "/slots")
    dt = time.monotonic() - t0
    slot_b = _slot_activo(b)
    if not slot_b:
        print(f"La petición terminó durante el muestreo ({dt:.1f} s).")
        return
    db = _datos_slot(slot_b)
    if db["task"] != da["task"]:
        print("Cambió la petición durante el muestreo; repite la medición.")
        return
    dec = db["decodificado"] - da["decodificado"]
    proc = db["procesado"] - da["procesado"]
    if dec > 0:
        print(
            "Velocidad medida (%.1f s): decodificación %.1f tok/s (%d tokens)"
            % (dt, dec / dt, dec)
        )
    elif proc > 0:
        print(
            "Procesando prompt (%.1f s): %.1f tok/s de prefill (%d tokens)"
            % (dt, proc / dt, proc)
        )
    else:
        print(
            "Sin avance medible en %.1f s (¿cargando o esperando?). "
            "Generado hasta ahora: %s tokens."
            % (dt, db["decodificado"])
        )


def _imprimir_cabecera(props: dict, flags: str, hora: str) -> None:
    p = _parametros(props)
    print(
        f"--- {hora} · Qwen en marcha -------------------------------------------"
    )
    print(
        "Modelo: %s | %s | perfil %s | contexto %s | slots %s"
        % (
            p["modelo"],
            p["cuantizacion"],
            _perfil(p["contexto"]),
            p["contexto"],
            p["slots"],
        )
    )
    spec = p["speculative"]
    if (not spec or spec == "none") and "--spec-type=" in flags:
        spec = flags.split("--spec-type=", 1)[1].split()[0]
    print(
        "Muestreo: temp %s, top_p %.2f, top_k %s, min_p %s | spec %s"
        % (
            p["temp"],
            float(p["top_p"] or 0),
            p["top_k"],
            p["min_p"],
            spec,
        )
    )
    if flags:
        print("Arranque:", flags)
    print("-" * 78, flush=True)


def _seguir(args) -> int:
    print("Monitor Qwen4 local (Ctrl+C para salir).", flush=True)
    print(
        "Columnas: hora | petición (prompt/caché/generados) | tok/s | GPU/VRAM",
        flush=True,
    )
    cabecera_mostrada = False
    ultima_cabecera = 0.0
    firma_props = None
    flags = ""
    anterior = None
    t_ant = time.monotonic()
    try:
        while True:
            foto = _foto(args.proxy, args.backend)
            ahora = time.monotonic()
            dt = max(0.001, ahora - t_ant)
            hora = datetime.now().strftime("%H:%M:%S")
            props = foto["props"]
            if props:
                p = _parametros(props)
                firma = (p["modelo"], p["cuantizacion"], p["contexto"], p["slots"])
                if firma != firma_props:
                    firma_props = firma
                    flags = _flags_arranque(_cmdline_llama())
                toca = (
                    not cabecera_mostrada
                    or (args.cabecera_cada > 0 and ahora - ultima_cabecera >= args.cabecera_cada)
                )
                if toca:
                    _imprimir_cabecera(props, flags, hora)
                    cabecera_mostrada = True
                    ultima_cabecera = ahora
            else:
                cabecera_mostrada = False
                firma_props = None
            datos = foto["slot"]
            hora = datetime.now().strftime("%H:%M:%S")
            if datos:
                vel = ""
                if (
                    anterior
                    and anterior["task"] == datos["task"]
                    and datos["decodificado"] >= anterior["decodificado"]
                ):
                    d_dec = datos["decodificado"] - anterior["decodificado"]
                    d_proc = datos["procesado"] - anterior["procesado"]
                    if d_dec > 0:
                        vel = f" | {d_dec / dt:.1f} tok/s"
                    elif d_proc > 0:
                        vel = f" | prefill {d_proc / dt:.1f} tok/s"
                print(
                    f"{hora} | task {datos['task']} | prompt {datos['prompt']} "
                    f"(caché {datos['cache']}, proc {datos['procesado']}) | "
                    f"gen {datos['decodificado']}{vel} | {foto['gpu']}",
                    flush=True,
                )
                anterior = datos
            else:
                print(
                    f"{hora} | en reposo"
                    f"{' (backend apagado)' if not foto['backend_vivo'] else ''}"
                    f" | {foto['gpu']}",
                    flush=True,
                )
                anterior = None
            t_ant = ahora
            time.sleep(max(0.2, args.intervalo))
    except KeyboardInterrupt:
        print("\nFin del seguimiento.")
        return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Estado y velocidad del modelo local")
    ap.add_argument("--proxy", default="http://127.0.0.1:8082")
    ap.add_argument("--backend", default="http://127.0.0.1:8080")
    ap.add_argument(
        "--muestreo",
        type=float,
        default=2.0,
        help="Segundos a muestrear la velocidad en la foto inicial (0 = no medir)",
    )
    ap.add_argument(
        "--seguir",
        action="store_true",
        help="Refresco continuo en lugar de una sola foto",
    )
    ap.add_argument("--intervalo", type=float, default=1.0)
    ap.add_argument(
        "--cabecera-cada",
        type=float,
        default=10.0,
        help="Cada cuantos segundos repetir el bloque de parametros de Qwen (0 = solo una vez)",
    )
    args = ap.parse_args(argv)
    args.proxy = args.proxy.rstrip("/")
    args.backend = args.backend.rstrip("/")

    if args.seguir:
        return _seguir(args)

    foto = _foto(args.proxy, args.backend, con_cmdline=True)
    _imprimir_foto(foto)
    if args.muestreo > 0 and foto["slot"]:
        _velocidad(args.backend, args.muestreo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
