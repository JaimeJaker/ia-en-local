#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Benchmark de Qwen4-35B-A3B sobre llama-server (API compatible OpenAI).

Solo usa la libreria estandar: no hace falta pip install.

Ejemplos:
    python bench.py
    python bench.py --runs 5 --cases chat_es,codigo
    python bench.py --max-tokens 128 --out-dir results

Mide, por caso:
  - TTFT real (streaming)
  - prefill t/s  (timings del motor, forzando reprocesado)
  - decode t/s   (timings del motor)
  - VRAM usada y RAM del sistema
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import json
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
DEFAULT_BASE = "http://127.0.0.1:8080"
PARAM_KEYS = (
    "temperature",
    "top_p",
    "top_k",
    "min_p",
    "presence_penalty",
    "frequency_penalty",
    "repeat_penalty",
)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
def _open(url: str, payload: dict | None = None, timeout: float = 900):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}
    )
    return urllib.request.urlopen(req, timeout=timeout)


def get_json(url: str, timeout: float = 30) -> dict:
    with _open(url, None, timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def wait_health(base: str, timeout: float = 900) -> float:
    """Espera a que /health devuelva ok y retorna los segundos de espera."""
    t0 = time.perf_counter()
    last = ""
    while time.perf_counter() - t0 < timeout:
        try:
            with _open(base + "/health", None, 5) as r:
                body = r.read().decode("utf-8", "replace")
                if r.status == 200 and '"ok"' in body:
                    return time.perf_counter() - t0
                last = body[:120]
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
        except Exception as e:  # conexion rechazada mientras carga
            last = type(e).__name__
        time.sleep(1.5)
    raise TimeoutError("llama-server no respondio en %ss (%s)" % (timeout, last))


# ---------------------------------------------------------------------------
# Hardware
# ---------------------------------------------------------------------------
class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def sys_ram():
    """Devuelve (usada_gb, total_gb) o (None, None)."""
    try:
        st = _MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
        total = st.ullTotalPhys / 1024**3
        used = (st.ullTotalPhys - st.ullAvailPhys) / 1024**3
        return round(used, 1), round(total, 1)
    except Exception:
        return None, None


def gpu_mem():
    """Devuelve (usada_mb, total_mb) o (None, None)."""
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=15,
        )
        first = out.strip().splitlines()[0]
        used, total = [int(x.strip()) for x in first.split(",")[:2]]
        return used, total
    except Exception:
        return None, None


def gpu_meta():
    """Nombre, VRAM total/usada y driver de la GPU, o {} si nvidia-smi falla."""
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,driver_version",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=15,
        )
        parts = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        return {
            "name": parts[0],
            "total_mb": int(parts[1]),
            "used_mb": int(parts[2]),
            "driver": parts[3] if len(parts) > 3 else None,
        }
    except Exception:
        return {}


def gpu_processes():
    """Procesos que usan la GPU segun nvidia-smi: [{pid, name, used_mb}]."""
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-compute-apps=pid,process_name,used_memory",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=15,
        )
    except Exception:
        return []
    rows = []
    for line in out.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 3:
            continue
        try:
            rows.append({
                "pid": int(parts[0]),
                "name": parts[1],
                "used_mb": int(parts[2]),
            })
        except ValueError:
            continue
    return rows


def llama_vram_mb(procs=None):
    """VRAM del proceso llama-server, o None si no aparece."""
    for item in (procs if procs is not None else gpu_processes()):
        if "llama-server" in item["name"].lower():
            return item["used_mb"]
    return None


# ---------------------------------------------------------------------------
# Casos
# ---------------------------------------------------------------------------
def _filler():
    return (
        "En el expediente consta que la revision periodica se realizo sin "
        "incidencias y que los registros fueron archivados por el equipo de "
        "operaciones conforme al procedimiento interno vigente. "
    )


