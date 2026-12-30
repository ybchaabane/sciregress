"""Store and render versioned regression reports."""

import json
from pathlib import Path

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
    if timing := report["timing"]:
        lines += [
            f"Performance — **{timing['status']}**",
            f"Median candidate/reference ratio — {timing['median_ratio']:.4f}",
            f"Maximum permitted ratio — {timing['threshold']:.4f}",
        ]
    if reason := report["detail"]:
        lines += ["", reason]
    lines += ["", f"Commands recorded — {len(report['attempts'])}", ""]
    return "\n".join(lines)


def save(run_dir: Path, report: dict) -> None:
    """Publish the JSON with an atomic rename, including after a partial run."""
    temporary = run_dir / ".report.json.tmp"
    temporary.write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    temporary.replace(run_dir / "report.json")
    (run_dir / "summary.md").write_text(render(report), encoding="utf-8")
