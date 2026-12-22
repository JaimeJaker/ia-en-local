# -*- coding: utf-8 -*-
"""Resume métricas de los finales de varias series/capítulos."""
import argparse
import json
import math
import statistics
from pathlib import Path

from comun import guardar_json


def _numero(valor, etiqueta, minimo=0.0):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"{etiqueta} debe ser numérico.")
    numero = float(valor)
    if not math.isfinite(numero) or numero < minimo:
        raise ValueError(f"{etiqueta} debe ser finito y >= {minimo}.")
    return numero


def _entero_no_negativo(valor, etiqueta):
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise SystemExit(f"{etiqueta} debe ser un entero no negativo.")
    return valor


def _leer_resumen(ruta):
    try:
        resumen = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"No se pudo leer {ruta}: {exc}") from exc
    if not isinstance(resumen, dict) or resumen.get("schema") != "manga-final-summary/v1":
        raise SystemExit(f"Resumen incompatible: {ruta}")
    serie = resumen.get("serie")
    capitulo = resumen.get("capitulo")
    if not isinstance(serie, str) or not serie.strip():
        raise SystemExit(f"serie inválida en {ruta}")
    if isinstance(capitulo, bool) or not isinstance(capitulo, int) or capitulo < 1:
        raise SystemExit(f"capitulo inválido en {ruta}")
    audio = resumen.get("audio", {})
    visual = resumen.get("revision_visual", {})
    qa = resumen.get("qa_tecnico", {})
    if not all(isinstance(valor, dict) for valor in (audio, visual, qa)):
        raise SystemExit(f"Los bloques de QA/audio están mal formados en {ruta}.")
    hallazgos = qa.get("hallazgos") or []
    if not isinstance(hallazgos, list):
        raise SystemExit(f"qa_tecnico.hallazgos debe ser una lista en {ruta}.")
    estado = str(resumen.get("estado") or "desconocido")
    estado_qa = qa.get("estado")
    if estado_qa is None:
        estado_qa = (
            "approved" if estado in {
                "qa_tecnico_aprobado", "requiere_revision_visual"
            } else "failed" if estado == "rechazado" else "desconocido"
        )
    return {
        "serie": serie.strip(),
        "capitulo": capitulo,
        "video": str(resumen.get("video") or ""),
        "estado": estado,
        "estado_qa_tecnico": str(estado_qa),
        "duracion_s": _numero(resumen.get("duracion_s"), f"{ruta}: duracion_s"),
        "tiempo_render_s": _numero(
            resumen.get("tiempo_render_s"), f"{ruta}: tiempo_render_s"
        ) if resumen.get("tiempo_render_s") is not None else None,
        "lineas": _entero_no_negativo(
            resumen.get("lineas_narradas", 0), f"{ruta}: lineas_narradas"
        ),
        "segmentos_musica": _entero_no_negativo(
            audio.get("segmentos_musica", 0), f"{ruta}: segmentos_musica"
        ),
        "sfx": _entero_no_negativo(audio.get("sfx", 0), f"{ruta}: sfx"),
        "tramos_sospechosos": _entero_no_negativo(
            visual.get("tramos_sospechosos", 0), f"{ruta}: tramos_sospechosos"
        ),
        "hallazgos_qa": len(hallazgos),
        "factor_tiempo_real": (
            round(float(resumen["tiempo_render_s"]) / float(resumen["duracion_s"]), 4)
            if resumen.get("tiempo_render_s") is not None
            and float(resumen.get("duracion_s") or 0) > 0 else None
        ),
        "informe": str(ruta),
    }