def expand_case(case: dict, needle_tokens: int = 0) -> dict:
    """Genera el documento largo de los casos tipo 'needle'."""
    if case.get("type") != "needle":
        return case
    if needle_tokens:
        # ~4.95 caracteres por token medidos con este tokenizer
        target = int(needle_tokens * 4.95)
    else:
        target = int(case.get("target_chars", 30000))
    marker = case.get("needle", "DATO CLAVE: TORNADO-47-XY.")
    filler = _filler()
    half = target // 2
    parts: list[str] = []
    size = 0
    n = 1
    while size < half:
        line = "%04d. %s" % (n, filler)
        parts.append(line)
        size += len(line)
        n += 1
    doc = "\n".join(parts) + "\n" + marker + "\n"
    size = 0
    while size < target - half:
        line = "%04d. %s" % (n, filler)
        doc += line + "\n"
        size += len(line)
        n += 1
    question = case.get("question", "Que dato clave aparece marcado?")
    return {
        "id": case["id"],
        "description": case.get("description", "needle"),
        "reasoning": case.get("reasoning", "off"),
        "max_tokens": case.get("max_tokens", 120),
        "params": case.get("params", {}),
        "checks": case.get("checks", {}),
        "chars": len(doc),
        "messages": [
            {"role": "user", "content": doc + "\n\nPregunta: " + question}
        ],
    }


def load_cases(path: Path, needle_tokens: int = 0) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    defaults = data.get("defaults", {})
    cases = []
    for raw in data.get("cases", []):
        case = dict(raw)
        case["params"] = {**defaults, **case.get("params", {})}
        cases.append(expand_case(case, needle_tokens))
    return cases


# ---------------------------------------------------------------------------
# Llamadas al modelo
# ---------------------------------------------------------------------------
def build_payload(case: dict, model: str, max_tokens: int) -> dict:
    payload = {
        "model": model,
        "messages": case["messages"],
        "max_tokens": max_tokens,
        "stream": False,
        "cache_prompt": False,
    }
    for key in PARAM_KEYS:
        if key in case["params"]:
            payload[key] = case["params"][key]
    effort = case.get("reasoning", "off")
    payload["reasoning_effort"] = effort
    payload["chat_template_kwargs"] = {
        "reasoning_effort": effort,
        "preserve_thinking": False,
        "enable_thinking": effort != "off",
    }
    return payload


def chat_once(base: str, payload: dict, timeout: float = 900):
    t0 = time.perf_counter()
    with _open(base + "/v1/chat/completions", payload, timeout) as r:
        body = json.loads(r.read().decode("utf-8"))
    return body, time.perf_counter() - t0


