# -*- coding: utf-8 -*-
"""Pipeline unificado con reanudacion por etapas y manifiesto local."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from .coordinator import model_switch_check
from .workflow import (
    MANIFEST_NAME,
    add_artifact,
    inspect_artifacts,
    load_manifest,
    save_manifest,
    update_stage,
)

ROOT = Path(__file__).resolve().parents[1]
VALID_REQUIRES = {"", "qwen", "tts"}


def _manifest_route(path: str | Path) -> Path:
    route = Path(path).expanduser()
    if route.is_dir():
        route = route / MANIFEST_NAME
    return route.resolve()


def normalize_steps(steps: Any) -> list[dict[str, Any]]:
    if not isinstance(steps, list):
        raise ValueError("El plan debe contener una lista 'steps'.")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(steps, 1):
        if not isinstance(raw, dict):
            raise ValueError(f"El paso {index} debe ser un objeto JSON.")
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"El paso {index} necesita un nombre no vacio.")
        name = name.strip()
        if name in seen:
            raise ValueError(f"Nombre de paso duplicado: {name}")
        seen.add(name)
        command = raw.get("command")
        if (
            not isinstance(command, list)
            or not command
            or any(not isinstance(part, str) or not part.strip() for part in command)
        ):
            raise ValueError(
                f"El paso {name} debe tener 'command' como lista no vacia de cadenas."
            )
        requires = raw.get("requires", "") or ""
        if not isinstance(requires, str) or requires not in VALID_REQUIRES:
            raise ValueError(
                f"requires del paso {name} debe ser '', 'qwen' o 'tts'."
            )
        raw_artifacts = raw.get("artifacts", []) or []
        if not isinstance(raw_artifacts, list):
            raise ValueError(f"artifacts del paso {name} debe ser una lista.")
        artifacts: list[dict[str, Any]] = []
        for item in raw_artifacts:
            if isinstance(item, str):
                item = {"path": item}
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("path"), str)
                or not item["path"].strip()
            ):
                raise ValueError(
                    f"Cada artefacto del paso {name} debe incluir una ruta no vacia."
                )
            kind = item.get("kind", "file")
            artifact_name = item.get("name")
            if not isinstance(kind, str) or not kind.strip():
                raise ValueError(
                    f"kind invalido en un artefacto del paso {name}."
                )
            if artifact_name is not None and (
                not isinstance(artifact_name, str) or not artifact_name.strip()
            ):
                raise ValueError(
                    f"name invalido en un artefacto del paso {name}."
                )
            artifacts.append({
                "path": item["path"].strip(),
                "kind": kind,
                "name": artifact_name,
                "optional": bool(item.get("optional", False)),
                "hash": bool(item.get("hash", False)),
            })
        cwd = raw.get("cwd", ".")
        if not isinstance(cwd, str) or not cwd.strip():
            raise ValueError(f"cwd del paso {name} debe ser texto no vacio.")
        normalized.append({
            "name": name,
            "command": list(command),
            "artifacts": artifacts,
            "requires": requires,
            "cwd": cwd,
        })
    return normalized


def load_plan(path: str | Path) -> list[dict[str, Any]]:
    route = Path(path).expanduser()
    payload = json.loads(route.read_text(encoding="utf-8-sig"))
    if isinstance(payload, list):
        raw_steps = payload
    elif isinstance(payload, dict):
        raw_steps = payload.get("steps")
    else:
        raise ValueError("El plan debe ser un objeto con 'steps' o una lista de pasos.")
    return normalize_steps(raw_steps)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _artifact_path(project_dir: Path, raw_path: str) -> Path:
    route = Path(raw_path).expanduser()
    return route if route.is_absolute() else project_dir / route


def _expand_argument(value: str, context: dict[str, str]) -> str:
    text = value
    for key, replacement in context.items():
        text = text.replace("{" + key + "}", replacement)
    return text


def _default_runner(command: list[str], *, cwd: str) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, shell=False)


def _artifact_is_current(
    project_dir: Path,
    manifest: dict[str, Any],
    artifact_report: dict[str, dict[str, Any]],
    step: dict[str, Any],
) -> list[str]:
    """Devuelve los motivos por los que el paso debe repetirse."""
    reasons: list[str] = []
    for item in step["artifacts"]:
        if item["optional"]:
            continue
        route = _artifact_path(project_dir, item["path"])
        if not route.exists():
            reasons.append(f"falta el artefacto {item['path']}")
    stage = manifest.get("stages", {}).get(step["name"], {})
    recorded = stage.get("details", {}).get("artifacts", [])
    if isinstance(recorded, list):
        for name in recorded:
            status = artifact_report.get(name, {}).get("status")
            if status in {"missing", "changed"}:
                reasons.append(f"artefacto registrado {name} esta {status}")
    return reasons


def _register_artifacts(
    manifest: dict[str, Any],
    project_dir: Path,
    step: dict[str, Any],
) -> tuple[list[str], list[str]]:
    registered: list[str] = []
    missing: list[str] = []
    for item in step["artifacts"]:
        route = _artifact_path(project_dir, item["path"]).resolve()
        if not route.exists():
            if item["optional"]:
                continue
            missing.append(item["path"])
            continue
        name = item["name"]
        if not name:
            if _is_within(route, project_dir):
                relative = route.relative_to(project_dir.resolve()).as_posix()
            else:
                relative = route.as_posix()
            name = f"{step['name']}:{relative}"
        stored_path = str(route)
        if _is_within(route, project_dir):
            stored_path = str(route.relative_to(project_dir.resolve()))
        add_artifact(
            manifest,
            name,
            route,
            kind=item["kind"],
            hash_content=item["hash"],
        )
        manifest["artifacts"][name]["path"] = stored_path
        registered.append(name)
    return registered, missing


def run_pipeline(
    manifest_path: str | Path,
    steps: Any,
    *,
    dry_run: bool = False,
    force: bool = False,
    keep_going: bool = False,
    output: Callable[[str], None] = print,
    runner: Callable[..., Any] | None = None,
    process_checker: Callable[[], dict[str, Any]] | None = None,
    resource_checker: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Ejecuta pasos en orden, omitiendo los ya completados y vigentes."""
    route = _manifest_route(manifest_path)
    manifest = load_manifest(route)
    project_dir = route.parent.resolve()
    normalized = normalize_steps(steps)
    run = runner or _default_runner

    source = str(manifest.get("source", ""))
    source_path = Path(source).expanduser()
    if source and not source_path.is_absolute():
        source = str((project_dir / source_path).resolve())
    context = {
        "python": sys.executable,
        "project": str(project_dir),
        "repo": str(ROOT),
        "source": source,
    }

    artifact_report = inspect_artifacts(route, manifest)
    results: list[dict[str, Any]] = []
    failed = False

    for step in normalized:
        name = step["name"]
        stage = manifest.get("stages", {}).get(name, {})
        complete = (
            stage.get("status") == "done"
            and not _artifact_is_current(project_dir, manifest, artifact_report, step)
        )
        if complete and not force:
            message = f"[omitido] {name}: etapa completada y artefactos vigentes"
            output(message)
            results.append({"name": name, "action": "skip", "status": "done"})
            continue

        cwd = _artifact_path(project_dir, step["cwd"])
        command = [_expand_argument(part, context) for part in step["command"]]
        guard: dict[str, Any] | None = None
        if step["requires"]:
            guard = model_switch_check(
                step["requires"],
                processes=process_checker() if process_checker else None,
                resources=resource_checker() if resource_checker else None,
            )
            if not guard["allowed"]:
                reasons = "; ".join(guard["blockers"])
                output(f"[bloqueado] {name}: {reasons}")
                if not dry_run:
                    update_stage(
                        manifest,
                        name,
                        "failed",
                        details={
                            "blocked_by": guard["blockers"],
                            "requires": step["requires"],
                        },
                    )
                    save_manifest(route, manifest)
                failed = True
                results.append({
                    "name": name,
                    "action": "blocked",
                    "status": "failed",
                    "reasons": guard["blockers"],
                })
                if not keep_going:
                    break
                continue

        if dry_run:
            action = "run"
            reason = "forzado" if force else "pendiente, fallido o artefactos cambiados"
            if complete and force:
                reason = "forzado"
            output(f"[ejecutaria] {name}: {reason}")
            results.append({
                "name": name,
                "action": action,
                "status": "planned",
                "command": command,
                "requires": step["requires"],
                "reason": reason,
            })
            continue

        output(f"[ejecutando] {name}")
        update_stage(
            manifest,
            name,
            "running",
            details={
                "command": command,
                "requires": step["requires"] or None,
                "cwd": str(cwd),
            },
        )
        save_manifest(route, manifest)
        started = time.monotonic()
        try:
            completed = run(command, cwd=str(cwd))
            returncode = int(getattr(completed, "returncode", 1))
            error = None
        except OSError as exc:
            returncode = 1
            error = str(exc)
        duration = round(time.monotonic() - started, 3)

        if returncode != 0:
            details: dict[str, Any] = {
                "returncode": returncode,
                "duration_s": duration,
            }
            if error:
                details["error"] = error
            update_stage(manifest, name, "failed", details=details)
            save_manifest(route, manifest)
            output(f"[fallo] {name}: codigo {returncode}")
            failed = True
            results.append({
                "name": name,
                "action": "run",
                "status": "failed",
                "returncode": returncode,
                "duration_s": duration,
                "error": error,
            })
            if not keep_going:
                break
            continue

        registered, missing = _register_artifacts(manifest, project_dir, step)
        if missing:
            details = {
                "returncode": returncode,
                "duration_s": duration,
                "missing_artifacts": missing,
            }
            update_stage(manifest, name, "failed", details=details)
            save_manifest(route, manifest)
            output(f"[fallo] {name}: faltan artefactos {', '.join(missing)}")
            failed = True
            results.append({
                "name": name,
                "action": "run",
                "status": "failed",
                "returncode": returncode,
                "duration_s": duration,
                "missing_artifacts": missing,
            })
            if not keep_going:
                break
            continue

        update_stage(
            manifest,
            name,
            "done",
            details={
                "returncode": returncode,
                "duration_s": duration,
                "artifacts": registered,
                "missing_artifacts": [],
            },
        )
        save_manifest(route, manifest)
        artifact_report = inspect_artifacts(route, manifest)
        output(f"[ok] {name} ({duration:.2f} s)")
        results.append({
            "name": name,
            "action": "run",
            "status": "done",
            "returncode": returncode,
            "duration_s": duration,
            "artifacts": registered,
        })

    if dry_run:
        status = "blocked" if failed else "dry_run"
    else:
        status = "failed" if failed or manifest.get("status") == "failed" else "completed"
    return {
        "manifest": str(route),
        "status": status,
        "dry_run": dry_run,
        "steps": results,
    }


