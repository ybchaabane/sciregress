# Example report outcomes

The final report combines correctness with the required performance gates.
These shortened examples show what to look for.

## Output mismatch, exit 1

```text
Verdict — failed
Numerical comparison — mismatch
Performance — within_budget
First failing output check — timed pair 1, result.bin: different
Run artifacts — timed/1/
```

The timing evidence meets the budget. The selected output comparison failed.
Inspect the pair's work directories and validator logs.

## Inconclusive timing, exit 2

```text
Verdict — inconclusive
Numerical comparison — match
Performance — inconclusive
Median candidate/reference ratio — 1.0000
Slowdown boundary (candidate/reference) — 1.0500
Pairs below / at / above boundary — 5 / 0 / 1
One-sided p-values below / above — 0.1094 / 0.9844
Neither direction met the 5% significance threshold.
```

The median is within the budget, but five of six pairs on the same side of
the boundary are insufficient at this threshold.

## Execution error, exit 3

```text
Verdict — error
Numerical comparison — not_run
warmup pair 1, candidate: Exceeded 40 s
Command status — timeout
Command logs — warmup/1/candidate/
```

The timed experiment did not complete. Inspect the failed command and confirm
launcher teardown before using the allocation again.
