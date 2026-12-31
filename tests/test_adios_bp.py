# SPDX-License-Identifier: Apache-2.0

import json
import sys
from pathlib import Path

import pytest

from sciregress import read_report, run
from sciregress.adios_bp import compare_bp5
from sciregress.config import Comparison

pytest.importorskip("adios2")
pytest.importorskip("numpy")

PRODUCER = """
import sys
import adios2
import numpy as np

path, mode = sys.argv[1:]
with adios2.Stream(path, "w") as archive:
    archive.io.set_engine("BP5")
    for step in archive.steps(2 if mode == "short" else 3):
        index = step.loop_index()
        field = np.arange(6, dtype=np.float64).reshape(2, 3) + index
        if mode == "changed" and index == 2:
            field[1, 2] += 2
        if mode == "split":
            archive.write("field", field[:1], [2, 3], [0, 0], [1, 3])
            archive.write("field", field[1:], [2, 3], [1, 0], [1, 3])
        elif mode == "shape" and index == 2:
            archive.write("field", field[:1], [1, 3], [0, 0], [1, 3])
        elif mode != "missing" or index != 1:
            archive.write("field", field, [2, 3], [0, 0], [2, 3])
        archive.write("step", np.array(index, dtype=np.int64))
"""


@pytest.fixture
def archives(tmp_path):
    import subprocess

    program = tmp_path / "produce.py"
    program.write_text(PRODUCER)
    paths = {}
    for mode in ("reference", "split", "changed", "short", "missing", "shape"):
        paths[mode] = tmp_path / f"{mode}.bp"
        subprocess.run(
            [sys.executable, str(program), str(paths[mode]), mode], check=True
        )
    return paths


def _policy(steps=None):
    return Comparison(
        "adios2", paths=(Path("results.bp"),), variables=("field", "step"), steps=steps
    )


@pytest.mark.parametrize(
    ("case", "status", "step"),
    [
        ("split", "match", None),
        ("changed", "different", 2),
        ("missing", "missing_variable", 1),
        ("shape", "shape_mismatch", 2),
    ],
)
def test_bp5_compares_logical_arrays_per_step(
    archives, monkeypatch, case, status, step
):
    monkeypatch.setattr("sciregress.numeric.TILE_BYTES", 16)
    field, scalar = compare_bp5(archives["reference"], archives[case], _policy())

    assert field["status"] == status
    assert field.get("step") == step
    assert scalar["status"] == "match"
    assert scalar["steps_compared"] == 3
    if case == "changed":
        assert field["mismatches"] == 1
        assert field["first_failing_slice"] == [[1, 2], [2, 3]]
        assert field["max_absolute_error"] == 2


def test_bp5_step_selection_and_short_archive(archives):
    selected = compare_bp5(archives["reference"], archives["changed"], _policy((0, 2)))
    assert all(record["status"] == "match" for record in selected)
    assert selected[0]["steps_compared"] == 2
    for steps in (None, (1, 3)):
        result = compare_bp5(archives["reference"], archives["short"], _policy(steps))
        assert result[-1] == {"status": "missing_step", "step": 2}


def test_named_bp5_comparison_through_runner(tmp_path):
    program = tmp_path / "produce.py"
    program.write_text(PRODUCER)
    config = tmp_path / "experiment.toml"
    base = [sys.executable, "{config_dir}/produce.py", "results.bp"]
    reference = json.dumps([*base, "reference"])
    candidate = json.dumps([*base, "changed"])
    config.write_text(
        f"version = 1\n[reference]\nargv = {reference}\n[candidate]\nargv = {candidate}\n"
        "[timing]\npairs = 5\nwarmup_pairs = 0\nslowdown_budget = 20\n"
        '[[comparison.check]]\nname = "fields"\nmode = "adios2"\n'
        'path = "results.bp"\nvariables = ["field", "step"]\nsteps = [1, 3]\natol = 0\nrtol = 0\n'
    )

    result = run(config)

    assert result.exit_code == 1
    comparison = read_report(result.directory)["comparison"]
    assert comparison["checks"]["fields"]["steps"] == [1, 3]
    assert comparison["pairs"][0]["checks"]["fields"]["details"][0]["step"] == 2
    assert "archive step 2" in (result.directory / "summary.md").read_text()
