# -*- coding: utf-8 -*-
"""Formatos y utilidades comunes para los flujos multimedia locales."""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

MANIFEST_NAME = "proyecto.local.json"


def resolve_manifest_path(value: str | Path) -> Path:
    """Resuelve un manifiesto o la carpeta de proyecto que lo contiene."""
    route = Path(value).expanduser()
    if route.exists() and route.is_dir():
        route = route / MANIFEST_NAME
    elif not route.exists() and route.suffix.lower() != ".json":
        route = route / MANIFEST_NAME
    return route.resolve()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_manifest(
    project_type: str,
    source: str,
    *,
    title: str = "",
    output_dir: str = "",
) -> dict[str, Any]:
    if not isinstance(project_type, str) or project_type not in {
        "manga", "video", "voice", "analysis"
    }:
        raise ValueError("Tipo de proyecto no admitido.")
    if not isinstance(source, (str, os.PathLike)) or not str(source).strip():
        raise ValueError("source no puede estar vacío.")
    if not isinstance(title, str) or not isinstance(output_dir, (str, os.PathLike)):
        raise ValueError("title debe ser texto y output_dir una ruta.")
    return {
        "schema": "local-media-project/v1",
        "type": project_type,
        "title": title,
        "source": str(source),
        "output_dir": str(output_dir),
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "status": "created",
        "stages": {},
        "artifacts": {},
        "provenance": {},
        "resources": {},
    }


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def validate_manifest(manifest: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(manifest, dict):
        return ["El manifiesto debe ser un objeto JSON."]
    if manifest.get("schema") != "local-media-project/v1":
        errors.append("schema debe ser local-media-project/v1")
    project_type = manifest.get("type")
    if not isinstance(project_type, str) or project_type not in {
        "manga", "video", "voice", "analysis"
    }:
        errors.append("type no es válido")
    if not isinstance(manifest.get("source"), str) or not manifest["source"].strip():
        errors.append("source debe ser una ruta no vacía.")
    if not isinstance(manifest.get("output_dir", ""), str):
        errors.append("output_dir debe ser texto.")
    if not isinstance(manifest.get("title", ""), str):
        errors.append("title debe ser texto.")
    for key in ("created_at", "updated_at"):
        if not _valid_timestamp(manifest.get(key)):
            errors.append(f"{key} debe ser una fecha ISO 8601 con zona horaria.")
    status = manifest.get("status")
    if not isinstance(status, str) or status not in {"created", "running", "completed", "failed"}:
        errors.append("status no es válido.")
    for key in ("stages", "artifacts", "resources"):
        if not isinstance(manifest.get(key), dict):
            errors.append(f"{key} debe ser un objeto")
    if "provenance" in manifest and not isinstance(manifest["provenance"], dict):
        errors.append("provenance debe ser un objeto")
    stages = manifest.get("stages")
    if isinstance(stages, dict):
        for name, stage in stages.items():
            if not isinstance(name, str) or not name.strip() or not isinstance(stage, dict):
                errors.append("Cada etapa debe tener un nombre y un objeto de estado.")
                continue
            status = stage.get("status")
            if status is not None and (
                not isinstance(status, str)
                or status not in {"pending", "running", "done", "failed", "skipped"}
            ):
                errors.append(f"Estado inválido en la etapa {name}.")
            if "details" in stage and not isinstance(stage["details"], dict):
                errors.append(f"details de la etapa {name} debe ser un objeto.")
            for field in ("started_at", "finished_at"):
                if field in stage and not _valid_timestamp(stage[field]):
                    errors.append(f"{field} de la etapa {name} debe ser ISO 8601.")
    artifacts = manifest.get("artifacts")
    if isinstance(artifacts, dict):
        for name, artifact in artifacts.items():
            if not isinstance(name, str) or not name.strip() or not isinstance(artifact, dict):
                errors.append("Cada artefacto debe tener un nombre y un objeto.")
                continue
            if not isinstance(artifact.get("path"), str) or not artifact["path"].strip():
                errors.append(f"path del artefacto {name} debe ser texto no vacío.")
            if not isinstance(artifact.get("kind"), str) or not artifact["kind"].strip():
                errors.append(f"kind del artefacto {name} debe ser texto no vacío.")
            if ("updated_at" in artifact
                    and not _valid_timestamp(artifact.get("updated_at"))):
                errors.append(f"updated_at del artefacto {name} debe ser ISO 8601.")
            if "size_bytes" in artifact and (
                isinstance(artifact["size_bytes"], bool)
                or not isinstance(artifact["size_bytes"], int)
                or artifact["size_bytes"] < 0
            ):
                errors.append(f"size_bytes del artefacto {name} debe ser entero no negativo.")
            if "mtime_ns" in artifact and (
                isinstance(artifact["mtime_ns"], bool)
                or not isinstance(artifact["mtime_ns"], int)
                or artifact["mtime_ns"] < 0
            ):
                errors.append(f"mtime_ns del artefacto {name} debe ser entero no negativo.")
            if "sha256" in artifact and (
                not isinstance(artifact["sha256"], str)
                or len(artifact["sha256"]) != 64
                or any(character not in "0123456789abcdef" for character in artifact["sha256"].lower())
            ):
                errors.append(f"sha256 del artefacto {name} debe contener 64 caracteres hexadecimales.")
    return errors


def load_manifest(path: str | Path) -> dict[str, Any]:
    route = Path(path)
    if route.name != MANIFEST_NAME and route.is_dir():
        route = route / MANIFEST_NAME
    with route.open("r", encoding="utf-8-sig") as handle:
        manifest = json.load(handle)
    if not isinstance(manifest, dict):
        raise ValueError("El manifiesto debe ser un objeto JSON.")
    errors = validate_manifest(manifest)
    if errors:
        raise ValueError("; ".join(errors))
    return manifest


def save_manifest(path: str | Path, manifest: dict[str, Any]) -> Path:
    route = Path(path)
    if route.name == MANIFEST_NAME:
        pass
    elif route.exists() and route.is_dir():
        route = route / MANIFEST_NAME
    elif route.exists():
        raise ValueError(
            "El destino debe ser una carpeta o llamarse " + MANIFEST_NAME + "; "
            "no se sobrescriben archivos existentes."
        )
    else:
        if route.suffix.lower() == ".json":
            raise ValueError(
                "El destino debe ser una carpeta o llamarse " + MANIFEST_NAME + "."
            )
        route = route / MANIFEST_NAME
    if not isinstance(manifest, dict):
        raise ValueError("El manifiesto debe ser un objeto JSON.")
    payload = dict(manifest)
    payload["updated_at"] = now_iso()
    errors = validate_manifest(payload)
    if errors:
        raise ValueError("; ".join(errors))
    route.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=route.parent,
            prefix=route.name + ".",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temporary, route)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return route


