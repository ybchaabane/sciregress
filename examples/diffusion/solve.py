# SPDX-License-Identifier: Apache-2.0

"""Run a periodic diffusion case and record the time spent stepping."""

import argparse
import json
from pathlib import Path
from time import perf_counter


def reference(field, alpha):
    size = len(field)
    return [
        center + alpha * (field[(i - 1) % size] + field[(i + 1) % size] - 2 * center)
        for i, center in enumerate(field)
    ]


def candidate(field, alpha):
    left = [field[-1], *field[:-1]]
    right = [*field[1:], field[0]]
    return [
        center + alpha * (before + after - 2 * center)
        for before, center, after in zip(left, field, right, strict=True)
    ]


def compute(implementation, model):
    field = [0.0] * model["cells"]
    field[len(field) // 2] = 1.0
    if implementation == "shortcut":
        # Deliberately wrong demonstration. A zero field cannot conserve the pulse.
        return [0.0] * len(field)
    update = reference if implementation == "reference" else candidate
    for _ in range(model["steps"]):
        field = update(field, model["diffusivity"])
    return field


def measure_compute(implementation, model):
    """Repeat the timed phase until the clock advances, then average."""
    started = perf_counter()
    repeats = 0
    field = None
    while True:
        field = compute(implementation, model)
        repeats += 1
        elapsed = perf_counter() - started
        if elapsed > 0:
            return field, elapsed / repeats
        if repeats >= 1_000_000:
            raise SystemExit("compute timing unavailable: the clock did not advance")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "implementation", choices=("reference", "candidate", "shortcut")
    )
    args = parser.parse_args()
    model = json.loads(Path("inputs/model.json").read_text())
    field, elapsed = measure_compute(args.implementation, model)

    Path("field.txt").write_text("".join(f"{value:.17g}\n" for value in field))
    Path("metrics.json").write_text(
        json.dumps(
            {
                "version": 1,
                "metrics": {"compute": {"value": elapsed, "unit": "s"}},
            }
        )
    )


if __name__ == "__main__":
    main()
