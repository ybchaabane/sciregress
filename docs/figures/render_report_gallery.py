# SPDX-License-Identifier: Apache-2.0

"""Render the report gallery using saved wall-time evidence."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

CASES = (
    (
        "Passing",
        "Measured · equivalent diffusion update",
        "passed",
        "match",
        "within_budget",
    ),
    (
        "Regressing",
        "Measured · less optimized stencil build",
        "failed",
        "match",
        "regressed",
    ),
    (
        "Numerical mismatch",
        "Measured · diffusion replaced by zeros",
        "failed",
        "mismatch",
        "within_budget",
    ),
    (
        "Inconclusive",
        "Fixture · five of six pairs within budget",
        "inconclusive",
        "skipped",
        "inconclusive",
    ),
)


def collect_reports(paths):
    results = []
    for path, (title, scenario, expected, comparison, timing) in zip(
        paths, CASES, strict=True
    ):
        report = json.loads(path.read_text())
        assert report["status"] == expected, path
        assert report["comparison"]["status"] == comparison, path
        assert report["timing"]["status"] == timing, path
        results.append(
            {
                "title": title,
                "scenario": scenario,
                "status": expected,
                "comparison": comparison,
                "timing": report["timing"],
            }
        )
    return results


def render(results, destination):
    plt.switch_backend("Agg")
    fig, ax = plt.subplots(figsize=(11.5, 6.1))
    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    fig.patch.set_facecolor("#f4f6fb")
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.set_axis_off()

    ink = "#16233b"
    muted = "#4b5c75"
    colors = ("#267772", "#8796a9", "#bd552f")
    count_labels = ("below", "at", "above")
    exits = {"passed": 0, "failed": 1, "inconclusive": 2}
    timing_labels = {
        "within_budget": "Timing within budget",
        "regressed": "Timing regressed",
        "inconclusive": "Timing unresolved",
    }
    output_labels = {
        "match": "Matched",
        "mismatch": "Mismatched",
        "skipped": "Skipped",
    }

    def label(x, y, value, *, size=11, color=ink, weight="normal"):
        ax.text(
            x,
            y,
            value,
            va="center",
            color=color,
            fontsize=size,
            weight=weight,
            fontfamily="DejaVu Sans",
        )

    label(0.052, 0.928, "Read a Sciregress verdict", size=27, weight="bold")
    label(
        0.052,
        0.861,
        "A faster run can still fail a scientific output check.",
        size=13,
        color=muted,
    )
    label(0.052, 0.771, "RUN OUTCOME", size=10, color=muted, weight="bold")
    label(0.389, 0.771, "WALL-TIME EVIDENCE", size=10, color=muted, weight="bold")
    label(0.746, 0.771, "NUMERICAL OUTPUT", size=10, color=muted, weight="bold")

    for index, item in enumerate(results):
        timing = item["timing"]
        top = 0.728 - index * 0.146
        bottom = top - 0.131
        ax.add_patch(
            Rectangle(
                (0.036, bottom),
                0.928,
                0.131,
                facecolor="white",
                edgecolor="#dce4ef",
                linewidth=0.9,
            )
        )
        outcome = f"{item['title']} · exit {exits[item['status']]}"
        label(0.052, top - 0.039, outcome, size=15, weight="bold")
        label(0.052, top - 0.086, item["scenario"], size=10.5, color=muted)
        label(
            0.746,
            top - 0.060,
            output_labels[item["comparison"]],
            size=15,
            weight="bold",
        )

        label(
            0.389,
            top - 0.028,
            timing_labels[timing["status"]],
            size=11.5,
            weight="bold",
        )
        counts = (timing["below"], timing["on_boundary"], timing["above"])
        total = sum(counts)
        position = 0.389
        for count, color in zip(counts, colors, strict=True):
            width = 0.293 * count / total
            if width:
                ax.add_patch(
                    Rectangle((position, top - 0.073), width, 0.021, facecolor=color)
                )
            position += width
        label(
            0.389,
            top - 0.101,
            "   ·   ".join(
                f"{count} {side}"
                for count, side in zip(counts, count_labels, strict=True)
            ),
            size=10,
            color=muted,
        )

    for x, color, name in zip((0.052, 0.246, 0.425), colors, count_labels, strict=True):
        ax.add_patch(Rectangle((x, 0.097), 0.012, 0.018, facecolor=color))
        label(
            x + 0.02,
            0.106,
            f"{name.capitalize()} the budget boundary",
            size=9.5,
            color=muted,
        )
    label(
        0.052,
        0.05,
        "Bars show the share of measured pairs on each side of that run's budget boundary.",
        size=10,
        color=muted,
    )
    fig.savefig(destination, dpi=150, metadata={"Title": "Sciregress report outcomes"})
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "reports",
        nargs="*",
        type=Path,
        help="passing, regressing, mismatch, and fixture JSON reports, in that order",
    )
    args = parser.parse_args()
    directory = Path(__file__).parent
    data = directory / "report-gallery.json"
    if args.reports:
        if len(args.reports) != len(CASES):
            parser.error(
                "Provide all four report JSON paths or omit them to use the saved evidence."
            )
        results = collect_reports(args.reports)
        data.write_text(json.dumps(results, indent=2) + "\n")
    else:
        results = json.loads(data.read_text())
    render(results, directory / "report-gallery.png")


if __name__ == "__main__":
    main()
