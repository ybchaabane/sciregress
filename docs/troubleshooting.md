# Troubleshoot a run

| Symptom | What to check |
| --- | --- |
| The CLI returns exit 2 with an inconclusive verdict | Inspect the paired counts and p-values in the summary. Use a stable allocation, choose a workload long enough to measure the intended change, and plan more pairs if the gate is near its boundary or has several required metrics. |
| A comparison reports a missing file | Check which arm and pair failed. Commands run in fresh work directories, and comparison paths are relative to them. Make the command write there. Missing or unreadable required artifacts yield exit 3. |
| An MPI rank remains after timeout or cancellation | Sciregress stops the local process group. Check the launcher and scheduler for ranks placed outside that group. Confirm the job or step has stopped before deleting its data. |
| A successful pair's output is gone | With `retention = "failures"`, successful work is removed after checking. The report, command logs, and validator logs remain. Use `retention = "all"` for a run where the fields themselves are needed. |
| The application sees EOF | It receives `/dev/null` as stdin. Stage the input file and use an application file option or a wrapper that redirects from that file. |
| Preflight succeeds but launch fails | Read the warnings on stderr from `validate` or `run`. Use `sciregress run --strict FILE` to stop on those warnings before creating a run directory. Run preflight in the target environment or allocation when possible. Compute nodes, modules, and launchers can behave differently. |
| `./solver` exists beside the TOML but fails to launch | The command starts in its own work directory. Use `{config_dir}/solver` to launch the file beside the TOML, or list `solver` in the arm's `inputs` to copy it before each run. |
| The progress line says `comparison: pending` | With full retention, all measured commands finish before output validation. The CLI reports each later comparison as it finishes. Compact retention validates each pair before starting the next one. |

To reopen saved evidence in CI, use `sciregress report RUN_DIR --exit-code`.
Add `--json` for JSON output. Command progress is sent to stderr, while
the final Markdown summary goes to stdout.

See the [configuration reference](configuration.md) for path rules and the
[Slurm guide](cluster.md) for launcher and scheduler details.
