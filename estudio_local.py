# -*- coding: utf-8 -*-
"""Orquestador CLI mínimo para los cuatro flujos locales."""
from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compartido.coordinator import diagnose, model_switch_check, runtime_status
from compartido.ocr import ocr_image
from compartido.pipeline import default_steps, load_plan, run_pipeline
from compartido.qa import (
    DEFAULT_BLACK_MIN,
    DEFAULT_FREEZE_MIN,
    DEFAULT_SILENCE_MIN,
    check_project,
    check_video,
)
from compartido.revision_visual import revisar_visual
from compartido.workflow import (
    MANIFEST_NAME,
    add_artifact,
    create_manifest,
    inspect_artifacts,
    load_manifest,
    save_manifest,
    update_stage,
)


def command_init(args: argparse.Namespace) -> int:
    source = Path(args.source).resolve()
    if args.output:
        output_dir = Path(args.output).resolve()
    else:
        is_directory = source.is_dir() or (not source.exists() and not source.suffix)
        output_dir = source if is_directory else source.parent
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError(f"El destino del manifiesto debe ser una carpeta: {output_dir}")
    if output_dir / MANIFEST_NAME == source:
        raise ValueError(
            "La fuente coincide con el nombre reservado del manifiesto; "
            "elige otra carpeta con --output."
        )
    manifest = create_manifest(args.type, str(source), title=args.title, output_dir=str(output_dir))
    manifest["provenance"] = {
        "tool": "estudio_local.py",
        "python": platform.python_version(),
    }
    add_artifact(
        manifest,
        "source",
        source,
        kind="source",
        hash_content=getattr(args, "hash_source", False),
    )
    route = save_manifest(output_dir / MANIFEST_NAME, manifest)
    print(route)
    return 0


def _manifest_path(value: str | Path) -> Path:
    route = Path(value).expanduser()
    if route.exists() and route.is_dir():
        route = route / MANIFEST_NAME
    elif not route.exists() and route.suffix.lower() != ".json":
        route = route / MANIFEST_NAME
    return route.resolve()


def command_validate(args: argparse.Namespace) -> int:
    route = _manifest_path(args.path)
    manifest = load_manifest(route)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


