# SPDX-License-Identifier: Apache-2.0

"""Load and validate a versioned regression experiment."""

import math
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .metrics import MetricGate


class ConfigError(ValueError):
    """An experiment could not be loaded or validated."""


@dataclass(frozen=True)
class Command:
    argv: tuple[str, ...]
    launcher: tuple[str, ...]
    env: dict[str, str] = field(repr=False)
    metrics_path: Path | None = None
    metrics_extractor: tuple[str, ...] = ()
    inputs: tuple[Path, ...] = ()

    def resolve(self, config_dir: Path) -> tuple[str, ...]:
        return tuple(
            argument.replace("{config_dir}", str(config_dir))
            for argument in (*self.launcher, *self.argv)
        )


@dataclass(frozen=True)
class Timing:
    pairs: int = 12
    warmup_pairs: int = 1
    seed: int = 0
    slowdown_budget: float = 0.05
    timeout_seconds: float = 600.0
    compare_warmups: bool = False


@dataclass(frozen=True)
class Comparison:
    mode: str
    paths: tuple[Path, ...] = ()
    argv: tuple[str, ...] = ()
    atol: float = 0.0
    rtol: float = 0.0
    allow_matching_nan: bool = False
    datasets: tuple[str, ...] = ()
    variables: tuple[str, ...] = ()
    steps: tuple[int, int] | None = None


@dataclass(frozen=True)
class Config:
    source: Path
    reference: Command
    candidate: Command
    timing: Timing
    comparison: Comparison | None
    metric_gates: tuple[MetricGate, ...] = ()
    named_checks: tuple[tuple[str, Comparison], ...] = ()
    retention: str = "all"
    provenance: dict = field(default_factory=dict)

    @property
    def comparisons(self) -> tuple[tuple[str | None, Comparison], ...]:
        if self.comparison is not None:
            return ((None, self.comparison),)
        return self.named_checks


def _table(value: object, where: str, allowed: set[str]) -> dict:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a table")
    unknown = set(value) - allowed
    if unknown:
        raise ConfigError(f"{where} has unknown keys: {', '.join(sorted(unknown))}")
    return value


def _strings(value: object, where: str, *, required: bool = True) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or (required and not value)
        or any(not isinstance(item, str) or "\0" in item for item in value)
    ):
        raise ConfigError(f"{where} must be an array of strings without NUL bytes")
    return tuple(value)


def _argv(value: object, where: str, *, required: bool = True) -> tuple[str, ...]:
    args = _strings(value, where, required=required)
    if args and not args[0]:
        raise ConfigError(f"{where} must start with an executable")
    return args


def _command(value: object, where: str) -> Command:
    table = _table(
        value,
        where,
        {"argv", "launcher", "env", "metrics_path", "metrics_extractor", "inputs"},
    )
    variables = table.get("env", {})
    if not isinstance(variables, dict) or any(
        not name
        or "=" in name
        or "\0" in name
        or not isinstance(item, str)
        or "\0" in item
        for name, item in variables.items()
    ):
        raise ConfigError(f"{where}.env must map valid environment names to strings")
    if "metrics_path" in table and "metrics_extractor" in table:
        raise ConfigError(f"{where} must choose one metric source")
    metrics_path = None
    if "metrics_path" in table:
        (raw,) = _strings([table["metrics_path"]], f"{where}.metrics_path")
        metrics_path = Path(raw)
        if (
            metrics_path.is_absolute()
            or metrics_path == Path(".")
            or ".." in metrics_path.parts
        ):
            raise ConfigError(
                f"{where}.metrics_path must name a file inside the work directory"
            )
    inputs = tuple(
        Path(name)
        for name in _strings(table.get("inputs", []), f"{where}.inputs", required=False)
    )
    if len(set(inputs)) != len(inputs) or any(
        path == Path(".") or path.is_absolute() or ".." in path.parts for path in inputs
    ):
        raise ConfigError(
            f"{where}.inputs must contain unique files relative to the config directory"
        )
    return Command(
        _argv(table.get("argv"), f"{where}.argv"),
        _argv(table.get("launcher", []), f"{where}.launcher", required=False),
        dict(variables),
        metrics_path,
        _argv(table["metrics_extractor"], f"{where}.metrics_extractor")
        if "metrics_extractor" in table
        else (),
        inputs,
    )


def _integer(value: object, where: str, minimum: int) -> int:
    if type(value) is not int or value < minimum:
        raise ConfigError(f"{where} must be an integer of at least {minimum}")
    return value


def _number(value: object, where: str, *, positive: bool = False) -> float:
    if (
        type(value) not in (int, float)
        or not math.isfinite(value)
        or value < 0
        or (positive and value == 0)
    ):
        adjective = "positive" if positive else "nonnegative"
        raise ConfigError(f"{where} must be a finite {adjective} number")
    return float(value)


