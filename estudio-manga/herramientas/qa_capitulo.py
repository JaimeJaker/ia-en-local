# -*- coding: utf-8 -*-
"""Puerta de revisión humana del borrador y aprobación para el render final."""
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from comun import cargar_json, cargar_proyecto, guardar_json, slug
from contratos import validar_manifiesto
from verificar_aceptacion import verificar_aceptacion


def _sha256(ruta):
    digest = hashlib.sha256()
    with open(ruta, "rb") as archivo:
        for bloque in iter(lambda: archivo.read(1024 * 1024), b""):
            digest.update(bloque)
    return digest.hexdigest()


def _firma_entradas(raiz):
    digest = hashlib.sha256()
    archivos = (
        "proyecto.json",
        "guion.json",
        "paneles.json",
        "build/timeline.json",
        "build/paneles_meta.json",
        "build/voice/narracion.wav",
    )
    carpetas = ("cortes", "build/bg", "build/fg", "build/overlays")
    for relativo in archivos:
        ruta = Path(raiz) / relativo
        if ruta.is_file():
            stat = ruta.stat()
            registro = (relativo, stat.st_size, stat.st_mtime_ns)
        else:
            registro = (relativo, None, None)
        digest.update(json.dumps(registro, ensure_ascii=False).encode("utf-8"))
    for relativo in carpetas:
        carpeta = Path(raiz) / relativo
        if not carpeta.is_dir():
            digest.update(json.dumps((relativo, None)).encode("utf-8"))
            continue
        for ruta in sorted(item for item in carpeta.rglob("*") if item.is_file()):
            stat = ruta.stat()
            registro = (
                str(ruta.relative_to(raiz)),
                stat.st_size,
                stat.st_mtime_ns,
            )
            digest.update(json.dumps(registro, ensure_ascii=False).encode("utf-8"))
    return digest.hexdigest()


def _ruta_real(ruta):
    ruta = os.path.abspath(os.path.expanduser(str(ruta)))
    return os.path.normcase(os.path.realpath(ruta))


def _cargar_manifiesto(raiz, cfg, crear=False):
    ruta = os.path.join(raiz, "manifiesto.json")
    if os.path.isfile(ruta):
        manifiesto = cargar_json(ruta)
        errores = validar_manifiesto(manifiesto)
        if errores:
            raise SystemExit("manifiesto.json inválido:\n  - " + "\n  - ".join(errores))
        if (manifiesto.get("serie") != str(cfg.get("serie") or "")
                or manifiesto.get("capitulo") != int(cfg.get("capitulo") or 1)):
            raise SystemExit(
                "manifiesto.json no corresponde a la serie y capítulo de proyecto.json."
            )
        return manifiesto, ruta
    if not crear:
        return None, ruta
    return {
        "schema": "manga-manifiesto/v1",
        "serie": str(cfg.get("serie") or ""),
        "capitulo": int(cfg.get("capitulo") or 1),
        "etapas": {},
    }, ruta


def _evidencias_borrador(raiz, cfg, video=None):
    carpeta = Path(raiz) / "build" / "borrador"
    ruta_video = (
        Path(video).expanduser().resolve()
        if video
        else (carpeta / (slug(cfg) + "_borrador.mp4")).resolve()
    )
    if ruta_video.parent != carpeta.resolve():
        raise SystemExit("El borrador debe estar dentro de build/borrador/.")
    if not ruta_video.is_file():
        raise SystemExit(f"No existe el borrador para revisar: {ruta_video}")

    base = ruta_video.stem.removesuffix("_subtitled")
    ruta_render = ruta_video.parent / f"{base}_render_report.json"
    ruta_visual = ruta_video.parent / f"{base}_revision_visual.json"
    for ruta, tipo in ((ruta_render, "informe QA"), (ruta_visual, "informe visual")):
        if not ruta.is_file():
            raise SystemExit(f"Falta {tipo} del borrador: {ruta}")

    informe = cargar_json(str(ruta_render))
    visual = cargar_json(str(ruta_visual))
    huella = _sha256(ruta_video)
    if informe.get("stage") != "borrador" or informe.get("status") != "approved":
        raise SystemExit("El QA profundo del borrador no está aprobado.")
    if informe.get("deep") is not True:
        raise SystemExit("El informe del borrador no demuestra que se ejecutó QA profundo.")
    if _ruta_real(informe.get("video", "")) != _ruta_real(ruta_video):
        raise SystemExit("El informe QA pertenece a otro vídeo.")
    if informe.get("video_sha256") != huella:
        raise SystemExit("El vídeo cambió después del QA técnico; vuelve a renderizar el borrador.")
    if visual.get("schema") != "revision-visual/v1":
        raise SystemExit("El informe de revisión visual no tiene un esquema reconocido.")
    if _ruta_real(visual.get("video", "")) != _ruta_real(ruta_video):
        raise SystemExit("El informe visual pertenece a otro vídeo.")
    if visual.get("video_sha256") != huella:
        raise SystemExit("El vídeo cambió después de la revisión visual; vuelve a revisarlo.")
    if visual.get("estado") not in {"revisado", "sin_intervalos_sospechosos"}:
        raise SystemExit("La revisión visual automática no terminó correctamente.")
    return {
        "video": str(ruta_video),
        "video_sha256": huella,
        "entradas_sha256": _firma_entradas(raiz),
        "informe_qa": str(ruta_render),
        "informe_qa_sha256": _sha256(ruta_render),
        "informe_visual": str(ruta_visual),
        "informe_visual_sha256": _sha256(ruta_visual),
        "informe_visual_estado": visual["estado"],
        "tramos_sospechosos": len(visual.get("tramos") or []),
    }


