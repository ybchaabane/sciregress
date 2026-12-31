# Changelog

## 0.1.0 draft

- Compare a reference and candidate using randomized measured pairs, warm-ups,
  and explicit performance budgets.
- Gate wall time, application phase times, or throughput using optional JSON
  sidecars or extractor commands. Keep adjusted per-metric evidence in the
  report when several metrics are required.
- Combine exact, NumPy, HDF5, XDMF, ADIOS2 BP5, NetCDF, MATLAB MAT, and external
  output checks.
- Validate a config before execution and replay versioned reports without
  rerunning the benchmark.
- Keep full output by default, or reclaim the work files from successful
  pairs while retaining logs and evidence.
- Support Linux and Python 3.11–3.14 for the core package. Scientific readers
  are optional extras.
