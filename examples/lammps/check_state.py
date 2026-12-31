# SPDX-License-Identifier: Apache-2.0

import argparse
import math
import sys
from pathlib import Path

ATOMS = 864
STEPS = 400
STATE_TOLERANCE = 1e-8
ENERGY_DRIFT_LIMIT = 2e-4


def state(work):
    header = "ITEM: ATOMS id xu yu zu vx vy vz\n"
    prefix, fields = (work / "final.dump").read_text().split(header)
    if not prefix.startswith(
        f"ITEM: TIMESTEP\n{STEPS}\nITEM: NUMBER OF ATOMS\n{ATOMS}\n"
    ):
        raise ValueError(f"{work}: expected the final step and {ATOMS} particles")
    values = []
    for atom_id, row in enumerate(fields.splitlines(), start=1):
        atom, *columns = row.split()
        numbers = tuple(map(float, columns))
        if (
            int(atom) != atom_id
            or len(numbers) != 6
            or not all(map(math.isfinite, numbers))
        ):
            raise ValueError(f"{work}: invalid row for atom {atom_id}")
        values.extend(numbers)
    if len(values) != ATOMS * 6:
        raise ValueError(f"{work}: expected {ATOMS} complete rows")
    return values


def energy_drift(work):
    before, after = (work / "energy.txt").read_text().splitlines()
    initial_step, initial_count, initial_energy = before.split()
    final_step, final_count, final_energy = after.split()
    if (int(initial_step), int(final_step), int(initial_count), int(final_count)) != (
        0,
        STEPS,
        ATOMS,
        ATOMS,
    ):
        raise ValueError(
            f"{work}: expected energy at steps 0 and {STEPS} for {ATOMS} particles"
        )
    initial, final = float(initial_energy), float(final_energy)
    if not initial or not all(map(math.isfinite, (initial, final))):
        raise ValueError(f"{work}: expected finite energy and nonzero initial energy")
    return abs(final - initial) / abs(initial)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("check", choices=("state", "energy"))
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        if args.check == "state":
            differences = [
                abs(a - b)
                for a, b in zip(
                    state(args.reference), state(args.candidate), strict=True
                )
            ]
            largest = max(differences)
            print(f"Maximum absolute component difference: {largest:.6g}")
            return int(largest > STATE_TOLERANCE)
        reference = energy_drift(args.reference)
        candidate = energy_drift(args.candidate)
        print(
            f"Relative energy drift: reference {reference:.6g}, candidate {candidate:.6g}"
        )
        return int(max(reference, candidate) > ENERGY_DRIFT_LIMIT)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
