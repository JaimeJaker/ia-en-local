"""Carga de configuración central con reemplazos por variables de entorno."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


CONFIG_PATH = Path(__file__).resolve().with_name("config.json")


def load_config() -> dict[str, Any]:
    with CONFIG_PATH.open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    if not isinstance(config, dict):
        raise ValueError(f"La configuración debe ser un objeto JSON: {CONFIG_PATH}")

    local_config_path = CONFIG_PATH.with_name("config.local.json")
    if local_config_path.is_file():
        with local_config_path.open("r", encoding="utf-8") as handle:
            local_config = json.load(handle)
        if not isinstance(local_config, dict):
            raise ValueError(
                f"La configuración local debe ser un objeto JSON: {local_config_path}"
            )
        config.update(local_config)

    overrides = {
        "project_dir": os.environ.get("VOZ_PROJECT_DIR"),
        "model_dir": os.environ.get("VOZ_MODEL_DIR"),
        "cache_dir": os.environ.get("VOZ_CACHE_DIR"),
        "venv_dir": os.environ.get("VOZ_VENV_DIR"),
    }
    for key, value in overrides.items():
        if value:
            config[key] = value
    for key in ("server_port", "preview_port", "output_retention_count"):
        env_key = "VOZ_" + key.upper()
        if os.environ.get(env_key):
            config[key] = int(os.environ[env_key])
    for key in ("gpu_load_min_gib", "gpu_keep_min_gib", "lufs_target"):
        env_key = "VOZ_" + key.upper()
        if os.environ.get(env_key):
            config[key] = float(os.environ[env_key])

    defaults = {
        "project_dir": ".",
        "model_dir": "%LOCALAPPDATA%/voz-tts/models",
        "cache_dir": "%LOCALAPPDATA%/voz-tts/cache",
        "venv_dir": ".venv",
    }
    for key, default in defaults.items():
        value = config.get(key) or default
        expanded = os.path.expandvars(os.path.expanduser(str(value)))
        path = Path(expanded)
        if not path.is_absolute():
            path = CONFIG_PATH.parent / path
        config[key] = str(path.resolve())
    return config
