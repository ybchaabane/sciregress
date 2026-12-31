# SPDX-License-Identifier: Apache-2.0

import json
import sys
from pathlib import Path

import pytest

from sciregress import read_report, run
from sciregress.compare import compare
from sciregress.config import Comparison

np = pytest.importorskip("numpy")
h5py = pytest.importorskip("h5py")
sio = pytest.importorskip("scipy.io")


def _write_v73(path, arrays):
    with h5py.File(path, "w", userblock_size=512) as archive:
        for name, array in arrays.items():
            stored = array.T
            if array.dtype.kind == "c":
                part = array.real.dtype
                stored = np.empty(stored.shape, dtype=[("real", part), ("imag", part)])
                stored["real"], stored["imag"] = array.real.T, array.imag.T
            if array.dtype.kind == "b":
                stored = stored.astype("u1")
            dataset = archive.create_dataset(name, data=stored, compression="gzip")
            dataset.attrs["MATLAB_class"] = np.bytes_(
                {"b": "logical", "f": "double", "c": "single"}[array.dtype.kind]
            )
    with path.open("r+b") as output:
        output.write(b"MATLAB 7.3 MAT-file".ljust(116) + bytes(8) + b"\x00\x02IM")


def _compare(tmp_path, left, right, variables, **options):
    policy = Comparison(
        "mat", paths=(Path("results.mat"),), variables=variables, **options
    )
    return compare(
        policy,
        left,
        right,
        validation=tmp_path / "validator",
        config_dir=tmp_path,
        timeout_seconds=5,
    )


@pytest.mark.parametrize("changed", [False, True])
def test_mat_cross_version_comparison_preserves_axes_and_complex_components(
    tmp_path, monkeypatch, changed
):
    monkeypatch.setattr("sciregress.numeric.TILE_BYTES", 16)
    left, right = tmp_path / "left", tmp_path / "right"
    left.mkdir()
    right.mkdir()
    field = np.arange(6, dtype="f8").reshape(2, 3)
    wave = field.astype("c8") * (1 + 1j)
    mask = field > 1
    sio.savemat(
        left / "results.mat",
        {"field": field, "wave": wave, "mask": mask},
        do_compression=True,
    )
    if changed:
        wave[1, 2] += 2j
    _write_v73(right / "results.mat", {"field": field, "wave": wave, "mask": mask})

    result = _compare(tmp_path, left, right, ("field", "wave", "mask"))

    field_result, wave_result, mask_result = result.details
    assert field_result["status"] == mask_result["status"] == "match"
    if changed:
        assert result.status == "mismatch"
        assert wave_result["mismatches"] == 1
        assert wave_result["first_failing_slice"] == [[1, 2], [2, 3]]
        assert wave_result["max_absolute_error"] == 2
    else:
        assert result.status == wave_result["status"] == "match"


def test_mat_v4_matches_level_five_with_tolerance(tmp_path):
    left, right = tmp_path / "left", tmp_path / "right"
    left.mkdir()
    right.mkdir()
    sio.savemat(left / "results.mat", {"x": np.array([[10.0, 20.0]])}, format="4")
    sio.savemat(
        right / "results.mat", {"x": np.array([[11.0, 20.0]])}, do_compression=True
    )

    result = _compare(tmp_path, left, right, ("x",), rtol=0.1)

    assert result.status == "match"


@pytest.mark.parametrize(
    ("variable", "status", "shape"),
    [
        ("missing", "mismatch", "missing_variable"),
        ("text", "error", "unreadable_dataset"),
    ],
)
def test_mat_missing_and_unsupported_variables(tmp_path, variable, status, shape):
    for name in ("left", "right"):
        arm = tmp_path / name
        arm.mkdir()
        sio.savemat(arm / "results.mat", {"text": "unsupported"})
    result = _compare(tmp_path, tmp_path / "left", tmp_path / "right", (variable,))

    assert result.status == status
    assert result.details[0]["status"] == shape


def test_mat_named_check_runs_and_reports_a_mismatch(tmp_path):
    for name, value in (("reference", 1.0), ("candidate", 2.0)):
        sio.savemat(tmp_path / f"{name}.mat", {"result": value})
    copy = "import shutil, sys; shutil.copyfile(sys.argv[1], 'results.mat')"
    ref = json.dumps([sys.executable, "-c", copy, "{config_dir}/reference.mat"])
    cand = json.dumps([sys.executable, "-c", copy, "{config_dir}/candidate.mat"])
    config = tmp_path / "experiment.toml"
    config.write_text(
        f"version = 1\n[reference]\nargv = {ref}\n[candidate]\nargv = {cand}\n"
        "[timing]\npairs = 5\nwarmup_pairs = 0\nslowdown_budget = 20\n"
        '[[comparison.check]]\nname = "solver"\nmode = "mat"\n'
        'path = "results.mat"\nvariables = ["result"]\natol = 0\nrtol = 0\n'
    )

    result = run(config)

    assert result.exit_code == 1
    checks = read_report(result.directory)["comparison"]["pairs"][0]["checks"]
    assert checks["solver"]["details"][0]["dataset"] == "result"
    assert checks["solver"]["details"][0]["mismatches"] == 1