def _metricas(filas):
    duraciones = [fila["duracion_s"] for fila in filas]
    tiempos = [
        fila["tiempo_render_s"] for fila in filas
        if fila["tiempo_render_s"] is not None and fila["tiempo_render_s"] > 0
    ]
    aprobados = sum(
        fila["estado_qa_tecnico"].casefold() in {"approved", "qa_tecnico_aprobado"}
        for fila in filas
    )
    factores_tiempo_real = [
        fila["factor_tiempo_real"] for fila in filas
        if fila["factor_tiempo_real"] is not None
    ]
    return {
        "capitulos": len(filas),
        "qa_tecnico_aprobado": aprobados,
        "qa_tecnico_aprobado_pct": round(
            aprobados * 100.0 / len(filas), 1
        ) if filas else 0.0,
        "requiere_revision_visual": sum(
            fila["estado"] == "requiere_revision_visual" for fila in filas
        ),
        "rechazados": sum(fila["estado"] == "rechazado" for fila in filas),
        "duracion_media_s": round(statistics.mean(duraciones), 3) if duraciones else 0,
        "tiempo_render_medio_s": round(statistics.mean(tiempos), 3) if tiempos else None,
        "factor_tiempo_real_medio": round(
            statistics.mean(factores_tiempo_real), 4
        ) if factores_tiempo_real else None,
        "lineas_media": round(statistics.mean([fila["lineas"] for fila in filas]), 2)
        if filas else 0,
        "segmentos_musica": sum(fila["segmentos_musica"] for fila in filas),
        "sfx": sum(fila["sfx"] for fila in filas),
        "tramos_sospechosos": sum(fila["tramos_sospechosos"] for fila in filas),
        "hallazgos_qa": sum(fila["hallazgos_qa"] for fila in filas),
        "hallazgos_qa_media_por_capitulo": round(
            statistics.mean([fila["hallazgos_qa"] for fila in filas]), 2
        ) if filas else 0,
    }


def crear_benchmark(raiz):
    carpeta = Path(raiz).expanduser().resolve()
    if not carpeta.is_dir():
        raise SystemExit(f"No existe la carpeta de proyectos: {carpeta}")
    rutas = sorted(carpeta.rglob("*_resumen_qa.json"))
    if not rutas:
        raise SystemExit(
            f"No se encontraron resúmenes *_resumen_qa.json en {carpeta}."
        )
    capitulos = [_leer_resumen(ruta) for ruta in rutas]
    capitulos.sort(key=lambda fila: (
        fila["serie"].casefold(), fila["capitulo"], fila["video"]
    ))
    por_serie = {}
    for fila in capitulos:
        por_serie.setdefault(fila["serie"], []).append(fila)
    return {
        "schema": "manga-benchmark/v1",
        "raiz": str(carpeta),
        "metricas": _metricas(capitulos),
        "series": {
            serie: _metricas(filas)
            for serie, filas in sorted(por_serie.items(),
                                       key=lambda item: item[0].casefold())
        },
        "capitulos": capitulos,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raiz", required=True,
                        help="Carpeta raíz que contiene las series/proyectos.")
    parser.add_argument("--salida", default=None,
                        help="Ruta opcional donde guardar el informe JSON.")
    parser.add_argument("--json", action="store_true",
                        help="Imprime el informe completo como JSON.")
    args = parser.parse_args()
    informe = crear_benchmark(args.raiz)
    if args.salida:
        guardar_json(args.salida, informe)
        print("Benchmark guardado:", args.salida)
    if args.json:
        print(json.dumps(informe, ensure_ascii=False, indent=2))
    else:
        print(
            f"Capítulos: {informe['metricas']['capitulos']} · "
            f"series: {len(informe['series'])} · "
            f"QA técnico OK: {informe['metricas']['qa_tecnico_aprobado']} "
            f"({informe['metricas']['qa_tecnico_aprobado_pct']}%) · "
            f"requieren revisión: {informe['metricas']['requiere_revision_visual']} · "
            f"rechazados: {informe['metricas']['rechazados']}"
        )
        for serie, metricas in informe["series"].items():
            print(
                f"  {serie}: {metricas['capitulos']} capítulos, "
                f"QA {metricas['qa_tecnico_aprobado_pct']}%, "
                f"duración media {metricas['duracion_media_s']:.1f}s, "
                f"render medio {metricas['tiempo_render_medio_s']}s, "
                f"factor tiempo real {metricas['factor_tiempo_real_medio']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
