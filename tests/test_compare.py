# SPDX-License-Identifier: Apache-2.0

import sys
from pathlib import Path

import pytest

from sciregress.compare import compare
from sciregress.config import Comparison


@pytest.fixture
def compare_pair(tmp_path):
    reference = tmp_path / "reference"
    candidate = tmp_path / "candidate"
    reference.mkdir()
    candidate.mkdir()

    def run(policy):
        return compare(
            policy,
            reference,
            candidate,
            validation=tmp_path / "validation",
            config_dir=tmp_path,
            timeout_seconds=5,
        )

    return reference, candidate, run


def test_exact_detects_a_change_and_prevents_escape(compare_pair, tmp_path):
    reference, candidate, run = compare_pair
    (reference / "file").write_bytes(b"result")
    (candidate / "file").write_bytes(b"result")
    policy = Comparison("exact", paths=(Path("file"),))

    assert run(policy).status == "match"
    (candidate / "file").write_bytes(b"difference")
    assert run(policy).status == "mismatch"
    (candidate / "file").unlink()
    (candidate / "file").symlink_to(tmp_path / "reference/file")
    assert run(policy).details[0]["status"] == "unreadable_output"


@pytest.mark.parametrize(
    ("code", "expected"), [(0, "match"), (1, "mismatch"), (2, "error")]
)
def test_external_validator_status(compare_pair, code, expected):
    _, _, run = compare_pair
    script = f"import sys; assert len(sys.argv) == 3; sys.exit({code})"
    result = run(Comparison("external", argv=(sys.executable, "-c", script)))
    assert result.status == expected


def test_npz_honors_tolerance_and_mask(compare_pair):
    np = pytest.importorskip("numpy")
    reference, candidate, run = compare_pair
    np.savez(reference / "result.npz", values=[1.0, np.nan], count=[10])
    np.savez(candidate / "result.npz", values=[1.02, np.nan], count=[10])
    paths = (Path("result.npz"),)

    assert run(Comparison("npz", paths, rtol=0.03)).status == "mismatch"
    assert (
        run(Comparison("npz", paths, rtol=0.03, allow_matching_nan=True)).status
        == "match"
    )
    result = run(Comparison("npz", paths, rtol=0.01, allow_matching_nan=True))
    assert result.status == "mismatch"
    assert result.details[1]["mismatches"] == 1
    assert result.details[1]["masked"] == 1


def test_npz_checks_structure_and_does_not_allow_object_arrays(compare_pair):
    np = pytest.importorskip("numpy")
    reference, candidate, run = compare_pair
    policy = Comparison("npz", (Path("result.npz"),))
    np.savez(reference / "result.npz", only_left=[1])
    np.savez(candidate / "result.npz", only_right=[1])
    assert {item["status"] for item in run(policy).details} == {"missing_array"}
    np.savez(reference / "result.npz", values=np.asarray([object()], dtype=object))
    np.savez(candidate / "result.npz", values=np.asarray([object()], dtype=object))
    assert run(policy).details[0]["status"] == "unreadable_output"


def test_npz_compares_logical_values_across_byte_order(compare_pair):
    np = pytest.importorskip("numpy")
    reference, candidate, run = compare_pair
    values = [1.0, 2.0, 3.0]
    np.savez(reference / "result.npz", field=np.asarray(values, dtype="<f8"))
    np.savez(candidate / "result.npz", field=np.asarray(values, dtype=">f8"))
    paths = (Path("result.npz"),)

    assert run(Comparison("npz", paths, atol=0, rtol=0)).status == "match"
    np.savez(candidate / "result.npz", field=np.asarray([1.0, 2.0, 4.0], dtype=">f8"))
    result = run(Comparison("npz", paths, atol=0, rtol=0))
    assert result.status == "mismatch"
    assert result.details[0]["status"] == "different"
    np.savez(candidate / "result.npz", field=np.asarray(values, dtype=">f4"))
    result = run(Comparison("npz", paths, atol=0, rtol=0))
    assert result.status == "mismatch"
    assert result.details[0]["status"] == "dtype_mismatch"


def test_npz_compares_extreme_finite_values_without_overflow(compare_pair):
    np = pytest.importorskip("numpy")
    reference, candidate, run = compare_pair
    maximum = np.finfo(np.longdouble).max
    np.savez(reference / "result.npz", value=np.array([maximum], dtype=np.longdouble))
    np.savez(candidate / "result.npz", value=np.array([-maximum], dtype=np.longdouble))
    paths = (Path("result.npz"),)

    assert run(Comparison("npz", paths, rtol=1.5)).status == "mismatch"
    assert run(Comparison("npz", paths, rtol=2.0)).status == "match"


def test_missing_npz_artifact_is_an_operational_error(compare_pair):
    np = pytest.importorskip("numpy")
    reference, _, run = compare_pair
    np.savez(reference / "result.npz", values=[1.0])

    result = run(Comparison("npz", (Path("result.npz"),)))

    assert result.status == "error"
    assert result.details[0]["status"] == "unreadable_output"