def _timing(value: object) -> Timing:
    table = _table(
        value,
        "timing",
        {
            "pairs",
            "warmup_pairs",
            "seed",
            "slowdown_budget",
            "timeout_seconds",
            "compare_warmups",
        },
    )
    defaults = Timing()
    compare_warmups = table.get("compare_warmups", False)
    if type(compare_warmups) is not bool:
        raise ConfigError("timing.compare_warmups must be a boolean")
    return Timing(
        pairs=_integer(table.get("pairs", defaults.pairs), "timing.pairs", 5),
        warmup_pairs=_integer(
            table.get("warmup_pairs", defaults.warmup_pairs), "timing.warmup_pairs", 0
        ),
        seed=_integer(table.get("seed", defaults.seed), "timing.seed", 0),
        slowdown_budget=_number(
            table.get("slowdown_budget", defaults.slowdown_budget),
            "timing.slowdown_budget",
        ),
        timeout_seconds=_number(
            table.get("timeout_seconds", defaults.timeout_seconds),
            "timing.timeout_seconds",
            positive=True,
        ),
        compare_warmups=compare_warmups,
    )


def _metric_gates(value: object) -> tuple[MetricGate, ...]:
    table = _table(value, "metrics", {"gate"})
    declarations = table.get("gate")
    if not isinstance(declarations, list) or not declarations:
        raise ConfigError("metrics.gate must contain at least one gate")

    gates = []
    names = set()
    for index, declaration in enumerate(declarations, 1):
        where = f"metrics.gate[{index}]"
        gate = _table(declaration, where, {"name", "direction", "budget"})
        (name,) = _strings([gate.get("name")], f"{where}.name")
        if not name or name.strip() != name or name in names:
            raise ConfigError(f"{where}.name must be nonempty and unique")
        (direction,) = _strings([gate.get("direction")], f"{where}.direction")
        if name == "wall_time" and direction != "lower":
            raise ConfigError(f"{where}: wall_time requires the lower direction")
        try:
            gates.append(
                MetricGate(
                    name, direction, _number(gate.get("budget"), f"{where}.budget")
                )
            )
        except ValueError as error:
            raise ConfigError(str(error)) from error
        names.add(name)
    return tuple(gates)


def _comparison(value: object) -> Comparison:
    modes = {
        "none": set(),
        "exact": {"paths"},
        "npz": {"paths", "atol", "rtol", "allow_matching_nan"},
        "external": {"argv"},
        "hdf5": {"path", "datasets", "atol", "rtol", "allow_matching_nan"},
        "adios2": {"path", "variables", "steps", "atol", "rtol", "allow_matching_nan"},
        "xdmf": {"path", "atol", "rtol", "allow_matching_nan"},
        "netcdf": {"path", "variables", "atol", "rtol", "allow_matching_nan"},
        "mat": {"path", "variables", "atol", "rtol", "allow_matching_nan"},
    }
    if not isinstance(value, dict) or not isinstance(value.get("mode"), str):
        raise ConfigError("comparison.mode is required; use 'none' for timing only")
    mode = value["mode"]
    if mode not in modes:
        raise ConfigError(f"unknown comparison.mode: {mode}")
    table = _table(value, "comparison", {"mode", *modes[mode]})
    if mode == "external":
        return Comparison(mode, argv=_argv(table.get("argv"), "comparison.argv"))
    if mode == "none":
        return Comparison(mode)

    raw_paths = (
        [table.get("path")]
        if mode in {"hdf5", "adios2", "xdmf", "netcdf", "mat"}
        else table.get("paths")
    )
    paths = tuple(Path(item) for item in _strings(raw_paths, "comparison output paths"))
    if any(
        path.is_absolute() or path == Path(".") or ".." in path.parts for path in paths
    ):
        raise ConfigError(
            "comparison.paths must name files relative to each command directory"
        )
    if len(set(paths)) != len(paths):
        raise ConfigError("comparison.paths contains a duplicate file")
    if mode == "exact":
        return Comparison(mode, paths=paths)
    if mode == "npz" and any(path.suffix != ".npz" for path in paths):
        raise ConfigError("comparison.paths must have the .npz suffix in npz mode")
    if type(table.get("allow_matching_nan", False)) is not bool:
        raise ConfigError("comparison.allow_matching_nan must be a boolean")
    datasets = ()
    variables = ()
    steps = None
    if mode == "hdf5":
        datasets = _strings(table.get("datasets"), "comparison.datasets")
        if len(set(datasets)) != len(datasets) or any(
            not name.startswith("/")
            or any(part in {"", ".", ".."} for part in name[1:].split("/"))
            for name in datasets
        ):
            raise ConfigError(
                "comparison.datasets must contain unique absolute HDF5 dataset paths"
            )
    if mode == "netcdf":
        names = _strings(table.get("variables"), "comparison.variables")
        variables = tuple("/" + name.removeprefix("/") for name in names)
        if len(set(variables)) != len(variables) or any(
            part in {"", ".", ".."}
            for name in variables
            for part in name[1:].split("/")
        ):
            raise ConfigError(
                "comparison.variables must contain unique NetCDF variable paths"
            )
    elif mode == "mat":
        variables = _strings(table.get("variables"), "comparison.variables")
        if len(set(variables)) != len(variables) or any(
            not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]*", name) for name in variables
        ):
            raise ConfigError(
                "comparison.variables must contain unique MATLAB variable names"
            )
    elif mode == "adios2":
        variables = _strings(table.get("variables"), "comparison.variables")
        if len(set(variables)) != len(variables) or any(not name for name in variables):
            raise ConfigError(
                "comparison.variables must contain unique nonempty ADIOS2 variable names"
            )
        if "steps" in table:
            bounds = table["steps"]
            if not isinstance(bounds, list) or len(bounds) != 2:
                raise ConfigError("comparison.steps must be [start, stop]")
            start = _integer(bounds[0], "comparison.steps start", 0)
            stop = _integer(bounds[1], "comparison.steps stop", start + 1)
            steps = (start, stop)
    return Comparison(
        mode,
        paths=paths,
        atol=_number(table.get("atol"), "comparison.atol"),
        rtol=_number(table.get("rtol"), "comparison.rtol"),
        allow_matching_nan=table.get("allow_matching_nan", False),
        datasets=datasets,
        variables=variables,
        steps=steps,
    )


