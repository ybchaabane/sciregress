"""Compare artifacts from one reference and candidate pair."""

from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path
from zipfile import BadZipFile

from .config import Comparison, ConfigError
from .execution import execute


@dataclass(frozen=True)
class Check:
    status: str
    details: list[dict] = field(default_factory=list)


def check_available(policy: Comparison) -> None:
    if policy.mode == "npz" and find_spec("numpy") is None:
        raise ConfigError("npz comparison requires the sciregress[numpy] extra")


def _output(directory: Path, path: Path) -> Path:
    file = (directory / path).resolve()
    if not file.is_relative_to(directory.resolve()):
        raise ValueError("output points outside the command directory")
    if not file.is_file():
        raise ValueError("output file is missing or is not a regular file")
    return file


def _exact(reference: Path, candidate: Path) -> bool:
    with reference.open("rb") as left, candidate.open("rb") as right:
        while True:
            first = left.read(1024 * 1024)
            second = right.read(1024 * 1024)
            if first != second:
                return False
            if not first:
                return True


def _npz(reference: Path, candidate: Path, policy: Comparison) -> list[dict]:
    import numpy as np

    details = []
    with (
        np.load(reference, allow_pickle=False) as left,
        np.load(candidate, allow_pickle=False) as right,
    ):
        reference_keys, candidate_keys = set(left.files), set(right.files)
        if not reference_keys and not candidate_keys:
            return [{"status": "empty_archive"}]
        for key in sorted(reference_keys | candidate_keys):
            detail = {"array": key}
            if key not in reference_keys or key not in candidate_keys:
                detail["status"] = "missing_array"
                detail["missing_in"] = (
                    "candidate" if key in reference_keys else "reference"
                )
            else:
                detail.update(_array(left[key], right[key], policy, np))
            details.append(detail)
    return details


def _array(left, right, policy: Comparison, np) -> dict:
    if left.shape != right.shape:
        return {
            "status": "shape_mismatch",
            "reference": left.shape,
            "candidate": right.shape,
        }
    if left.dtype != right.dtype:
        return {
            "status": "dtype_mismatch",
            "reference": str(left.dtype),
            "candidate": str(right.dtype),
        }
    if left.dtype.kind in "biu":
        mismatches = int(np.count_nonzero(left != right))
        return {
            "status": "different" if mismatches else "match",
            "mismatches": mismatches,
        }
    if left.dtype.kind not in "fc":
        return {"status": "unsupported_dtype", "dtype": str(left.dtype)}

    left_nan, right_nan = np.isnan(left), np.isnan(right)
    if np.isinf(left).any() or np.isinf(right).any():
        return {"status": "nonfinite"}
    masked = int(np.count_nonzero(left_nan))
    if not np.array_equal(left_nan, right_nan):
        return {"status": "mask_mismatch"}
    if masked and not policy.allow_matching_nan:
        return {"status": "nonfinite"}

    working_type = np.clongdouble if left.dtype.kind == "c" else np.longdouble
    reference = left[~left_nan].astype(working_type, copy=False)
    candidate = right[~right_nan].astype(working_type, copy=False)
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        delta = np.abs(candidate - reference)
        tolerance = policy.atol + policy.rtol * np.abs(reference)
        close = delta <= tolerance
        largest = float(np.max(delta, initial=0))
        overflow = ~np.isfinite(delta) | ~np.isfinite(tolerance)
        if overflow.any():
            old, new = reference[overflow], candidate[overflow]
            # Scale the components only when direct arithmetic left the finite range.
            scale = np.maximum.reduce(
                (np.abs(old.real), np.abs(new.real), np.abs(old.imag), np.abs(new.imag))
            )
            scale = np.maximum(scale, max(policy.atol, 1))
            old, new = old / scale, new / scale
            close[overflow] = np.abs(
                new - old
            ) <= policy.atol / scale + policy.rtol * np.abs(old)
        mismatches = int(np.count_nonzero(~close))
    return {
        "status": "different" if mismatches else "match",
        "mismatches": mismatches,
        "masked": masked,
        "max_absolute_error": largest if np.isfinite(largest) else None,
    }


def compare(
    policy: Comparison,
    reference: Path,
    candidate: Path,
    *,
    validation: Path,
    config_dir: Path,
    timeout_seconds: float,
) -> Check:
    """Return a comparison verdict distinct from failure to run a validator."""
    if policy.mode == "none":
        return Check("skipped")
    if policy.mode == "external":
        validation.mkdir(parents=True)
        argv = tuple(
            part.replace("{config_dir}", str(config_dir)) for part in policy.argv
        )
        result = execute(
            (*argv, str(reference), str(candidate)),
            cwd=validation,
            logs=validation,
            env={},
            timeout_seconds=timeout_seconds,
        )
        if result.status == "ok":
            return Check("match")
        verdict = (
            "mismatch"
            if result.status == "failed" and result.returncode == 1
            else "error"
        )
        return Check(verdict, [{"status": result.status, "detail": result.detail}])

    details = []
    for path in policy.paths:
        try:
            left, right = (
                _output(directory, path) for directory in (reference, candidate)
            )
            if policy.mode == "exact":
                records = [{"status": "match" if _exact(left, right) else "different"}]
            else:
                records = _npz(left, right, policy)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            BadZipFile,
            EOFError,
        ) as error:
            records = [{"status": "unreadable_output", "detail": str(error)}]
        details.extend({"path": path.as_posix(), **record} for record in records)
    status = (
        "match" if all(item["status"] == "match" for item in details) else "mismatch"
    )
    return Check(status, details)
