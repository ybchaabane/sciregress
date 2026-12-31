# Stencil example

The program updates a periodic one-dimensional grid and writes its final values
as binary doubles. The reference uses `-O0`, and the candidate uses `-O3`.
Both disable floating-point contraction so the byte-for-byte comparison checks
the same arithmetic.

From the repository root on Linux:

```sh
uv sync --locked
sh examples/stencil/build.sh
uv run --no-sync sciregress validate --strict examples/stencil/experiment.toml
uv run --no-sync sciregress run --strict examples/stencil/experiment.toml
```

The report includes timings, a numerical verdict, and the artifact directory.
To demonstrate a wrong but fast candidate, copy the config alongside the
original and change the candidate's step count to `1`. To demonstrate a
slowdown, exchange the two executable paths while keeping their step counts
equal. The timing verdict depends on the host and its load.

## MPI

With a matching MPI compiler and launcher available, run from the source
distribution or checkout. On a cluster, run the last two commands inside
an existing allocation with resources for at least two ranks.

```sh
sh examples/stencil/build-mpi.sh
sciregress validate --strict examples/stencil/experiment-mpi.toml
sciregress run --strict examples/stencil/experiment-mpi.toml
```

Set `MPICC` if the compiler wrapper is installed under another name.
Both arms in the sample launch two MPI ranks. The program exchanges one
halo value with each periodic neighbor and writes rank-ordered output
from rank zero, so the two builds can be checked byte for byte.
See [Running inside a Slurm allocation](../../docs/cluster.md) for site launchers.
