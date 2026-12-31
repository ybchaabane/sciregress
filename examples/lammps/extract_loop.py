# SPDX-License-Identifier: Apache-2.0

import json
import re
import sys
from pathlib import Path

work, destination = map(Path, sys.argv[1:])
log = (work / "log.lammps").read_text()
matches = re.findall(
    r"^Loop time of (\S+) on 1 procs for 400 steps with 864 atoms", log, re.M
)
if len(matches) != 1:
    raise SystemExit("Expected one loop timer for the 400-step, single-process run.")
destination.write_text(
    json.dumps(
        {
            "version": 1,
            "metrics": {"loop_time": {"value": float(matches[0]), "unit": "s"}},
        }
    )
)
