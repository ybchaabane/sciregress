# SPDX-License-Identifier: Apache-2.0

"""Check mass conservation for each output independently."""

import json
import math
import sys
from pathlib import Path


def main():
    for label, work in zip(
        ("reference", "candidate"), map(Path, sys.argv[1:]), strict=True
    ):
        model = json.loads((work / "inputs/model.json").read_text())
        field = [
            float(value) for value in (work / "field.txt").read_text().splitlines()
        ]
        if len(field) != model["cells"] or any(
            not math.isfinite(value) or value < 0 for value in field
        ):
            print(f"{label}: expected a complete, finite, nonnegative field")
            return 1
        mass = math.fsum(field)
        print(f"{label}: total mass = {mass:.12g}")
        if not math.isclose(mass, 1.0, rel_tol=0.0, abs_tol=1e-12):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