def update_stage(
    manifest: dict[str, Any],
    stage: str,
    status: str,
    *,
    started_at: str | None = None,
    finished_at: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(status, str) or status not in {
        "pending", "running", "done", "failed", "skipped"
    }:
        raise ValueError("Estado de etapa no válido.")
    errors = validate_manifest(manifest)
    if errors:
        raise ValueError("; ".join(errors))
    if not isinstance(stage, str) or not stage.strip():
        raise ValueError("El nombre de etapa no puede estar vacío.")
    if details is not None and not isinstance(details, dict):
        raise ValueError("details debe ser un objeto.")
    for label, timestamp in (("started_at", started_at), ("finished_at", finished_at)):
        if timestamp is not None and not _valid_timestamp(timestamp):
            raise ValueError(f"{label} debe ser una fecha ISO 8601 con zona horaria.")
    stage_data = manifest.setdefault("stages", {}).setdefault(stage, {})
    stage_data["status"] = status
    if started_at is not None:
        stage_data["started_at"] = started_at
    elif status == "running":
        stage_data["started_at"] = now_iso()
    if finished_at is not None:
        stage_data["finished_at"] = finished_at
    elif status in {"done", "failed", "skipped"}:
        stage_data["finished_at"] = now_iso()
    elif status == "running":
        stage_data.pop("finished_at", None)
    if details is not None:
        stage_data.setdefault("details", {}).update(details)
    statuses = [item.get("status") for item in manifest["stages"].values()]
    if "running" in statuses:
        manifest["status"] = "running"
    elif "failed" in statuses:
        manifest["status"] = "failed"
    elif statuses and all(item in {"done", "skipped"} for item in statuses):
        manifest["status"] = "completed"
    else:
        manifest["status"] = "created"
    manifest["updated_at"] = now_iso()
    return manifest


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def add_artifact(
    manifest: dict[str, Any],
    name: str,
    path: str | Path,
    kind: str = "file",
    *,
    hash_content: bool = False,
) -> dict[str, Any]:
    errors = validate_manifest(manifest)
    if errors:
        raise ValueError("; ".join(errors))
    if not isinstance(name, str) or not name.strip():
        raise ValueError("El nombre del artefacto no puede estar vacío.")
    if path is None or not isinstance(path, (str, os.PathLike)) or not str(path).strip():
        raise ValueError("path del artefacto no puede estar vacío.")
    if not isinstance(kind, str) or not kind.strip():
        raise ValueError("kind del artefacto no puede estar vacío.")
    if not isinstance(hash_content, bool):
        raise ValueError("hash_content debe ser booleano.")
    route = Path(path)
    artifact = {
        "path": str(path),
        "kind": kind,
        "updated_at": now_iso(),
    }
    if route.is_file():
        stat = route.stat()
        artifact["size_bytes"] = stat.st_size
        artifact["mtime_ns"] = stat.st_mtime_ns
        if hash_content:
            artifact["sha256"] = _sha256(route)
    elif hash_content:
        raise ValueError("Solo se puede calcular SHA-256 de un archivo existente.")
    manifest.setdefault("artifacts", {})[name] = artifact
    manifest["updated_at"] = now_iso()
    return manifest


def inspect_artifacts(manifest_path: str | Path, manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    errors = validate_manifest(manifest)
    if errors:
        raise ValueError("; ".join(errors))
    root = Path(manifest_path).resolve().parent
    result: dict[str, dict[str, Any]] = {}
    for name, artifact in manifest["artifacts"].items():
        route = Path(artifact["path"])
        if not route.is_absolute():
            route = root / route
        item: dict[str, Any] = {"path": str(route), "kind": artifact["kind"]}
        if not route.exists():
            item["status"] = "missing"
        elif route.is_dir():
            item["status"] = "unverified"
            item["reason"] = "Los directorios no tienen fingerprint recursivo."
        elif not route.is_file():
            item["status"] = "unverified"
            item["reason"] = "La ruta existe pero no es un archivo regular."
        elif "sha256" in artifact:
            item["status"] = "current" if _sha256(route) == artifact["sha256"] else "changed"
        else:
            stat = route.stat()
            tracked = ("size_bytes" in artifact and "mtime_ns" in artifact)
            if not tracked:
                item["status"] = "unverified"
                item["reason"] = "No se guardó un fingerprint para este archivo."
            else:
                item["status"] = (
                    "current"
                    if stat.st_size == artifact["size_bytes"] and stat.st_mtime_ns == artifact["mtime_ns"]
                    else "changed"
                )
        result[name] = item
    return result


def validate_timeline(timeline: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(timeline, dict):
        return ["timeline debe ser un objeto JSON"]
    if "schema" in timeline and timeline.get("schema") != "local-timeline/v1":
        errors.append("schema debe ser local-timeline/v1")
    if "total" not in timeline:
        errors.append("falta la clave obligatoria total")
    total_value = timeline.get("total")
    if isinstance(total_value, bool) or not isinstance(total_value, (int, float)):
        total_value = None
    try:
        total = float(total_value)
    except (TypeError, ValueError):
        total = -1.0
    if not math.isfinite(total) or total <= 0:
        errors.append("total debe ser una duración finita y positiva")
    cues = timeline.get("cues")
    if cues is None:
        lines = timeline.get("lineas")
        if isinstance(lines, list):
            cues = []
            if not lines:
                errors.append("lineas no puede estar vacía.")
            for index, line in enumerate(lines):
                if not isinstance(line, dict):
                    errors.append(f"lineas[{index}] debe ser un objeto.")
                    cues.append(None)
                else:
                    cues.append({
                        "id": line.get("id"),
                        "start": line.get("inicio"),
                        "end": line.get("fin"),
                    })
    if not isinstance(cues, list):
        errors.append("cues debe ser una lista")
        cues = []
    if not cues:
        errors.append("cues no puede estar vacía.")
    previous = -1.0
    cue_ids: set[str] = set()
    for index, cue in enumerate(cues):
        if not isinstance(cue, dict):
            errors.append(f"cues[{index}] debe ser un objeto")
            continue
        cue_id = cue.get("id")
        if not isinstance(cue_id, str) or not cue_id.strip():
            errors.append(f"cues[{index}] debe incluir un id no vacío.")
        elif cue_id in cue_ids:
            errors.append(f"cues[{index}] repite el id {cue_id}.")
        else:
            cue_ids.add(cue_id)
        start_value, end_value = cue.get("start"), cue.get("end")
        if (isinstance(start_value, bool) or isinstance(end_value, bool)
                or not isinstance(start_value, (int, float))
                or not isinstance(end_value, (int, float))):
            errors.append(f"cues[{index}] tiene tiempos inválidos")
            continue
        try:
            start = float(start_value)
            end = float(end_value)
        except (TypeError, ValueError):
            errors.append(f"cues[{index}] tiene tiempos inválidos")
            continue
        if not math.isfinite(start) or not math.isfinite(end):
            errors.append(f"cues[{index}] tiene tiempos no finitos")
            continue
        if start < 0 or end <= start:
            errors.append(f"cues[{index}] tiene tiempos fuera de orden")
        if end > total:
            errors.append(f"cues[{index}] termina después de total")
        if start < previous:
            errors.append(f"cues[{index}] se solapa o está desordenado")
        previous = end
    return errors


def make_render_report(
    video_path: str,
    *,
    duration: float | None = None,
    width: int | None = None,
    height: int | None = None,
    fps: float | None = None,
    has_audio: bool | None = None,
    findings: Iterable[str] = (),
) -> dict[str, Any]:
    findings_list = [str(item) for item in findings]
    return {
        "schema": "local-render-report/v1",
        "video": str(video_path),
        "duration": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "has_audio": has_audio,
        "status": "rejected" if findings_list else "approved",
        "findings": findings_list,
        "created_at": now_iso(),
    }