def default_steps(
    project_type: str,
    project_dir: str | Path,
    *,
    source: str | Path = "",
    audio_mode: str = "",
    escala: float | None = None,
    burn: bool = False,
    con_render: bool = False,
    salida: str = "video.mp4",
    voz: str = "Voz integrada",
    perfil: str = "Neutral",
) -> list[dict[str, Any]]:
    """Construye el plan por defecto segun el tipo de proyecto."""
    project = Path(project_dir).resolve()
    repo = ROOT
    steps: list[dict[str, Any]] = []
    if project_type == "manga":
        guion = project / "guion.json"
        lotes_dir = project / "lotes"
        lotes = sorted(lotes_dir.glob("*.json")) if lotes_dir.is_dir() else []
        cortes = project / "cortes.json"
        paneles = project / "paneles.json"
        if lotes and not guion.is_file():
            steps.append({
                "name": "fusionar_guion",
                "command": [
                    "{python}",
                    str(repo / "estudio-manga" / "herramientas" / "fusionar_guion.py"),
                    "--proyecto", "{project}",
                ],
                "artifacts": [{"path": "guion.json", "kind": "source"}],
            })
        if cortes.is_file() and not paneles.is_file():
            steps.append({
                "name": "paneles",
                "command": [
                    "{python}",
                    str(repo / "estudio-manga" / "herramientas" / "paneles.py"),
                    "--proyecto", "{project}",
                ],
                "artifacts": [
                    {"path": "paneles.json", "kind": "source"},
                    {"path": "clasificacion.json", "kind": "file"},
                ],
            })
        has_guion = guion.is_file() or bool(lotes)
        if has_guion:
            audio_command = [
                "{python}",
                str(repo / "estudio-manga" / "herramientas" / "audio.py"),
                "--proyecto", "{project}",
            ]
            if audio_mode:
                audio_command.extend(["--modo", audio_mode])
            steps.append({
                "name": "audio",
                "command": audio_command,
                "requires": "tts" if audio_mode == "chatterbox" else "",
                "artifacts": [
                    {"path": "build/timeline.json", "kind": "timeline"},
                    {"path": "build/voice/narracion.wav", "kind": "audio"},
                ],
            })
            if paneles.is_file() or cortes.is_file():
                steps.append({
                    "name": "assets",
                    "command": [
                        "{python}",
                        str(repo / "estudio-manga" / "pipeline" / "assets.py"),
                        "--proyecto", "{project}",
                    ],
                    "artifacts": [{"path": "build/paneles_meta.json", "kind": "file"}],
                })
                render_command = [
                    "{python}",
                    str(repo / "estudio-manga" / "pipeline" / "render.py"),
                    "--proyecto", "{project}",
                ]
                if escala is not None:
                    render_command.extend(["--escala", str(escala)])
                if burn:
                    render_command.append("--burn")
                steps.append({
                    "name": "render",
                    "command": render_command,
                    "artifacts": [{"path": "build/final", "kind": "output"}],
                })
        return steps
    if project_type == "video":
        historia = project / "historia.json"
        if historia.is_file():
            steps.append({
                "name": "generar",
                "command": [
                    "{python}",
                    str(repo / "estudio-video" / "generador" / "generar.py"),
                    "--historia", str(historia),
                    "--salida", str(project / "escena.py"),
                ],
                "artifacts": [{"path": "escena.py", "kind": "source"}],
            })
            if con_render:
                render_script = project / "render.ps1"
                steps.append({
                    "name": "render",
                    "command": [
                        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                        "-File", str(render_script), "-Salida", salida,
                    ],
                    "cwd": str(project),
                    "artifacts": [{"path": salida, "kind": "video"}],
                })
                steps.append({
                    "name": "qa",
                    "command": [
                        "{python}",
                        str(repo / "estudio-video" / "herramientas" / "verificar_mp4.py"),
                        str(project / salida),
                    ],
                    "artifacts": [],
                })
        return steps
    if project_type == "voice":
        guion_value = str(source or manifest_source_fallback(project))
        guion_path = Path(guion_value).expanduser()
        if not guion_path.is_absolute():
            guion_path = project / guion_path
        steps.append({
            "name": "tts",
            "command": [
                "{python}",
                str(repo / "voz-tts" / "batch_tts.py"),
                "--guion", str(guion_path),
                "--salida-dir", "{project}",
                "--voz", voz,
                "--perfil", perfil,
                "--reanudar",
            ],
            "requires": "tts",
            "artifacts": [],
        })
        return steps
    return steps


def manifest_source_fallback(project_dir: Path) -> Path:
    for name in ("guion.json", "guion.txt", "historia.json"):
        candidate = project_dir / name
        if candidate.is_file():
            return candidate
    return project_dir / "guion.json"


def _relative_or_absolute(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path.resolve())


def describe_steps(steps: list[dict[str, Any]]) -> str:
    lines = []
    for index, step in enumerate(steps, 1):
        requires = f" [requiere {step['requires']}]" if step.get("requires") else ""
        lines.append(
            f"{index}. {step['name']}{requires}: "
            + " ".join(step["command"])
        )
    return "\n".join(lines)


__all__ = [
    "ROOT",
    "default_steps",
    "describe_steps",
    "load_plan",
    "normalize_steps",
    "run_pipeline",
    "_relative_or_absolute",
    "_manifest_route",
    "_artifact_path",
    "_is_within",
    "_expand_argument",
    "_default_runner",
    "_artifact_is_current",
    "_register_artifacts",
    "os",
]
