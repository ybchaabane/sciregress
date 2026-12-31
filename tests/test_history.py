# SPDX-License-Identifier: Apache-2.0

import copy
import json
import sys
from pathlib import Path

from sciregress import run
from sciregress.cli import main
from sciregress.history import collect_history


def test_history_groups_completed_reports_by_workload_hardware_and_metric(
    tmp_path, capsys
):
    argv = json.dumps([sys.executable, "-c", "pass"])
    config = tmp_path / "experiment.toml"
    config.write_text(
        f"""
version = 1
[reference]
argv = {argv}
[candidate]
argv = {argv}
[comparison]
mode = "none"
[timing]
pairs = 5
warmup_pairs = 0
slowdown_budget = 10
[provenance]
experiment = "case"
workload = "fixed-v1"
hardware = "local-v1"
reference_revision = "baseline"
candidate_revision = "first"
"""
    )
    runs = tmp_path / "runs"
    first = run(config, output_root=runs, strict=True)
    sample = first.report
    sample["provenance"]["detected"]["hardware"]["cpu_model"] = "Example Model"

    def store(name, transform):
        destination = runs / name
        destination.mkdir(exist_ok=True)
        report = copy.deepcopy(sample)
        transform(report)
        (destination / "report.json").write_text(json.dumps(report))

    store(first.directory.name, lambda report: None)
    store(
        "second",
        lambda report: report["provenance"]["declared"].update(
            candidate_revision="second"
        ),
    )
    store(
        "other-workload",
        lambda report: report["provenance"]["declared"].update(workload="fixed-v2"),
    )
    store(
        "other-cpu",
        lambda report: report["provenance"]["detected"]["hardware"].update(
            cpu_model="Other"
        ),
    )
    store(
        "other-budget",
        lambda report: report["timing_policy"].update(slowdown_budget=0.1),
    )
    store(
        "other-baseline",
        lambda report: report["provenance"]["declared"].update(
            reference_revision="next-baseline"
        ),
    )
    store("incomplete", lambda report: report["provenance"]["declared"].pop("workload"))
    store("running", lambda report: report.update(status="running"))
    legacy = runs / "legacy"
    legacy.mkdir()
    fixture = Path(__file__).parent / "fixtures/report-v1/report.json"
    (legacy / "report.json").write_bytes(fixture.read_bytes())

    index = collect_history([runs, first.directory])
    assert sorted(len(series["runs"]) for series in index["series"]) == [1, 1, 1, 1, 2]
    assert {Path(item["path"]).name for item in index["excluded"]} == {
        "legacy",
        "incomplete",
        "running",
    }
    assert main(["history", str(runs), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == index


def test_history_separates_definitions_of_required_application_metric(tmp_path):
    fixture = Path(__file__).parent / "fixtures/report-v1/report.json"
    report = json.loads(fixture.read_text())
    report["timing_policy"]["slowdown_budget"] = None
    report["metrics"] = {
        "gate_status": "inconclusive",
        "gates": [{"name": "compute", "direction": "lower", "budget": 0.05}],
        "pairs": [],
        "verdicts": {
            "compute": {
                "unit": "s",
                "evidence": report["timing"],
                "p_regression_adjusted": 0.9844,
                "p_within_budget_adjusted": 0.1094,
            }
        },
    }
    arm = {
        "launcher_name": None,
        "requested_ranks": None,
        "placement": {},
        "arguments_sha256": "same-args",
        "staged_inputs": {},
    }
    for definition in ("loop-v1", "loop-v2", ""):
        report["provenance"] = {
            "version": 1,
            "declared": {
                "experiment": "case",
                "workload": "v1",
                "hardware": "local",
                "reference_revision": "baseline",
                "metrics": {"compute": definition} if definition else {},
            },
            "detected": {
                "started_at": "2027-01-01T00:00:00+00:00",
                "hardware": {
                    "architecture": "x86_64",
                    "cpu_model": "CPU",
                    "logical_cpus": 8,
                    "controller_affinity": [0],
                    "visible_drm_devices": [],
                },
                "software": {},
                "scheduler": None,
                "arms": {"reference": arm, "candidate": arm},
            },
        }
        folder = tmp_path / (definition or "no-definition")
        folder.mkdir()
        (folder / "report.json").write_text(json.dumps(report))
    index = collect_history([tmp_path])
    assert len(index["series"]) == 2
    assert len(index["excluded"]) == 1
    assert "definition identifier for metric compute" in index["excluded"][0]["reason"]
