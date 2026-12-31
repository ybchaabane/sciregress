# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

from sciregress.cli import main


def test_replays_version_one_report_with_timing_evidence(capsys):
    run_dir = Path(__file__).parent / "fixtures" / "report-v1"

    assert main(["report", str(run_dir)]) == 0

    summary = capsys.readouterr().out
    assert "Verdict — **inconclusive**" in summary
    assert "Measured pairs completed — 6/6" in summary
    assert "Pairs below / at / above boundary — 5 / 0 / 1" in summary
    assert "One-sided p-values below / above — 0.1094 / 0.9844" in summary
    assert "Neither direction met the 5% significance threshold." in summary
