# sciregress

Sciregress compares the runtime and numerical output of a reference and
candidate executable. Use it locally or inside an existing MPI allocation to
check a change before merging it.

## Quick start

Run the [stencil example](examples/stencil/README.md), or write a TOML config
for your own commands. Each launcher and command is an argument array. The
config directory is available as `{config_dir}`, and each execution starts
with an empty working directory.

```toml
version = 1

[reference]
argv = ["{config_dir}/bin/reference", "100"]
launcher = ["mpiexec", "-n", "2"]
env = { OMP_NUM_THREADS = "1" }

[candidate]
argv = ["{config_dir}/bin/candidate", "100"]
launcher = ["mpiexec", "-n", "2"]
env = { OMP_NUM_THREADS = "1" }

[timing]
pairs = 12
warmup_pairs = 1
seed = 0
slowdown_budget = 0.05
timeout_seconds = 600

[comparison]
mode = "exact"
paths = ["result.bin"]
```

```sh
uv sync --locked
uv run --no-sync sciregress validate experiment.toml
uv run --no-sync sciregress run experiment.toml
uv run --no-sync sciregress report RUN_DIR --json
```

By default the tool writes a unique directory under `runs/` beside the
experiment. Use `run --output DIRECTORY` to choose another root. The directory
holds a versioned JSON report, a Markdown summary, and per-execution work
directories and logs. The Python API is `sciregress.run(config_path)` and
`sciregress.read_report(run_dir)`.

See the [configuration and report reference](docs/configuration.md) for all
supported fields and a worked example of an inconclusive result.

## Output policies

| Mode | Configuration |
| --- | --- |
| `exact` | Set `paths` to the relative files that must agree byte for byte. |
| `npz` | Install the `numpy` extra and set `paths`, `atol`, and `rtol`. Array keys, shapes, and dtypes must match. Integer and Boolean values compare exactly. Set `allow_matching_nan = true` to allow shared NaN masks. |
| `external` | Set `argv` to a validator command. It receives absolute reference and candidate work directories as its last two arguments. Exit 0 for agreement, 1 for a mismatch, or any other status for a validator error. |
| `none` | Run a timing-only comparison. The report marks correctness as skipped. |

The runner interleaves reference and candidate commands in seeded pairs and
keeps warm-ups out of the timing verdict. It measures the whole command
including launcher and application startup. After all timed pairs, it checks
their output. The default slowdown budget is 5%. Exact one-sided sign tests at
5% significance distinguish a resolved result from an inconclusive one.

| Exit | Meaning |
| --- | --- |
| 0 | Timing is within budget and the selected output policy passed or was explicitly skipped. |
| 1 | A numerical comparison failed or the slowdown exceeded the budget. |
| 2 | The timing evidence was inconclusive. |
| 3 | Configuration, execution, or validation failed. |

Timeout and cancellation clean up the local process group. MPI launchers and
schedulers manage processes outside that group. Run the comparison on a stable
allocation and verify the launcher's teardown behavior before using it in CI.

## Development

The GitHub Actions matrix checks Linux with Python 3.11–3.14.

```sh
uv sync --locked --all-extras
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pytest
uv build --no-sources
```

## License

[Apache License 2.0](LICENSE).
