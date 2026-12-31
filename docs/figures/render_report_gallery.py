# SPDX-License-Identifier: Apache-2.0

"""Render the report gallery using saved wall-time evidence."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter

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
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.labelcolor": "#223046"})
    fig, panels = plt.subplots(
        2, 2, figsize=(11, 5.1), sharex=True, layout="constrained"
    )
    fig.patch.set_facecolor("#f6f7fb")
    fig.suptitle(
        "How to read a Sciregress verdict",
        x=0.03,
        ha="left",
        fontsize=20,
        fontweight="bold",
    )
    ticks = [0.25, 0.5, 1, 2, 4, 8, 16]
    for ax, item in zip(panels.flat, results, strict=True):
        timing = item["timing"]
        normalized = [ratio / timing["threshold"] for ratio in timing["ratios"]]
        ax.set_facecolor("#ffffff")
        ax.set_title(item["title"], loc="left", fontweight="bold", color="#18243a")
        ax.text(
            0.02,
            0.84,
            item["scenario"],
            transform=ax.transAxes,
            fontsize=9,
            color="#364860",
        )
        ax.set_xscale("log")
        ax.set_xlim(0.24, 16)
        ax.set_ylim(-0.2, 1)
        ax.xaxis.set_major_locator(FixedLocator(ticks))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}×"))
        ax.tick_params(axis="x", which="minor", length=0)
        ax.set_yticks([])
        ax.grid(axis="x", color="#dce3ee", linewidth=0.8)
        ax.axvline(
            1, ymin=0.25, ymax=0.73, color="#293b52", linewidth=1.2, linestyle="--"
        )
        for i, value in enumerate(normalized):
            y = 0.22 + 0.42 * (i + 1) / (len(normalized) + 1)
            marker, color = ("o", "#17687b") if value < 1 else ("^", "#9d3e13")
            ax.scatter(
                value,
                y,
                marker=marker,
                c=color,
                edgecolors="white",
                linewidths=0.45,
                s=44,
                zorder=3,
            )
        text = f"Outputs {item['comparison']}   ·   {timing['below']} below / {timing['on_boundary']} at / {timing['above']} above"
        ax.text(0.02, 0.13, text, transform=ax.transAxes, fontsize=9, color="#273950")
        for spine in ax.spines.values():
            spine.set_color("#dce3ee")
    fig.supxlabel(
        "Each marker is one pair · wall-time ratio divided by its budget boundary",
        fontsize=10,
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
