# SPDX-License-Identifier: Apache-2.0

"""Compare selected variables across steps in completed local BP5 archives."""

from contextlib import contextmanager
from itertools import islice, zip_longest
from pathlib import Path

from .config import Comparison
from .numeric import compare_tiles

DTYPES = {
    **{f"int{bits}_t": f"i{bits // 8}" for bits in (8, 16, 32, 64)},
    **{f"uint{bits}_t": f"u{bits // 8}" for bits in (8, 16, 32, 64)},
    "float": "f4",
    "double": "f8",
    "float complex": "c8",
    "double complex": "c16",
}


@contextmanager
def _reader(path, adios2):
    if any(entry.is_symlink() or not entry.is_file() for entry in path.iterdir()):
        raise ValueError(f"{path}: BP5 archives must contain only regular local files")
    if not (path / "md.idx").is_file():
        raise ValueError(f"{path}: missing BP5 archive index md.idx")
    adios = adios2.Adios()
    io = adios.declare_io("sciregress_reader")
    io.set_engine("BP5")
    with adios2.Stream(io, str(path), "r") as stream:
        yield stream


def _selection_reader(stream, variable):
    def read(selection):
        start = [axis.start for axis in selection]
        count = [axis.stop - axis.start for axis in selection]
        return stream.read(variable, start=start, count=count)

    return read


def _variable(left, right, name, policy, adios2, np):
    first, second = left.inquire_variable(name), right.inquire_variable(name)
    if first is None or second is None:
        missing = [
            arm
            for arm, value in (("reference", first), ("candidate", second))
            if value is None
        ]
        return {"status": "missing_variable", "missing_in": missing}
    shape_ids = adios2.bindings.ShapeID
    for variable in (first, second):
        if variable.shape_id() not in {shape_ids.GlobalArray, shape_ids.GlobalValue}:
            raise ValueError("only global arrays and scalars are supported")
        if variable.type() not in DTYPES or 0 in variable.shape():
            raise ValueError(f"unsupported or empty variable of type {variable.type()}")
    shape = first.shape()
    if shape != second.shape():
        return {
            "status": "shape_mismatch",
            "reference": shape,
            "candidate": second.shape(),
        }
    dtype = np.dtype(DTYPES[first.type()])
    candidate_dtype = np.dtype(DTYPES[second.type()])
    if dtype != candidate_dtype:
        return {
            "status": "dtype_mismatch",
            "reference": str(dtype),
            "candidate": str(candidate_dtype),
        }
    return compare_tiles(
        shape,
        dtype,
        _selection_reader(left, first),
        _selection_reader(right, second),
        policy,
        np,
    )


def compare_bp5(reference: Path, candidate: Path, policy: Comparison) -> list[dict]:
    import adios2
    import numpy as np

    failures = {}
    counts = dict.fromkeys(policy.variables, 0)
    peaks = {}
    start, stop = policy.steps if policy.steps is not None else (0, None)
    matched_steps = 0
    missing_step = None
    with _reader(reference, adios2) as left, _reader(candidate, adios2) as right:
        for index, (first, second) in enumerate(
            islice(zip_longest(left.steps(), right.steps()), stop)
        ):
            if first is None or second is None:
                missing_step = index
                break
            if left.current_step() != index or right.current_step() != index:
                raise ValueError("BP5 reader returned an unexpected archive step")
            if index < start:
                continue
            matched_steps += 1
            for name in policy.variables:
                try:
                    outcome = _variable(left, right, name, policy, adios2, np)
                except (OSError, RuntimeError, TypeError, ValueError) as error:
                    outcome = {"status": "unreadable_dataset", "detail": str(error)}
                counts[name] += outcome.get("mismatches", 0)
                if "max_absolute_error" in outcome:
                    prior, observed = (
                        peaks.get(name, 0.0),
                        outcome["max_absolute_error"],
                    )
                    peaks[name] = (
                        max(prior, observed)
                        if prior is not None and observed is not None
                        else None
                    )
                status = outcome["status"]
                if status != "match" and (
                    name not in failures
                    or (
                        status == "unreadable_dataset"
                        and failures[name]["status"] != status
                    )
                ):
                    failures[name] = {**outcome, "step": index}

    details = [
        {
            "dataset": name,
            **failures.get(name, {"status": "match"}),
            "steps_compared": matched_steps,
            "mismatches": counts[name],
            **({"max_absolute_error": peaks[name]} if name in peaks else {}),
        }
        for name in policy.variables
    ]
    if (
        missing_step is not None
        or not matched_steps
        or (stop is not None and matched_steps != stop - start)
    ):
        details.append(
            {
                "status": "missing_step",
                "step": missing_step
                if missing_step is not None
                else start + matched_steps,
            }
        )
    return details
