#!/usr/bin/env python3
"""Servidor MCP local `estudio-local`: estado, manifiestos, QA y OCR de solo lectura."""
from __future__ import annotations

import json
import logging
import math
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from compartido.coordinator import diagnose
from compartido.ocr import ocr_image
from compartido.qa import (
    DEFAULT_BLACK_MIN,
    DEFAULT_FREEZE_MIN,
    DEFAULT_SILENCE_MIN,
    check_video,
)
from compartido.revision_visual import revisar_visual
from compartido.workflow import inspect_artifacts, load_manifest, resolve_manifest_path

SERVER_NAME = "opencode-estudio-local"
SERVER_VERSION = "0.1.0"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def tool_result(payload: Any) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": False}


def mcp_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": f"Error: {message}"}], "isError": True}


def _text_arg(args: dict[str, Any], name: str) -> str:
    value = args.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Indica '{name}' como texto no vacío.")
    return value.strip()


def _bool_arg(args: dict[str, Any], name: str, default: bool = False) -> bool:
    value = args.get(name, default)
    if not isinstance(value, bool):
        raise ValueError(f"{name} debe ser booleano.")
    return value


def _number_arg(args: dict[str, Any], name: str, default: float, *, positive: bool = False) -> float:
    value = args.get(name, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} debe ser un número finito.")
    if positive and value <= 0:
        raise ValueError(f"{name} debe ser un número finito y positivo.")
    return float(value)


def _int_arg(args: dict[str, Any], name: str, default: int, *, positive: bool = False) -> int:
    value = args.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} debe ser un entero.")
    if positive and value <= 0:
        raise ValueError(f"{name} debe ser un entero positivo.")
    return value


def tool_diagnose(args: dict[str, Any]) -> dict[str, Any]:
    if args:
        desconocidas = ", ".join(sorted(str(key) for key in args))
        raise ValueError(f"diagnose no admite argumentos: {desconocidas}.")
    return tool_result(diagnose())


def tool_validate(args: dict[str, Any]) -> dict[str, Any]:
    route = resolve_manifest_path(_text_arg(args, "path"))
    manifest = load_manifest(route)
    return tool_result({
        "schema": "estudio-local-validate/v1",
        "path": str(route),
        "valid": True,
        "manifest": manifest,
    })


def tool_status(args: dict[str, Any]) -> dict[str, Any]:
    route = resolve_manifest_path(_text_arg(args, "path"))
    manifest = load_manifest(route)
    artifacts = inspect_artifacts(route, manifest)
    failed_stages = [
        name for name, stage in manifest["stages"].items()
        if stage.get("status") == "failed"
    ]
    has_bad_artifacts = any(
        artifact["status"] in {"missing", "changed"} for artifact in artifacts.values()
    )
    ok = not (manifest["status"] == "failed" or failed_stages or has_bad_artifacts)
    return tool_result({
        "schema": "estudio-local-status/v1",
        "manifest": str(route),
        "ok": ok,
        "status": manifest["status"],
        "stages": manifest["stages"],
        "failed_stages": failed_stages,
        "artifacts": artifacts,
    })


def _resumen_revision(informe: dict[str, Any]) -> dict[str, Any]:
    return {
        "estado": informe.get("estado"),
        "informe": informe.get("informe"),
        "tramos": [
            {
                "id": tramo.get("id"),
                "start": tramo.get("start"),
                "end": tramo.get("end"),
                "motivos": tramo.get("motivos"),
                "origen": tramo.get("origen"),
                "fotogramas": tramo.get("fotogramas"),
                "hoja_contacto": tramo.get("hoja_contacto"),
            }
            for tramo in informe.get("tramos", [])
        ],
    }


