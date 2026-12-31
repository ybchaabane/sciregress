# SPDX-License-Identifier: Apache-2.0

import json
import sys
import tomllib
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from sciregress import run
from sciregress.cli import main
from sciregress.reports import ATTEMPT_STATUSES, CHECK_STATUSES, EXIT_CODES

ROOT = Path(__file__).resolve().parents[1]


def _schema(name):
    return json.loads((ROOT / "src/sciregress/schemas" / f"{name}-v1.json").read_text())


@pytest.mark.parametrize("name", ["experiment", "report", "metrics"])
def test_schema_command_exposes_valid_draft_2020_12_contract(name, capsys):
    assert main(["schema", name, "--version", "1"]) == 0
    schema = json.loads(capsys.readouterr().out)
    Draft202012Validator.check_schema(schema)
    assert schema == _schema(name)


def test_experiment_schema_validates_all_packaged_templates():
    validator = Draft202012Validator(_schema("experiment"))
    configs = sorted((ROOT / "examples").rglob("experiment*.toml"))
    assert configs
    for path in configs:
        validator.validate(tomllib.loads(path.read_text()))
    config = tomllib.loads(configs[0].read_text())
    config["candidate"]["unknown"] = True
    assert not validator.is_valid(config)


def test_report_schema_preserves_old_reports_and_matches_a_current_run(tmp_path):
    schema = _schema("report")
    validator = Draft202012Validator(schema)
    assert set(schema["properties"]["status"]["enum"]) == EXIT_CODES.keys() | {
        "running"
    }
    assert (
        set(schema["$defs"]["attempt"]["properties"]["status"]["enum"])
        == ATTEMPT_STATUSES
    )
    assert (
        set(schema["$defs"]["pair"]["properties"]["status"]["enum"]) == CHECK_STATUSES
    )
    legacy = json.loads((ROOT / "tests/fixtures/report-v1/report.json").read_text())
    validator.validate({**legacy, "future": {"field": True}})
    config = tmp_path / "experiment.toml"
    payload = '{"version": 1, "metrics": {"compute": {"value": 1, "unit": "s"}}}'
    argv = json.dumps(
        [
            sys.executable,
            "-c",
            f"open('metrics.json', 'w').write({payload!r})",
        ]
    )
    config.write_text(
        f"""
version = 1
[reference]
argv = {argv}
metrics_path = "metrics.json"
[candidate]
argv = {argv}
metrics_path = "metrics.json"
[comparison]
mode = "none"
[timing]
pairs = 6
warmup_pairs = 0
[[metrics.gate]]
name = "compute"
direction = "lower"
budget = 1
"""
    )
    result = run(config, strict=True)
    assert result.report["status"] == "passed"
    validator.validate(json.loads((result.directory / "report.json").read_text()))


def test_metrics_schema_reserves_wall_time():
    validator = Draft202012Validator(_schema("metrics"))
    sidecar = json.loads((ROOT / "tests/fixtures/metrics-v1.json").read_text())
    validator.validate(sidecar)
    sidecar["metrics"]["wall_time"] = {"value": 1, "unit": "ns"}
    assert not validator.is_valid(sidecar)
