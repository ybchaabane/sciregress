"""Compare selected logical datasets in completed HDF5 output files."""

from pathlib import Path

from .config import Comparison
from .numeric import compare_tiles


def _dataset(archive, name, h5py):
    current = archive
    for part in name[1:].split("/"):
        if not isinstance(current, h5py.Group):
            return None
        link = current.get(part, getlink=True)
        if link is None:
            return None
        if not isinstance(link, h5py.HardLink):
            raise ValueError(f"{name}: soft and external links are unsupported")
        current = current[part]
    if not isinstance(current, h5py.Dataset):
        return None
    if current.is_virtual or current.external:
        raise ValueError(f"{name}: virtual and external datasets are unsupported")
    if not current.size:
        raise ValueError(f"{name}: empty datasets are unsupported")
    if current.dtype.kind not in "biufc" or current.dtype.metadata:
        raise ValueError(f"{name}: unsupported dataset dtype {current.dtype}")
    return current


def _compare_datasets(left, right, policy, np):
    if left.shape != right.shape:
        return {
            "status": "shape_mismatch",
            "reference": left.shape,
            "candidate": right.shape,
        }
    dtype = left.dtype.newbyteorder("=")
    candidate_dtype = right.dtype.newbyteorder("=")
    if dtype != candidate_dtype:
        return {
            "status": "dtype_mismatch",
            "reference": str(dtype),
            "candidate": str(candidate_dtype),
        }
    return compare_tiles(
        left.shape, dtype, left.__getitem__, right.__getitem__, policy, np
    )


def compare_hdf5(reference: Path, candidate: Path, policy: Comparison) -> list[dict]:
    import h5py
    import numpy as np

    details = []
    with h5py.File(reference, "r") as left, h5py.File(candidate, "r") as right:
        for name in policy.datasets:
            try:
                first, second = _dataset(left, name, h5py), _dataset(right, name, h5py)
                if first is None or second is None:
                    missing = []
                    if first is None:
                        missing.append("reference")
                    if second is None:
                        missing.append("candidate")
                    outcome = {"status": "missing_dataset", "missing_in": missing}
                else:
                    outcome = _compare_datasets(first, second, policy, np)
            except (OSError, RuntimeError, TypeError, ValueError) as error:
                outcome = {"status": "unreadable_dataset", "detail": str(error)}
            details.append({"dataset": name, **outcome})
    return details
