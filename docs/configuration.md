# Experiment configuration and reports

Run `sciregress validate experiment.toml` before an experiment to check the
TOML and installed comparison dependencies. The preflight creates no run
directory and launches no commands. Executable availability, launcher behavior
and generated outputs are checked during the run.

## Config version 1

Set `version = 1` at the top level and supply `[reference]`, `[candidate]`
and `[comparison]`. Unknown keys are errors.

Each command table takes:

- `argv` (required), an argument array starting with the executable.
- `launcher`, an optional argument array prepended to `argv`.
- `env`, an optional table of string overrides for the inherited environment.

Each execution starts in a fresh work directory. Use `{config_dir}` in
launcher, command or external validator arguments to refer to files beside
the TOML. Argument arrays are passed directly to the process.

| Optional `[timing]` key | Default | Meaning |
| --- | ---: | --- |
| `pairs` | 12 | Measured pairs, at least five |
| `warmup_pairs` | 1 | Pairs excluded from timing and correctness checks |
| `seed` | 0 | Nonnegative integer seed for the run order |
| `slowdown_budget` | 0.05 | Nonnegative relative slowdown allowed |
| `timeout_seconds` | 600 | Positive timeout for each command or external validator |

Select one `[comparison]` mode:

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

## Saved report version 1

`sciregress report RUN_DIR` renders the saved JSON as Markdown.
`sciregress report RUN_DIR --json` returns the JSON for tooling. The public
Python entry points are `sciregress.run(config_path, output_root=...)`, which
returns the report, directory and exit code through its result object, and
`sciregress.read_report(run_dir)`, which returns a decoded report. Report v1
may gain optional fields. Consumers should permit unknown keys.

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

A partial report can have null timing and record only the attempts completed
or stopped so far. The report's `status` covers the whole experiment.
Reopening a saved report does not recompute the verdict or run any commands.
