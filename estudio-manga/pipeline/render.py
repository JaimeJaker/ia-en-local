# -*- coding: utf-8 -*-
"""Render final: Ken Burns sobre paneles, concat, mux y subtítulos.

Entrada : build/timeline.json, build/paneles_meta.json, build/bg, build/fg,
          build/voice/narracion.wav, guion.json
Salida  : build/shots/shot_XXX.mp4
          build/final/<slug>.mp4
          build/final/subs/<slug>.ass|.srt
          build/final/<slug>_subtitled.mp4   (con --burn)

Uso:
    python render.py --proyecto "D:\\videos\\Player 12" --escala 0.5   # borrador
    python render.py --proyecto "D:\\videos\\Player 12" --burn        # final
"""
import argparse
import hashlib
import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "herramientas"))

from comun import cargar_json, cargar_proyecto, correr_ffmpeg, dirs, ffmpeg, slug

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
from compartido.qa import check_video
from compartido.workflow import make_render_report, validate_timeline

PRESETS = [(100, 0), (-100, 0), (0, 80), (0, -80), (60, 45), (-60, -45)]
_FILE_FINGERPRINTS = {}


def _file_fingerprint(path):
    stat = os.stat(path)
    key = (os.path.abspath(path), stat.st_size, stat.st_mtime_ns)
    if key not in _FILE_FINGERPRINTS:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        _FILE_FINGERPRINTS[key] = digest.hexdigest()
    return {"path": key[0], "size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
            "sha256": _FILE_FINGERPRINTS[key]}


