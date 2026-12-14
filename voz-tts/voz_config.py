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
    return config
