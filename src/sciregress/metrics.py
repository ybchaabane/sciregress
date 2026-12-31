# SPDX-License-Identifier: Apache-2.0

"""Read the application metrics emitted by a completed command."""

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class Metric:
    value: float
    unit: str
    description: str | None = None


@dataclass(frozen=True)
class MetricGate:
    name: str
    direction: Literal["lower", "higher"]
    budget: float

    def __post_init__(self) -> None:
        if self.direction not in {"lower", "higher"}:
            raise ValueError(f"{self.name}: metric direction must be lower or higher")
        if not math.isfinite(self.budget) or self.budget < 0:
            raise ValueError(
                f"{self.name}: metric budget must be finite and nonnegative"
            )
        if self.direction == "higher" and self.budget >= 1:
            raise ValueError(f"{self.name}: a higher-is-better budget must be below 1")


def _unique_object(items: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _number(value: object, name: str) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"metric {name!r} must have a finite numeric value")
    try:
        number = float(value)
    except OverflowError as error:
        raise ValueError(f"metric {name!r} must have a finite numeric value") from error
    if not math.isfinite(number):
        raise ValueError(f"metric {name!r} must have a finite numeric value")
    return number


def _metric(name: str, entry: object) -> Metric:
    if not name or name.strip() != name or name == "wall_time":
        raise ValueError(f"invalid or reserved metric name {name!r}")
    if not isinstance(entry, dict) or entry.keys() - {"value", "unit", "description"}:
        raise ValueError(
            f"metric {name!r} must specify value, unit and optional description"
        )
    unit = entry.get("unit")
    if not isinstance(unit, str) or not unit or unit.strip() != unit:
        raise ValueError(f"metric {name!r} must have a nonempty unit")
    description = entry.get("description")
    if "description" in entry and not (
        isinstance(description, str) and description.strip()
    ):
        raise ValueError(
            f"metric {name!r} must have a nonempty description if supplied"
        )
    return Metric(_number(entry.get("value"), name), unit, description)


def read_metrics(path: Path) -> dict[str, Metric]:
    """Read a v1 JSON sidecar and identify the source in any diagnostic."""
    try:
        with path.open(encoding="utf-8") as stream:
            document = json.load(stream, object_pairs_hook=_unique_object)
        if not isinstance(document, dict) or document.keys() != {"version", "metrics"}:
            raise ValueError("sidecar must contain version and metrics")
        version = document["version"]
        if type(version) is not int or version != 1:
            raise ValueError("sidecar version must be 1")
        metrics = document["metrics"]
        if not isinstance(metrics, dict) or not metrics:
            raise ValueError("metrics must be a nonempty object")
        return {name: _metric(name, entry) for name, entry in metrics.items()}
    except (OSError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error
