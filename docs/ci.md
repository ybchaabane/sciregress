# Running Sciregress in CI

Build both executables before starting the experiment. Give them the same
input and run them on the same runner within one job. A hosted runner can
smoke-test the workflow and check outputs. For a performance gate that blocks
merges, pick an allocation with predictable CPU placement and load, and
measure a workload long enough to show the change you care about.

Start with a supported Python interpreter (3.11–3.14) and a config that
points at the two built commands. Replace `benchmarks/experiment.toml` with
your config. Set `SCIREGRESS_REQUIREMENT` to the absolute path of the wheel
you staged on the runner. The example uses the HDF5 extra. For a base
install, remove `[hdf5]` from the path. Once a release is on PyPI, you can
use `sciregress` or `sciregress[hdf5]` as the requirement.

```mermaid
flowchart LR
    A["Reference and candidate commands"] --> B["Run both in randomized pairs"]
    B --> C["Measure wall time and collect application metrics"]
    B --> D["Compare outputs and check scientific invariants"]
    C --> E["CI verdict, report and logs"]
    D --> E
```

```yaml
- name: Install Sciregress
  shell: bash
  env:
    SCIREGRESS_REQUIREMENT: "/path/to/sciregress-0.1.0rc5-py3-none-any.whl[hdf5]"
  run: python -m pip install "$SCIREGRESS_REQUIREMENT"

- name: Compare reference and candidate
  shell: bash
  run: |
    sciregress validate --strict benchmarks/experiment.toml
    sciregress run benchmarks/experiment.toml --output sciregress-runs

- name: Save regression evidence
  if: ${{ always() }}
  uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7
  with:
    name: sciregress-evidence
    retention-days: 7
    if-no-files-found: ignore
    path: |
      sciregress-runs/*/report.json
      sciregress-runs/*/summary.md
      sciregress-runs/**/*.log
      !sciregress-runs/**/work/**
```

This gate treats both a regression (exit 1) and inconclusive evidence (exit 2)
as failed CI checks. A research team that accepts inconclusive results during
an exploratory phase can use an explicit rule to surface that result and
continue the job. Always distinguish a configuration, execution, or validator
error (exit 3) from a measured slowdown. Preserve the verdict and the logs
when investigating any nonzero exit.

The upload step keeps reports and logs while excluding application work
files. Reports include command arguments and selected environment settings.
Keep credentials out of experiment arguments and review the files before
making CI artifacts available to a wider audience. Adjust retention to your
project's needs. [GitHub Actions workflow artifacts](https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts)

## Read the result

- A passing gate means every required measured metric met its budget with
  sufficient evidence and the selected output checks passed.
- A mismatch can fail a run even when the candidate is much faster.
- An inconclusive gate means the measurements did not resolve the budget.
  Inspect the pair counts, machine load, and runtime before deciding on a new
  experiment and sample size.
- An execution or validator error includes the failed command or check and
  pointers to its logs.

Use `sciregress report RUN_DIR --exit-code` to reopen an uploaded report and
return the saved verdict as the process exit code. Omit `--exit-code` to
render the report without applying its verdict.
See the [timing examples and configuration reference](configuration.md).
