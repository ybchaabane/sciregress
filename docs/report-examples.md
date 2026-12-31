# Example report outcomes

![Four panels show passing diffusion, a stencil regression with matching outputs, a faster diffusion shortcut with mismatching outputs, and a timing-only inconclusive fixture. The text table below gives the same evidence.](figures/report-gallery.png)

Each marker is one pair. Its horizontal position is the candidate/reference wall-time ratio divided by the configured budget boundary. The dashed line marks that boundary. Circles to the left support meeting the budget, and triangles to the right support a regression. The plot uses a logarithmic horizontal scale.

| Outcome | Evidence | Median wall-time ratio | Boundary | Below / at / above | Outputs | Exit |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| Passing | Measured. Shifted-neighbor diffusion replaces per-cell modulo with equivalent arithmetic | 0.8711 | 1.20 | 12 / 0 / 0 | Exact field and mass match | 0 |
| Regressing | Measured. The stencil switches from `-O3` to `-O0` | 6.4473 | 1.05 | 0 / 0 / 12 | Identical output bytes | 1 |
| Numerical mismatch | Measured. The candidate skips diffusion and returns zeros | 0.5512 | 1.20 | 12 / 0 / 0 | Exact field and independent mass checks both fail | 1 |
| Inconclusive | Timing-only fixture. Five of six pairs are below the boundary, with a one-sided p-value of 0.1094 | 1.0000 | 1.05 | 5 / 0 / 1 | Explicitly skipped | 2 |

The first three rows came from Sciregress 0.1.0 on Linux x86-64 on an AMD
Ryzen AI 7 350, with Python 3.12.15 for diffusion and GCC 16.2.0 for the
stencil, using one warm-up and 12 measured pairs. The fourth row uses the
[version 1 report fixture](../tests/fixtures/report-v1/report.json).
The [figure data](figures/report-gallery.json) stores the ratios and
timing evidence plotted here. Performance estimates are specific to the
recorded runs.

## Reproduce the outcomes

From a checkout or unpacked source archive with Sciregress installed:

```sh
gallery="$(mktemp -d)"
sh examples/stencil/build.sh
sciregress run --strict examples/diffusion/experiment.toml --output "$gallery/pass"
sciregress run --strict examples/stencil/experiment-regression.toml --output "$gallery/regress" || test "$?" -eq 1
sciregress run --strict examples/diffusion/experiment-shortcut.toml --output "$gallery/mismatch" || test "$?" -eq 1
sciregress report tests/fixtures/report-v1 --exit-code || test "$?" -eq 2
```

Check the output rather than inferring the cause from exit 1. In the
regression run, the selected output matches and the timing gate fails.
In the shortcut run, the timing gates meet their budgets and the field
comparison fails. The mass check independently finds that the candidate
lost the entire unit pulse. See the [diffusion example](../examples/diffusion/README.md)
for a second failure mode where both files match but the invariant fails.

To redraw the figure from the recorded data without taking new
measurements, install Matplotlib in an optional environment and run:

```sh
python -m pip install 'matplotlib==3.11.2'
python docs/figures/render_report_gallery.py
```

To plot your reproduced examples, give that script the four report JSON
paths in the order shown in the table. It checks the outcomes before
replacing the figure data. On a noisy host or different platform, observed
timing verdicts can differ. The [methodology guide](statistics.md) explains
how to interpret those results.

## Execution error, exit 3

An unfinished execution still saves the evidence it has. This illustrative
excerpt shows the timeout shape:

```text
Verdict — error
Numerical comparison — not_run
warmup pair 1, candidate: Exceeded 40 s
Command status — timeout
Command logs — warmup/1/candidate/
```

Inspect the failed command and confirm launcher teardown before reusing
the allocation.
