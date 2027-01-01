# Compare two diffusion implementations

This periodic one-dimensional diffusion case starts with a unit pulse.
Both implementations use the same arithmetic for each cell. The reference
uses modulo indexing. The candidate builds shifted neighbor lists per step.
The exact field check detects divergent outputs, while the independent mass
check rejects all-zero fields even if both arms produce the same result.

From the source distribution or checkout, with Sciregress installed:

```sh
sciregress validate --strict examples/diffusion/experiment.toml
sciregress run --strict examples/diffusion/experiment.toml
```

Sciregress copies the same model input into each fresh work directory.
Both implementations record a `compute` metric in a JSON sidecar. That
timer covers field initialization and the subsequent updates, or the
shortcut's zero fill. If one pass is shorter than the clock resolution,
the example repeats the same work until the clock advances and stores the
average measured duration. If the clock never advances, the example exits
without writing a metric. The experiment gates this compute metric and
whole-command wall time independently. The 20% budgets illustrate how to
configure a gate. CPU load and process startup can affect the timing
verdict on a shared host.

Compact retention removes successful work directories after both checks
finish. The reports retain metric values and the validator's mass log. To
inspect the output fields from successful pairs, change the retention in
the experiment to `"all"` before running it.

To see an independent invariant catch a bad result, use a copy of the
example and change the initial pulse from `1.0` to `0.0` in `solve.py`.
The two output files will still match each other. The mass check fails
and Sciregress retains the work directories so you can inspect them.

## A fast shortcut that fails both checks

```sh
sciregress validate --strict examples/diffusion/experiment-shortcut.toml
sciregress run --strict examples/diffusion/experiment-shortcut.toml
```

The `shortcut` arm skips the updates and emits an all-zero field. It
finishes quickly, but the field differs from the reference and the
candidate mass is zero. The same mass check that accepted the legitimate
implementation rejects this shortcut independently of the field comparison.
The expected exit code is 1.

In the recorded run, the legitimate shifted-neighbor implementation had
a median candidate/reference wall-time ratio of 0.8711. The compute ratio
of 0.6354 is from that same run, when the timer covered only the step
loop. Both field and mass checks passed in 12 of 12 pairs. The
shortcut's wall-time ratio was 0.5512, and both of its output checks
failed in every measured pair. See the [report gallery](../../docs/report-examples.md)
for the measured samples and how to reproduce the figure.
