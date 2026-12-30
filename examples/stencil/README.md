# Stencil example

The program updates a periodic one-dimensional grid and writes its final values
as binary doubles. The reference uses `-O0`, and the candidate uses `-O3`.
Both disable floating-point contraction so the byte-for-byte comparison checks
the same arithmetic.

From the repository root on Linux:

```sh
uv sync --locked
mkdir -p examples/stencil/build
cc -std=c11 -O0 -ffp-contract=off examples/stencil/stencil.c -o examples/stencil/build/reference
cc -std=c11 -O3 -ffp-contract=off examples/stencil/stencil.c -o examples/stencil/build/candidate
uv run --no-sync sciregress run examples/stencil/experiment.toml
```

The report includes timings, a numerical verdict, and the artifact directory.
To demonstrate a wrong but fast candidate, copy the config alongside the
original and change the candidate's step count to `1`. To demonstrate a
slowdown, exchange the two executable paths while keeping their step counts
equal. The timing verdict depends on the host and its load.

## MPI

With MPI installed, compile both programs as above using `mpicc -DUSE_MPI` in
place of `cc`. Add `launcher = ["mpiexec", "-n", "2"]` to both command
tables. Run the comparison inside an existing allocation. The example exchanges
one halo value with each periodic neighbor and writes rank-ordered output from
rank zero, so the two builds can be checked byte for byte.