def aprobar_borrador(proyecto, confirmar_visual=False, video=None):
    """Registra aprobación humana después de comprobar QA y revisión visual."""
    raiz = os.path.abspath(proyecto)
    cfg = cargar_proyecto(raiz)
    if confirmar_visual is not True:
        raise SystemExit(
            "La aprobación requiere --confirmar-visual después de ver el borrador "
            "y revisar los informes/fotogramas."
        )
    evidencias = _evidencias_borrador(raiz, cfg, video=video)
    revision = verificar_aceptacion(raiz)
    if not revision["ok"]:
        raise SystemExit(
            "La puerta de aceptación no está aprobada:\n  - "
            + "\n  - ".join(revision["errores"])
        )

    manifiesto, ruta_manifiesto = _cargar_manifiesto(raiz, cfg, crear=True)
    etapas = manifiesto.setdefault("etapas", {})
    anterior = etapas.get("borrador") or {}
    etapa = {
        "estado": "aprobado",
        "aprobado_en": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "confirmacion_visual": True,
        **evidencias,
    }
    etapas["borrador"] = etapa
    etapas["qa"] = {
        "estado": "aprobado",
        "informe": evidencias["informe_qa"],
        "informe_visual": evidencias["informe_visual"],
    }
    if anterior.get("video_sha256") != evidencias["video_sha256"]:
        etapas["final"] = {
            "estado": "stale",
            "motivo": "El borrador aprobado cambió; el final anterior ya no es vigente.",
        }
    guardar_json(ruta_manifiesto, manifiesto)
    return evidencias


def verificar_borrador_aprobado(proyecto):
    """Bloquea el final si el borrador o sus evidencias cambiaron tras aprobarse."""
    raiz = os.path.abspath(proyecto)
    cfg = cargar_proyecto(raiz)
    manifiesto, _ = _cargar_manifiesto(raiz, cfg)
    if manifiesto is None:
        return True, "proyecto antiguo sin manifiesto"
    etapa = manifiesto.get("etapas", {}).get("borrador")
    if not isinstance(etapa, dict) or etapa.get("estado") != "aprobado":
        return False, "borrador no aprobado; revisa el vídeo y ejecuta qa_capitulo.py aprobar-borrador"
    if etapa.get("confirmacion_visual") is not True:
        return False, "falta la confirmación humana de revisión visual"
    if etapa.get("entradas_sha256") != _firma_entradas(raiz):
        return False, "cambiaron los archivos fuente desde la aprobación; genera y revisa un nuevo borrador"
    for campo, hash_campo in (
        ("video", "video_sha256"),
        ("informe_qa", "informe_qa_sha256"),
        ("informe_visual", "informe_visual_sha256"),
    ):
        ruta = etapa.get(campo)
        if not isinstance(ruta, str) or not os.path.isfile(ruta):
            return False, f"falta evidencia aprobada del borrador: {ruta or campo}"
        if _sha256(ruta) != etapa.get(hash_campo):
            return False, f"la evidencia {campo} cambió después de la aprobación"
    return True, "borrador y revisión visual aprobados"


def registrar_estado_render(
    proyecto, etapa, informe_qa, ruta_informe, ruta_visual=None, ruta_resumen=None
):
    """Persiste el resultado de QA en manifiesto.json cuando existe."""
    raiz = os.path.abspath(proyecto)
    cfg = cargar_proyecto(raiz)
    manifiesto, ruta_manifiesto = _cargar_manifiesto(raiz, cfg)
    if manifiesto is None or etapa not in {"borrador", "final"}:
        return
    aprobado = informe_qa.get("status") == "approved"
    estado = "ok" if aprobado else "error"
    estado_qa = (
        "ok" if aprobado and ruta_visual
        else "pendiente" if aprobado
        else "error"
    )
    datos = {
        "estado": estado,
        "video": informe_qa.get("video"),
        "video_sha256": informe_qa.get("video_sha256"),
        "informe_qa": ruta_informe,
        "informe_visual": ruta_visual,
    }
    if ruta_resumen:
        datos["resumen"] = ruta_resumen
    etapas = manifiesto.setdefault("etapas", {})
    etapas[etapa] = datos
    etapas["qa"] = {
        "estado": estado_qa,
        "informe": ruta_informe,
        "informe_visual": ruta_visual,
        "resumen": ruta_resumen,
    }
    guardar_json(ruta_manifiesto, manifiesto)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)
    aprobar = comandos.add_parser(
        "aprobar-borrador",
        help="Registra la revisión humana y habilita el render final.",
    )
    aprobar.add_argument("--proyecto", required=True)
    aprobar.add_argument("--video", default=None,
                         help="Borrador alternativo dentro de build/borrador.")
    aprobar.add_argument("--confirmar-visual", action="store_true",
                         help="Confirma que revisaste el vídeo y sus evidencias visuales.")
    args = parser.parse_args()

    evidencias = aprobar_borrador(
        args.proyecto,
        confirmar_visual=args.confirmar_visual,
        video=args.video,
    )
    print("Borrador aprobado para final.")
    print("Vídeo:", evidencias["video"])
    print("QA:", evidencias["informe_qa"])
    print(
        "Revisión visual:",
        evidencias["informe_visual"],
        f"({evidencias['tramos_sospechosos']} tramos sospechosos)",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
