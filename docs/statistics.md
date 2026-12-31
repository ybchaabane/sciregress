# How performance verdicts work

Sciregress evaluates whether a candidate meets a practical budget. Choose
that budget and the number of pairs before collecting measurements.

## Pairing and timing

Each pair launches the reference and candidate once in separate work
directories. A seeded pseudorandom draw chooses their order independently
for each pair. The two launches are sequential. Pairing helps share local
conditions such as clock speed or background load. Random order spreads
first-launch effects across the arms. It can still produce unequal counts
of each order. Warm-ups use the same execution model and never enter
timing inference.

Wall time includes the launcher, initialization, computation, and
shutdown. Staging and validators are outside that timer. Application metrics
use their own reported timing boundaries, units, and aggregation. A loop
timer and whole-command wall time can support different conclusions.

## Thresholds and the one-sided sign test

For every required metric, form the ratio `candidate / reference` in each
measured pair. A sample for a gate must be positive and finite. For a
lower-is-better metric, the boundary is `1 + budget`. For a higher-is-better
metric, it is `1 - budget`.

| Gate | Example budget | Boundary | Within-budget evidence |
| --- | ---: | ---: | --- |
| Wall time or compute time | 5% allowed slowdown | 1.05 | Ratios strictly below 1.05 |
| Throughput | 5% allowed loss | 0.95 | Ratios strictly above 0.95 |

The two one-sided tests use separate counts. For a side with `k` pairs
strictly beyond the threshold in that direction out of `n` measured pairs,
the p-value is the upper binomial tail `Pr[Binomial(n, 0.5) ≥ k]`.
Exactly-on-boundary ratios support neither side and **stay in the
denominator**. That is conservative for either directional test.
The default wall-time gate compares each p-value to the fixed 0.05 cutoff.

For example, with six measured pairs, five below the boundary give a
within-budget p-value of 7/64, or 0.1094. All six below give 1/64, or
0.0156. The median can be below the boundary in both cases. It describes the
observed effect size and does not determine the verdict.

## Multiple required metrics

Explicit metric gates use [Holm's step-down correction](https://www.ime.usp.br/~abe/lista/pdf4R8xPVzCnX.pdf).
The implementation applies it separately to the family of regression
p-values and to the family of within-budget p-values. With `m` gates, sort
each family's raw p-values. The first is tested at `0.05 / m`, then the
second at `0.05 / (m - 1)` if the first passed, and so on. The report
provides equivalent adjusted p-values to compare directly with 0.05.
Holm accounts for testing several gates even if their metrics are
correlated. The two directional families are separate. The implementation
does not provide a single joint 5% guarantee across both directions,
across different experiments, or across repeated looks at the measurements.

An operational or validator error takes precedence. A numerical mismatch or
confirmed performance regression fails the run. With no failure, any
unresolved gate makes it inconclusive. A pass requires all selected output
checks to pass or be explicitly skipped and every required gate to be
within budget. In particular, evidence of meeting a 5% slowdown budget
does not establish that the candidate is faster than the reference.

## Choosing the number of pairs

The smallest possible one-sided p-value from `n` pairs is `2^-n`. The
minimum below assumes unanimous signs and the first Holm cutoff. It is
a feasibility check. Real sampling plans usually need more pairs.

| Required gates | Minimum measured pairs |
| ---: | ---: |
| 1 | 5 |
| 2 | 6 |
| 4 | 7 |
| 8 | 8 |

At 12 pairs for one gate, 10 on the same side are enough (79/4096 ≈ 0.0193),
while nine are insufficient. At the first Holm cutoff for four gates,
11 of 12 are needed. As an example, if the probability of landing on the
desired side is 0.8 and pairs are independent, 12 pairs give about a 56%
chance of seeing at least 10 favorable pairs. Use a representative pilot
to choose a meaningful budget and a plausible sign probability, then
plan a fresh experiment with enough pairs. Close-to-boundary effects or
frequent ties can require substantially more observations.

## Assumptions and limitations

- The binomial model assumes independent pair signs and, under a given
  directional null, at most a 50% chance of favoring that direction. Pairing
  and random order help with drift. They do not remove thermal effects,
  shared filesystems, queue placement differences, or autocorrelation
  across pairs.
- Use equivalent inputs, output precision, convergence criteria, ranks,
  threads, and device placement unless the change under study is one of
  those controls. Make runs long enough for the phase you care about to
  dominate launch jitter, or gate a separately measured phase.
- The sign test uses counts rather than magnitudes. One very slow pair
  counts once, just as a pair slightly over budget does. Inspect the ratios
  and logs if tails or outliers matter. This is not a tail-latency guarantee.
- An inconclusive result means this experiment did not resolve the budget.
  Repeatedly rerunning until a result passes or changing the threshold after
  seeing the data invalidates the stated inference. Plan a fresh run after
  fixing the noisy conditions or revising the sampling plan.

See the [report examples](report-examples.md) and the
[configuration reference](configuration.md) for the corresponding fields.
