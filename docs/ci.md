# Running Sciregress in CI

Build both executables before starting the experiment. Give them the same
input and run them on the same runner within one job. A hosted runner can
smoke-test the workflow and check outputs. For a performance gate that blocks
merges, pick an allocation with predictable CPU placement and load, and
measure a workload long enough to show the change you care about.

## GitHub Actions

Copy the [complete workflow](ci/github-actions.yml) to
`.github/workflows/scientific-regression.yml`. It runs the packaged stencil
in a Sciregress checkout, so its defaults install Sciregress from the local
source tree. Ubuntu provides the C compiler used by the build step.

Adapt these settings for your application.

| Setting | What to use |
| --- | --- |
| `SCIREGRESS_REQUIREMENT` | `sciregress==0.1.0` after that version is on PyPI, `sciregress[hdf5]==0.1.0` for the HDF5 reader, or an absolute wheel path with optional `[hdf5]` for a staged build |
| Build step | Commands that put both tested executables where your experiment refers to them |
| `SCIREGRESS_CONFIG` | The path to your versioned experiment TOML |
| `ALLOW_INCONCLUSIVE` | `"true"` for a warning on timing exit 2, or `"false"` to require a conclusive timing result |

The workflow first validates local executable and input paths with
`--strict`. Its compare step accepts only exit 2 in warning mode.
Output mismatches, measured regressions, and operational errors still fail
the job. The saved `report.json` retains the real verdict.

The upload step runs after a failed comparison and keeps reports and logs
while excluding application work files. Reports include command arguments
and selected environment settings. Review those files before using this
upload pattern in a public repo. Keep credentials out of the config and
command arguments. [GitHub Actions workflow artifacts](https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts)

## Replay a saved verdict

With Sciregress installed, run the following loop from the unpacked
`sciregress-evidence` directory.

```sh
for report in */report.json; do
  test -f "$report" || continue
  sciregress report "${report%/report.json}" --exit-code
done
```

In a CI step with a single saved run, call
`sciregress report RUN_DIR --exit-code` as the last command so the job
receives the saved verdict. Omit `--exit-code` to print the Markdown
without applying the verdict.

| Exit | CI interpretation |
| --- | --- |
| 0 | All required performance gates and output checks passed or the outputs were explicitly skipped |
| 1 | At least one measured regression or output mismatch |
| 2 | The data did not resolve at least one performance budget |
| 3 | Configuration, execution, or validation error |

See the [report gallery](report-examples.md) and
[statistical methodology](statistics.md) for what each performance result
means.

## Reusable Action

The [composite Action](../action.yml) installs Sciregress from the Action
revision, then executes a config with strict preflight. It uses an isolated
Python environment on a Linux runner and does not check out or build your
solver. After checkout and build steps in your own workflow, add:

```yaml
- name: Compare solver builds
  id: experiment
  uses: ybchaabane/sciregress@v0.1.0
  with:
    config: benchmarks/experiment.toml
    extras: hdf5
    allow-inconclusive: "true"
    artifact-name: solver-comparison
```

Use a published tag or a reviewed commit SHA. When testing inside a
Sciregress checkout, use `uses: ./` instead. Omit `extras` for the
dependency-free base. The `python-version` input defaults to 3.12.

The step exposes `status`, `exit-code`, and `run-directory`. If output is
uploaded it also returns `artifact-id`. These outputs report the saved
verdict before applying the optional exit 2 policy. A preflight error
returns exit 3 and an empty run directory. The step fails on nonzero exits
by default. A caller that needs to read outputs after failure can add
`if: ${{ !cancelled() }}` to a later step.

Providing `artifact-name` uploads the JSON and Markdown summaries before
applying the verdict. The upload excludes logs and work files. Leave the
name empty to keep reports on the runner. Use a unique artifact name for
each matrix entry. Run only trusted configs and executables, and review
what your command's arguments and validators can put in the saved report
before opting into uploads.
