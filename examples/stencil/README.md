# Stencil example

The program updates a periodic one-dimensional grid and writes its final values
as binary doubles. The reference uses `-O0`, and the candidate uses `-O3`.
Both disable floating-point contraction so the byte-for-byte comparison checks
the same arithmetic.

From the repository root on Linux:

```sh
uv sync --locked
sh examples/stencil/build.sh
uv run --no-sync sciregress run examples/stencil/experiment.toml
```

The report includes timings, a numerical verdict, and the artifact directory.
To demonstrate a wrong but fast candidate, copy the config alongside the
original and change the candidate's step count to `1`. To demonstrate a
slowdown, exchange the two executable paths while keeping their step counts
equal. The timing verdict depends on the host and its load.

## MPI

With MPI installed, set `CC` to a compiler wrapper that invokes
`mpicc -DUSE_MPI`, or compile the two variants manually using
`mpicc -DUSE_MPI` in place of `cc`. Add `launcher = ["mpiexec", "-n", "2"]` to both command
tables. Run the comparison inside an existing allocation. The example exchanges
one halo value with each periodic neighbor and writes rank-ordered output from
rank zero, so the two builds can be checked byte for byte.
