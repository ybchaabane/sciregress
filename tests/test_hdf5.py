# SPDX-License-Identifier: Apache-2.0

import json
import sys
from pathlib import Path

import pytest

from sciregress import run

h5py = pytest.importorskip("h5py")
np = pytest.importorskip("numpy")


def _trial(tmp_path, change):
    program = tmp_path / "produce.py"
    program.write_text(
        """import sys
import h5py
import numpy as np

policy = sys.argv[1]
values = np.arange(60, dtype=np.float64).reshape(3, 20)
if policy == 'mismatch':
    values[-1, -2:] += 1
with h5py.File('result.h5', 'w') as archive:
    if policy == 'missing':
        pass
    elif policy == 'unsupported':
        archive['field'] = h5py.ExternalLink('outside.h5', '/field')
    else:
        layout = {'chunks': (2, 5), 'compression': 'gzip'} if policy != 'reference' else {}
        archive.create_dataset('field', data=values, **layout)
    archive['step'] = 1
"""
    )
    config = tmp_path / "experiment.toml"
    ref = json.dumps([sys.executable, "{config_dir}/produce.py", "reference"])
    cand = json.dumps([sys.executable, "{config_dir}/produce.py", change])
    config.write_text(
        f"version = 1\n[reference]\nargv = {ref}\n[candidate]\nargv = {cand}\n"
        "[timing]\npairs = 5\nwarmup_pairs = 0\nslowdown_budget = 20\n"
        '[[comparison.check]]\nname = "fields"\nmode = "hdf5"\n'
        'path = "result.h5"\ndatasets = ["/field", "/step"]\natol = 0\nrtol = 0\n'
    )
    return config


@pytest.mark.parametrize(
    ("change", "exit_code", "status"),
    [
        ("other-layout", 0, "match"),
        ("mismatch", 1, "different"),
        ("missing", 1, "missing_dataset"),
        ("unsupported", 3, "unreadable_dataset"),
    ],
)
def test_hdf5_comparison_through_runner(
    tmp_path, monkeypatch, change, exit_code, status
):
    monkeypatch.setattr("sciregress.numeric.TILE_BYTES", 64)
    result = run(_trial(tmp_path, change))

    assert result.exit_code == exit_code
    field, scalar = result.report["comparison"]["pairs"][0]["checks"]["fields"][
        "details"
    ]
    assert field["dataset"] == "/field"
    assert field["status"] == status
    assert scalar["status"] == "match"
    if change == "mismatch":
        assert field["first_failing_slice"] == [[2, 3], [16, 20]]
        assert field["mismatches"] == 2
        assert field["max_absolute_error"] == 1


def test_hdf5_uses_logical_dtype_and_reference_relative_tolerance(tmp_path):
    from sciregress.config import Comparison
    from sciregress.hdf5 import compare_hdf5

    for name, value, dtype in (("reference", 10, ">f8"), ("candidate", 11, "<f8")):
        with h5py.File(tmp_path / name, "w") as archive:
            archive["field"] = np.asarray([value], dtype=dtype)

    policy = Comparison(
        "hdf5", paths=(Path("output.h5"),), rtol=0.1, datasets=("/field",)
    )
    (result,) = compare_hdf5(tmp_path / "reference", tmp_path / "candidate", policy)

    assert result["status"] == "match"
