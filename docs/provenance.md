# Experiment provenance

New reports contain a version 1 `provenance` object. Its `declared` section
contains experiment identifiers you supply in TOML. Its `detected` section
reports what the Sciregress controller can observe.

```toml
[provenance]
experiment = "cavity-flow"
workload = "mesh64-dt2e-3-500steps-v1"
hardware = "local-zen4-2rank-v1"
mpi = "mpich-4.3.2"
reference_revision = "baseline-2026-12"
candidate_revision = "candidate-a"

[provenance.metrics]
compute = "step-loop-max-rank-v1"
```

All fields are optional for a run. Use stable, non-secret identifiers and
change them when the workload, hardware setup, or measurement definition
changes. Use a distinct identifier for a different metric scope, timer
boundary, or rank reduction, even if its name and unit are the same.
Revision labels refer to the tested builds and can differ from the
repository containing the TOML.

The controller records available CPU model, architecture, logical CPU count,
affinity, enumerated DRM PCI device IDs, kernel and Python versions, and the
Git HEAD containing the configuration. Git HEAD identifies the checkout
only. It does not certify a clean tree or an executable's source revision.

The report records recognized launchers and explicit rank counts when it can
parse them, plus selected scheduler and placement settings. It does not query
the scheduler or measure the placement of remote processes. Set the declared
MPI identifier when the implementation or version matters. Controller
affinity is an inherited starting condition. A launcher, runtime, or solver
can change the affinity of its processes.

For executables resolvable on the controller, provenance records the
resolved path and file identity. For stable files up to 64 MiB it also
records a SHA-256 digest taken after the timed commands. Interpreted
programs identify the interpreter through this mechanism. Use the revision
labels to identify the application script or a remote executable.
Unavailable observations are empty or null.

The report also fingerprints configured argument lists without duplicating
their raw values and fingerprints stable, small staged inputs. The local
history command uses these to distinguish changes in the run setup.

Only allowlisted placement and scheduler variables with recognized
values are copied. The existing report still includes command arguments
and environment override names. Keep credentials out of arguments and
provenance labels, pass them via your trusted runtime environment, and
review logs before publishing reports.
