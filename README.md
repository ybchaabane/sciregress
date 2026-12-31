# Sciregress

**Check that a scientific code change stays within its performance budget and
preserves the outputs you care about.**

Sciregress grew from an internal A/B runner into a standalone tool for comparing scientific executables.

Use it to review a solver optimization, compare compiler or MPI settings, or
check a new backend against an established implementation. For example, gate
both solver-loop time and total wall time, compare the field arrays within a
tolerance, and run a separate physical check that rejects all-zero output.

```mermaid
flowchart LR
    A["Reference and candidate commands"] --> B["Run both in randomized pairs"]
    B --> C["Measure wall time and collect application metrics"]
    B --> D["Compare outputs and check scientific invariants"]
    C --> E["CI verdict, report and logs"]
    D --> E
```

## Try the stencil example

On Linux with Python 3.11–3.14 and a C compiler, install the Sciregress wheel in a virtual environment. From a Sciregress checkout, build the
example and run its experiment:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install /path/to/sciregress-0.1.0rc1-py3-none-any.whl

mkdir -p examples/stencil/build
cc -std=c11 -O0 -ffp-contract=off examples/stencil/stencil.c -o examples/stencil/build/reference
cc -std=c11 -O3 -ffp-contract=off examples/stencil/stencil.c -o examples/stencil/build/candidate
sciregress validate examples/stencil/experiment.toml
sciregress run examples/stencil/experiment.toml
```

The example checks whether two builds of the same stencil produce identical
output bytes and meet the runtime budget. The median wall-time ratio offers
an effect size, and the paired measurements determine whether the evidence is
conclusive. For a source checkout, `uv sync --locked` and
`uv run --no-sync sciregress …` provide the same entry points.

## Configure your own experiment

Point the reference and candidate at commands that run comparable workloads.
Each command starts in its own empty working directory. Use `{config_dir}` to
refer to executables and inputs beside the TOML file.

```toml
version = 1

[reference]
argv = ["{config_dir}/bin/reference", "{config_dir}/case.json"]

[candidate]
argv = ["{config_dir}/bin/candidate", "{config_dir}/case.json"]

[timing]
pairs = 12
warmup_pairs = 1
slowdown_budget = 0.05

[comparison]
mode = "exact"
paths = ["result.bin"]
```

- **Performance.** Sciregress times the complete command. Add application
  metrics such as compute time or throughput through a JSON sidecar or an
  extractor command. Give each required metric its own budget.
- **Correctness.** Compare files exactly, compare values in NPZ, HDF5, XDMF,
  ADIOS2 BP5, NetCDF, or MATLAB MAT output, or run an external validator.
  Use named checks to combine them. Numerical formats use optional extras.
- **Evidence.** Reopen a run with `sciregress report RUN_DIR` or read its
  versioned JSON with `sciregress report RUN_DIR --json`. Use compact retention
  to discard successful work after each pair while retaining logs and
  failed outputs.

| Exit | Meaning |
| --- | --- |
| 0 | Within budget, with correct outputs or an explicitly skipped comparison |
| 1 | Regression or output mismatch |
| 2 | Inconclusive timing evidence |
| 3 | Configuration, execution, or validation error |

The Python API exposes `sciregress.run(config_path)` and
`sciregress.read_report(run_dir)`.

## Guides

- [Configuration and report reference](docs/configuration.md)
- [CI integration and artifact upload](docs/ci.md)
- [Running inside a Slurm allocation](docs/cluster.md)
- [Serial and MPI stencil example](examples/stencil/README.md)

## Development

The Linux CI matrix checks Python 3.11–3.14.

```sh
uv sync --locked --all-extras
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pytest
uv build --no-sources
```

[Apache License 2.0](LICENSE).
