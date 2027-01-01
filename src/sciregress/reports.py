# SPDX-License-Identifier: Apache-2.0

"""Store and render versioned regression reports."""

import json
import math
from pathlib import Path

from .timing import ALPHA

VERSION = 1


def _unique_object(items: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


EXIT_CODES = {"passed": 0, "failed": 1, "inconclusive": 2, "error": 3}
ATTEMPT_STATUSES = {
    "ok",
    "launch_error",
    "interrupted",
    "timeout",
    "lingering_processes",
    "failed",
    "invalid_duration",
}
CHECK_STATUSES = {"match", "mismatch", "skipped", "error"}
TIMING_STATUSES = {"within_budget", "regressed", "inconclusive"}


def _field(record, key, expected, location):
    if (
        not isinstance(record, dict)
        or key not in record
        or type(record[key]) not in expected
    ):
        names = " or ".join(kind.__name__ for kind in expected)
        raise ValueError(f"{location}.{key}: expected {names}")
    return record[key]


def _timing_fields(timing, location, *, gated):
    allowed = TIMING_STATUSES if gated else TIMING_STATUSES | {"informational"}
    _status(timing, location, allowed)
    numeric = (int, float)
    keys = ["median_ratio"]
    if gated:
        keys += ["threshold", "p_below", "p_above"]
        for key in ("below", "above", "on_boundary"):
            _field(timing, key, (int,), location)
    for key in keys:
        if not math.isfinite(_field(timing, key, numeric, location)):
            raise ValueError(f"{location}.{key}: expected finite number")


def _status(record, location, allowed):
    status = _field(record, "status", (str,), location)
    if status not in allowed:
        raise ValueError(f"{location}.status: unknown value {status!r}")
    return status


def _check_fields(check, location):
    for detail in _field(check, "details", (list,), location):
        _field(detail, "status", (str,), location + ".details")
        for key in ("path", "detail"):
            if key in detail:
                _field(detail, key, (str,), location + ".details")
    return _status(check, location, CHECK_STATUSES)


def _validate_report(report):
    status = _field(report, "status", (str,), "report")
    if status not in EXIT_CODES and status != "running":
        raise ValueError(f"report.status: unknown verdict {status!r}")
    _field(report, "detail", (str, type(None)), "report")
    timing_policy = _field(report, "timing_policy", (dict,), "report")
    for key in ("pairs", "warmup_pairs"):
        _field(timing_policy, key, (int,), "timing_policy")
    for index, attempt in enumerate(_field(report, "attempts", (list,), "report")):
        location = f"report.attempts[{index}]"
        _field(attempt, "phase", (str,), location)
        if _status(attempt, location, ATTEMPT_STATUSES) != "ok":
            _field(attempt, "directory", (str,), location)

    comparison = _field(report, "comparison", (dict,), "report")
    _status(comparison, "comparison", CHECK_STATUSES | {"not_run"})
    named = _field(comparison, "mode", (str,), "comparison") == "named"
    checks = _field(comparison, "checks", (dict,), "comparison") if named else {}
    for pair_list in ("pairs", "warmup_pairs"):
        if pair_list == "warmup_pairs" and pair_list not in comparison:
            continue
        for pair in _field(comparison, pair_list, (list,), "comparison"):
            _field(pair, "pair", (int,), "comparison pair")
            pair_status = _status(pair, "comparison pair", CHECK_STATUSES)
            if named:
                results = _field(pair, "checks", (dict,), "comparison pair")
                statuses = set()
                for name, result in results.items():
                    _field(
                        checks.get(name), "mode", (str,), f"comparison.checks.{name}"
                    )
                    statuses.add(_check_fields(result, f"comparison pair.{name}"))
                if pair_status not in statuses:
                    raise ValueError(
                        "comparison pair: no check with the recorded status"
                    )
            else:
                _check_fields(pair, "comparison pair")

    gates = []
    if "metrics" in report:
        metrics = _field(report, "metrics", (dict,), "report")
        gates = _field(metrics, "gates", (list,), "metrics")
        for pair in _field(metrics, "pairs", (list,), "metrics"):
            _field(pair, "pair", (int,), "metric pair")
            for arm in ("reference", "candidate"):
                _field(pair, arm, (dict,), "metric pair")
        if gates:
            gate_status = _field(metrics, "gate_status", (str, type(None)), "metrics")
            if gate_status not in TIMING_STATUSES | {"error", None}:
                raise ValueError(f"metrics.gate_status: unknown value {gate_status!r}")
            verdicts = _field(metrics, "verdicts", (dict,), "metrics")
            for gate in gates:
                name = _field(gate, "name", (str,), "metric gate")
                _field(gate, "direction", (str,), "metric gate")
                if name in verdicts:
                    verdict = verdicts[name]
                    _field(verdict, "unit", (str,), "metric verdict")
                    evidence = _field(verdict, "evidence", (dict,), "metric verdict")
                    _timing_fields(evidence, "metric verdict.evidence", gated=True)
                    for key in ("p_regression_adjusted", "p_within_budget_adjusted"):
                        if not math.isfinite(
                            _field(verdict, key, (int, float), "metric verdict")
                        ):
                            raise ValueError(
                                f"metric verdict.{key}: expected finite number"
                            )
    timing = _field(report, "timing", (dict, type(None)), "report")
    if timing is not None:
        _timing_fields(timing, "timing", gated=not gates)
    if "artifacts" in report:
        artifacts = _field(report, "artifacts", (dict,), "report")
        _field(artifacts, "retention", (str,), "artifacts")
        for item in _field(artifacts, "cleanup", (list,), "artifacts"):
            status = _field(item, "status", (str,), "cleanup item")
            _field(item, "path", (str,), "cleanup item")
            if status == "error":
                _field(item, "detail", (str,), "cleanup item")


def read_report(run_dir: str | Path) -> dict:
    """Read and validate a saved report without executing any commands."""
    path = Path(run_dir) / "report.json"
    try:
        with path.open(encoding="utf-8") as stream:
            report = json.load(stream, object_pairs_hook=_unique_object)
        if _field(report, "schema_version", (int,), "report") != VERSION:
            raise ValueError("unsupported report schema")
        _validate_report(report)
    except (ValueError, OverflowError, RecursionError) as error:
        raise ValueError(f"{path}: {error}") from error
    return report


def render(report: dict) -> str:
    lines = [
        "# Sciregress",
        "",
        f"Verdict — **{report['status']}**",
        f"Numerical comparison — **{report['comparison']['status']}**",
    ]
    timing_policy = report["timing_policy"]
    attempts = report["attempts"]
    completed = [attempt for attempt in attempts if attempt["status"] == "ok"]
    warmup_label = (
        "Warm-up (excluded from timing)"
        if timing_policy.get("compare_warmups")
        else "Warm-up (excluded from verdict)"
    )
    for phase, label, policy_key in (
        ("timed", "Measured", "pairs"),
        ("warmup", warmup_label, "warmup_pairs"),
    ):
        commands = sum(attempt["phase"] == phase for attempt in completed)
        lines.append(
            f"{label} pairs completed — {commands // 2}/{timing_policy[policy_key]}"
        )
    metrics = report.get("metrics", {})
    explicit_gates = metrics.get("gates", [])
    if explicit_gates:
        gate_status = metrics["gate_status"] or "not_run"
        lines += ["", f"Performance gates — **{gate_status}**"]
        if timing := report["timing"]:
            lines.append(
                f"Command wall time median candidate/reference ratio — {timing['median_ratio']:.4f}"
            )
        for gate in explicit_gates:
            name = gate["name"]
            if verdict := metrics["verdicts"].get(name):
                evidence = verdict["evidence"]
                lines += [
                    f"- `{name}` ({verdict['unit']}) — **{evidence['status']}**. "
                    f"Median ratio {evidence['median_ratio']:.4f}, "
                    f"boundary {evidence['threshold']:.4f} ({gate['direction']} is better). "
                    f"Pairs below / at / above: {evidence['below']} / "
                    f"{evidence['on_boundary']} / {evidence['above']}. "
                    "Adjusted p-values for regression / within budget: "
                    f"{verdict['p_regression_adjusted']:.4g} / "
                    f"{verdict['p_within_budget_adjusted']:.4g}."
                ]
    elif timing := report["timing"]:
        lines += [
            f"Performance — **{timing['status']}**",
            "Metric — command wall time, from launch through exit",
            f"Median candidate/reference ratio — {timing['median_ratio']:.4f}",
            f"Slowdown boundary (candidate/reference) — {timing['threshold']:.4f}",
            f"Pairs below / at / above boundary — "
            f"{timing['below']} / {timing['on_boundary']} / {timing['above']}",
            f"One-sided p-values below / above — "
            f"{timing['p_below']:.4g} / {timing['p_above']:.4g}",
        ]
        if timing["status"] == "inconclusive":
            lines.append(
                f"Neither direction met the {ALPHA:.0%} significance threshold."
            )
    if reason := report["detail"]:
        lines += ["", reason]
    source_errors = [
        (pair["pair"], arm, pair[arm])
        for pair in metrics.get("pairs", [])
        for arm in ("reference", "candidate")
        if "error" in pair[arm]
    ]
    if source_errors:
        pair, arm, source = source_errors[0]
        lines.append(
            f"Metric source errors — {len(source_errors)}. First: timed pair {pair}, {arm}: {source['error']}"
        )
        if source.get("extractor"):
            lines.append(f"Extractor logs — timed/{pair}/{arm}/metrics-extractor/")
    comparison = report["comparison"]
    if comparison["mode"] == "named":
        lines += ["", "Required output checks: " + ", ".join(comparison["checks"])]
    failed_checks = [
        (phase, pair)
        for phase, records in (
            ("warmup", comparison.get("warmup_pairs", [])),
            ("timed", comparison["pairs"]),
        )
        for pair in records
        if pair["status"] in {"mismatch", "error"}
    ]
    if failed_checks:
        phase, pair = next(
            (item for item in failed_checks if item[1]["status"] == "error"),
            failed_checks[0],
        )
        check = pair
        mode = comparison["mode"]
        name = None
        if mode == "named":
            name, check = next(
                (name, check)
                for name, check in pair["checks"].items()
                if check["status"] == pair["status"]
            )
            mode = comparison["checks"][name]["mode"]
        details = next(
            (item for item in check["details"] if item["status"] != "match"), {}
        )
        location = details.get("path", mode)
        if name is not None:
            location = f"{name} ({location})"
        if member := details.get("array", details.get("dataset")):
            location += f" ({member})"
        if "step" in details:
            location += f", archive step {details['step']}"
        if field := details.get("field"):
            location += f", {field}"
        lines += [
            f"{'Output check error' if pair['status'] == 'error' else 'First failing output check'} "
            f"— {phase} pair {pair['pair']}, {location}: {details.get('status', pair['status'])}",
            f"Run artifacts — {phase}/{pair['pair']}/",
        ]
        if mode == "external":
            subdirectory = f"{name}/" if name is not None else ""
            lines.append(
                f"Validator logs — {phase}/{pair['pair']}/validator/{subdirectory}"
            )
        if detail := details.get("detail"):
            lines.append(detail)
    if attempts and attempts[-1]["status"] != "ok":
        failed = attempts[-1]
        lines.append(f"Command status — {failed['status']}")
        lines.append(f"Command logs — {failed['directory']}/")
    if artifacts := report.get("artifacts"):
        cleanup = artifacts["cleanup"]
        removed = sum(item["status"] == "removed" for item in cleanup)
        lines += [
            "",
            f"Artifact retention — {artifacts['retention']}. Work directories removed: {removed}.",
        ]
        for item in cleanup:
            if item["status"] == "error":
                lines.append(
                    f"Artifact cleanup warning — {item['path']}: {item['detail']}"
                )
            elif item["status"] == "pending":
                lines.append(f"Artifact cleanup interrupted — check {item['path']}")
    lines += ["", f"Commands recorded — {len(attempts)}", ""]
    return "\n".join(lines)


def _publish(path: Path, contents: str) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(contents, encoding="utf-8")
    temporary.replace(path)


def save(run_dir: Path, report: dict) -> None:
    """Publish the JSON and Markdown with atomic renames, including after a partial run."""
    _publish(
        run_dir / "report.json",
        json.dumps(report, indent=2, allow_nan=False) + "\n",
    )
    _publish(run_dir / "summary.md", render(report))
