# Machine-readable formats

Sciregress packages JSON Schema Draft 2020-12 contracts for the
[experiment](../src/sciregress/schemas/experiment-v1.json),
[run report](../src/sciregress/schemas/report-v1.json), and
[application metrics](../src/sciregress/schemas/metrics-v1.json).
They can be exported from a base installation.

```sh
sciregress schema experiment --version 1 > experiment-v1.schema.json
sciregress schema report --version 1 > report-v1.schema.json
sciregress schema metrics --version 1 > metrics-v1.schema.json
```

The experiment schema describes TOML after parsing into a JSON-compatible
mapping. Use it in editors and integrations that support JSON Schema for
TOML. The metrics schema describes the JSON sidecar written by either
the application or its extractor.

The schemas describe the wire shape. Use `sciregress validate` for the
authoritative config validation, including path rules and conditions across
tables. For example, JSON Schema cannot resolve symlinks, reject duplicate
JSON keys after they have been parsed, or check that every measured pair
supplies compatible metric units. Sciregress continues to use its existing
validators and has no runtime JSON Schema dependency.

Report consumers should accept unknown keys. Fields such as provenances,
metric gates, and retention records appear when available. `timing` can
be null for an interrupted or still-running experiment, and an
informational wall-time summary can omit budget evidence. A previously
saved v1 report can still be opened with `sciregress report`.
