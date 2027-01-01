# Running inside a Slurm allocation

Build the executables and prepare inputs before starting a measured job.
Install Sciregress into an environment available on the compute nodes. Set
both arms' launcher explicitly if they use different executables, modules, or
rank counts. This single-node example uses a two-rank Open MPI allocation.

```toml
version = 1

[reference]
argv = ["{config_dir}/bin/reference", "{config_dir}/case.json"]
launcher = ["mpirun", "--bind-to", "core"]
env = { OMP_NUM_THREADS = "1" }

[candidate]
argv = ["{config_dir}/bin/candidate", "{config_dir}/case.json"]
launcher = ["mpirun", "--bind-to", "core"]
env = { OMP_NUM_THREADS = "1" }

[comparison]
mode = "exact"
paths = ["result.bin"]

[artifacts]
retention = "failures"
```

Open MPI can use the active Slurm allocation to launch the allocated ranks.
Direct launch through `srun` depends on the site's MPI and PMIx support. Use
the runtime modules and placement settings recommended at your site.
[Open MPI and Slurm](https://docs.open-mpi.org/en/main/launching-apps/slurm.html)

Run Sciregress once per experiment from the batch script, after setting up the
environment. The application launchers inside the TOML launch the MPI ranks.

```sh
#!/bin/bash -l
#SBATCH --nodes=1
#SBATCH --ntasks=2
#SBATCH --cpus-per-task=1
#SBATCH --time=00:10:00

set -euo pipefail
# Load your site MPI modules and activate the Sciregress environment here.
sciregress validate --strict experiment.toml
exec sciregress run --strict experiment.toml --output "${SLURM_SUBMIT_DIR}/sciregress-runs"
```

Choose a run directory on a filesystem that all participating ranks can
access. Compact retention still needs space for both outputs of the current
pair. Sciregress manages local process groups. MPI and Slurm manage ranks or
job steps outside that process group. Verify teardown for your launcher and
check the job or step state before deleting run data. [Slurm cancellation](https://slurm.schedmd.com/scancel.html)
