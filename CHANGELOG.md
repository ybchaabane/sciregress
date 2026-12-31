# Changelog

## 0.1.0rc5 (2026-12-31)

- Warn about local paths before a run and add `run --strict` to stop before creating artifacts.
- Explain how to launch or stage executables located beside the experiment file.
- Reject unknown comparison and timing statuses when reopening a saved report.
- Run the packaged diffusion and two-rank MPI examples in CI.

## 0.1.0rc4 (2026-12-31)

- Show pair progress and return saved verdicts with `report --exit-code`.
- Validate saved reports and reject nonpositive command timings.
- Preflight command and file paths, stage declared input files, and optionally check warm-up outputs.
- Expose `validate_config`, add the `all` extra, and document complete MPI and diffusion examples.

## 0.1.0rc3 (2026-12-31)

- Document installing wheel extras locally and in CI.
- Link README guides and the license to the files in the source archive.

## 0.1.0rc2 (2026-12-31)

- Ship the docs, examples, tests, and contributor guide in the source distribution. CI runs the stencil from those packaged files.
- Report missing or unreadable exact and NPZ outputs as operational errors.
- Accept XDMF sidecars with inline-only DataItems.
- Record applied wall-time and application metric budgets in JSON reports.
- Support `python -m sciregress` and report missing commands as CLI usage errors.
- Restrict package installation to Python 3.11–3.14 and clarify installation, stdin, warm-up, and artifact behavior.

## 0.1.0rc1 (2026-12-31)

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
