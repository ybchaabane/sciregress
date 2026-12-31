# SPDX-License-Identifier: Apache-2.0

"""Render a self-contained, script-free view of a saved report."""

import json
import math
import os
import re
import stat
from html import escape
from pathlib import Path

from .reports import EXIT_CODES, render

MAX_LOGS = 24
LOG_BYTES = 4096

STYLE = """
html { color-scheme: light dark; font: 1rem/1.5 system-ui,sans-serif; }
body { max-width: 76rem; margin: auto; padding: 1rem; }
h1,h2,h3 { line-height: 1.15; }
.table { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; }
th,td { border-bottom: 1px solid GrayText; padding: .3rem .6rem; text-align: left; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; }
summary { cursor: pointer; }
.distribution { position: relative; height: 4rem; border: 1px solid GrayText; margin: .5rem; }
.point { position: absolute; width: .45rem; height: .45rem; border-radius: 50%;
         background: currentColor; transform: translate(-50%,-50%); }
.boundary { position: absolute; height: 100%; border-left: 2px dashed GrayText; }
"""


def _text(value):
    return escape(str(value), quote=True)


def _table(caption, headings, rows):
    header = "".join(f'<th scope="col">{_text(value)}</th>' for value in headings)
    body = "".join(
        "<tr>" + "".join(f"<td>{_text(value)}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return (
        f'<div class="table"><table><caption>{_text(caption)}</caption>'
        f"<thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def _positive_number(value):
    return type(value) in (int, float) and 0 < value <= float.fromhex(
        "0x1.fffffffffffffp+1023"
    )


def _distribution(label, timing):
    values = timing.get("ratios", [])
    if not isinstance(values, (tuple, list)) or not values:
        return ""
    if not all(map(_positive_number, values)):
        return ""
    threshold = timing.get("threshold")
    points = [math.log2(value) for value in values]
    boundary = math.log2(threshold) if _positive_number(threshold) else None
    limits = points + ([boundary] if boundary is not None else [])
    low, high = min(limits), max(limits)
    low, high = low - 0.1, high + 0.1

    def position(log_ratio):
        return 2 + 96 * (log_ratio - low) / (high - low)

    marks = [
        f'<span class="point" style="left:{position(point):.3f}%;top:{15 + 14 * (i % 6)}%"></span>'
        for i, point in enumerate(points)
    ]
    if boundary is not None:
        marks.append(
            f'<span class="boundary" style="left:{position(boundary):.3f}%"></span>'
        )
    description = (
        f"{len(values)} paired candidate/reference ratios on a logarithmic axis. "
        f"Observed range {min(values):.6g} to {max(values):.6g}."
    )
    if boundary is not None:
        description += f" Dashed budget boundary at {threshold:.6g}."
    return (
        f"<section><h3>{_text(label)}</h3><p>{_text(description)}</p>"
        f'<div class="distribution" aria-hidden="true">{"".join(marks)}</div>'
        + _table(
            "Paired ratios",
            ("Measured pair", "Candidate / reference"),
            ((i, f"{value:.8g}") for i, value in enumerate(values, 1)),
        )
        + "</section>"
    )


def _comparison_rows(comparison):
    for phase, key in (("Measured", "pairs"), ("Warm-up", "warmup_pairs")):
        for pair in comparison.get(key, []):
            checks = (
                pair["checks"]
                if comparison["mode"] == "named"
                else {comparison["mode"]: pair}
            )
            for name, result in checks.items():
                details = "; ".join(
                    " · ".join(f"{key}={value}" for key, value in detail.items())
                    for detail in result["details"]
                )
                yield phase, pair["pair"], name, result["status"], details or "—"


def log_candidates(report):
    """Derive known log locations from saved attempts and validator results."""
    candidates = []
    for attempt in report["attempts"]:
        phase, pair, arm = (attempt.get(key) for key in ("phase", "pair", "arm"))
        if (
            phase in ("warmup", "timed")
            and type(pair) is int
            and pair > 0
            and arm in ("reference", "candidate")
        ):
            candidates.append((attempt["status"] == "ok", Path(phase, str(pair), arm)))
    for phase, key in (("warmup", "warmup_pairs"), ("timed", "pairs")):
        comparison = report["comparison"]
        for pair in comparison.get(key, []):
            folder = Path(phase, str(pair["pair"]), "validator")
            if comparison["mode"] == "external":
                candidates.append((pair["status"] == "match", folder))
            if comparison["mode"] == "named":
                for name, check in pair["checks"].items():
                    if (
                        re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name)
                        and comparison["checks"][name]["mode"] == "external"
                    ):
                        candidates.append((check["status"] == "match", folder / name))
    for pair in report.get("metrics", {}).get("pairs", []):
        for arm in ("reference", "candidate"):
            if pair[arm].get("extractor"):
                candidates.append(
                    (
                        "error" not in pair[arm],
                        Path("timed", str(pair["pair"]), arm, "metrics-extractor"),
                    )
                )
    for _, folder in sorted(candidates, key=lambda item: item[0]):
        yield from (folder / "stderr.log", folder / "stdout.log")


def _preview(run_dir, relative):
    # Open only normal files under the run, without blocking on pipes.
    path = run_dir / relative
    try:
        if not path.resolve(strict=True).is_relative_to(run_dir):
            return ""
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return ""
            data = stream.read(LOG_BYTES + 1)
    except (OSError, RuntimeError):
        return ""
    return data[:LOG_BYTES].decode("utf-8", errors="replace") + (
        "\n[preview truncated]" if len(data) > LOG_BYTES else ""
    )


def _logs(run_dir, report):
    root = Path(run_dir).resolve()
    logs = []
    for path in log_candidates(report):
        if content := _preview(root, path):
            logs.append(
                f"<details><summary>{_text(path)}</summary><pre>{_text(content)}</pre></details>"
            )
            if len(logs) >= MAX_LOGS:
                break
    return (
        "".join(logs) or "<p>No nonempty logs were available in the run directory.</p>"
    )


def render_html(report: dict, run_dir: str | Path) -> str:
    """Render a validated saved report and bounded local log previews."""
    status = report["status"]
    comparison = report["comparison"]
    metrics = report.get("metrics", {})
    plots = _distribution("Whole-command wall time", report["timing"] or {})
    gates = metrics.get("verdicts", {})
    if not isinstance(gates, dict):
        gates = {}
    for metric in metrics.get("gates", []):
        name = metric["name"]
        if name != "wall_time" and name in gates:
            plots += _distribution(name, gates[name]["evidence"])
    attempts = _table(
        "Command attempts",
        ("Phase", "Pair", "Arm", "Status", "Elapsed seconds", "Return code", "Detail"),
        (
            (
                attempt["phase"],
                attempt.get("pair", "—"),
                attempt.get("arm", "—"),
                attempt["status"],
                f"{duration / 1e9:.8g}"
                if _positive_number(duration := attempt.get("elapsed_ns"))
                else "—",
                attempt.get("returncode", "—"),
                attempt.get("detail") or "—",
            )
            for attempt in report["attempts"]
        ),
    )
    comparisons = _table(
        "Saved comparisons",
        ("Phase", "Pair", "Check", "Outcome", "Details"),
        _comparison_rows(comparison),
    )
    provenance = _text(json.dumps(report.get("provenance", {}), indent=2))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Sciregress report</title><style>{STYLE}</style></head>
<body><main><h1>Sciregress report</h1>
<p>Saved verdict <strong>{_text(status)}</strong> · exit {EXIT_CODES.get(status, 3)} · comparison <strong>{_text(comparison["status"])}</strong></p>
<section><h2>Saved verdict and performance budgets</h2><pre>{_text(render(report))}</pre></section>
<section><h2>Timing distributions</h2>{plots or "<p>No paired timing distribution was saved.</p>"}</section>
<section><h2>Numerical comparisons and validation</h2>{comparisons}</section>
<section><h2>Execution</h2>{attempts}</section>
<section><h2>Provenance</h2><pre>{provenance if provenance != "{}" else "Unavailable in this report."}</pre></section>
<section><h2>Log previews</h2><p>Up to {MAX_LOGS} nonempty logs, {LOG_BYTES} bytes per log. Review before sharing.</p>{_logs(run_dir, report)}</section>
</main></body></html>
"""
