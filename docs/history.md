# Local experiment history

Keep the `report.json` files from completed experiments under one or more
local directories. The history command discovers them recursively and
builds an index in memory. It stops descending once it finds a run
directory, so a solver's own files inside a run are never indexed.

```sh
sciregress history ~/benchmarks/solver-runs ~/downloaded-evidence
sciregress history ~/benchmarks/solver-runs --json > history.json
```

Each compatible series lists runs chronologically, their saved verdicts,
and their candidate/reference median ratios for each required gate.
The first and latest ratios summarize the recorded series.
The JSON index uses `version: 1` with `series` and `excluded` arrays. The
command does not modify artifacts or compute a new regression verdict.

To establish a series, declare an experiment, workload, hardware, and
reference revision as shown in the [provenance guide](provenance.md).
Changing the baseline starts a new series. For application
gates, declare each metric's definition identifier. Launched MPI
experiments also need a declared MPI identity and a detected explicit
rank request for each launched arm.

A series separates changes in hardware, affinity, controller software,
scheduler placement, workload identity, command arguments, staged input
contents, comparison policy, warm-ups, measured pair count, retention,
and metric definitions, units, directions, or budgets. Executable hashes
and candidate revisions can vary within a series. Git HEAD identifies the config
checkout unless you provide build revisions.

Keep workload identifiers accurate when inputs are provided outside the
staging list, and use hardware identifiers that describe remote nodes and
accelerators as well as the controller. Hardware detection and input
fingerprints alone cannot certify scientific equivalence. If a staged file
cannot be fingerprinted or required evidence is absent, the run is listed
outside comparable series. This includes older reports without provenance
and experiments that stopped with an error. A recorded mismatch remains a
failed run even if its ratio was fast.
