# Changelog

## 0.1.0

- Run isolated, randomized reference and candidate pairs with warm-ups,
  progress reporting, and optional strict preflight.
- Gate wall time and application metrics, including named phases from
  JSON sidecars or extractors.
- Compare exact files and scientific data with optional readers for NPZ,
  HDF5, XDMF, ADIOS2 BP5, NetCDF, and MATLAB MAT. Combine named checks and
  independent validators for scientific invariants.
- Compare NPZ arrays by logical dtype so opposite byte orders with the same
  values match.
- Save versioned JSON and Markdown reports, replay verdicts in CI, and use
  compact retention for successful work.
- Reject duplicate keys when reopening a saved report.
- Publish `summary.md` with an atomic rename, matching `report.json`.
- Include serial and MPI stencil examples, a diffusion case with a mass
  check, and configuration, CI, cluster, and troubleshooting guides.
- Repeat the diffusion example's timed phase until the clock advances,
  then record the average measured duration.
- Use `--strict` in the diffusion and Slurm example commands.
- Demonstrate OpenMP, compiler, and OpenCL backend comparisons and include
  a reproducible LAMMPS case study, visual report gallery, and methodology guide.
