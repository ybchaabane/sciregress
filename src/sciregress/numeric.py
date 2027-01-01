# SPDX-License-Identifier: Apache-2.0

"""Shared elementwise numeric comparison and bounded selections."""

from .config import Comparison


def compare_array(left, right, policy: Comparison, np) -> dict:
    if left.shape != right.shape:
        return {
            "status": "shape_mismatch",
            "reference": left.shape,
            "candidate": right.shape,
        }
    left_dtype = left.dtype.newbyteorder("=")
    right_dtype = right.dtype.newbyteorder("=")
    if left_dtype != right_dtype:
        return {
            "status": "dtype_mismatch",
            "reference": str(left.dtype),
            "candidate": str(right.dtype),
        }
    left = np.asarray(left, dtype=left_dtype)
    right = np.asarray(right, dtype=right_dtype)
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


TILE_BYTES = 2 * 1024 * 1024


def _selections(shape, limit):
    sizes = [1] * len(shape)
    for axis in reversed(range(len(shape))):
        sizes[axis] = max(1, min(shape[axis], limit))
        limit //= sizes[axis]

    def visit(axis, prefix):
        if axis == len(shape):
            yield prefix
            return
        stride = sizes[axis]
        for start in range(0, shape[axis], stride):
            selection = slice(start, min(start + stride, shape[axis]))
            yield from visit(axis + 1, (*prefix, selection))

    yield from visit(0, ())


def _compare_masked(left, right, policy, np):
    left = np.ma.asarray(left)
    right = np.ma.asarray(right)
    left_mask, right_mask = np.ma.getmaskarray(left), np.ma.getmaskarray(right)
    if not np.array_equal(left_mask, right_mask):
        return {"status": "missing_mask_mismatch"}
    first = np.asarray(left.data, dtype=left.dtype.newbyteorder("="))
    second = np.asarray(right.data, dtype=right.dtype.newbyteorder("="))
    result = compare_array(first[~left_mask], second[~right_mask], policy, np)
    result["missing"] = int(np.count_nonzero(left_mask))
    return result


def compare_tiles(shape, dtype, reference, candidate, policy, np, *, masked=False):
    """Compare matching logical selections without loading the complete array."""
    summary = {"status": "match", "mismatches": 0}
    itemsize = max(dtype.itemsize, 16) if masked else dtype.itemsize
    for selection in _selections(shape, TILE_BYTES // itemsize):
        left, right = reference(selection), candidate(selection)
        if masked:
            result = _compare_masked(left, right, policy, np)
        else:
            result = compare_array(
                np.asarray(left, dtype=dtype),
                np.asarray(right, dtype=dtype),
                policy,
                np,
            )
        status = result["status"]
        if status != "match":
            bounds = [[axis.start, axis.stop] for axis in selection]
            summary.setdefault("first_failing_slice", bounds)
            if status != "different":
                return {**result, "first_failing_slice": bounds}
            summary["status"] = "different"
        summary["mismatches"] += result["mismatches"]
        for key in ("masked", "missing"):
            if key in result:
                summary[key] = summary.get(key, 0) + result[key]
        if "max_absolute_error" in result:
            peak, observed = (
                summary.get("max_absolute_error", 0.0),
                result["max_absolute_error"],
            )
            summary["max_absolute_error"] = (
                max(peak, observed)
                if peak is not None and observed is not None
                else None
            )
    return summary
