# SPDX-License-Identifier: Apache-2.0

"""Compare selected dense numeric and logical variables in MATLAB MAT files."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from struct import error as StructError
from zlib import error as CompressionError

from .config import Comparison
from .numeric import compare_tiles

MATLAB_DTYPES = {
    "double": "f8",
    "single": "f4",
    "logical": "?",
    **{f"int{bits}": f"i{bits // 8}" for bits in (8, 16, 32, 64)},
    **{f"uint{bits}": f"u{bits // 8}" for bits in (8, 16, 32, 64)},
}


@dataclass(frozen=True)
class ArraySource:
    shape: tuple[int, ...]
    dtype: object
    read: Callable[[tuple[slice, ...]], object]


def _v73_variable(archive, name, h5py, np):
    link = archive.get(name, getlink=True)
    if link is None:
        return None
    if not isinstance(link, h5py.HardLink):
        raise ValueError(f"{name}: soft and external MAT links are unsupported")
    dataset = archive[name]
    if not isinstance(dataset, h5py.Dataset) or dataset.is_virtual or dataset.external:
        raise ValueError(f"{name}: expected a local dense MAT dataset")
    label = dataset.attrs.get("MATLAB_class")
    if isinstance(label, bytes):
        label = label.decode("ascii")
    if not isinstance(label, str) or label not in MATLAB_DTYPES:
        raise ValueError(f"{name}: unsupported MATLAB class {label!r}")
    if dataset.attrs.get("MATLAB_empty", 0) or not dataset.size:
        raise ValueError(f"{name}: empty MATLAB arrays are unsupported")
    dtype = np.dtype(MATLAB_DTYPES[label])
    storage = dataset.dtype.newbyteorder("=")
    component_fields = storage.names
    if component_fields:
        if (
            label not in {"single", "double"}
            or set(component_fields) != {"real", "imag"}
            or any(storage.fields[field][0] != dtype for field in component_fields)
        ):
            raise ValueError(
                f"{name}: unsupported MATLAB complex storage dtype {dataset.dtype}"
            )
        dtype = np.dtype("c8" if label == "single" else "c16")
    elif label == "logical":
        if storage.kind not in "bu" or storage.itemsize != 1:
            raise ValueError(
                f"{name}: unsupported MATLAB logical storage dtype {dataset.dtype}"
            )
    elif storage != dtype:
        raise ValueError(
            f"{name}: storage dtype {dataset.dtype} does not match MATLAB class {label}"
        )

    def read(selection):
        values = dataset[selection[::-1]].T
        if component_fields:
            result = np.empty(values.shape, dtype=dtype)
            result.real = values["real"]
            result.imag = values["imag"]
            return result
        if label == "logical" and np.any(values > 1):
            raise ValueError(f"{name}: MATLAB logical values must be 0 or 1")
        return values

    return ArraySource(dataset.shape[::-1], dtype, read)


def _legacy_variable(path, name, classes, io, np):
    label = classes.get(name)
    if label is None:
        return None
    if label not in MATLAB_DTYPES:
        raise ValueError(f"{name}: unsupported MATLAB class {label!r}")
    # Preserve complex components from scipy; logical flags are decoded separately.
    values = io.loadmat(path, appendmat=False, variable_names=[name]).get(name)
    if not isinstance(values, np.ndarray) or values.dtype.kind not in "biufc":
        raise ValueError(f"{name}: expected a dense numeric MATLAB array")
    if not values.size:
        raise ValueError(f"{name}: empty MATLAB arrays are unsupported")
    if label == "logical" and np.any((values != 0) & (values != 1)):
        raise ValueError(f"{name}: MATLAB logical values must be 0 or 1")
    dtype = np.dtype("?") if label == "logical" else values.dtype.newbyteorder("=")
    return ArraySource(values.shape, dtype, values.__getitem__)


@contextmanager
def _reader(path, selected, h5py, io, np):
    with path.open("rb") as stream:
        version = stream.read(128)
    if version.startswith(b"MATLAB 7.3 MAT-file"):
        with h5py.File(path, "r") as archive:
            yield lambda name: _v73_variable(archive, name, h5py, np)
    else:
        classes = {}
        for name, _, kind in io.whosmat(path, appendmat=False):
            if name in selected:
                if name in classes:
                    raise ValueError(f"{path}: duplicate MATLAB variable {name!r}")
                classes[name] = kind
        yield lambda name: _legacy_variable(path, name, classes, io, np)


def _compare_variable(left, right, policy, np):
    if left is None or right is None:
        missing = [
            arm
            for arm, source in (("reference", left), ("candidate", right))
            if source is None
        ]
        return {"status": "missing_variable", "missing_in": missing}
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
    return compare_tiles(left.shape, left.dtype, left.read, right.read, policy, np)


def compare_mat(reference: Path, candidate: Path, policy: Comparison) -> list[dict]:
    import h5py
    import numpy as np
    from scipy import io
    from scipy.io.matlab import MatReadError

    selected = set(policy.variables)
    details = []
    try:
        with (
            _reader(reference, selected, h5py, io, np) as left,
            _reader(candidate, selected, h5py, io, np) as right,
        ):
            for name in policy.variables:
                try:
                    outcome = _compare_variable(left(name), right(name), policy, np)
                except (
                    MatReadError,
                    CompressionError,
                    StructError,
                    EOFError,
                    OSError,
                    RuntimeError,
                    TypeError,
                    ValueError,
                ) as error:
                    outcome = {"status": "unreadable_dataset", "detail": str(error)}
                details.append({"dataset": name, **outcome})
    except (MatReadError, CompressionError, StructError, EOFError) as error:
        raise ValueError(f"MAT file could not be read: {error}") from error
    return details
