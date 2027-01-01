# SPDX-License-Identifier: Apache-2.0

import json
from pathlib import Path

import pytest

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


def test_report_exit_code_and_unknown_keys(tmp_path, capsys):
    fixture = Path(__file__).parent / "fixtures" / "report-v1" / "report.json"
    report = json.loads(fixture.read_text())
    report["future_field"] = {"ok": True}
    for status, expected in (
        ("passed", 0),
        ("failed", 1),
        ("inconclusive", 2),
        ("error", 3),
        ("running", 3),
    ):
        report["status"] = status
        (tmp_path / "report.json").write_text(json.dumps(report))
        assert main(["report", str(tmp_path), "--json", "--exit-code"]) == expected
        assert json.loads(capsys.readouterr().out)["future_field"] == {"ok": True}
    assert main(["report", str(tmp_path)]) == 0


def test_report_rejects_duplicate_json_keys(tmp_path, capsys):
    fixture = Path(__file__).parent / "fixtures" / "report-v1" / "report.json"
    payload = fixture.read_text().rstrip()
    assert payload.endswith("}")
    (tmp_path / "report.json").write_text(payload[:-1] + ',\n  "status": "passed"\n}\n')

    assert main(["report", str(tmp_path), "--exit-code"]) == 3
    error = capsys.readouterr().err
    assert "duplicate JSON key 'status'" in error
    assert "Traceback" not in error


def test_invalid_report_reports_its_path_and_field(tmp_path, capsys):
    path = tmp_path / "report.json"
    for payload, expected in (
        ('{"schema_version": 1}', "report.status"),
        ('{"schema_version":', "Expecting value"),
    ):
        path.write_text(payload)
        assert main(["report", str(tmp_path)]) == 3
        error = capsys.readouterr().err
        assert str(path) in error and expected in error
        assert "Traceback" not in error


@pytest.mark.parametrize("section", ["comparison", "timing"])
def test_report_rejects_unknown_verdict_status(tmp_path, capsys, section):
    fixture = Path(__file__).parent / "fixtures" / "report-v1" / "report.json"
    report = json.loads(fixture.read_text())
    report[section]["status"] = "unexpected"
    (tmp_path / "report.json").write_text(json.dumps(report))

    assert main(["report", str(tmp_path)]) == 3
    assert f"{section}.status: unknown value 'unexpected'" in capsys.readouterr().err


def test_report_rejects_unknown_attempt_status(tmp_path, capsys):
    fixture = Path(__file__).parent / "fixtures" / "report-v1" / "report.json"
    report = json.loads(fixture.read_text())
    report["attempts"][0].update(status="unexpected", directory="timed/1/reference")
    (tmp_path / "report.json").write_text(json.dumps(report))

    assert main(["report", str(tmp_path)]) == 3
    assert "report.attempts[0].status: unknown value" in capsys.readouterr().err
