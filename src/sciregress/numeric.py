"""Shared elementwise numeric comparison and bounded selections."""

from .config import Comparison


def compare_array(left, right, policy: Comparison, np) -> dict:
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


def compare_tiles(shape, dtype, reference, candidate, policy, np):
    """Compare matching logical selections without loading the complete array."""
    summary = {"status": "match", "mismatches": 0}
    if dtype.kind in "fc":
        summary.update(masked=0, max_absolute_error=0.0)
    for selection in _selections(shape, TILE_BYTES // dtype.itemsize):
        result = compare_array(
            np.asarray(reference(selection), dtype=dtype),
            np.asarray(candidate(selection), dtype=dtype),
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
        if "masked" in summary:
            summary["masked"] += result["masked"]
            peak, observed = summary["max_absolute_error"], result["max_absolute_error"]
            summary["max_absolute_error"] = (
                max(peak, observed)
                if peak is not None and observed is not None
                else None
            )
    return summary