def command_status(args: argparse.Namespace) -> int:
    route = _manifest_path(args.path)
    manifest = load_manifest(route)
    artifacts = inspect_artifacts(route, manifest)
    failed_stages = [
        name for name, stage in manifest["stages"].items()
        if stage.get("status") == "failed"
    ]
    report = {
        "manifest": str(route),
        "status": manifest["status"],
        "stages": manifest["stages"],
        "failed_stages": failed_stages,
        "artifacts": artifacts,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    has_bad_artifacts = any(
        artifact["status"] in {"missing", "changed"} for artifact in artifacts.values()
    )
    return 1 if manifest["status"] == "failed" or failed_stages or has_bad_artifacts else 0


def command_artifact_add(args: argparse.Namespace) -> int:
    route = _manifest_path(args.path)
    manifest = load_manifest(route)
    artifact_path = Path(args.artifact_path).expanduser()
    if not artifact_path.is_absolute():
        artifact_path = route.parent / artifact_path
    artifact_path = artifact_path.resolve()
    try:
        stored_path = str(artifact_path.relative_to(route.parent.resolve()))
    except ValueError:
        stored_path = str(artifact_path)
    add_artifact(
        manifest,
        args.name,
        artifact_path,
        kind=args.kind,
        hash_content=args.hash,
    )
    manifest["artifacts"][args.name]["path"] = stored_path
    save_manifest(route, manifest)
    print(json.dumps(manifest["artifacts"][args.name], ensure_ascii=False, indent=2))
    return 0


def command_stage(args: argparse.Namespace) -> int:
    route = _manifest_path(args.path)
    manifest = load_manifest(route)
    details = json.loads(args.details) if args.details else None
    if details is not None and not isinstance(details, dict):
        raise ValueError("--details debe ser un objeto JSON.")
    update_stage(manifest, args.name, args.status, details=details)
    save_manifest(route, manifest)
    print(json.dumps(manifest["stages"][args.name], ensure_ascii=False, indent=2))
    return 0


def command_diagnose(args: argparse.Namespace) -> int:
    print(json.dumps(diagnose(), ensure_ascii=False, indent=2))
    return 0


def command_qa(args: argparse.Namespace) -> int:
    metadata, findings = check_video(
        args.video,
        width=args.width,
        height=args.height,
        fps=args.fps,
        require_audio=not args.no_audio,
        deep=args.deep,
        black_min=args.black_min,
        freeze_min=args.freeze_min,
        silence_min=args.silence_min,
    )
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    quality = metadata.get("quality")
    if isinstance(quality, dict) and quality.get("warnings"):
        print("AVISOS:")
        for warning in quality["warnings"]:
            print(f"  - {warning}")
    if findings:
        print("FALLOS:")
        for finding in findings:
            print(f"  - {finding}")
        if getattr(args, "revision_visual", False):
            informe = revisar_visual(
                args.video,
                salida=getattr(args, "revision_salida", None),
                quality=metadata.get("quality"),
                metadata=metadata,
                usar_mcp=not getattr(args, "sin_mcp", False),
            )
            print(f"REVISIÓN VISUAL: {informe['estado']} -> {informe['informe']}")
        return 1
    print("RESULTADO: aprobado")
    if getattr(args, "revision_visual", False):
        informe = revisar_visual(
            args.video,
            salida=getattr(args, "revision_salida", None),
            quality=metadata.get("quality"),
            metadata=metadata,
            usar_mcp=not getattr(args, "sin_mcp", False),
        )
        print(f"REVISIÓN VISUAL: {informe['estado']} -> {informe['informe']}")
    return 0


def command_revision_visual(args: argparse.Namespace) -> int:
    informe = revisar_visual(
        args.video,
        salida=args.salida,
        usar_mcp=not args.sin_mcp,
        detectar_cortes=not args.sin_cortes,
        maxima_tramos=args.max_tramos,
    )
    print(json.dumps({
        key: value for key, value in informe.items()
        if key not in {"tramos"}
    }, ensure_ascii=False, indent=2))
    for tramo in informe["tramos"]:
        print(f"  - {tramo['id']} {tramo['start']:.2f}-{tramo['end']:.2f}s "
              f"{', '.join(tramo['motivos'])} ({tramo['origen']}, "
              f"{tramo['fotogramas']} fotogramas)")
    return 0


def command_qa_project(args: argparse.Namespace) -> int:
    route = _manifest_path(args.path)
    manifest = load_manifest(route)
    report = check_project(
        route,
        manifest,
        width=args.width,
        height=args.height,
        fps=args.fps,
        require_audio=not args.no_audio,
        deep=args.deep,
        black_min=args.black_min,
        freeze_min=args.freeze_min,
        silence_min=args.silence_min,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


def command_ocr(args: argparse.Namespace) -> int:
    text = ocr_image(args.image, language=args.language)
    print(text)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    return 0



def command_run(args: argparse.Namespace) -> int:
    route = _manifest_path(args.path)
    if not route.is_file():
        if not args.type:
            raise RuntimeError(
                f"No existe el manifiesto {route}. Crea uno con 'init' o indica --type."
            )
        project_dir = route.parent
        source = Path(args.source).expanduser() if args.source else project_dir
        source = source.resolve()
        manifest = create_manifest(
            args.type,
            str(source),
            title=args.title or "",
            output_dir=str(project_dir),
        )
        manifest["provenance"] = {
            "tool": "estudio_local.py run",
            "python": platform.python_version(),
        }
        if source.exists():
            add_artifact(manifest, "source", source, kind="source")
        save_manifest(route, manifest)
    else:
        manifest = load_manifest(route)

    if args.plan:
        steps = load_plan(args.plan)
    else:
        steps = default_steps(
            manifest["type"],
            route.parent,
            source=manifest.get("source", ""),
            audio_mode=args.audio_mode,
            escala=args.escala,
            burn=args.burn,
            con_render=args.con_render,
            salida=args.salida,
            voz=args.voz,
            perfil=args.perfil,
        )
    if not steps:
        raise ValueError(
            "No hay pasos aplicables para este proyecto. Revisa sus archivos de entrada o usa --plan."
        )

    logs: list[str] = []

    def emit(message: str) -> None:
        logs.append(message)
        if not args.json:
            print(message)

    report = run_pipeline(
        route,
        steps,
        dry_run=args.dry_run,
        force=args.force,
        keep_going=args.keep_going,
        output=emit,
    )
    if args.json:
        report["logs"] = logs
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] in {"completed", "dry_run"} else 1


def command_status_runtime(args: argparse.Namespace) -> int:
    status = runtime_status()
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0


def command_guard(args: argparse.Namespace) -> int:
    result = model_switch_check(args.target)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["allowed"] else 2


def _add_quality_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--deep",
        action="store_true",
        help="Analiza pantallas negras, congelamientos, silencios y volumen con FFmpeg",
    )
    parser.add_argument("--black-min", type=float, default=DEFAULT_BLACK_MIN)
    parser.add_argument("--freeze-min", type=float, default=DEFAULT_FREEZE_MIN)
    parser.add_argument("--silence-min", type=float, default=DEFAULT_SILENCE_MIN)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Orquestador de producción multimedia local")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Crear un manifiesto local")
    init.add_argument("--type", choices=["manga", "video", "voice", "analysis"], required=True)
    init.add_argument("--source", required=True)
    init.add_argument("--output")
    init.add_argument("--title", default="")
    init.add_argument("--hash-source", action="store_true", help="Calcular SHA-256 si la fuente es un archivo")
    init.set_defaults(func=command_init)

    validate = sub.add_parser("validate", help="Validar y mostrar un manifiesto")
    validate.add_argument("path")
    validate.set_defaults(func=command_validate)

    status = sub.add_parser("status", help="Consultar etapas y vigencia de los artefactos")
    status.add_argument("path", help="Manifiesto o carpeta del proyecto")
    status.set_defaults(func=command_status)

    artifact = sub.add_parser("artifact-add", help="Registrar un artefacto existente o previsto")
    artifact.add_argument("path", help="Manifiesto o carpeta del proyecto")
    artifact.add_argument("name")
    artifact.add_argument("artifact_path")
    artifact.add_argument("--kind", default="file", choices=["file", "source", "video", "audio", "timeline", "subtitle"])
    artifact.add_argument("--hash", action="store_true", help="Calcular SHA-256 del archivo existente")
    artifact.set_defaults(func=command_artifact_add)

    stage = sub.add_parser("stage", help="Actualizar el estado de una etapa")
    stage.add_argument("path", help="Manifiesto o carpeta del proyecto")
    stage.add_argument("name")
    stage.add_argument("status", choices=["pending", "running", "done", "failed", "skipped"])
    stage.add_argument("--details", help="Detalles adicionales como objeto JSON")
    stage.set_defaults(func=command_stage)

    diagnose = sub.add_parser(
        "diagnose", help="Comprobar FFmpeg/FFprobe, GPU, procesos, disco y OCR"
    )
    diagnose.set_defaults(func=command_diagnose)

    qa = sub.add_parser("qa", help="Comprobar un MP4")
    qa.add_argument("video")
    qa.add_argument("--width", type=int, default=1920)
    qa.add_argument("--height", type=int, default=1080)
    qa.add_argument("--fps", type=float, default=30)
    qa.add_argument("--no-audio", action="store_true")
    qa.add_argument("--revision-visual", action="store_true",
                    help="Revisa con video_detail/FFmpeg solo los tramos sospechosos")
    qa.add_argument("--revision-salida", default=None,
                    help="Ruta del informe JSON de revisión visual")
    qa.add_argument("--sin-mcp", action="store_true",
                    help="No invocar video-vision; extraer fotogramas con FFmpeg")
    _add_quality_args(qa)
    qa.set_defaults(func=command_qa)
    visual = sub.add_parser(
        "revision-visual",
        help="Revisa solo tramos sospechosos de un MP4 y guarda informe JSON",
    )
    visual.add_argument("video")
    visual.add_argument("--salida", default=None)
    visual.add_argument("--sin-mcp", action="store_true")
    visual.add_argument("--sin-cortes", action="store_true")
    visual.add_argument("--max-tramos", type=int, default=12)
    visual.set_defaults(func=command_revision_visual)
    project_qa = sub.add_parser("qa-project", help="Validar artefactos registrados de un proyecto")
    project_qa.add_argument("path", help="Manifiesto o carpeta del proyecto")
    project_qa.add_argument("--width", type=int, default=1920)
    project_qa.add_argument("--height", type=int, default=1080)
    project_qa.add_argument("--fps", type=float, default=30)
    project_qa.add_argument("--no-audio", action="store_true")
    _add_quality_args(project_qa)
    project_qa.set_defaults(func=command_qa_project)
    run = sub.add_parser(
        "run", help="Ejecutar el pipeline del proyecto con reanudacion por etapas"
    )
    run.add_argument("path", help="Manifiesto o carpeta del proyecto")
    run.add_argument("--plan", help="Plan JSON de pasos (sustituye al plan por defecto)")
    run.add_argument("--type", choices=["manga", "video", "voice", "analysis"],
                     help="Crear el manifiesto si no existe")
    run.add_argument("--source", help="Fuente para el manifiesto creado")
    run.add_argument("--title", default="")
    run.add_argument("--audio-mode", default="",
                     choices=["", "auto", "lineas", "narracion", "chatterbox"])
    run.add_argument("--escala", type=float, default=None)
    run.add_argument("--burn", action="store_true")
    run.add_argument("--con-render", action="store_true")
    run.add_argument("--salida", default="video.mp4")
    run.add_argument("--voz", default="Voz integrada")
    run.add_argument("--perfil", default="Neutral")
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--force", action="store_true")
    run.add_argument("--keep-going", action="store_true")
    run.add_argument("--json", action="store_true", help="Salida JSON con los registros")
    run.set_defaults(func=command_run)

    runtime = sub.add_parser(
        "status-runtime", help="Puertos, procesos, VRAM y seguridad de cambio de modelo"
    )
    runtime.set_defaults(func=command_status_runtime)

    guard = sub.add_parser(
        "guard", help="Devuelve 0 si es seguro arrancar el modelo indicado; 2 si est? bloqueado"
    )
    guard.add_argument("target", choices=["qwen", "tts", "whisper"])
    guard.set_defaults(func=command_guard)

    ocr = sub.add_parser("ocr", help="OCR local opcional de una imagen")
    ocr.add_argument("image")
    ocr.add_argument("--language", default="spa")
    ocr.add_argument("--output")
    ocr.set_defaults(func=command_ocr)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"FALLO: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
