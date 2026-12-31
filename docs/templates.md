# Experiment templates

Run these commands from the checkout or unpacked source archive with
Sciregress installed. The templates change one control at a time and
leave outputs in each arm's fresh work directory.

| What changes | Config | What to keep fixed |
| --- | --- | --- |
| Serial optimization flags | [Serial stencil](../examples/stencil/experiment.toml) | Compiler, input size, step count, and floating-point options |
| MPI build | [Two-rank stencil](../examples/stencil/experiment-mpi.toml) | Rank count, placement, and work per rank |
| OpenMP thread count | [OpenMP stencil](../examples/stencil/experiment-openmp.toml) | Executable, problem size, and core allocation |
| Compiler | [Compiler stencil](../examples/stencil/experiment-compilers.toml) | Optimization flags, precision, and source |
| CPU vs GPU backend | [OpenCL smoothing](../examples/opencl/experiment.toml) | Initial field, steps, and precision |

## Serial and MPI

For the serial template, build with `sh examples/stencil/build.sh`, then
validate and run `examples/stencil/experiment.toml` with `--strict`.
The reference and candidate use `-O0` and `-O3` respectively.

For MPI, use `sh examples/stencil/build-mpi.sh` and the
`experiment-mpi.toml` config. Run inside an allocation when your site
requires it. Set `MPICC` to the compiler wrapper if it differs from
`mpicc`, and adapt the launcher in both arms together. For a meaningful
scaling comparison, hold total problem size fixed for strong scaling or
work per rank fixed for weak scaling, and choose a suitable comparison of
the resulting outputs. [Stencil instructions](../examples/stencil/README.md)
· [Slurm instructions](cluster.md)

## OpenMP

```sh
mkdir -p examples/stencil/build
gcc -std=c11 -O3 -ffp-contract=off -fopenmp examples/stencil/stencil.c \
  -o examples/stencil/build/stencil-openmp
sciregress validate --strict examples/stencil/experiment-openmp.toml
sciregress run --strict examples/stencil/experiment-openmp.toml
```

The same binary uses one thread in the reference and two in the candidate.
Assign at least two physical cores. The small stencil can be slower with
two threads because each step ends at a barrier. The template checks
output equality and measures that overhead as part of the command.

## Compiler comparison

```sh
mkdir -p examples/stencil/build
gcc -std=c11 -O3 -ffp-contract=off examples/stencil/stencil.c \
  -o examples/stencil/build/stencil-compiler-a
clang -std=c11 -O3 -ffp-contract=off examples/stencil/stencil.c \
  -o examples/stencil/build/stencil-compiler-b
sciregress validate --strict examples/stencil/experiment-compilers.toml
sciregress run --strict examples/stencil/experiment-compilers.toml
```

Record compiler versions and check that the flags have comparable meaning.
This stencil disables contraction and compares bytes. For a scientific
solver that permits rounding differences, select a numerical reader and
set tolerances based on the solver's accuracy requirements.

## CPU and GPU backends

Use a Linux machine with a supported OpenCL GPU and a working vendor ICD.
Install the extra dependencies in the same environment as Sciregress.

```sh
python -m pip install '.[numpy]' pyopencl
python -c 'import pyopencl as cl; print([d.name for p in cl.get_platforms() for d in p.get_devices()])'
sciregress validate --strict examples/opencl/experiment.toml
sciregress run --strict examples/opencl/experiment.toml
```

If several GPU devices are visible, set `SCIREGRESS_OPENCL_DEVICE` to a
unique substring of the target device name. The example runs the same
periodic stencil using NumPy and an OpenCL kernel, then compares the NPZ
arrays. `validate` checks the config and local paths. The actual run
initializes the driver and exercises the GPU.

The wall-time gate includes process startup, kernel build, transfers, and
output. The additional `smoothing` metric is diagnostic. In the GPU arm
it covers the dispatch loop through queue completion. Compare end-to-end
timings when a user pays all setup costs. Consider an explicit phase gate
if the steady-state loop is the experiment's actual subject.

In a 12-pair validation on an AMD Radeon 860M with Mesa Rusticl, all
fields matched within tolerance. The median diagnostic phase times were
84 ms on the CPU and 5.4 ms on the GPU. The median **whole-command** ratio
was 1.2275 and all 12 pairs exceeded the 1.05 boundary, so the wall-time
gate reported a regression. The CPU and GPU phase definitions include
different host work, so use the figures only to explain this run's scope.
[PyOpenCL device and driver setup](https://documen.tician.de/pyopencl/misc.html)
