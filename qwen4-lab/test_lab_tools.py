#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pruebas unitarias de las utilidades de qwen4-lab (sin red ni llama-server)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import agent
import bench
import chat
import opencode_proxy
import regression
import tune
import vision_test

HERE = Path(__file__).resolve().parent


class ChatHistoryTests(unittest.TestCase):
    def test_trim_history_removes_oldest_pairs(self) -> None:
        history = [
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "a1"},
            {"role": "user", "content": "u2"},
            {"role": "assistant", "content": "a2"},
        ]
        removed = chat.trim_history(history, budget=1)
        self.assertEqual(removed, 2)
        self.assertEqual(history[0]["content"], "u2")

    def test_trim_history_keeps_short_history(self) -> None:
        history = [{"role": "user", "content": "hola"}]
        self.assertEqual(chat.trim_history(history, budget=1), 0)
        self.assertEqual(len(history), 1)


class BenchTests(unittest.TestCase):
    def test_expand_case_inserts_needle_and_keeps_target(self) -> None:
        case = {
            "id": "needle",
            "type": "needle",
            "target_chars": 2000,
            "needle": "DATO CLAVE: X-1.",
        }
        expanded = bench.expand_case(case)
        text = expanded["messages"][0]["content"]
        self.assertIn("DATO CLAVE: X-1.", text)
        self.assertIn("Pregunta:", text)
        self.assertGreaterEqual(len(text), 2000)

    def test_load_cases_reads_all_prompt_cases(self) -> None:
        cases = bench.load_cases(HERE / "prompts.json")
        self.assertEqual(len(cases), 6)
        short = bench.build_payload(cases[0], "qwen4", 100)
        self.assertTrue(short["chat_template_kwargs"]["preserve_thinking"] is False)
        self.assertFalse(short["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(short["max_tokens"], 100)

    def test_extract_metrics_prefers_engine_timings_and_falls_back(self) -> None:
        body = {
            "timings": {
                "predicted_n": 40,
                "prompt_n": 100,
                "predicted_per_second": 25.5,
                "prompt_per_second": 120.0,
            }
        }
        metrics = bench.extract_metrics(body, wall=2.0, ttft=0.5)
        self.assertEqual(metrics["completion_tokens"], 40)
        self.assertEqual(metrics["decode_tps"], 25.5)
        self.assertEqual(metrics["prefill_tps"], 120.0)

        fallback = bench.extract_metrics({"usage": {"completion_tokens": 20, "prompt_tokens": 10}},
                                         wall=2.0, ttft=0.5)
        self.assertAlmostEqual(fallback["decode_tps"], 20 / 1.5, places=1)
        self.assertEqual(fallback["prefill_tps"], 20.0)


class RegressionTests(unittest.TestCase):
    def test_prompt_cases_define_checks(self) -> None:
        cases = bench.load_cases(HERE / "prompts.json")
        self.assertEqual(len(cases), 6)
        for case in cases:
            self.assertTrue(case.get("checks"), case["id"])

    def test_json_and_needle_criteria(self) -> None:
        cases = {case["id"]: case for case in bench.load_cases(HERE / "prompts.json")}
        good = regression.evaluate_answer(
            cases["tool_call"],
            '{"ciudad":"sevilla","temperatura_c":28,"unidad":"c","lluvia":false}',
        )
        self.assertTrue(good["passed"], good)
        self.assertEqual(good["score"], 1.0)
        bad = regression.evaluate_answer(
            cases["tool_call"],
            '{"ciudad":"Sevilla","temperatura_c":30,"unidad":"C","lluvia":true}',
        )
        self.assertFalse(bad["passed"])
        self.assertIn("temperatura_c", str(bad["checks"]))

        needle = regression.evaluate_answer(cases["contexto_8k"], "TORNADO-47-XY")
        self.assertTrue(needle["passed"], needle)
        wrong = regression.evaluate_answer(cases["contexto_8k"], "No aparece en el documento.")
        self.assertFalse(wrong["passed"])

    def test_groups_regex_and_length_criteria(self) -> None:
        cases = {case["id"]: case for case in bench.load_cases(HERE / "prompts.json")}
        code = (
            "def merge_intervals(intervals):\n"
            "    return merged\n"
            "assert merge_intervals([(1, 3), (2, 5)]) == [(1, 5)]\n"
            "assert merge_intervals([]) == []\n"
            "assert merge_intervals([(1, 2)]) == [(1, 2)]\n"
            + "x" * 120
        )
        self.assertTrue(regression.evaluate_answer(cases["codigo"], code)["passed"])
        reasoning = "El segundo tren tarda 6 horas en alcanzar al primero a 720 km de A. " + "cálculo " * 10
        self.assertTrue(regression.evaluate_answer(cases["razonamiento"], reasoning)["passed"])
        summary = (
            "1. Plazo de cancelación sin coste: catorce días. "
            "2. Respuesta a incidencias críticas: menos de cuatro horas. "
            "3. Duración inicial: doce meses prorrogable hasta tres años. " + "detalle " * 10
        )
        self.assertTrue(regression.evaluate_answer(cases["resumen"], summary)["passed"])
        self.assertFalse(regression.evaluate_answer(cases["chat_es"], "MoE")["passed"])

    def test_run_suite_and_report_without_network(self) -> None:
        cases = [case for case in bench.load_cases(HERE / "prompts.json") if case["id"] == "contexto_8k"]

        def fake_chat(base, payload, timeout=900):
            self.assertEqual(base, "http://127.0.0.1:8080")
            return {"choices": [{"message": {"content": "TORNADO-47-XY"}}]}, 1.25

        results = regression.run_suite(
            cases, "http://127.0.0.1:8080", "qwen4", runs=2,
            runner=fake_chat, progress=lambda _message: None,
        )
        self.assertTrue(results["contexto_8k"]["passed"])
        self.assertEqual(results["contexto_8k"]["latency_s_median"], 1.25)
        self.assertEqual(len(results["contexto_8k"]["runs"]), 2)
        report = regression.build_report(
            results, base_url="http://127.0.0.1:8080", model="qwen4", profile="work", runs=2
        )
        self.assertEqual(report["summary"], {"cases": 1, "passed": 1, "failed": 0, "score": 1.0})

    def test_compare_reports_detects_regressions_and_improvements(self) -> None:
        baseline = {
            "profile": "work",
            "results": {
                "a": {"passed": True, "score": 1.0, "latency_s_median": 2.0},
                "b": {"passed": False, "score": 0.5, "latency_s_median": 3.0},
                "c": {"passed": True, "score": 1.0, "latency_s_median": 1.0},
            },
        }
        candidate = {
            "profile": "long",
            "results": {
                "a": {"passed": False, "score": 0.5, "latency_s_median": 2.5},
                "b": {"passed": True, "score": 1.0, "latency_s_median": 3.5},
                "c": {"passed": True, "score": 1.0, "latency_s_median": 1.5},
            },
        }
        comparison = regression.compare_reports(baseline, candidate)
        self.assertEqual(comparison["verdict"], "regression")
        self.assertFalse(comparison["ok"])
        self.assertEqual([item["case"] for item in comparison["regressions"]], ["a"])
        self.assertEqual([item["case"] for item in comparison["improvements"]], ["b"])
        self.assertEqual(comparison["latency_delta_median_s"], 0.5)
        self.assertIn("c", comparison["unchanged"])

        same = regression.compare_reports(baseline, baseline)
        self.assertEqual(same["verdict"], "ok")
        self.assertTrue(same["ok"])
        self.assertEqual(same["latency_delta_median_s"], 0.0)

    def test_compare_cli_writes_json_and_returns_status(self) -> None:
        base = {"profile": "work", "results": {"a": {"passed": True, "score": 1.0}}}
        cand = {"profile": "work", "results": {"a": {"passed": True, "score": 1.0}}}
        bad = {"profile": "long", "results": {"a": {"passed": False, "score": 0.0}}}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            paths = []
            for name, payload in (("base.json", base), ("cand.json", cand), ("bad.json", bad)):
                path = root / name
                path.write_text(json.dumps(payload), encoding="utf-8")
                paths.append(path)
            with patch("builtins.print") as printed:
                self.assertEqual(regression.main(["compare", str(paths[0]), str(paths[1]), "--json"]), 0)
                output = json.loads(printed.call_args.args[0])
            self.assertTrue(output["ok"])
            with patch("builtins.print"):
                self.assertEqual(regression.main(["compare", str(paths[0]), str(paths[2])]), 1)


class AgentToolsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "sub").mkdir()
        (self.root / "notas.txt").write_text("linea uno\nalfa dos\nlinea tres\n", encoding="utf-8")
        (self.root / "sub" / "codigo.py").write_text("def suma(a, b):\n    return a + b\n", encoding="utf-8")
        self.agent = agent.Agent("http://127.0.0.1:9", "qwen4", self.root, "off", 0.7, 128, quiet=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_read_with_range_numbers_lines(self) -> None:
        result = self.agent.run("leer_archivo", {"ruta": "notas.txt", "inicio": 2, "limite": 1})
        self.assertIn("2: alfa dos", result)
        self.assertIn("(3 lineas)", result)

    def test_grep_filters_by_include(self) -> None:
        result = self.agent.run("buscar_texto", {"patron": r"def \w+", "include": "*.py"})
        self.assertIn("sub/codigo.py:1", result)
        result = self.agent.run("buscar_texto", {"patron": "alfa", "include": "*.py"})
        self.assertIn("Sin coincidencias", result)

    def test_list_is_recursive_and_skips_nothing_relevant(self) -> None:
        result = self.agent.run("listar_directorio", {"ruta": ".", "recursivo": True})
        self.assertIn("notas.txt", result)
        self.assertIn("sub/codigo.py", result)

    def test_write_asks_permission_by_default(self) -> None:
        with patch.object(self.agent, "confirm", return_value=False) as confirm:
            result = self.agent.run("escribir_archivo", {"ruta": "nuevo.txt", "contenido": "x"})
        confirm.assert_called_once()
        self.assertIn("CANCELADO", result)
        self.assertFalse((self.root / "nuevo.txt").exists())

    def test_write_creates_file_when_allowed(self) -> None:
        self.agent.session_allowed.add("write")
        result = self.agent.run("escribir_archivo", {"ruta": "sub/nuevo.txt", "contenido": "hola"})
        self.assertIn("OK:", result)
        self.assertEqual((self.root / "sub" / "nuevo.txt").read_text(encoding="utf-8"), "hola")

    def test_external_tools_are_disabled_until_session_opt_in(self) -> None:
        requests = [
            ("buscar_web", {"consulta": "consulta"}),
            ("abrir_url", {"url": "https://example.com"}),
            ("clima", {"lugar": "Madrid"}),
        ]
        with patch.object(agent, "http_text") as http_text, patch.object(agent, "http_json") as http_json:
            for name, args in requests:
                result = self.agent.run(name, args)
                self.assertIn("ACCESO EXTERNO DESHABILITADO", result)

        http_text.assert_not_called()
        http_json.assert_not_called()

    def test_external_tools_work_after_session_opt_in(self) -> None:
        self.agent.session_allowed.add("web")
        with patch.object(agent, "http_text", return_value="<p>contenido local de prueba</p>") as http_text:
            result = self.agent.run("abrir_url", {"url": "https://example.com"})

        self.assertIn("contenido local de prueba", result)
        http_text.assert_called_once()

    def test_trim_keeps_system_and_latest_user_turn(self) -> None:
        self.agent.messages += [
            {"role": "user", "content": "u1"},
            {"role": "assistant", "content": "a1"},
            {"role": "user", "content": "u2"},
            {"role": "assistant", "content": "a2"},
        ]
        self.agent.trim(budget_chars=1)
        self.assertEqual(self.agent.messages[0]["role"], "system")
        self.assertEqual(self.agent.messages[1]["content"], "u2")
        self.assertEqual(len(self.agent.messages), 3)


class TuneTests(unittest.TestCase):
    def test_machine_paths_merge_local_overrides_with_example(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "paths.example.json").write_text(
                json.dumps({"llama_server_exe": "", "qwen_model_dir": "default-model"}),
                encoding="utf-8",
            )
            (root / "paths.local.json").write_text(
                json.dumps({"llama_server_exe": "local-server"}),
                encoding="utf-8",
            )
            with patch.object(tune, "ROOT", root):
                paths = tune.machine_paths()

        self.assertEqual(paths["llama_server_exe"], "local-server")
        self.assertEqual(paths["qwen_model_dir"], "default-model")

    def test_machine_paths_reports_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "paths.local.json").write_text("{", encoding="utf-8")
            with patch.object(tune, "ROOT", root):
                with self.assertRaisesRegex(SystemExit, "No se pudo leer"):
                    tune.machine_paths()

    def test_cache_suite_includes_baseline_and_values(self) -> None:
        configs = tune.suites("cache", 2048, [1024, 2048])
        names = [c["name"] for c in configs]
        self.assertEqual(names, ["baseline_ncmoe36", "cache_1024", "cache_2048"])
        self.assertEqual(configs[0]["ncmoe"], 36)
        self.assertEqual(configs[0]["cache"], 0)
        self.assertEqual(configs[1]["cache"], 1024)

    def test_build_command_delegates_to_run_server_with_overrides(self) -> None:
        cfg = tune.base_cfg(
            name="prueba", cache=1234, ncmoe=0, mtp=1, ctx=16384,
            batch=512, ubatch=256, threads=8, share=0.95,
            ctk="q4_0", ctv="q4_0", cache_reuse=0,
        )
        cmd = tune.build_command(
            r"C:\llama\llama-server.exe", r"C:\modelos\modelo.gguf", cfg
        )
        self.assertTrue(cmd[cmd.index("-File") + 1].endswith("run_server.ps1"))
        self.assertEqual(cmd[cmd.index("-Model") + 1], r"C:\modelos\modelo.gguf")
        self.assertEqual(cmd[cmd.index("-Port") + 1], "8090")
        self.assertEqual(cmd[cmd.index("-Ctx") + 1], "16384")
        self.assertEqual(cmd[cmd.index("-Ctk") + 1], "q4_0")
        self.assertEqual(cmd[cmd.index("-MoeCache") + 1], "1234")
        self.assertEqual(cmd[cmd.index("-Mtp") + 1], "1")
        self.assertEqual(cmd[cmd.index("-CacheReuse") + 1], "0")
        self.assertIn("-NoVision", cmd)

    def test_vision_flag_omits_no_vision(self) -> None:
        cfg = tune.base_cfg(vision=True)
        cmd = tune.build_command("server.exe", "model.gguf", cfg)
        self.assertNotIn("-NoVision", cmd)


class ProxyPureTests(unittest.TestCase):
    def test_non_chat_path_is_forwarded_untouched(self) -> None:
        body = b'{"max_tokens": 999999}'
        self.assertIs(opencode_proxy.normalize_chat_request_body("/v1/embeddings", body), body)

    def test_invalid_json_is_forwarded_untouched(self) -> None:
        body = b"not json"
        self.assertIs(opencode_proxy.normalize_chat_request_body("/v1/chat/completions", body), body)

    def test_nested_image_detection(self) -> None:
        body = json.dumps({"messages": [{"role": "user", "content": [
            {"type": "text", "text": "x"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}},
        ]}]}).encode()
        self.assertTrue(opencode_proxy.chat_request_needs_vision(body))
        self.assertFalse(opencode_proxy.chat_request_needs_vision(None))


class VisionTests(unittest.TestCase):
    def test_make_png_has_png_signature(self) -> None:
        data = vision_test.make_png()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(data), 100)


if __name__ == "__main__":
    unittest.main()
