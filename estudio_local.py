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

from compartido.coordinator import diagnose
from compartido.ocr import ocr_image
from compartido.qa import (
    DEFAULT_BLACK_MIN,
    DEFAULT_FREEZE_MIN,
    DEFAULT_SILENCE_MIN,
    check_project,
    check_video,
)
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
    if route.is_dir():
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
        return 1
    print("RESULTADO: aprobado")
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
    _add_quality_args(qa)
    qa.set_defaults(func=command_qa)
    project_qa = sub.add_parser("qa-project", help="Validar artefactos registrados de un proyecto")
    project_qa.add_argument("path", help="Manifiesto o carpeta del proyecto")
    project_qa.add_argument("--width", type=int, default=1920)
    project_qa.add_argument("--height", type=int, default=1080)
    project_qa.add_argument("--fps", type=float, default=30)
    project_qa.add_argument("--no-audio", action="store_true")
    _add_quality_args(project_qa)
    project_qa.set_defaults(func=command_qa_project)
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
