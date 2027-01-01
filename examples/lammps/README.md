# LAMMPS case study · Faster neighbor search, same dynamics

This case uses LAMMPS to integrate 864 Lennard-Jones particles for 400 steps
in a periodic box. Both arms run the same input, on one process and one
thread. The reference builds its neighbor list with `nsq`. The candidate
uses the spatially binned `bin` algorithm. The cutoff, integrator,
timestep, initial state, and random seed are identical. LAMMPS documents
the different search costs and expects the two styles to give the same
answers. In Lennard-Jones units, `bin` is already the LAMMPS default.
The deliberately selected `nsq` baseline makes this a controlled
comparison between search algorithms. [LAMMPS neighbor algorithms](https://docs.lammps.org/neighbor.html)

## Reproduce the comparison

Use an existing LAMMPS installation with `lmp` on your `PATH`, or reproduce
the software used below with the Linux x86-64 wheels in a disposable
Python 3.12 environment. Run the following from a Sciregress checkout or
unpacked source archive.

```sh
python3.12 -m venv .venv-lammps
. .venv-lammps/bin/activate
python -m pip install . 'lammps==2025.7.22.4.0' 'mpich==5.0.2'
lmp -help
sciregress validate --strict examples/lammps/experiment.toml
sciregress run --strict examples/lammps/experiment.toml
```

The MPICH wheel supplies the library used by this LAMMPS wheel. The case
runs directly and needs no MPI launcher. If your platform has no matching
wheel, install LAMMPS separately and keep the case on one process and thread.
The test ran in seconds on the recorded host. Sciregress itself has no LAMMPS
dependency. [LAMMPS installation options](https://docs.lammps.org/Install.html)

## What the experiment checks

- **Performance.** Gate end-to-end wall time at 10% and the application's
  reported integration loop time at 5%. An extractor reads the loop timer
  from `log.lammps` outside the timed command and requires the expected
  process, step, and atom counts.
- **Numerical agreement.** Compare final unwrapped positions and velocities
  in atom-ID order. The absolute tolerance is `1e-8` in reduced units.
  The check also requires the expected final step and complete finite data.
- **Physical invariant.** In each arm separately, require the total energy
  change divided by the magnitude of the initial energy to be at most
  `2e-4`. This tolerance allows integration error in this
  finite-step NVE case. It applies to this workload and timestep.
  [LAMMPS NVE integrator](https://docs.lammps.org/fix_nve.html)

## Recorded result

Sciregress 0.1.0, LAMMPS 22 Jul 2025 Update 4, MPICH wheel 5.0.2,
Linux x86-64 on an AMD Ryzen AI 7 350. One warm-up pair and 12 measured
pairs, with seed 0. The run passed both output checks on all 12 pairs.
The [saved evidence](evidence.json) contains the pair ratios and check
statuses from that run.

| Metric | Median candidate/reference | Budget boundary | Below / at / above |
| --- | ---: | ---: | ---: |
| Whole command wall time | 0.8321 | 1.10 | 12 / 0 / 0 |
| LAMMPS loop time | 0.7176 | 1.05 | 12 / 0 / 0 |

Holm-adjusted within-budget p-values were 0.0004883 for both metrics.
The largest observed absolute position or velocity component difference
was `1.21e-13` rounded up. Both runs' relative energy drift
was about `9.37e-7`. These ratios describe this host and
short case. The expected engineering result is that `bin` preserves the
selected outputs while improving the neighbor search in this workload.

Compact retention keeps the two validator logs and metric evidence for each
pair. To inspect the raw dumps on a successful run, use `retention = "all"`.

## Why this case

| Solver considered | What it could show | Cost and reproducibility |
| --- | --- | --- |
| LAMMPS | Interchangeable neighbor search algorithms, particle-state comparison, and NVE energy drift | A small seeded input, two command-line options, and a prebuilt executable. Selected for the walkthrough. [Input scripts](https://docs.lammps.org/Commands_input.html) |
| OpenFOAM | A lid-driven cavity with velocity-field comparison and a convergence check | A useful CFD example with more mesh, case-file, and distribution-specific solver setup. [Lid-driven cavity tutorial](https://www.openfoam.com/documentation/tutorial-guide/2-incompressible-flow/2.1-lid-driven-cavity-flow) |
| Meep | Field or flux preservation at a fixed electromagnetic discretization | A good native-HDF5 example, with separate runtime setup and choices about simulation end time and convergence. [Meep tutorial](https://meep.readthedocs.io/en/stable/Python_Tutorials/Basics/) |
| GROMACS | Backend or parallel-layout comparison in molecular dynamics | Needs a prepared topology and run input. Floating-point changes complicate long trajectory comparisons. [GROMACS reproducibility](https://manual.gromacs.org/current/user-guide/mdrun-features.html) |
