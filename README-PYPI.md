# Sciregress

**Check that a scientific code change stays within its performance budget and
preserves the outputs you care about.**

Sciregress started as an internal A/B runner for scientific executables.
It grew into a standalone tool for comparing scientific executables.

Use it to review a solver optimization, compare compiler or MPI settings, or
check a new backend against an established implementation. For example, gate
both solver-loop time and total wall time, compare the field arrays within a
tolerance, and run a separate physical check that rejects all-zero output.

## From two commands to a verdict

1. Run the reference and candidate in randomized pairs.
2. Measure wall time and application metrics.
3. Compare outputs and check scientific invariants.
4. Read the verdict, report, and logs.


## Install

Sciregress supports Linux and Python 3.11–3.14. Choose an interpreter in
that range when creating the virtual environment.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
```

Install Sciregress from PyPI:

```sh
python -m pip install sciregress
python -m pip install 'sciregress[hdf5]'
```

The base package has no runtime dependencies. From a checkout or unpacked
source archive, use `python -m pip install .` or `python -m pip install '.[hdf5]'`.

| Extra | Format | Install from PyPI |
| --- | --- | --- |
| `numpy` | NumPy NPZ | `python -m pip install 'sciregress[numpy]'` |
| `hdf5` | HDF5 | `python -m pip install 'sciregress[hdf5]'` |
| `xdmf` | XDMF sidecars | `python -m pip install 'sciregress[xdmf]'` |
| `adios2` | ADIOS2 BP5 | `python -m pip install 'sciregress[adios2]'` |
| `netcdf` | NetCDF | `python -m pip install 'sciregress[netcdf]'` |
| `mat` | MATLAB MAT | `python -m pip install 'sciregress[mat]'` |
| `all` | All optional readers | `python -m pip install 'sciregress[all]'` |

## Try the stencil example

The example files are in the source distribution and repository. With
Sciregress installed and a C compiler available, run these commands from the
unpacked source distribution or checkout:

```sh
sh examples/stencil/build.sh
sciregress validate --strict examples/stencil/experiment.toml
sciregress run --strict examples/stencil/experiment.toml
```

The example checks whether two stencil builds produce identical bytes and
meet the runtime budget. The warm-up pair runs the commands and must
complete successfully. Only measured pairs contribute to the timing and
correctness verdicts. The median wall-time ratio shows the size of the
difference, and the paired measurements determine whether it is conclusive.

A passing stencil `summary.md` includes the numerical and performance verdicts.

```text
Verdict — passed
Numerical comparison — match
Measured pairs completed — 12/12
Performance — within_budget
Median candidate/reference ratio — 0.1474
Slowdown boundary (candidate/reference) — 1.0500
Pairs below / at / above boundary — 12 / 0 / 0
```

See the [report gallery and reproduction commands](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/report-examples.md).
The CLI prints progress to stderr and the final Markdown summary to stdout.

Each command reads stdin from `/dev/null` and sees EOF. Use a wrapper to
open an input file for tools that read stdin.
By default, the report and logs go under `runs/` beside the TOML file.
Use `sciregress run FILE --output DIRECTORY` to choose another location.
The CLI is also available as `python -m sciregress`. Run
`sciregress --help` for the command list.

## Configure your own experiment

Point the reference and candidate at commands that run comparable workloads.
Each command starts in its own empty working directory. Use `{config_dir}` to
refer to executables and inputs beside the TOML file. Use `inputs` to copy
config-relative files into each work directory before a command starts.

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

## Python API

```python
from sciregress import RunResult, read_report, run, validate_config

validate_config("experiment.toml", strict=True)
result: RunResult = run("experiment.toml")
saved = read_report(result.directory)
```

| Member | Meaning |
| --- | --- |
| `RunResult.directory` | Path to the saved run directory |
| `RunResult.report` | Decoded v1 report dictionary |
| `RunResult.exit_code` | The experiment's CI exit code |

`validate_config()` returns the parsed configuration without running the
commands. Pass `strict=True` to `run()` to reject local path warnings before
creating a run directory. `read_report()` validates and returns a saved report
dictionary.
Use `sciregress report RUN_DIR --exit-code` to reuse a saved verdict from the CLI.

## Guides

The same guides are included under `docs/` in the source distribution.

- [Worked diffusion example with wall time, compute time, and mass conservation](https://github.com/ybchaabane/sciregress/blob/v0.1.0/examples/diffusion/README.md)
- [LAMMPS neighbor-search case study](https://github.com/ybchaabane/sciregress/blob/v0.1.0/examples/lammps/README.md)
- [MPI, OpenMP, GPU, compiler, and serial templates](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/templates.md)
- [Statistical methodology and sample-size guidance](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/statistics.md)
- [Choosing a tool for scientific benchmarking](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/tool-selection.md)
- [Troubleshooting](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/troubleshooting.md)
- [Configuration and report reference](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/configuration.md)
- [CI integration and artifact upload](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/ci.md)
- [Running inside a Slurm allocation](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/cluster.md)
- [Serial and MPI stencil example](https://github.com/ybchaabane/sciregress/blob/v0.1.0/examples/stencil/README.md)
- [Versions, release files, and checksums](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/releases.md)
- [Experiment provenance](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/provenance.md)
- [Machine-readable configuration, report, and metric schemas](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/schemas.md)
- [Compatible local history across candidate revisions](https://github.com/ybchaabane/sciregress/blob/v0.1.0/docs/history.md)

## Development

The Linux CI matrix checks Python 3.11–3.14.

```sh
uv sync --locked --all-extras
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pytest
uv build --no-sources
```

[Apache License 2.0](https://github.com/ybchaabane/sciregress/blob/v0.1.0/LICENSE).
