# SPDX-License-Identifier: Apache-2.0

"""Store and render versioned regression reports."""

import json
from pathlib import Path

from .timing import ALPHA

VERSION = 1


def read_report(run_dir: str | Path) -> dict:
    """Read a saved report without executing any commands."""
    path = Path(run_dir) / "report.json"
    with path.open(encoding="utf-8") as stream:
        report = json.load(stream)
    if not isinstance(report, dict) or report.get("schema_version") != VERSION:
        raise ValueError(f"{path}: unsupported report schema")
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
    for phase, label, policy_key in (
        ("timed", "Measured", "pairs"),
        ("warmup", "Warm-up (excluded from verdict)", "warmup_pairs"),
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
        (pair["pair"], arm, pair[arm]["error"])
        for pair in metrics.get("pairs", [])
        for arm in ("reference", "candidate")
        if "error" in pair[arm]
    ]
    if source_errors:
        pair, arm, error = source_errors[0]
        lines.append(
            f"Metric source errors — {len(source_errors)}. First: timed pair {pair}, {arm}: {error}"
        )
        if metrics["pairs"][pair - 1][arm].get("extractor"):
            lines.append(f"Extractor logs — timed/{pair}/{arm}/metrics-extractor/")
    comparison = report["comparison"]
    if comparison["mode"] == "named":
        lines += ["", "Required output checks: " + ", ".join(comparison["checks"])]
    failed_checks = [
        pair for pair in comparison["pairs"] if pair["status"] in {"mismatch", "error"}
    ]
    if failed_checks:
        pair = next(
            (item for item in failed_checks if item["status"] == "error"),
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
            f"— timed pair {pair['pair']}, {location}: {details.get('status', pair['status'])}",
            f"Run artifacts — timed/{pair['pair']}/",
        ]
        if mode == "external":
            subdirectory = f"{name}/" if name is not None else ""
            lines.append(
                f"Validator logs — timed/{pair['pair']}/validator/{subdirectory}"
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


def save(run_dir: Path, report: dict) -> None:
    """Publish the JSON with an atomic rename, including after a partial run."""
    temporary = run_dir / ".report.json.tmp"
    temporary.write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    temporary.replace(run_dir / "report.json")
    (run_dir / "summary.md").write_text(render(report), encoding="utf-8")