def tool_qa(args: dict[str, Any]) -> dict[str, Any]:
    raw = _text_arg(args, "path")
    video = Path(raw).expanduser().resolve()
    if not video.is_file():
        raise ValueError(f"No existe el vídeo: {video}")
    width = _int_arg(args, "width", 1920, positive=True)
    height = _int_arg(args, "height", 1080, positive=True)
    fps = _number_arg(args, "fps", 30.0, positive=True)
    deep = _bool_arg(args, "deep", False)
    revision_visual_flag = _bool_arg(args, "revision_visual", False)
    sin_mcp = _bool_arg(args, "sin_mcp", False)
    no_audio = _bool_arg(args, "no_audio", False)
    black_min = _number_arg(args, "black_min", DEFAULT_BLACK_MIN, positive=True)
    freeze_min = _number_arg(args, "freeze_min", DEFAULT_FREEZE_MIN, positive=True)
    silence_min = _number_arg(args, "silence_min", DEFAULT_SILENCE_MIN, positive=True)
    metadata, findings = check_video(
        video,
        width=width,
        height=height,
        fps=fps,
        require_audio=not no_audio,
        deep=deep,
        black_min=black_min,
        freeze_min=freeze_min,
        silence_min=silence_min,
    )
    quality = metadata.get("quality") if isinstance(metadata.get("quality"), dict) else {}
    warnings = list(quality.get("warnings") or [])
    revision: dict[str, Any] | None = None
    if revision_visual_flag:
        try:
            informe = revisar_visual(
                video,
                quality=metadata.get("quality"),
                metadata=metadata,
                usar_mcp=not sin_mcp,
            )
            revision = _resumen_revision(informe)
        except (OSError, RuntimeError, ValueError) as exc:
            revision = {"estado": "error", "error": str(exc)}
    return tool_result({
        "schema": "estudio-local-qa/v1",
        "video": str(video),
        "passed": not findings,
        "metadata": metadata,
        "findings": list(findings),
        "warnings": warnings,
        "revision_visual": revision,
    })


def tool_ocr(args: dict[str, Any]) -> dict[str, Any]:
    raw = _text_arg(args, "path")
    route = Path(raw).expanduser().resolve()
    if not route.is_file():
        raise ValueError(f"No existe la imagen: {route}")
    if route.suffix.lower() not in IMAGE_EXTENSIONS:
        raise ValueError(
            "La ruta debe apuntar a una imagen local (PNG, JPG, JPEG, BMP, TIF, TIFF o WEBP)."
        )
    language = args.get("language", "spa")
    if not isinstance(language, str) or not language.strip():
        raise ValueError("language debe ser texto no vacío, por ejemplo spa o spa+eng.")
    language = language.strip()
    text = ocr_image(route, language=language)
    return tool_result({
        "schema": "estudio-local-ocr/v1",
        "path": str(route),
        "language": language,
        "text": text,
        "note": (
            "OCR local opcional con Tesseract; puede contener errores de reconocimiento. "
            "No se contactó ningún servicio externo."
        ),
    })


