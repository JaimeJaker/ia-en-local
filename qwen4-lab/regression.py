#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Evaluación de regresión de Qwen4 por criterios y comparación de perfiles.

Solo usa la biblioteca estándar y el endpoint local de llama-server.

Ejemplos:
    python regression.py run --profile work --out results/regression-work.json
    python regression.py run --profile long --out results/regression-long.json
    python regression.py compare results/regression-work.json results/regression-long.json
    python regression.py compare base.json candidato.json --json

Cada caso de prompts.json define `checks`:
  - must_include_any: al menos una de las cadenas (sin distinguir mayúsculas/acentos)
  - must_include_all: todas las cadenas
  - must_include_groups: lista de grupos; cada grupo exige al menos una opción
  - must_not_include: ninguna de las cadenas
  - regex_all: todas las expresiones regulares (ignorando mayúsculas)
  - json_object / json_fields: objeto JSON válido y campos esperados
  - min_chars / max_chars: longitud mínima/máxima de la respuesta
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bench  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Evaluación por criterios
# ---------------------------------------------------------------------------
def normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value))
    without_accents = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_accents).strip().lower()


def _extract_json(answer: str) -> tuple[Any, str | None]:
    text = answer.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text), None
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(text[start:end + 1]), None
            except json.JSONDecodeError as exc:
                return None, f"JSON inválido: {exc}"
        return None, "no se encontró un objeto JSON"


def _json_value_matches(expected: Any, actual: Any) -> bool:
    if isinstance(expected, bool):
        return isinstance(actual, bool) and actual is expected
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        return (
            isinstance(actual, (int, float))
            and not isinstance(actual, bool)
            and math.isclose(float(expected), float(actual), rel_tol=1e-6, abs_tol=1e-6)
        )
    if isinstance(expected, str):
        return isinstance(actual, str) and normalize_text(expected) == normalize_text(actual)
    return expected == actual