def _render_signature(shot, idx, src, fg_src, meta, W, H, fg_ancho, fps, cfg):
    sources = {"background": _file_fingerprint(src)}
    if os.path.abspath(fg_src) != os.path.abspath(src):
        sources["foreground"] = _file_fingerprint(fg_src)
    payload = {
        "shot": shot,
        "index": idx,
        "sources": sources,
        "panel_meta": meta.get(shot["panel"]),
        "dimensions": [W, H, fg_ancho],
        "fps": fps,
        "crf": cfg["crf"],
        "preset": cfg["preset"],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _write_cache_signature(path, signature):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump({"signature": signature}, handle)
    os.replace(temporary, path)


def kb_params(pid, idx, meta, H):
    if pid.startswith("_"):
        return 60, 40, 1.03
    h = int(hashlib.md5(pid.encode()).hexdigest(), 16)
    ax, ay = PRESETS[h % len(PRESETS)]
    zoom = (1.02, 1.05, 1.08)[h % 3]
    if meta[pid]["pan"] > 0:
        ax, ay = 0, min(ay or 80, max(20, meta[pid]["pan"] // 4))
    return ax, ay, zoom


def build_shots(timeline, meta):
    try:
        titulo = float(timeline["titulo"])
        cierre = float(timeline["cierre"])
        total = float(timeline["total"])
    except (KeyError, TypeError, ValueError):
        raise SystemExit("La timeline debe incluir titulo, cierre y total numéricos.")
    if (not all(map(math.isfinite, (titulo, cierre, total)))
            or titulo < 0 or cierre < 0 or total <= 0 or titulo + cierre > total):
        raise SystemExit("La timeline tiene duraciones de título/cierre inválidas.")
    lineas = timeline.get("lineas")
    if not isinstance(lineas, list) or not lineas:
        raise SystemExit("La timeline debe contener al menos una línea narrada.")

    shots = [{"panel": "_titulo", "start": 0.0, "end": titulo}] if titulo > 0 else []
    previous_end = titulo
    for i, ln in enumerate(lineas):
        if not isinstance(ln, dict):
            raise SystemExit(f"La línea {i + 1} de la timeline no es un objeto.")
        if not isinstance(ln.get("id"), str) or not ln["id"]:
            raise SystemExit(f"La línea {i + 1} no tiene un ID válido.")
        try:
            start = float(ln["inicio"])
            end = float(ln["fin"])
        except (KeyError, TypeError, ValueError):
            raise SystemExit(f"La línea {ln.get('id', i + 1)} no tiene tiempos válidos.")
        ids = ln.get("paneles")
        if (not math.isfinite(start) or not math.isfinite(end)
                or start < previous_end or end <= start or end > total - cierre):
            raise SystemExit(f"La línea {ln.get('id', i + 1)} tiene tiempos inválidos.")
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 2
                or any(not isinstance(pid, str) or not pid for pid in ids)):
            raise SystemExit(f"La línea {ln.get('id', i + 1)} debe referenciar 1 o 2 paneles.")
        n = len(ids)
        span = end - start
        for k, pid in enumerate(ids):
            if pid not in meta:
                raise SystemExit(f"Panel inexistente {pid} en {ln['id']}")
            s = start + k * span / n
            e = start + (k + 1) * span / n
            if k == n - 1:
                if i + 1 < len(lineas):
                    next_line = lineas[i + 1]
                    if not isinstance(next_line, dict):
                        raise SystemExit(f"La línea {i + 2} de la timeline no es un objeto.")
                    try:
                        e = float(next_line["inicio"])
                    except (KeyError, TypeError, ValueError):
                        raise SystemExit(
                            f"La línea {next_line.get('id', i + 2)} no tiene inicio válido."
                        )
                else:
                    e = total - cierre
            shots.append({"panel": pid, "start": round(s, 3), "end": round(e, 3)})
        previous_end = end
    if cierre > 0:
        shots.append({"panel": "_cierre", "start": total - cierre, "end": total})
    return shots


def render_shot(shot, idx, d, meta, W, H, fg_ancho, fps, cfg):
    pid = shot["panel"]
    dur = shot["end"] - shot["start"]
    ax, ay, zoom = kb_params(pid, idx, meta, H)
    src = os.path.join(d["bg"], pid + ".png")
    fg_src = src if pid.startswith("_") else os.path.join(d["fg"], pid + ".png")
    out = os.path.join(d["shots"], f"shot_{idx:03d}.mp4")
    signature = _render_signature(shot, idx, src, fg_src, meta, W, H, fg_ancho, fps, cfg)
    cache_file = out + ".cache.json"
    try:
        with open(cache_file, encoding="utf-8") as handle:
            cached = json.load(handle).get("signature")
    except (OSError, ValueError, AttributeError):
        cached = None
    if os.path.exists(out) and os.path.getsize(out) > 10000 and cached == signature:
        return out
    try:
        os.remove(cache_file)
    except FileNotFoundError:
        pass
    W2, H2 = 2 * W, 2 * H
    t = max(dur, 0.1)
    x0, y0 = (W2 - W) // 2, (H2 - H) // 2
    ex = f"{x0}+{ax}*(2*t/{t:.3f}-1)"
    ey = f"{y0}+{ay}*(2*t/{t:.3f}-1)"
    fg_w = int(round(2 * fg_ancho * zoom))
    graph = (
        f"[0:v]scale={W2}:{H2}[b];"
        f"[1:v]scale={fg_w}:-2[f];"
        f"[b][f]overlay=(W-w)/2:(H-h)/2:format=auto[c];"
        f"[c]crop={W}:{H}:x='{ex}':y='{ey}'[v]"
    )
    correr_ffmpeg(["-loop", "1", "-t", f"{t:.3f}", "-i", src,
                   "-loop", "1", "-t", f"{t:.3f}", "-i", fg_src,
                   "-filter_complex", graph, "-map", "[v]",
                   "-r", str(fps), "-c:v", "libx264", "-crf", str(cfg["crf"]),
                   "-preset", str(cfg["preset"]), "-pix_fmt", "yuv420p",
                   "-an", out], f"shot {idx}")
    _write_cache_signature(cache_file, signature)
    print(f"  shot {idx:03d}  {pid}  {dur:.2f}s")
    return out


def split_text(texto, max_chars=92):
    palabras, out, cur = texto.split(), [], ""
    for w in palabras:
        if len(cur) + len(w) + 1 > max_chars and cur:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out


def ts_ass(t):
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t - h * 3600 - m * 60
    return f"{h}:{m:02d}:{s:05.2f}"


def ts_srt(t):
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    if ms == 1000:
        s += 1
        ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def escribir_subs(timeline, d, nombre, escala):
    ass = os.path.join(d["subs"], nombre + ".ass")
    srt = os.path.join(d["subs"], nombre + ".srt")
    fs = max(16, round(46 * escala))
    mlr = max(30, round(80 * escala))
    mv = max(24, round(60 * escala))
    with open(ass, "w", encoding="utf-8") as a, open(srt, "w", encoding="utf-8") as s:
        a.write(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {round(1920 * escala)}
PlayResY: {round(1080 * escala)}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narr, Arial, {fs}, &H00FFFFFF, &H000000FF, &H00000000, &H80000000, 1, 0, 0, 0, 100, 100, 0, 0, 3, 2, 2, 2, {mlr}, {mlr}, {mv}, 1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""")
        for i, ln in enumerate(timeline["lineas"], 1):
            piezas = split_text(ln["texto"])
            total = sum(len(p) for p in piezas)
            cur = ln["inicio"]
            for p in piezas:
                dt = (ln["fin"] - ln["inicio"]) * len(p) / total
                nxt = cur + dt
                a.write(f"Dialogue: 0,{ts_ass(cur)},{ts_ass(nxt)},Narr,,0,0,0,,{p}\n")
                s.write(f"{i}\n{ts_srt(cur)} --> {ts_srt(nxt)}\n{p}\n\n")
                cur = nxt
    return ass, srt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--escala", type=float, default=1.0)
    ap.add_argument("--fps", type=int, default=0)
    ap.add_argument("--burn", action="store_true")
    ap.add_argument("--salida", default=None)
    args = ap.parse_args()

    cfg = cargar_proyecto(args.proyecto)
    d = dirs(cfg)
    esc = args.escala
    W, H = round(cfg["ancho"] * esc), round(cfg["alto"] * esc)
    fps = args.fps or int(cfg["fps"])

    timeline = cargar_json(os.path.join(d["build"], "timeline.json"))
    timeline_errors = validate_timeline(timeline)
    if timeline_errors:
        raise SystemExit("Timeline inválida:\n  - " + "\n  - ".join(timeline_errors))
    meta = cargar_json(os.path.join(d["build"], "paneles_meta.json"))
    nombre = args.salida or slug(cfg)

    shots = build_shots(timeline, meta)
    print(f"shots: {len(shots)}  {W}x{H}@{fps}  duración {timeline['total']:.1f}s")

    rutas = [render_shot(s, i, d, meta, W, H, cfg["fg_ancho"], fps, cfg)
             for i, s in enumerate(shots)]

    lista = os.path.join(d["shots"], "list.txt")
    with open(lista, "w", encoding="utf-8") as f:
        f.write("".join(f"file '{p}'\n" for p in rutas))
    mudo = os.path.join(d["build"], "mudo.mp4")
    correr_ffmpeg(["-f", "concat", "-safe", "0", "-i", lista,
                   "-c", "copy", mudo], "concat")

    wav = os.path.join(d["voice"], "narracion.wav")
    if not os.path.exists(wav):
        raise SystemExit(f"Falta {wav}. Ejecuta audio.py primero.")
    final = os.path.join(d["final"], nombre + ".mp4")
    musica = str(cfg.get("musica") or "").strip()
    if musica:
        ruta_musica = musica
        if not os.path.isabs(ruta_musica):
            ruta_musica = os.path.join(cfg["_raiz"], ruta_musica)
        if os.path.isfile(ruta_musica):
            try:
                musica_db = float(cfg.get("musica_db", -22))
            except (TypeError, ValueError):
                musica_db = -22
            musica_db = max(-60.0, min(0.0, musica_db))
            filter_complex = (
                f"[2:a]volume={musica_db:.1f}dB[bg];"
                "[bg][1:a]sidechaincompress="
                "threshold=0.03:ratio=8:attack=30:release=500[music_duck];"
                "[1:a][music_duck]amix=inputs=2:duration=shortest:"
                "dropout_transition=2:normalize=0[a]"
            )
            correr_ffmpeg([
                "-i", mudo, "-i", wav, "-stream_loop", "-1", "-i", ruta_musica,
                "-filter_complex", filter_complex, "-map", "0:v:0", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart", final,
            ], "mux con música y ducking")
        else:
            print(f"AVISO: no existe la música configurada: {ruta_musica}")
            correr_ffmpeg(["-i", mudo, "-i", wav, "-c:v", "copy", "-c:a", "aac",
                           "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                           final], "mux")
    else:
        correr_ffmpeg(["-i", mudo, "-i", wav, "-c:v", "copy", "-c:a", "aac",
                       "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                       final], "mux")
    print("Vídeo:", final)
    ass, srt = escribir_subs(timeline, d, nombre, esc)
    delivery = final
    if args.burn:
        probe = subprocess.run([ffmpeg(), "-hide_banner", "-filters"],
                               capture_output=True, text=True, timeout=15, check=False, shell=False)
        if probe.returncode == 0 and "subtitles" in (probe.stdout + probe.stderr):
            quemado = os.path.join(d["final"], nombre + "_subtitled.mp4")
            vf = srt.replace("\\", "/").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,")
            correr_ffmpeg(["-i", final, "-vf", f"subtitles=filename='{vf}'",
                           "-c:v", "libx264", "-crf", str(cfg["crf"]),
                           "-preset", str(cfg["preset"]), "-c:a", "copy",
                           quemado], "burn")
            delivery = quemado
            print("Quemado:", quemado)
        else:
            print("AVISO: este ffmpeg no trae libass; subtítulos solo como archivo.")
    metadata, findings = check_video(
        delivery,
        width=int(W),
        height=int(H),
        fps=fps,
        require_audio=True,
        expected_duration=float(timeline["total"]),
        duration_tolerance=1 / max(1, fps),
    )
    report = make_render_report(
        delivery,
        duration=metadata["duration"],
        width=metadata["width"],
        height=metadata["height"],
        fps=metadata["fps"],
        has_audio=metadata["has_audio"],
        findings=findings,
    )
    report_path = os.path.join(d["final"], nombre + "_render_report.json")
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print("Informe:", report_path)
    if findings:
        print("HALLAZGOS DE QA:")
        for finding in findings:
            print("  - " + finding)
    else:
        print("QA: aprobado")
    print("Subtítulos:", ass)
    if findings:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
