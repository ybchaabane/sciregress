# Choosing a scientific benchmarking tool

Sciregress is for an A/B decision on two runnable commands. Bring the
builds, input, and machine allocation. Sciregress runs paired experiments,
applies explicit performance budgets, and checks outputs or scientific
invariants in the same experiment. It fits between a quick command timing
and a system-wide benchmarking suite.

| Tool | What to use it for | How it relates to Sciregress |
| --- | --- | --- |
| ASV (airspeed velocity) | Track benchmarks across project revisions and environments, publish historical charts, and locate performance changes. It also compares two revisions with `asv continuous`. | Use ASV for trends, revision comparisons and bisecting regressions. Use Sciregress when the two built commands need a paired timing verdict and a numerical output check in one experiment. [ASV usage](https://asv.readthedocs.io/en/stable/using.html) |
| pytest-benchmark | Time Python callables inside pytest and compare saved benchmark statistics, with a threshold that can fail a test. | Use it alongside Python assertions and fixtures. Sciregress starts fresh processes and can compare scientific files or run an independent validator. [Comparing past runs](https://pytest-benchmark.readthedocs.io/en/latest/comparing.html) |
| ReFrame | Run HPC regression suites across systems, scheduler partitions, and programming environments. Define sanity and performance checks with system-specific references. | Use ReFrame for cluster-wide coverage and scheduler integration. Use Sciregress inside an existing allocation to answer a focused reference-versus-candidate question. [ReFrame tutorial](https://reframe-hpc.readthedocs.io/en/stable/tutorial.html) |
| Hyperfine | Explore whole-command timing with warm-ups, preparation hooks, parameter scans, and exports. | Use Hyperfine to investigate CLI runtimes quickly. Sciregress adds paired ordering, budget verdicts, and explicitly selected output checks. [Hyperfine documentation](https://github.com/sharkdp/hyperfine) |
| Google Benchmark | Microbenchmark C++ kernels or functions in process. Interleave repetitions and record counters or manually timed GPU work. | Use it to isolate a hot kernel and diagnose changes. Use Sciregress to test the complete solver command, including setup and outputs. Google Benchmark also supplies a separate result comparison tool. [User guide](https://google.github.io/benchmark/user_guide.html) · [Comparison tools](https://google.github.io/benchmark/tools.html) |
| CTest | Run a project's existing command and correctness suite as part of CMake. | Keep broad correctness checks in CTest. A CTest case can also invoke Sciregress for a specific performance budget and carry its exit code. [CTest manual](https://cmake.org/cmake/help/latest/manual/ctest.1.html) |

For example, profile a slow kernel with Google Benchmark, then run a
Sciregress experiment to see whether the optimization matters end to end and
preserves the output. Use a project benchmark service or ASV when you also
need durable performance history. Sciregress leaves building, scheduling,
profiling, and long-term retention to the surrounding tools.
