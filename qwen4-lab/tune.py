#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Barrido automatico de configuraciones de llama-server para Qwen4-35B-A3B.

Cada configuracion se lanza a traves de run_server.ps1 (el mismo lanzador que
se usa en produccion), se calienta, se mide y se para. Asi el tuning no puede
divergir de los flags reales del servidor.

Ejemplos:
    python tune.py --suite cache
    python tune.py --suite cache,share,mtp --runs 3
    python tune.py --suite all --best-cache 2048
    python tune.py --dry-run
"""
from __future__ import annotations

import argparse
import csv
import json
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import bench

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PORT = 8090
BASE = "http://127.0.0.1:%d" % PORT

PROMPT = (
    "Escribe una funcion Python que reciba una lista de enteros y devuelva la "
    "suma de los cuadrados de los numeros pares. Incluye dos tests con assert."
)


def machine_paths() -> dict:
    """Lee paths.local.json (o el ejemplo) de la raiz del proyecto."""
    data = {}
    for name in ("paths.example.json", "paths.local.json"):
        path = ROOT / name
        if not path.exists():
            continue
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit("No se pudo leer %s: %s" % (path, exc)) from exc
        if not isinstance(loaded, dict):
            raise SystemExit("La configuración debe ser un objeto JSON: %s" % path)
        data.update(loaded)
    return data


def default_server() -> str:
    return str(machine_paths().get("llama_server_exe") or "")


def default_model() -> str:
    model_dir = machine_paths().get("qwen_model_dir")
    if model_dir:
        folder = Path(model_dir)
        for pattern in ("*-00001-of-00002.gguf", "*.gguf"):
            candidates = sorted(folder.glob(pattern))
            if candidates:
                return str(candidates[0])
    return ""


def base_cfg(**over) -> dict:
    cfg = dict(
        name="base",
        cache=1536,
        share=0.99,
        ncmoe=0,
        batch=1024,
        ubatch=512,
        threads=6,
        mtp=2,
        ctx=32768,
        ctk="q8_0",
        ctv="q8_0",
        cache_reuse=256,
        vision=False,
    )
    cfg.update(over)
    return cfg


def build_command(server: str, model: str, cfg: dict) -> list[str]:
    """Comando PowerShell que lanza run_server.ps1 con los overrides del barrido."""
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy", "Bypass",
        "-File", str(HERE / "run_server.ps1"),
        "-Server", server,
        "-Model", model,
        "-Port", str(PORT),
        "-Ctx", str(cfg["ctx"]),
        "-Ctk", str(cfg.get("ctk", "q8_0")),
        "-Ctv", str(cfg.get("ctv", "q8_0")),
        "-Batch", str(cfg["batch"]),
        "-Ubatch", str(cfg["ubatch"]),
        "-Threads", str(cfg["threads"]),
        "-MoeCache", str(cfg.get("cache", 0)),
        "-MoeShare", str(cfg.get("share", 0.99)),
        "-Ncmoe", str(cfg.get("ncmoe", 0)),
        "-Mtp", str(cfg.get("mtp", 0)),
        "-CacheReuse", str(cfg.get("cache_reuse", 256)),
    ]
    if not cfg.get("vision", False):
        cmd.append("-NoVision")
    return cmd


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def free_port(port: int) -> None:
    if not port_open(port):
        return
    try:
        out = subprocess.check_output(["netstat", "-ano"], text=True, timeout=10)
    except Exception:
        return
    for line in out.splitlines():
        if (":%d " % port) in line and "LISTENING" in line.upper():
            pid = line.split()[-1]
            subprocess.run(
                ["taskkill", "/F", "/PID", pid], capture_output=True, text=True
            )
    time.sleep(2)


def payload(max_tokens: int) -> dict:
    return {
        "model": "qwen4",
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": max_tokens,
        "stream": False,
        "cache_prompt": False,
        "temperature": 1.0,
        "top_p": 0.95,
        "top_k": 20,
        "min_p": 0.0,
        "presence_penalty": 0.0,
        "repeat_penalty": 1.0,
        "reasoning_effort": "off",
        "chat_template_kwargs": {
            "reasoning_effort": "off",
            "enable_thinking": False,
        },
    }


def wait_ready(proc: subprocess.Popen, base: str, timeout: float = 900) -> float:
    """Espera a /health; aborta en cuanto el proceso muere (p.ej. OOM)."""
    t0 = time.perf_counter()
    last = ""
    while time.perf_counter() - t0 < timeout:
        if proc.poll() is not None:
            raise RuntimeError("run_server.ps1/llama-server termino con codigo %s" % proc.returncode)
        try:
            with bench._open(base + "/health", None, 5) as r:
                if r.status == 200 and '"ok"' in r.read().decode("utf-8", "replace"):
                    return time.perf_counter() - t0
        except Exception as exc:
            last = type(exc).__name__
        time.sleep(1.5)
    raise TimeoutError("sin /health en %ss (%s)" % (timeout, last))


def run_one(server: str, model: str, cfg: dict, runs: int, max_tokens: int) -> dict:
    name = cfg["name"]
    log_dir = HERE / "logs"
    log_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = log_dir / ("tune-%s-%s.log" % (stamp, name))

    free_port(PORT)
    print("\n--- %s" % name)
    print("    cache=%s share=%s ncmoe=%s b/ub=%s/%s t=%s mtp=%s ctx=%s kv=%s/%s cr=%s"
          % (cfg.get("cache"), cfg.get("share"), cfg.get("ncmoe"),
             cfg["batch"], cfg["ubatch"], cfg["threads"], cfg.get("mtp"), cfg["ctx"],
             cfg.get("ctk"), cfg.get("ctv"), cfg.get("cache_reuse")))
    cmd = build_command(server, model, cfg)
    print("    log: %s" % log_path.name)

    log_fh = open(log_path, "wb")
    log_fh.write(("comando: " + subprocess.list2cmdline(cmd) + "\n\n").encode("utf-8"))
    log_fh.flush()
    proc = None
    t0 = time.perf_counter()
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            cwd=str(HERE),
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        wait_ready(proc, BASE, timeout=900)
        load_s = time.perf_counter() - t0
        print("    cargado en %.1f s" % load_s)

        # Calentamiento real: dos pasadas (la primera llena la cache de expertos
        # y compila kernels; la segunda estabiliza). No se miden.
        bench.chat_once(BASE, payload(16), 600)
        bench.chat_once(BASE, payload(max_tokens), 900)
        time.sleep(2)
        recs = []
        for i in range(1, runs + 1):
            vram0, total = bench.gpu_mem()
            body, wall = bench.chat_once(BASE, payload(max_tokens), 900)
            vram1, _ = bench.gpu_mem()
            m = bench.extract_metrics(body, wall, None)
            m["run"] = i
            m["vram_used_mb"] = vram1 or vram0
            m["vram_total_mb"] = total
            recs.append(m)
            print("    run %d: decode %6s t/s | prefill %7s t/s | %d tok | VRAM %s MB"
                  % (i,
                     "%.1f" % m["decode_tps"] if m["decode_tps"] else "n/a",
                     "%.1f" % m["prefill_tps"] if m["prefill_tps"] else "n/a",
                     m["completion_tokens"],
                     m["vram_used_mb"] or "?"))
        dec = [r["decode_tps"] for r in recs if r["decode_tps"]]
        pre = [r["prefill_tps"] for r in recs if r["prefill_tps"]]
        return {
            "name": name,
            "config": cfg,
            "command": subprocess.list2cmdline(cmd),
            "load_s": round(load_s, 1),
            "decode_tps": round(sum(dec) / len(dec), 2) if dec else None,
            "prefill_tps": round(sum(pre) / len(pre), 2) if pre else None,
            "vram_used_mb": max([r["vram_used_mb"] for r in recs if r["vram_used_mb"]] or [0]),
            "records": recs,
            "error": None,
        }
    except Exception as exc:
        return {"name": name, "config": cfg, "error": "%s: %s" % (type(exc).__name__, exc)}
    finally:
        if proc is not None:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True, text=True,
                )
            except Exception:
                pass
            try:
                proc.wait(timeout=15)
            except Exception:
                pass
        log_fh.close()
        time.sleep(5)


def suites(which: str, best_cache: int, cache_values: list[int]) -> list[dict]:
    out = []
    if "cache" in which:
        out.append(base_cfg(name="baseline_ncmoe36", cache=0, ncmoe=36, mtp=2))
        for c in cache_values:
            out.append(base_cfg(name="cache_%d" % c, cache=c, mtp=2))
    if "share" in which:
        for s in (0.95, 0.99, 1.0):
            out.append(base_cfg(name="share_%s" % s, cache=best_cache, share=s, mtp=2))
    if "ub" in which:
        for b, ub in ((256, 256), (512, 512), (1024, 512), (1024, 1024)):
            out.append(base_cfg(name="ub_%d_%d" % (b, ub), batch=b, ubatch=ub, mtp=2))
    if "threads" in which:
        for t in (6, 8):
            out.append(base_cfg(name="threads_%d" % t, threads=t, mtp=2))
    if "mtp" in which:
        for n in (0, 1, 2):
            out.append(base_cfg(name="mtp_%d" % n, mtp=n))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Auto-tuning de llama-server para Qwen4")
    ap.add_argument("--server", default=None,
                    help="llama-server.exe (por defecto, paths.local.json)")
    ap.add_argument("--model", default=None,
                    help="GGUF exacto (por defecto, primer shard de qwen_model_dir)")
    ap.add_argument("--suite", default="cache",
                    help="cache, share, ub, threads, mtp, all (coma-separados)")
    ap.add_argument("--best-cache", type=int, default=2048,
                    help="cache usada en el suite 'share'")
    ap.add_argument("--cache-values", default="1024,1536,2048,2560",
                    help="valores de --moe-cache-mib para el suite 'cache'")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=192)
    ap.add_argument("--ctk", default="q8_0", help="tipo de KV cache K")
    ap.add_argument("--ctv", default="q8_0", help="tipo de KV cache V")
    ap.add_argument("--cache-reuse", type=int, default=256,
                    help="--cache-reuse de run_server.ps1 (0 lo desactiva)")
    ap.add_argument("--vision", action="store_true",
                    help="deja vision activa (por defecto se pasa -NoVision)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    args.server = args.server or default_server()
    args.model = args.model or default_model()
    if not args.server:
        raise SystemExit("Configura llama_server_exe en paths.local.json o usa --server.")
    if not args.model:
        raise SystemExit("Configura qwen_model_dir en paths.local.json o usa --model.")
    if not Path(args.server).exists():
        raise SystemExit("No existe llama-server: %s" % args.server)
    if not Path(args.model).exists():
        raise SystemExit("No existe el modelo: %s" % args.model)

    which = {s.strip() for s in args.suite.split(",") if s.strip()}
    if "all" in which:
        which = {"cache", "share", "ub", "threads", "mtp"}

    try:
        cache_vals = [int(v) for v in args.cache_values.split(",") if v.strip()]
    except ValueError:
        raise SystemExit("--cache-values debe ser una lista de enteros: 1024,1536,2048")
    if not cache_vals:
        raise SystemExit("--cache-values vacio")

    configs = suites(which, args.best_cache, cache_vals)
    for cfg in configs:
        cfg["ctk"] = args.ctk
        cfg["ctv"] = args.ctv
        cfg["cache_reuse"] = args.cache_reuse
        cfg["vision"] = args.vision
    print("Configuraciones a probar: %d (suite=%s)" % (len(configs), ",".join(sorted(which))))
    if args.dry_run:
        for cfg in configs:
            print("\n# %s" % cfg["name"])
            print(subprocess.list2cmdline(build_command(args.server, args.model, cfg)))
        return

    results = []
    for idx, cfg in enumerate(configs, 1):
        print("\n[%d/%d] %s" % (idx, len(configs), cfg["name"]))
        results.append(run_one(args.server, args.model, cfg, args.runs, args.max_tokens))

    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    json_path = out_dir / ("tune-%s.json" % stamp)
    json_path.write_text(
        json.dumps({"timestamp_utc": stamp, "results": results}, indent=2),
        encoding="utf-8",
    )
    csv_path = out_dir / ("tune-%s.csv" % stamp)
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["config", "cache", "share", "ncmoe", "batch", "ubatch",
                    "threads", "mtp", "ctx", "ctk", "ctv", "cache_reuse",
                    "load_s", "decode_tps", "prefill_tps", "vram_mb", "error"])
        for r in results:
            c = r["config"]
            w.writerow([r["name"], c.get("cache"), c.get("share"), c.get("ncmoe"),
                        c.get("batch"), c.get("ubatch"), c.get("threads"),
                        c.get("mtp"), c.get("ctx"), c.get("ctk"), c.get("ctv"),
                        c.get("cache_reuse"), r.get("load_s"),
                        r.get("decode_tps"), r.get("prefill_tps"),
                        r.get("vram_used_mb"), r.get("error")])

    print("\n=== Resumen (ordenado por decode t/s) ===")
    print("%-22s %8s %8s %8s %8s" % ("config", "load s", "decode", "prefill", "VRAM MB"))
    for r in sorted(results, key=lambda x: x.get("decode_tps") or -1, reverse=True):
        if r.get("error"):
            print("%-22s ERROR: %s" % (r["name"], r["error"]))
        else:
            print("%-22s %8s %8s %8s %8s" % (
                r["name"], r.get("load_s"), r.get("decode_tps"),
                r.get("prefill_tps"), r.get("vram_used_mb")))
    print("\nGuardado:\n  %s\n  %s" % (json_path, csv_path))


if __name__ == "__main__":
    main()
