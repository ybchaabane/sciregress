# SPDX-License-Identifier: Apache-2.0

"""Compare selected decoded numeric variables in local NetCDF files."""

from pathlib import Path

from .config import Comparison
from .numeric import compare_tiles


def _variable(dataset, name):
    *groups, variable = name.removeprefix("/").split("/")
    for group in groups:
        dataset = dataset.groups.get(group)
        if dataset is None:
            return None
    return dataset.variables.get(variable)


def _metadata_difference(left, right, np):
    if left.dimensions != right.dimensions:
        return "dimension_names"
    for attr in ("units", "calendar"):
        if (attr in left.ncattrs()) != (attr in right.ncattrs()):
            return attr
        if attr in left.ncattrs() and not np.array_equal(
            left.getncattr(attr), right.getncattr(attr)
        ):
            return attr
    return None


def _compare_variable(left, right, policy, np):
    if left is None or right is None:
        missing = [
            arm
            for arm, variable in (("reference", left), ("candidate", right))
            if variable is None
        ]
        return {"status": "missing_variable", "missing_in": missing}
    for variable in (left, right):
        if (
            not isinstance(variable.datatype, np.dtype)
            or variable.dtype.kind not in "biufc"
        ):
            raise ValueError(f"unsupported NetCDF variable type {variable.datatype}")
        if not variable.size:
            raise ValueError("empty NetCDF variables are unsupported")
    if left.shape != right.shape:
        return {
            "status": "shape_mismatch",
            "reference": left.shape,
            "candidate": right.shape,
        }
    if field := _metadata_difference(left, right, np):
        return {"status": "metadata_mismatch", "field": field}
    return compare_tiles(
        left.shape,
        left.dtype,
        left.__getitem__,
        right.__getitem__,
        policy,
        np,
        masked=True,
    )


def compare_netcdf(reference: Path, candidate: Path, policy: Comparison) -> list[dict]:
    import netCDF4
    import numpy as np

    details = []
    with netCDF4.Dataset(reference) as left, netCDF4.Dataset(candidate) as right:
        left.set_auto_maskandscale(True)
        right.set_auto_maskandscale(True)
        for name in policy.variables:
            try:
                outcome = _compare_variable(
                    _variable(left, name), _variable(right, name), policy, np
                )
            except (OSError, RuntimeError, TypeError, ValueError) as error:
                outcome = {"status": "unreadable_dataset", "detail": str(error)}
            details.append({"dataset": name, **outcome})
    return details
