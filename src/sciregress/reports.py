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
    if timing := report["timing"]:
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
    comparison = report["comparison"]
    failed_checks = [
        pair for pair in comparison["pairs"] if pair["status"] in {"mismatch", "error"}
    ]
    if failed_checks:
        pair = failed_checks[0]
        details = next(
            (item for item in pair["details"] if item["status"] != "match"), {}
        )
        location = details.get("path", comparison["mode"])
        if "array" in details:
            location += f" ({details['array']})"
        lines += [
            f"First failing output check — timed pair {pair['pair']}, "
            f"{location}: {details.get('status', pair['status'])}",
            f"Run artifacts — timed/{pair['pair']}/",
        ]
        if comparison["mode"] == "external":
            lines.append(f"Validator logs — timed/{pair['pair']}/validator/")
        if detail := details.get("detail"):
            lines.append(detail)
    if attempts and attempts[-1]["status"] != "ok":
        failed = attempts[-1]
        lines.append(f"Command status — {failed['status']}")
        lines.append(f"Command logs — {failed['directory']}/")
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
