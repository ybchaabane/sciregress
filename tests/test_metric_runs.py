# SPDX-License-Identifier: Apache-2.0

import json
import sys

import pytest

from sciregress import read_report, run
from sciregress.cli import main


def _config(tmp_path, *, unit="s", pairs=6, extra_gates="", reference_value=1):
    extractor = tmp_path / "extract.py"
    extractor.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "work, output = map(Path, sys.argv[1:])\n"
        "value = float((work / 'phase.log').read_text())\n"
        f"metric = {{'value': value, 'unit': {unit!r}}}\n"
        "shutdown = {'value': 1, 'unit': 's'}\n"
        "output.write_text(json.dumps({'version': 1, 'metrics': "
        "{'compute': metric, 'shutdown': shutdown}}))\n"
        "print('extracted compute')\n"
    )
    reference = {
        "version": 1,
        "metrics": {
            "compute": {"value": reference_value, "unit": "s"},
            "setup": {"value": 0, "unit": "s"},
            "shutdown": {"value": 2, "unit": "s"},
        },
    }
    emit = (
        "from pathlib import Path; "
        f"Path('metrics.json').write_text({json.dumps(reference)!r})"
    )
    candidate = "from pathlib import Path; Path('phase.log').write_text('2')"
    path = tmp_path / "experiment.toml"
    path.write_text(
        f"version = 1\n[reference]\nargv = {json.dumps([sys.executable, '-c', emit])}\n"
        'metrics_path = "metrics.json"\n'
        f"[candidate]\nargv = {json.dumps([sys.executable, '-c', candidate])}\n"
        f"metrics_extractor = {json.dumps([sys.executable, '{config_dir}/extract.py'])}\n"
        f"[timing]\npairs = {pairs}\nwarmup_pairs = 1\n"
        '[comparison]\nmode = "none"\n'
        '[[metrics.gate]]\nname = "compute"\ndirection = "lower"\nbudget = 0.05\n'
        + extra_gates
    )
    return path


def test_run_uses_extracted_and_emitted_metrics_for_verdict(tmp_path):
    shutdown_gate = (
        '[[metrics.gate]]\nname = "shutdown"\ndirection = "lower"\nbudget = 0.05\n'
    )
    result = run(_config(tmp_path, extra_gates=shutdown_gate))

    assert result.exit_code == 1
    assert len(result.report["attempts"]) == 14
    assert result.report["timing_policy"]["slowdown_budget"] is None
    assert result.report["timing"]["status"] == "informational"
    assert "threshold" not in result.report["timing"]
    metrics = read_report(result.directory)["metrics"]
    assert metrics["gate_status"] == "regressed"
    assert len(metrics["pairs"]) == 6
    assert metrics["pairs"][0]["reference"]["values"]["setup"]["value"] == 0
    compute = metrics["verdicts"]["compute"]
    assert compute["evidence"]["ratios"] == [2] * 6
    assert compute["p_regression_adjusted"] == 2 / 64
    assert metrics["verdicts"]["shutdown"]["evidence"]["status"] == "within_budget"
    logs = result.directory / "timed/1/candidate/metrics-extractor"
    assert (logs / "stdout.log").read_text() == "extracted compute\n"
    assert not (result.directory / "warmup/1/candidate/metrics-extractor").exists()
    assert (
        "`compute` (s) — **regressed**" in (result.directory / "summary.md").read_text()
    )


@pytest.mark.parametrize(
    ("unit", "reference_value", "diagnostic"),
    [("ms", 1, "differs from"), ("s", 0, "must be positive")],
)
def test_invalid_required_metric_is_operational_error(
    tmp_path, unit, reference_value, diagnostic
):
    result = run(_config(tmp_path, unit=unit, reference_value=reference_value))

    assert result.exit_code == 3
    assert result.report["metrics"]["gate_status"] == "error"
    assert diagnostic in result.report["detail"]
    assert result.report["comparison"]["status"] == "skipped"
    assert result.report["timing"]


def test_extractor_failure_has_logs_and_sidecar_data(tmp_path):
    config = _config(tmp_path)
    (tmp_path / "extract.py").write_text("raise SystemExit('invalid log')\n")

    result = run(config)

    assert result.exit_code == 3
    pair = result.report["metrics"]["pairs"][0]
    assert pair["reference"]["values"]["compute"]["value"] == 1
    assert pair["candidate"]["extractor"]["returncode"] == 1
    assert "metric extractor failed" in result.report["detail"]
    assert (
        "Extractor logs — timed/1/candidate/metrics-extractor/"
        in (result.directory / "summary.md").read_text()
    )


def test_metric_preflight_warns_about_insufficient_pairs(tmp_path, capsys):
    extra = "".join(
        f'[[metrics.gate]]\nname = "{name}"\ndirection = "lower"\nbudget = 0.05\n'
        for name in ("wall_time", "setup", "shutdown")
    )
    config = _config(tmp_path, extra_gates=extra)

    assert main(["validate", str(config)]) == 0

    captured = capsys.readouterr()
    assert "compute, wall_time, setup, shutdown" in captured.out
    assert "at least 7 pairs" in captured.err
    assert not (tmp_path / "runs").exists()


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (
            lambda text: text.replace('metrics_path = "metrics.json"\n', ""),
            "reference requires",
        ),
        (
            lambda text: text.replace(
                'metrics_path = "metrics.json"', 'metrics_path = "../outer.json"'
            ),
            "inside the work directory",
        ),
        (
            lambda text: text.replace("[timing]", "[timing]\nslowdown_budget = 0.05"),
            "set the wall_time budget",
        ),
    ],
)
def test_invalid_metric_config_launches_nothing(tmp_path, capsys, edit, message):
    config = _config(tmp_path)
    config.write_text(edit(config.read_text()))

    assert main(["validate", str(config)]) == 3

    assert message in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()


def test_report_records_explicit_wall_time_budget(tmp_path):
    gate = '[[metrics.gate]]\nname = "wall_time"\ndirection = "lower"\nbudget = 0.50\n'
    result = run(_config(tmp_path, extra_gates=gate))
    report = read_report(result.directory)

    assert report["timing_policy"]["slowdown_budget"] == 0.50
    assert report["timing_policy"]["metric_gates"] == report["metrics"]["gates"]
    assert report["timing"]["threshold"] == 1.50
    assert report["timing"] == report["metrics"]["verdicts"]["wall_time"]["evidence"]