def _named_checks(value: object) -> tuple[tuple[str, Comparison], ...]:
    table = _table(value, "comparison", {"check"})
    declarations = table.get("check")
    if not isinstance(declarations, list) or not declarations:
        raise ConfigError("comparison.check must contain at least one check")

    checks = {}
    for index, declaration in enumerate(declarations, 1):
        where = f"comparison.check[{index}]"
        if not isinstance(declaration, dict):
            raise ConfigError(f"{where} must be a table")
        name = declaration.get("name")
        if not isinstance(name, str) or not re.fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name
        ):
            raise ConfigError(
                f"{where}.name must use letters, digits, underscores or hyphens"
            )
        if name in checks:
            raise ConfigError(f"{where}.name duplicates check {name!r}")
        try:
            policy = _comparison(
                {key: item for key, item in declaration.items() if key != "name"}
            )
        except ConfigError as error:
            raise ConfigError(f"{where} ({name}): {error}") from error
        if policy.mode == "none":
            raise ConfigError(
                f"{where}: none is only supported as a standalone comparison mode"
            )
        checks[name] = policy
    return tuple(checks.items())


PROVENANCE_FIELDS = {
    "experiment",
    "workload",
    "hardware",
    "mpi",
    "reference_revision",
    "candidate_revision",
    "metrics",
}
IDENTIFIER = r"[A-Za-z0-9][A-Za-z0-9._:/+@-]{0,127}"


def _identifier(value, where):
    if not isinstance(value, str) or not re.fullmatch(IDENTIFIER, value):
        raise ConfigError(
            f"{where} must be a nonempty identifier of at most 128 characters"
        )
    return value


def _provenance(value):
    table = _table(value, "provenance", PROVENANCE_FIELDS)
    declared = {
        key: _identifier(item, f"provenance.{key}")
        for key, item in table.items()
        if key != "metrics"
    }
    if "metrics" in table:
        metrics = table["metrics"]
        if not isinstance(metrics, dict) or any(
            not key or key.strip() != key or key == "wall_time" or "\0" in key
            for key in metrics
        ):
            raise ConfigError(
                "provenance.metrics must map application metric names to identifiers"
            )
        declared["metrics"] = {
            key: _identifier(item, f"provenance.metrics.{key}")
            for key, item in metrics.items()
        }
    return declared


def load_config(path: str | Path) -> Config:
    """Load an experiment and reject unsupported fields before it can execute."""
    source = Path(path).expanduser().resolve()
    try:
        with source.open("rb") as stream:
            document = tomllib.load(stream)
    except (OSError, ValueError) as error:
        raise ConfigError(f"{source}: {error}") from error

    document = _table(
        document,
        "experiment",
        {
            "version",
            "reference",
            "candidate",
            "timing",
            "comparison",
            "metrics",
            "artifacts",
            "provenance",
        },
    )
    if type(document.get("version")) is not int or document["version"] != 1:
        raise ConfigError("experiment.version must be 1")
    reference = _command(document.get("reference"), "reference")
    candidate = _command(document.get("candidate"), "candidate")
    timing_table = document.get("timing", {})
    timing = _timing(timing_table)
    gates = _metric_gates(document["metrics"]) if "metrics" in document else ()
    if gates and "slowdown_budget" in timing_table:
        raise ConfigError(
            "set the wall_time budget in metrics.gate when declaring explicit gates"
        )
    if any(gate.name != "wall_time" for gate in gates):
        for name, command in (("reference", reference), ("candidate", candidate)):
            if command.metrics_path is None and not command.metrics_extractor:
                raise ConfigError(
                    f"{name} requires a metric source for application gates"
                )
    comparison = document.get("comparison")
    named = isinstance(comparison, dict) and "check" in comparison
    artifacts = _table(document.get("artifacts", {}), "artifacts", {"retention"})
    retention = artifacts.get("retention", "all")
    if retention not in ("all", "failures"):
        raise ConfigError("artifacts.retention must be 'all' or 'failures'")
    return Config(
        source,
        reference,
        candidate,
        timing,
        None if named else _comparison(comparison),
        gates,
        _named_checks(comparison) if named else (),
        retention,
        _provenance(document.get("provenance", {})),
    )
