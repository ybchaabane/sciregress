"""Load and validate a versioned regression experiment."""

import math
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(ValueError):
    """An experiment could not be loaded or validated."""


@dataclass(frozen=True)
class Command:
    argv: tuple[str, ...]
    launcher: tuple[str, ...]
    env: dict[str, str] = field(repr=False)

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


@dataclass(frozen=True)
class Comparison:
    mode: str
    paths: tuple[Path, ...] = ()
    argv: tuple[str, ...] = ()
    atol: float = 0.0
    rtol: float = 0.0
    allow_matching_nan: bool = False


@dataclass(frozen=True)
class Config:
    source: Path
    reference: Command
    candidate: Command
    timing: Timing
    comparison: Comparison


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
    table = _table(value, where, {"argv", "launcher", "env"})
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
    return Command(
        _argv(table.get("argv"), f"{where}.argv"),
        _argv(table.get("launcher", []), f"{where}.launcher", required=False),
        dict(variables),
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
        {"pairs", "warmup_pairs", "seed", "slowdown_budget", "timeout_seconds"},
    )
    defaults = Timing()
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
    )


def _comparison(value: object) -> Comparison:
    modes = {
        "none": set(),
        "exact": {"paths"},
        "npz": {"paths", "atol", "rtol", "allow_matching_nan"},
        "external": {"argv"},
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

    paths = tuple(
        Path(item) for item in _strings(table.get("paths"), "comparison.paths")
    )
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
    if any(path.suffix != ".npz" for path in paths):
        raise ConfigError("comparison.paths must have the .npz suffix in npz mode")
    if type(table.get("allow_matching_nan", False)) is not bool:
        raise ConfigError("comparison.allow_matching_nan must be a boolean")
    return Comparison(
        mode,
        paths=paths,
        atol=_number(table.get("atol"), "comparison.atol"),
        rtol=_number(table.get("rtol"), "comparison.rtol"),
        allow_matching_nan=table.get("allow_matching_nan", False),
    )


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
        {"version", "reference", "candidate", "timing", "comparison"},
    )
    if type(document.get("version")) is not int or document["version"] != 1:
        raise ConfigError("experiment.version must be 1")
    return Config(
        source,
        _command(document.get("reference"), "reference"),
        _command(document.get("candidate"), "candidate"),
        _timing(document.get("timing", {})),
        _comparison(document.get("comparison")),
    )
