# Sciregress

**Check that a scientific code change stays within its performance budget and
preserves the outputs you care about.**

Sciregress grew from an internal A/B runner into a standalone tool for comparing scientific executables.

Use it to review a solver optimization, compare compiler or MPI settings, or
check a new backend against an established implementation. For example, gate
both solver-loop time and total wall time, compare the field arrays within a
tolerance, and run a separate physical check that rejects all-zero output.

## Install

Sciregress supports Linux and Python 3.11–3.14. Choose an interpreter in
that range when creating the virtual environment.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
```

For a release available from PyPI, run `python -m pip install sciregress`.
To install a release candidate distributed as a wheel, run
`python -m pip install /path/to/sciregress-0.1.0rc2-py3-none-any.whl`.
In an unpacked source distribution or repository checkout, use
`python -m pip install .`.

The base package has no runtime dependencies. Install the extra for
your output format, for example `python -m pip install 'sciregress[hdf5]'`
for an index release or `python -m pip install '.[hdf5]'` from source.
The available extras are `numpy` (NPZ), `hdf5`, `xdmf`, `adios2` (BP5),
`netcdf`, and `mat`.

## Try the stencil example

The example files are in the source distribution and repository. With
Sciregress installed and a C compiler available, run these commands from the
unpacked source distribution or checkout:

```sh
sh examples/stencil/build.sh
sciregress validate examples/stencil/experiment.toml
sciregress run examples/stencil/experiment.toml
```

The example checks whether two stencil builds produce identical bytes and
meet the runtime budget. The warm-up pair runs the commands and must
complete successfully. Only measured pairs contribute to the timing and
correctness verdicts. The median wall-time ratio shows the size of the
difference, and the paired measurements determine whether it is conclusive.

Each command reads stdin from `/dev/null` and sees EOF. Use a wrapper to
open an input file for tools that read stdin.
By default, the report and logs go under `runs/` beside the TOML file.
Use `sciregress run FILE --output DIRECTORY` to choose another location.
The CLI is also available as `python -m sciregress`. Run
`sciregress --help` for the command list.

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

The same guides are included under `docs/` in the source distribution.

- [Configuration and report reference](https://github.com/ybchaabane/sciregress/blob/main/docs/configuration.md)
- [CI integration and artifact upload](https://github.com/ybchaabane/sciregress/blob/main/docs/ci.md)
- [Running inside a Slurm allocation](https://github.com/ybchaabane/sciregress/blob/main/docs/cluster.md)
- [Serial and MPI stencil example](https://github.com/ybchaabane/sciregress/blob/main/examples/stencil/README.md)

## Development

The Linux CI matrix checks Python 3.11–3.14.

```sh
uv sync --locked --all-extras
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pytest
uv build --no-sources
```

[Apache License 2.0](https://github.com/ybchaabane/sciregress/blob/main/LICENSE).
