# Experiment configuration and reports

Run `sciregress validate --strict experiment.toml` before an experiment to check the
TOML and installed comparison dependencies. The preflight creates no run
directory and launches no commands. It warns about missing executables,
launchers, and path arguments written as `{config_dir}/…` or
`--option={config_dir}/…`. Both `validate` and `run` print these warnings.
Use `--strict` with either command to treat warnings as errors.
`run --strict` stops before creating a run directory.

Preflight checks the current environment and cannot infer whether an
argument denotes an intended output. Run in the target environment to
check launcher behavior and generated outputs.

## Config version 1

Set `version = 1` at the top level and supply `[reference]`, `[candidate]`
and `[comparison]`. Unknown keys are errors.

Each command table takes:

- `argv` (required), an argument array starting with the executable.
- `launcher`, an optional argument array prepended to `argv`.
- `env`, an optional table of string overrides for the inherited environment.
- `inputs`, an optional list of files relative to the config directory.
  Each file is copied before timing starts, keeping its relative path.
  Sources must resolve to readable files inside the config directory.
  For example, `inputs = ["mesh/case.json"]` creates `mesh/case.json` in
  each work directory. Each execution gets its own copy.

Each execution starts in a fresh work directory with any declared inputs
staged. Use `{config_dir}` in launcher, command or external validator
arguments to refer to files beside the TOML. For example, use
`{config_dir}/solver` to launch a binary beside the TOML, or stage it with
`inputs = ["solver"]` and set `argv = ["./solver"]` in the same arm.

Argument arrays are passed directly to the process. Commands,
metric extractors and external validators get `/dev/null` as stdin. Wrap
commands that need stdin to open the input file explicitly.

| Optional `[timing]` key | Default | Meaning |
| --- | ---: | --- |
| `pairs` | 12 | Measured pairs, at least five |
| `warmup_pairs` | 1 | Pairs excluded from timing and, by default, correctness checks |
| `compare_warmups` | false | Include warm-up output checks in the correctness verdict |
| `seed` | 0 | Nonnegative integer seed for the run order |
| `slowdown_budget` | 0.05 | Nonnegative relative slowdown allowed |
| `timeout_seconds` | 600 | Positive timeout for each command, metric extractor, or external validator |

For a single `[comparison]`, choose any of the modes below. The scientific
readers have separate configuration examples on this page:

- `exact` requires `paths`, a list of relative files in both work directories.
  Files are compared byte for byte.
- `npz` requires `paths` to name NumPy archives, and explicit nonnegative
  `atol` and `rtol`. Install `sciregress[numpy]` for this mode. Floating and
  complex values use `abs(candidate - reference) <= atol + rtol * abs(reference)`.
  Keys, shapes and dtypes must agree. Integer and Boolean values compare
  exactly. Infinities fail and NaNs require matching masks and
  `allow_matching_nan = true`. Choose absolute tolerance in the units of
  the data, especially near zero.
- `external` requires `argv`. The two absolute work directory paths are
  appended, reference first. Exit 0 means match, 1 means mismatch, and any
  other exit or execution failure means validator error.