TOOL_DEFINITIONS = [
    {
        "name": "diagnose",
        "description": (
            "Diagnóstico local de solo lectura: FFmpeg/FFprobe, GPU, procesos, disco y Tesseract. "
            "No arranca ni detiene modelos ni renderiza."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "validate",
        "description": (
            "Valida un manifiesto local proyecto.local.json (o la carpeta que lo contiene) y "
            "devuelve el manifiesto validado. Solo lectura."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta del manifiesto proyecto.local.json o de la carpeta del proyecto.",
                }
            },
            "required": ["path"],
        },
    },
    {
        "name": "status",
        "description": (
            "Consulta etapas y vigencia de los artefactos registrados en un manifiesto local "
            "(o carpeta del proyecto). Solo lectura."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta del manifiesto proyecto.local.json o de la carpeta del proyecto.",
                }
            },
            "required": ["path"],
        },
    },
    {
        "name": "qa",
        "description": (
            "Comprueba un vídeo local con FFprobe: resolución, FPS, duración y pista de audio; "
            "opcionalmente análisis profundo de negros, congelamientos, silencios y volumen y "
            "revisión de tramos sospechosos. No renderiza ni arranca modelos."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Ruta local del vídeo que se quiere comprobar."},
                "width": {"type": "integer", "description": "Ancho esperado en píxeles (por defecto 1920)."},
                "height": {"type": "integer", "description": "Alto esperado en píxeles (por defecto 1080)."},
                "fps": {"type": "number", "description": "FPS esperados (por defecto 30)."},
                "no_audio": {
                    "type": "boolean",
                    "description": "Omite la pista de audio solo si el vídeo es mudo.",
                },
                "deep": {
                    "type": "boolean",
                    "description": "Añade blackdetect, freezedetect, silencedetect y ebur128 con FFmpeg.",
                },
                "black_min": {"type": "number", "description": "Duración mínima de negro en segundos (0.5)."},
                "freeze_min": {"type": "number", "description": "Duración mínima de congelamiento en segundos (3)."},
                "silence_min": {"type": "number", "description": "Duración mínima de silencio en segundos (2)."},
                "revision_visual": {
                    "type": "boolean",
                    "description": "Revisa automáticamente solo los tramos sospechosos y guarda un informe JSON.",
                },
                "sin_mcp": {
                    "type": "boolean",
                    "description": "En la revisión visual usa FFmpeg en lugar de video_detail.",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "ocr",
        "description": (
            "OCR local opcional con Tesseract sobre una imagen local. No usa servicios externos; "
            "el texto puede contener errores de reconocimiento."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta local de una imagen (PNG, JPG, JPEG, BMP, TIF, TIFF o WEBP).",
                },
                "language": {
                    "type": "string",
                    "description": "Idioma Tesseract, por ejemplo spa o spa+eng (por defecto spa).",
                },
            },
            "required": ["path"],
        },
    },
]


def dispatch(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Ejecuta una herramienta y convierte los fallos esperados en resultado MCP de error."""
    try:
        if name == "diagnose":
            return tool_diagnose(args)
        if name == "validate":
            return tool_validate(args)
        if name == "status":
            return tool_status(args)
        if name == "qa":
            return tool_qa(args)
        if name == "ocr":
            return tool_ocr(args)
        return mcp_error(f"Herramienta desconocida: {name}")
    except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as exc:
        return mcp_error(str(exc))


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _configure_streams() -> None:
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main() -> None:
    # stdout es el transporte MCP: los avisos solo van a stderr.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    _configure_streams()
    for line in sys.stdin:
        if not line.strip():
            continue
        request_id = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                continue
            method = request.get("method")
            request_id = request.get("id")
            if method in {"notifications/initialized", "notifications/cancelled"}:
                continue
            if method == "initialize":
                params = request.get("params")
                requested = params.get("protocolVersion") if isinstance(params, dict) else None
                protocol = (
                    requested
                    if requested in {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
                    else "2025-03-26"
                )
                send({
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": protocol,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                        "instructions": (
                            "Herramientas locales de solo lectura para estado, manifiestos proyecto.local.json, "
                            "QA de vídeos y OCR de imágenes. No arranca ni detiene modelos ni renderiza. "
                            "El QA puede escribir informes y hojas de contacto junto al vídeo revisado."
                        ),
                    },
                })
            elif method == "ping":
                send({"jsonrpc": "2.0", "id": request_id, "result": {}})
            elif method == "tools/list":
                send({"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOL_DEFINITIONS}})
            elif method == "tools/call":
                params = request.get("params")
                if not isinstance(params, dict):
                    params = {}
                arguments = params.get("arguments")
                if not isinstance(arguments, dict):
                    arguments = {}
                result = dispatch(str(params.get("name", "")), arguments)
                send({"jsonrpc": "2.0", "id": request_id, "result": result})
            elif request_id is not None:
                send({
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": f"Método no soportado: {method}"},
                })
        except Exception as exc:
            if request_id is not None:
                send({
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32603, "message": str(exc)},
                })


if __name__ == "__main__":
    main()
