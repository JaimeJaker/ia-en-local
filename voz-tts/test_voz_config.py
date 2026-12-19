from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import voz_config


class VoiceConfigTests(unittest.TestCase):
    def test_foreground_launcher_resolves_app_path_before_invoking_python(self) -> None:
        launcher = Path(__file__).with_name("GeneradorDeVoz.ps1").read_text(encoding="utf-8")
        self.assertIn("$AppPath = Join-Path $ProjectDir 'app.py'", launcher)
        self.assertIn("Test-Path -LiteralPath $AppPath", launcher)
        self.assertIn("& $PythonExe -u -B $AppPath", launcher)

    def test_package_script_includes_complete_files_and_excludes_local_data(self) -> None:
        script = Path(__file__).with_name("crear_paquete.ps1").read_text(encoding="utf-8-sig")
        for required in (
            "batch_tts.py", "tts_engine.py", "ui_styles.py", "voice_store.py",
            "test_batch_tts.py", "test_voz_config.py", "compile_exe.ps1",
            "CrearAccesoDirecto.ps1", "crear_icono.py",
            "guard_model.ps1", "estudio_local.py",
        ):
            self.assertIn(f"'{required}'", script)
        self.assertNotIn("'config.local.json'", script)
        self.assertNotIn("'preferencias.json'", script)
        self.assertNotIn("'voces'", script)
        self.assertNotIn("'salidas'", script)
        self.assertIn("compartido", script)
        self.assertIn("Compress-Archive", script)

    def test_local_config_and_environment_overrides_are_resolved(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config_path = root / "config.json"
            config_path.write_text(
                json.dumps({
                    "project_dir": ".",
                    "model_dir": "default-model",
                    "cache_dir": "default-cache",
                    "venv_dir": ".venv",
                    "server_port": 7860,
                }),
                encoding="utf-8",
            )
            (root / "config.local.json").write_text(
                json.dumps({"model_dir": "private-model", "cache_dir": "private-cache"}),
                encoding="utf-8",
            )
            environment_project = root / "environment-project"
            environment_cache = root / "environment-cache"
            environment_project.mkdir()
            environment_cache.mkdir()

            with (
                patch.object(voz_config, "CONFIG_PATH", config_path),
                patch.dict(os.environ, {
                    "VOZ_PROJECT_DIR": str(environment_project),
                    "VOZ_CACHE_DIR": str(environment_cache),
                }),
            ):
                config = voz_config.load_config()

        self.assertEqual(config["project_dir"], str(environment_project.resolve()))
        self.assertEqual(config["model_dir"], str((root / "private-model").resolve()))
        self.assertEqual(config["cache_dir"], str(environment_cache.resolve()))
        self.assertEqual(config["venv_dir"], str((root / ".venv").resolve()))

    def test_invalid_local_config_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config_path = root / "config.json"
            config_path.write_text('{"project_dir": "."}', encoding="utf-8")
            (root / "config.local.json").write_text("[]", encoding="utf-8")
            with patch.object(voz_config, "CONFIG_PATH", config_path):
                with self.assertRaisesRegex(ValueError, "config.local.json"):
                    voz_config.load_config()


if __name__ == "__main__":
    unittest.main()