- `none` explicitly requests timing only.
- [HDF5](#hdf5-datasets), [ADIOS2 BP5](#adios2-bp5-variables),
  [XDMF](#xdmf-sidecars), [NetCDF](#netcdf-variables), and
  [MATLAB MAT](#matlab-mat-files) compare selected scientific outputs.

A missing or unreadable expected output file is an operational error (exit 3).
Differences in readable outputs are mismatches (exit 1).

## Named correctness checks

Use a list of named checks to combine comparison modes in one experiment.
Each check runs against the same reference and candidate work directories
for every measured pair. With `timing.compare_warmups = true`, the checks
also run after each warm-up pair. The JSON stores these outcomes in
`comparison.warmup_pairs`. For example, compare an exact binary output and
call a separate validator for a physical invariant:

```toml
[[comparison.check]]
name = "field"
mode = "exact"
paths = ["field.bin"]

[[comparison.check]]
name = "physical_invariant"
mode = "external"
argv = ["python3", "{config_dir}/check_physics.py"]
```

Names are unique and start with a letter or digit. Later characters can
also include underscores and hyphens. Use named checks or the single
`[comparison]` syntax. Timing-only mode is available through
`[comparison] mode = "none"`.

A measured pair matches when all checks match. A mismatch fails the
experiment, while an operational error yields exit 3 and stops comparison
after the current pair. External validator logs are saved under
`timed/PAIR/validator/NAME/`. In saved reports, `comparison.mode` is
`named`, `comparison.checks` maps names to policies, and each
`comparison.pairs` entry contains a `checks` map of individual outcomes.

## HDF5 datasets

Install the `sciregress[hdf5]` extra and select dataset paths explicitly
in a completed HDF5 output file:

```toml
[[comparison.check]]
name = "fields"
mode = "hdf5"
path = "results.h5"
datasets = ["/fields/electric", "/step"]
atol = 1e-10
rtol = 1e-6
```

HDF5 mode compares named numeric scalars and arrays in bounded selections.
It checks matching shapes and logical dtypes, and uses the same tolerance
and NaN policy as NPZ. Storage layout, compression, byte order, attributes
and unselected datasets do not participate. It reports the first failing
slice and aggregate element mismatch counts for numeric differences.

A missing selected dataset or a shape, dtype or value difference is a
mismatch. An unreadable file or dataset is an operational error. Empty
datasets, unsupported dtypes, soft and external links, and virtual or
externally stored datasets are unsupported. Use a named external validator
if the comparison depends on application metadata or an unsupported
layout.

## ADIOS2 BP5 variables

Install `sciregress[adios2]` to compare completed local BP5 archives.
Select global numeric arrays or scalars explicitly:

```toml
[[comparison.check]]
name = "fields"
mode = "adios2"
path = "results.bp"
variables = ["electric", "step"]
steps = [0, 4]
atol = 1e-10
rtol = 1e-6
```

Omit `steps` to compare every archive step. The optional range uses a
zero-based inclusive start and exclusive stop. Both archives must contain
the requested steps. Each selected variable must be present at each
selected step with matching shape and logical dtype. Global arrays may
have different producer block layouts. The comparison reads bounded
spatial windows and records the failing step and slice.

Missing steps or variables and shape, dtype or value differences are
mismatches. Unreadable archives, local arrays or values, unsupported
types, incomplete/live streams, linked archive data, and other BP engine
formats are outside the supported reader. The reader uses ADIOS2 2.13
Python bindings. Availability of the optional dependency depends on the
target Python and platform. An external validator can be used where a
supported binding cannot be installed.

## XDMF sidecars

Install `sciregress[xdmf]` to compare a sidecar and the datasets it
describes in one check:

```toml
[[comparison.check]]
name = "visualization"
mode = "xdmf"
path = "visual/mesh.xmf"
atol = 1e-10
rtol = 1e-6
```

The reader compares the XML structure, attributes and normalized inline
data. Mesh topology, time and field metadata participate in the comparison.
For a direct HDF DataItem such as `../fields.h5:/electric`, the filename is
relative to the sidecar and must resolve inside that arm's work directory.
Sciregress compares the datasets referenced at corresponding XML
locations, so the two arms can use different HDF5 filenames or dataset
paths. Declared dimensions, when present, are checked against the data.
Referenced arrays use the HDF5 numeric comparison policy.

This mode covers direct local HDF links and inline XML data, including
sidecars whose DataItems are all inline. XInclude,
XPath references, HyperSlab and function DataItems, and raw binary data
require an external validator. XML formatting whitespace and HDF
reference strings are normalized independently of their contents.
Use an additional exact check if you require byte-identical sidecars.

## NetCDF variables

Install `sciregress[netcdf]` to compare selected numeric variables in local
NetCDF files. Root variable names may omit the leading slash. Grouped
variables use paths such as `/fields/temperature`.

```toml
[[comparison.check]]
name = "temperature"
mode = "netcdf"
path = "results.nc"
variables = ["/fields/temperature", "/time"]
atol = 1e-8
rtol = 1e-6
```

The reader uses the NetCDF bindings to decode packed values and missing
values. It compares matching shapes, dimension names and order, decoded
dtypes, units and calendars. It requires the same missing-value mask in
each arm and applies the numeric tolerance and NaN policy only to the
remaining values. Packing and storage layout can differ when the decoded
variables agree. Include coordinate variables such as `/time` explicitly
when their values should also be checked. Variable-length, compound,
enum, string and empty variables are outside the native reader's scope.

## MATLAB MAT files

Install `sciregress[mat]` to compare selected top-level dense numeric or
logical variables from MATLAB MAT files:

```toml
[[comparison.check]]
name = "solver_output"
mode = "mat"
path = "results.mat"
variables = ["field", "residual"]
atol = 1e-10
rtol = 1e-6
```

The reader supports v4, v6 through v7.2, and HDF5-backed v7.3. It checks
MATLAB array shapes and numeric dtypes, preserves complex components,
and applies the same reference-relative tolerance and NaN rules as NPZ.
A legacy file and a v7.3 file can match when their selected variables
decode identically. Legacy versions load one selected variable at a time
per arm. The v7.3 reader compares bounded selections in MATLAB axis
order. [SciPy MAT reader](https://docs.scipy.org/doc/scipy/reference/generated/scipy.io.matlab.loadmat.html)
· [MathWorks MAT-file versions](https://www.mathworks.com/help/matlab/import_export/mat-file-versions.html)

Missing variables and differences in shape, dtype or value are mismatches.
Sparse arrays, structs, cells, character arrays, empty arrays and linked
HDF5 data are outside the native reader's scope. Use a named external
validator for those variables.

## Application metrics and explicit gates

Each arm may set one metric source. The runner reads or extracts metrics
after the timed commands have finished. Warm-ups are excluded.

- `metrics_path` names a JSON file relative to the arm's fresh work directory.
- `metrics_extractor` is an argument array with optional `{config_dir}`
  placeholders. Sciregress appends the absolute work directory and a fresh
  destination JSON path, in that order. The extractor runs in its own artifact
  directory with the inherited environment and the same per-command timeout.
  Its logs and the emitted JSON, if any, are preserved.

Both sources use this version 1 format:

```json
{
  "version": 1,
  "metrics": {
    "setup": {"value": 0.28, "unit": "s"},
    "compute": {"value": 1.87, "unit": "s", "description": "Maximum rank duration of the solver loop"},
    "shutdown": {"value": 0.11, "unit": "s"}
  }
}
```

Names are application-defined. Sciregress reserves `wall_time`. Values must
be finite numbers, and units must be nonempty strings. A metric can carry an
optional description such as its phase boundaries or MPI rank reduction.
The application defines the clock, boundaries and aggregation. Sciregress
does not derive phase times by subtraction or require them to add to wall
time. Ungated values remain available in the JSON as diagnostics.

For example, set `metrics_path = "metrics.json"` in the reference table and
`metrics_extractor = ["python3", "{config_dir}/extract_metrics.py"]` in the
candidate table. The following gates require both command wall time and the
application's compute metric to meet their respective budgets:

```toml
[[metrics.gate]]
name = "wall_time"
direction = "lower"
budget = 0.05

[[metrics.gate]]
name = "compute"
direction = "lower"
budget = 0.03
```

The explicit gates replace the default wall-time gate. When using them, omit
`timing.slowdown_budget`. Include `wall_time` explicitly to gate it. Its
direction is always `lower`. For an application metric, both arms need a
source and each measured pair needs positive values with the same unit
across the entire experiment. A missing or invalid required value gives
exit 3. Source failures for diagnostics alone appear in the report.

Ratios always put candidate over reference. For `lower`, the budget boundary
is `1 + budget`. For `higher`, it is `1 - budget`, with a budget below 1.
For example, a 5% throughput loss puts the boundary at 0.95 when higher is
better. Sciregress uses Holm adjustment across required gates separately
for regression and within-budget decisions. An operational or validator
error takes precedence, then a confirmed regression or output mismatch,
then unresolved evidence. A pass requires every gate to be within budget
and the selected output checks to pass or be explicitly skipped.

`sciregress validate` warns if the planned pair count is too small to
resolve the gates even with unanimous evidence. Four required gates need
at least seven pairs at the default 5% significance threshold. Noisy
workloads can need more pairs.

In reports with explicit gates, `timing_policy.metric_gates` lists the applied
metrics and budgets. `timing_policy.slowdown_budget` is the applied wall-time
budget, or null when wall time is informational. The top-level `timing`
describes wall time. Without a wall-time gate, it contains the observed
ratios and median with `status: "informational"`. With an evaluated wall gate
it contains that gate's evidence. Use `metrics.gate_status` for the combined
performance outcome, `metrics.verdicts` for per-metric evidence, and
`metrics.pairs` for the recorded values and extractor outcomes.

## Reading timing evidence

Sciregress compares candidate/reference wall-time ratios. Wall time includes
the launcher, setup, computation and shutdown. Tests count ratios strictly
below and above `1 + slowdown_budget`. Ratios at the boundary support neither
direction and remain in the denominator. Each one-sided binomial test compares
its count with all measured pairs at a 5% significance threshold.

For example, with six measured pairs, five below the boundary give a one-sided
p-value of about 0.1094. A median below the boundary can therefore coincide
with an inconclusive verdict. Six below give about 0.0156 and resolve that
direction. Collect comparable pairs on a stable allocation and choose the
sample size before the run.

See the [statistical methodology](statistics.md) for assumptions, sample
size, and the two families of Holm-adjusted tests.

## Saved report version 1

`sciregress report RUN_DIR` renders the saved JSON as Markdown.
`sciregress report RUN_DIR --json` returns the JSON for tooling. The public
Python entry points are `sciregress.run(config_path, output_root=...)`, which
returns the report, directory and exit code through its result object, and
`sciregress.read_report(run_dir)`, which returns a decoded report. Report v1
may gain optional fields. Consumers should permit unknown keys.

Generate a standalone web page from a saved report with
`sciregress report RUN_DIR --html > report.html`. The page works offline
and shows timing distributions, budgets, comparison and validator outcomes,
and bounded previews of available logs. It can render older v1 reports
without the original configuration or executable. Use `--exit-code` to
return the saved verdict. Review previews before sharing the HTML.

The following excerpt shows the significant result fields. The complete JSON
also includes the experiment plan, commands and policy. Attempt durations
are stored as integer nanoseconds. Ratios and p-values are unitless.

```json
{
  "schema_version": 1,
  "status": "inconclusive",
  "timing": {
    "status": "inconclusive",
    "median_ratio": 1.0,
    "threshold": 1.05,
    "below": 5,
    "on_boundary": 0,
    "above": 1,
    "p_below": 0.109375,
    "p_above": 0.984375
  },
  "comparison": {"mode": "exact", "status": "match"}
}
```

Use `sciregress report RUN_DIR --exit-code` to return the saved verdict.
A saved run still marked `running` returns exit 3 with this option.

A partial report can have null timing and record only the attempts completed
or stopped so far. The report's `status` covers the whole experiment.
Reopening a saved report does not recompute the verdict or run any commands.

## Artifact retention

The default `[artifacts] retention = "all"` keeps every work directory.
For large outputs, select compact retention:

```toml
[artifacts]
retention = "failures"
```

Sciregress compares each measured pair after both commands have exited,
records its metrics and check outcomes, and then removes that pair's two
work directories when checks and metric collection succeeded. Completed
warm-ups are eligible for removal if they pass any enabled output checks. Timing-only pairs are eligible after
both measurements have been saved. Reports, command and validator logs,
extractor logs and outputs from failed or incomplete pairs stay available.

The JSON records each attempted removal under `artifacts.cleanup`. A
`pending` entry means the cleanup had started and the work path should be
checked. A cleanup error is shown as a warning without changing the
experiment's scientific verdict. Earlier successful outputs can already
be gone when a later pair fails or when the final timing verdict is a
regression. Compact retention still needs space for a complete pair.
Use `all` for workloads sensitive to validation I/O between timed pairs.