def evaluate_answer(case: dict[str, Any], answer: str) -> dict[str, Any]:
    """Evalúa una respuesta con los criterios `checks` del caso."""
    checks = case.get("checks") or {}
    text = str(answer or "")
    normalized = normalize_text(text)
    results: list[dict[str, Any]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        results.append({"name": name, "passed": bool(passed), "detail": detail})

    if not isinstance(checks, dict) or not checks:
        return {"passed": False, "score": 0.0, "checks": [
            {"name": "criterios", "passed": False, "detail": "el caso no define checks"}
        ]}

    if "must_include_any" in checks:
        options = list(checks["must_include_any"])
        hits = [item for item in options if normalize_text(item) in normalized]
        add("must_include_any", bool(hits), f"coincide: {hits}" if hits else f"ninguna de {options}")

    if "must_include_all" in checks:
        required = list(checks["must_include_all"])
        missing = [item for item in required if normalize_text(item) not in normalized]
        add("must_include_all", not missing, f"faltan: {missing}" if missing else "todas presentes")

    if "must_include_groups" in checks:
        missing_groups = []
        for group in checks["must_include_groups"]:
            if not any(normalize_text(item) in normalized for item in group):
                missing_groups.append(list(group))
        add("must_include_groups", not missing_groups,
            f"grupos sin coincidencia: {missing_groups}" if missing_groups else "todos los grupos cubiertos")

    if "must_not_include" in checks:
        forbidden = list(checks["must_not_include"])
        found = [item for item in forbidden if normalize_text(item) in normalized]
        add("must_not_include", not found, f"encontrado: {found}" if found else "sin términos prohibidos")

    if "regex_all" in checks:
        patterns = list(checks["regex_all"])
        misses = []
        for pattern in patterns:
            try:
                if not re.search(pattern, text, re.IGNORECASE | re.DOTALL):
                    misses.append(pattern)
            except re.error as exc:
                misses.append(f"{pattern} (regex inválida: {exc})")
        add("regex_all", not misses, f"no cumplen: {misses}" if misses else "todos los patrones cumplen")

    if "json_object" in checks or "json_fields" in checks:
        payload, error = _extract_json(text)
        ok_object = error is None and isinstance(payload, dict)
        if "json_object" in checks:
            add("json_object", bool(checks["json_object"]) == ok_object, error or "objeto JSON válido")
        if "json_fields" in checks:
            expected_fields = checks["json_fields"]
            if not ok_object:
                add("json_fields", False, error or "la respuesta no es un objeto JSON")
            else:
                mismatches = []
                for key, expected in expected_fields.items():
                    if key not in payload:
                        mismatches.append(f"{key}: ausente")
                    elif not _json_value_matches(expected, payload[key]):
                        mismatches.append(f"{key}: {payload[key]!r} != {expected!r}")
                add("json_fields", not mismatches, "; ".join(mismatches) if mismatches else "campos correctos")

    if "min_chars" in checks:
        minimum = int(checks["min_chars"])
        length = len(text.strip())
        add("min_chars", length >= minimum, f"{length} caracteres (mínimo {minimum})")

    if "max_chars" in checks:
        maximum = int(checks["max_chars"])
        length = len(text.strip())
        add("max_chars", length <= maximum, f"{length} caracteres (máximo {maximum})")

    passed_count = sum(1 for item in results if item["passed"])
    score = passed_count / len(results) if results else 0.0
    return {
        "passed": bool(results) and passed_count == len(results),
        "score": round(score, 4),
        "checks": results,
    }


# ---------------------------------------------------------------------------
# Ejecución contra llama-server local
# ---------------------------------------------------------------------------
def run_suite(
    cases: list[dict[str, Any]],
    base: str,
    model: str,
    runs: int = 1,
    timeout: float = 900,
    max_tokens_override: int = 0,
    runner: Callable[[str, dict[str, Any], float], tuple[dict[str, Any], float]] | None = None,
    progress: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Ejecuta los casos y evalúa cada respuesta; `runner` permite pruebas sin red."""
    ask = runner or bench.chat_once
    results: dict[str, Any] = {}
    for case in cases:
        cid = case["id"]
        max_tokens = max_tokens_override or int(case.get("max_tokens", 256))
        payload = bench.build_payload(case, model, max_tokens)
        records: list[dict[str, Any]] = []
        for run_number in range(1, max(1, runs) + 1):
            body, wall = ask(base, payload, timeout)
            answer = bench.text_of(body) or ""
            evaluation = evaluate_answer(case, answer)
            records.append({
                "run": run_number,
                "wall_s": round(float(wall), 3),
                "passed": evaluation["passed"],
                "score": evaluation["score"],
                "checks": evaluation["checks"],
                "answer": answer[:4000],
            })
            progress(
                f"{cid} run {run_number}/{max(1, runs)}: "
                f"{'OK' if evaluation['passed'] else 'FALLO'} ({evaluation['score']:.0%})"
            )
        results[cid] = {
            "description": case.get("description", ""),
            "passed": all(item["passed"] for item in records),
            "score": round(sum(item["score"] for item in records) / len(records), 4),
            "latency_s_median": round(statistics.median([item["wall_s"] for item in records]), 3),
            "runs": records,
            "answer_sample": records[-1]["answer"][:600],
        }
    return results


def summarize(results: dict[str, Any]) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for item in results.values() if item.get("passed"))
    score = round(sum(float(item.get("score", 0.0)) for item in results.values()) / total, 4) if total else 0.0
    return {"cases": total, "passed": passed, "failed": total - passed, "score": score}


def build_report(
    results: dict[str, Any],
    *,
    base_url: str,
    model: str,
    profile: str = "",
    cases_count: int | None = None,
    runs: int = 1,
) -> dict[str, Any]:
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": base_url,
        "model": model,
        "profile": profile,
        "runs": runs,
        "cases_requested": cases_count if cases_count is not None else len(results),
        "summary": summarize(results),
        "results": results,
    }


# ---------------------------------------------------------------------------
# Comparación de perfiles / informes
# ---------------------------------------------------------------------------
def _results_of(report: Any) -> dict[str, Any]:
    if isinstance(report, dict) and isinstance(report.get("results"), dict):
        return report["results"]
    if isinstance(report, dict):
        return report
    raise ValueError("El informe debe ser un objeto JSON con 'results'.")


def compare_reports(baseline: dict[str, Any], candidate: dict[str, Any], tolerance: float = 0.0) -> dict[str, Any]:
    """Compara dos informes; marca regresiones si un caso empeora."""
    base_results = _results_of(baseline)
    cand_results = _results_of(candidate)
    base_ids, cand_ids = set(base_results), set(cand_results)
    common = sorted(base_ids & cand_ids)
    regressions: list[dict[str, Any]] = []
    improvements: list[dict[str, Any]] = []
    unchanged: list[str] = []
    rows: list[dict[str, Any]] = []
    latency_deltas: list[float] = []

    for cid in common:
        base = base_results[cid]
        cand = cand_results[cid]
        base_score = float(base.get("score", 0.0))
        cand_score = float(cand.get("score", 0.0))
        base_passed = bool(base.get("passed"))
        cand_passed = bool(cand.get("passed"))
        delta = round(cand_score - base_score, 4)
        row = {
            "case": cid,
            "baseline_passed": base_passed,
            "candidate_passed": cand_passed,
            "baseline_score": base_score,
            "candidate_score": cand_score,
            "score_delta": delta,
        }
        if base.get("latency_s_median") is not None and cand.get("latency_s_median") is not None:
            row["latency_delta_s"] = round(float(cand["latency_s_median"]) - float(base["latency_s_median"]), 3)
            latency_deltas.append(float(cand["latency_s_median"]) - float(base["latency_s_median"]))
        rows.append(row)
        if (base_passed and not cand_passed) or cand_score < base_score - tolerance:
            regressions.append(row)
        elif (cand_passed and not base_passed) or cand_score > base_score + tolerance:
            improvements.append(row)
        else:
            unchanged.append(cid)

    missing_in_candidate = sorted(base_ids - cand_ids)
    missing_in_baseline = sorted(cand_ids - base_ids)
    if missing_in_candidate:
        for cid in missing_in_candidate:
            base = base_results[cid]
            if base.get("passed"):
                regressions.append({
                    "case": cid,
                    "reason": "falta en el informe candidato",
                    "baseline_score": float(base.get("score", 0.0)),
                    "candidate_score": None,
                })
    base_summary = summarize(base_results)
    cand_summary = summarize(cand_results)
    verdict = "regression" if regressions else ("improvement" if improvements else "ok")
    return {
        "verdict": verdict,
        "ok": not regressions,
        "tolerance": tolerance,
        "baseline": {
            "profile": baseline.get("profile", "") if isinstance(baseline, dict) else "",
            "summary": base_summary,
        },
        "candidate": {
            "profile": candidate.get("profile", "") if isinstance(candidate, dict) else "",
            "summary": cand_summary,
        },
        "score_delta": round(cand_summary["score"] - base_summary["score"], 4),
        "latency_delta_median_s": round(statistics.median(latency_deltas), 3) if latency_deltas else None,
        "regressions": regressions,
        "improvements": improvements,
        "unchanged": unchanged,
        "missing_in_candidate": missing_in_candidate,
        "missing_in_baseline": missing_in_baseline,
        "cases": rows,
    }


def print_comparison(comparison: dict[str, Any]) -> None:
    print(f"Veredicto: {comparison['verdict']} (ok={comparison['ok']})")
    print(
        f"Baseline [{comparison['baseline']['profile'] or 'sin perfil'}]: "
        f"{comparison['baseline']['summary']['passed']}/{comparison['baseline']['summary']['cases']} "
        f"(score {comparison['baseline']['summary']['score']:.2%})"
    )
    print(
        f"Candidato [{comparison['candidate']['profile'] or 'sin perfil'}]: "
        f"{comparison['candidate']['summary']['passed']}/{comparison['candidate']['summary']['cases']} "
        f"(score {comparison['candidate']['summary']['score']:.2%})"
    )
    if comparison.get("latency_delta_median_s") is not None:
        print(f"Latencia mediana Δ: {comparison['latency_delta_median_s']:+.3f} s")
    for label, key in (("REGRESIONES", "regressions"), ("MEJORAS", "improvements")):
        items = comparison.get(key) or []
        print(f"\n{label}: {len(items)}")
        for item in items:
            print(
                f"  - {item.get('case')}: {item.get('baseline_score')} -> {item.get('candidate_score')}"
                + (f" ({item['reason']})" if item.get("reason") else "")
            )
    if comparison.get("missing_in_candidate"):
        print(f"Casos ausentes en candidato: {', '.join(comparison['missing_in_candidate'])}")
    if comparison.get("missing_in_baseline"):
        print(f"Casos nuevos en candidato: {', '.join(comparison['missing_in_baseline'])}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _filter_cases(cases: list[dict[str, Any]], wanted: str) -> list[dict[str, Any]]:
    if not wanted:
        return cases
    ids = {item.strip() for item in wanted.split(",") if item.strip()}
    selected = [case for case in cases if case["id"] in ids]
    if not selected:
        raise SystemExit("Ningún caso coincide con --cases")
    return selected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluación de regresión de Qwen4 local")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Ejecuta casos y guarda un informe con criterios")
    run_parser.add_argument("--base-url", default=bench.DEFAULT_BASE)
    run_parser.add_argument("--model", default="qwen4")
    run_parser.add_argument("--profile", default="")
    run_parser.add_argument("--prompts", default=str(HERE / "prompts.json"))
    run_parser.add_argument("--runs", type=int, default=1)
    run_parser.add_argument("--cases", default="")
    run_parser.add_argument("--max-tokens", type=int, default=0)
    run_parser.add_argument("--needle-tokens", type=int, default=0)
    run_parser.add_argument("--timeout", type=float, default=900)
    run_parser.add_argument("--out", default="")

    compare_parser = sub.add_parser("compare", help="Compara dos informes JSON")
    compare_parser.add_argument("baseline")
    compare_parser.add_argument("candidate")
    compare_parser.add_argument("--tolerance", type=float, default=0.0,
                                help="Diferencia mínima de score para considerarla cambio")
    compare_parser.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "run":
        base = args.base_url.rstrip("/")
        waited = bench.wait_health(base, timeout=args.timeout)
        print(f"Servidor listo tras {waited:.1f} s")
        cases = _filter_cases(bench.load_cases(Path(args.prompts), args.needle_tokens), args.cases)
        results = run_suite(
            cases, base, args.model, runs=max(1, args.runs), timeout=args.timeout,
            max_tokens_override=args.max_tokens,
        )
        report = build_report(
            results, base_url=base, model=args.model, profile=args.profile,
            cases_count=len(cases), runs=max(1, args.runs),
        )
        summary = report["summary"]
        print(f"\nResumen: {summary['passed']}/{summary['cases']} casos, score {summary['score']:.2%}")
        if args.out:
            out_path = Path(args.out)
        else:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            suffix = args.profile.strip() or args.model
            out_path = HERE / "results" / f"regression-{suffix}-{stamp}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Informe: {out_path}")
        return 0 if summary["failed"] == 0 else 1

    try:
        baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        candidate = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"No se pudieron leer los informes: {exc}", file=sys.stderr)
        return 1
    comparison = compare_reports(baseline, candidate, tolerance=args.tolerance)
    if args.json:
        print(json.dumps(comparison, indent=2, ensure_ascii=False))
    else:
        print_comparison(comparison)
    return 0 if comparison["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