def chat_stream(base: str, payload: dict, timeout: float = 900):
    """Devuelve (ttft, total_s, texto, usage). TTFT = primer token real."""
    payload = dict(payload, stream=True)
    t0 = time.perf_counter()
    ttft = None
    parts: list[str] = []
    usage = None
    with _open(base + "/v1/chat/completions", payload, timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            if chunk.get("usage"):
                usage = chunk["usage"]
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            piece = delta.get("content") or delta.get("reasoning_content") or ""
            if piece:
                if ttft is None:
                    ttft = time.perf_counter() - t0
                parts.append(piece)
    return ttft, time.perf_counter() - t0, "".join(parts), usage


def extract_metrics(body: dict, wall: float, ttft: float | None) -> dict:
    timings = body.get("timings") or {}
    usage = body.get("usage") or {}
    out_tok = int(timings.get("predicted_n") or usage.get("completion_tokens") or 0)
    in_tok = int(timings.get("prompt_n") or usage.get("prompt_tokens") or 0)
    decode = timings.get("predicted_per_second")
    prefill = timings.get("prompt_per_second")
    if decode is None and out_tok and wall > 0:
        decode = out_tok / max(wall - (ttft or 0.0), 1e-6)
    if prefill is None and in_tok and ttft:
        prefill = in_tok / ttft
    return {
        "wall_s": round(wall, 3),
        "ttft_s": round(ttft, 3) if ttft else None,
        "prompt_tokens": in_tok,
        "completion_tokens": out_tok,
        "prefill_tps": round(float(prefill), 2) if prefill else None,
        "decode_tps": round(float(decode), 2) if decode else None,
    }


def text_of(body: dict) -> str:
    try:
        return body["choices"][0]["message"].get("content") or ""
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
def run(base, model, cases, runs, max_tokens_override, do_ttft, timeout):
    results = {}
    for case in cases:
        cid = case["id"]
        max_tokens = max_tokens_override or int(case.get("max_tokens", 256))
        payload = build_payload(case, model, max_tokens)
        print("\n=== %-14s %s" % (cid, case.get("description", "")))

        ttft = None
        sample = ""
        if do_ttft:
            stream_payload = dict(payload, max_tokens=min(48, max_tokens))
            ttft, total, sample, _ = chat_stream(base, stream_payload, timeout)
            print("  TTFT: %s s" % (("%.3f" % ttft) if ttft else "n/a"))

        records = []
        for i in range(1, runs + 1):
            vram0, vram_total = gpu_mem()
            ram0, ram_total = sys_ram()
            body, wall = chat_once(base, payload, timeout)
            vram1, _ = gpu_mem()
            ram1, _ = sys_ram()
            m = extract_metrics(body, wall, ttft)
            m.update(
                {
                    "run": i,
                    "vram_used_mb": vram1 or vram0,
                    "vram_total_mb": vram_total,
                    "ram_used_gb": ram1,
                    "ram_total_gb": ram_total,
                    "answer_chars": len(text_of(body)),
                    "answer": text_of(body)[:400],
                }
            )
            records.append(m)
            print(
                "  run %d: decode %6s t/s | prefill %6s t/s | %d tok | %5s s | VRAM %s MB"
                % (
                    i,
                    "%.1f" % m["decode_tps"] if m["decode_tps"] else "n/a",
                    "%.1f" % m["prefill_tps"] if m["prefill_tps"] else "n/a",
                    m["completion_tokens"],
                    "%.2f" % m["wall_s"],
                    m["vram_used_mb"] or "?",
                )
            )

        def med(key):
            vals = [r[key] for r in records if r.get(key)]
            return round(statistics.median(vals), 2) if vals else None

        summary = {
            "runs": runs,
            "ttft_s": round(ttft, 3) if ttft else None,
            "decode_tps_median": med("decode_tps"),
            "prefill_tps_median": med("prefill_tps"),
            "prompt_tokens": records[-1]["prompt_tokens"] if records else 0,
            "completion_tokens": records[-1]["completion_tokens"] if records else 0,
            "vram_used_mb": max(
                [r["vram_used_mb"] for r in records if r["vram_used_mb"]] or [0]
            ),
            "answer_sample": sample[:300] if sample else records[-1]["answer"],
        }
        results[cid] = {"summary": summary, "records": records}
    return results


def print_table(results):
    print("\n%-14s %8s %10s %10s %8s %10s" % (
        "caso", "TTFT s", "prefill t/s", "decode t/s", "out tok", "VRAM MB"))
    print("-" * 66)
    for cid, data in results.items():
        s = data["summary"]
        print(
            "%-14s %8s %10s %10s %8s %10s"
            % (
                cid,
                "%.2f" % s["ttft_s"] if s["ttft_s"] else "-",
                "%.1f" % s["prefill_tps_median"] if s["prefill_tps_median"] else "-",
                "%.1f" % s["decode_tps_median"] if s["decode_tps_median"] else "-",
                s["completion_tokens"] or "-",
                s["vram_used_mb"] or "-",
            )
        )


def save(results, base, model, out_dir: Path, server=None, arguments=None):
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": base,
        "model": model,
        "server": server or {},
        "arguments": arguments or {},
        "results": results,
    }
    json_path = out_dir / ("bench-%s.json" % stamp)
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    csv_path = out_dir / "bench-runs.csv"
    new_file = not csv_path.exists()
    fields = [
        "timestamp_utc", "case", "run", "ttft_s", "prefill_tps", "decode_tps",
        "prompt_tokens", "completion_tokens", "wall_s", "vram_used_mb", "ram_used_gb",
    ]
    with csv_path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        if new_file:
            writer.writeheader()
        for cid, data in results.items():
            for rec in data["records"]:
                writer.writerow(
                    {
                        "timestamp_utc": payload["timestamp_utc"],
                        "case": cid,
                        "run": rec["run"],
                        "ttft_s": rec["ttft_s"],
                        "prefill_tps": rec["prefill_tps"],
                        "decode_tps": rec["decode_tps"],
                        "prompt_tokens": rec["prompt_tokens"],
                        "completion_tokens": rec["completion_tokens"],
                        "wall_s": rec["wall_s"],
                        "vram_used_mb": rec["vram_used_mb"],
                        "ram_used_gb": rec["ram_used_gb"],
                    }
                )
    return json_path, csv_path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Benchmark de Qwen4 en llama-server")
    ap.add_argument("--base-url", default=DEFAULT_BASE)
    ap.add_argument("--model", default="qwen4")
    ap.add_argument("--profile", default="",
                    help="etiqueta del perfil del servidor (work, fast, long, manual)")
    ap.add_argument("--prompts", default=str(HERE / "prompts.json"))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--cases", default="", help="lista separada por comas; vacio = todos")
    ap.add_argument("--max-tokens", type=int, default=0, help="0 = usar el de cada caso")
    ap.add_argument("--needle-tokens", type=int, default=0,
                    help="tamano del documento del caso needle, en tokens (0 = el del JSON)")
    ap.add_argument("--out-dir", default=str(HERE / "results"))
    ap.add_argument("--timeout", type=float, default=900)
    ap.add_argument("--skip-ttft", action="store_true")
    ap.add_argument("--warmup", action=argparse.BooleanOptionalAction, default=True,
                    help="calienta antes de medir (por defecto si; --no-warmup para desactivar)")
    args = ap.parse_args(argv)

    base = args.base_url.rstrip("/")
    print("Esperando a llama-server en %s ..." % base)
    waited = wait_health(base, timeout=args.timeout)
    print("Servidor listo tras %.1f s" % waited)

    props = {}
    try:
        props = get_json(base + "/props", 20)
        print("Modelo: %s" % props.get("model_path", "?"))
        print("n_ctx : %s" % props.get("default_generation_settings", {}).get("n_ctx", "?"))
    except Exception:
        pass
    if args.profile:
        print("Perfil: %s" % args.profile)

    props_summary = {
        key: props.get(key)
        for key in (
            "model_path", "build_info", "modalities", "mmproj_path",
            "total_slots", "default_generation_settings",
        )
        if key in props
    }
    procs_start = gpu_processes()
    server_meta = {
        "profile": args.profile,
        "health_wait_s": round(waited, 2),
        "props": props_summary,
        "gpu_at_start": gpu_meta(),
        "gpu_processes_at_start": procs_start,
        "llama_vram_mb_at_start": llama_vram_mb(procs_start),
    }

    cases = load_cases(Path(args.prompts), args.needle_tokens)
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",") if c.strip()}
        cases = [c for c in cases if c["id"] in wanted]
        if not cases:
            raise SystemExit("Ningun caso coincide con --cases")

    if args.warmup:
        print("Calentando (se descarta)...")
        warm = {
            "id": "warmup",
            "messages": [{"role": "user", "content": "Responde solo: OK"}],
            "params": cases[0]["params"],
            "reasoning": "off",
        }
        try:
            chat_once(base, build_payload(warm, args.model, 16), 300)
        except Exception as exc:
            print("  aviso: warmup fallo: %s" % exc)

    results = run(
        base, args.model, cases, max(1, args.runs), args.max_tokens,
        not args.skip_ttft, args.timeout,
    )
    print_table(results)
    procs_end = gpu_processes()
    server_meta["gpu_at_end"] = gpu_meta()
    server_meta["gpu_processes_at_end"] = procs_end
    server_meta["llama_vram_mb_at_end"] = llama_vram_mb(procs_end)
    json_path, csv_path = save(
        results, base, args.model, Path(args.out_dir),
        server=server_meta, arguments=vars(args),
    )
    print("\nGuardado:\n  %s\n  %s" % (json_path, csv_path))


if __name__ == "__main__":
    main()
