# SPDX-License-Identifier: Apache-2.0

"""Compare artifacts from one reference and candidate pair."""

from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path
from zipfile import BadZipFile

from .adios_bp import compare_bp5
from .config import Comparison, ConfigError
from .execution import execute
from .hdf5 import compare_hdf5
from .matlab import compare_mat
from .netcdf import compare_netcdf
from .numeric import compare_array
from .xdmf import compare_xdmf


@dataclass(frozen=True)
class Check:
    status: str
    details: list[dict] = field(default_factory=list)


def check_available(policy: Comparison) -> None:
    dependencies = {
        "npz": ("numpy", ("numpy",)),
        "hdf5": ("hdf5", ("h5py",)),
        "adios2": ("adios2", ("adios2",)),
        "xdmf": ("xdmf", ("h5py", "defusedxml")),
        "netcdf": ("netcdf", ("netCDF4",)),
        "mat": ("mat", ("scipy", "h5py")),
    }
    if policy.mode in dependencies:
        extra, modules = dependencies[policy.mode]
        if any(find_spec(module) is None for module in modules):
            raise ConfigError(
                f"{policy.mode} comparison requires the sciregress[{extra}] extra"
            )


def _output(directory: Path, path: Path, *, archive: bool = False) -> Path:
    file = (directory / path).resolve()
    if not file.is_relative_to(directory.resolve()):
        raise ValueError("output points outside the command directory")
    if archive:
        if not file.is_dir():
            raise ValueError("output must be a BP5 archive directory")
    elif not file.is_file():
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
                detail.update(compare_array(left[key], right[key], policy, np))
            details.append(detail)
    return details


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

    native_readers = {
        "hdf5": compare_hdf5,
        "adios2": compare_bp5,
        "netcdf": compare_netcdf,
        "mat": compare_mat,
    }
    if policy.mode in native_readers or policy.mode == "xdmf":
        (path,) = policy.paths
        try:
            archive = policy.mode == "adios2"
            left, right = (
                _output(directory, path, archive=archive)
                for directory in (reference, candidate)
            )
            if policy.mode == "xdmf":
                details = compare_xdmf(left, right, policy, (reference, candidate))
            else:
                details = native_readers[policy.mode](left, right, policy)
        except (ImportError, OSError, RuntimeError, TypeError, ValueError) as error:
            return Check(
                "error",
                [
                    {
                        "path": path.as_posix(),
                        "status": "unreadable_output",
                        "detail": str(error),
                    }
                ],
            )
        statuses = {detail["status"] for detail in details}
        status = "match"
        if "unreadable_dataset" in statuses:
            status = "error"
        elif statuses != {"match"}:
            status = "mismatch"
        return Check(
            status, [{"path": path.as_posix(), **detail} for detail in details]
        )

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
    statuses = {item["status"] for item in details}
    if "unreadable_output" in statuses:
        return Check("error", details)
    status = "match" if statuses == {"match"} else "mismatch"
    return Check(status, details)
