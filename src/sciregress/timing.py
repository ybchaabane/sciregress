"""Plan paired runs and evaluate their runtime against a practical threshold."""

import math
import random
import statistics
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from .config import Timing

ALPHA = 0.05


@dataclass(frozen=True)
class Pair:
    phase: str
    index: int
    order: tuple[str, str]


@dataclass(frozen=True)
class TimingVerdict:
    status: str
    median_ratio: float
    ratios: tuple[float, ...]
    threshold: float
    above: int
    below: int
    on_boundary: int
    p_above: float
    p_below: float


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


@dataclass(frozen=True)
class MetricVerdict:
    evidence: TimingVerdict
    p_regression_adjusted: float
    p_within_budget_adjusted: float


def plan_pairs(timing: Timing) -> Iterator[Pair]:
    random_order = random.Random(timing.seed)
    for phase, count in (("warmup", timing.warmup_pairs), ("timed", timing.pairs)):
        for index in range(1, count + 1):
            order = ("reference", "candidate")
            yield Pair(
                phase, index, order[::-1] if random_order.getrandbits(1) else order
            )


def _upper_tail(successes: int, total: int) -> float:
    return sum(math.comb(total, count) for count in range(successes, total + 1)) / (
        1 << total
    )


def _status(p_regression: float, p_within_budget: float) -> str:
    if p_regression <= ALPHA:
        return "regressed"
    if p_within_budget <= ALPHA:
        return "within_budget"
    return "inconclusive"


def _judge_ratios(
    ratios: tuple[float, ...], threshold: float, direction: Literal["lower", "higher"]
) -> TimingVerdict:
    above = sum(ratio > threshold for ratio in ratios)
    below = sum(ratio < threshold for ratio in ratios)
    total = len(ratios)
    p_above = _upper_tail(above, total)
    p_below = _upper_tail(below, total)
    p_regression, p_within = (
        (p_above, p_below) if direction == "lower" else (p_below, p_above)
    )
    median = statistics.median(ratios)
    if not math.isfinite(median):
        middle = total // 2
        ordered = sorted(ratios)
        lower, upper = ordered[middle - 1 : middle + 1]
        median = lower + (upper - lower) / 2
    return TimingVerdict(
        _status(p_regression, p_within),
        median,
        ratios,
        threshold,
        above,
        below,
        total - above - below,
        p_above,
        p_below,
    )


def judge(samples: Sequence[tuple[int, int]], slowdown_budget: float) -> TimingVerdict:
    """Classify complete (reference, candidate) durations in nanoseconds."""
    ratios = tuple(candidate / reference for reference, candidate in samples)
    return _judge_ratios(ratios, 1 + slowdown_budget, "lower")


def _holm(p_values: Mapping[str, float]) -> dict[str, float]:
    adjusted = {}
    floor = 0.0
    for index, (name, p_value) in enumerate(
        sorted(p_values.items(), key=lambda item: item[1])
    ):
        floor = min(1.0, max(floor, p_value * (len(p_values) - index)))
        adjusted[name] = floor
    return adjusted


def judge_gates(
    gates: Sequence[MetricGate], samples: Mapping[str, Sequence[tuple[float, float]]]
) -> dict[str, MetricVerdict]:
    """Evaluate required gates over the same timed pairs, adjusting each direction."""
    names = {gate.name for gate in gates}
    if not gates or len(names) != len(gates) or names != samples.keys():
        raise ValueError("metric gates require a unique name and samples for each gate")
    counts = {len(pairs) for pairs in samples.values()}
    if len(counts) != 1 or 0 in counts:
        raise ValueError("metric gates require the same nonempty set of timed pairs")

    evidence = {}
    regression = {}
    within_budget = {}
    for gate in gates:
        pairs = samples[gate.name]
        if any(
            not (value > 0 and math.isfinite(value)) for pair in pairs for value in pair
        ):
            raise ValueError(
                f"{gate.name}: gate samples must be positive finite values"
            )
        ratios = tuple(candidate / reference for reference, candidate in pairs)
        if any(not (ratio > 0 and math.isfinite(ratio)) for ratio in ratios):
            raise ValueError(f"{gate.name}: candidate/reference ratio is out of range")
        threshold = 1 + gate.budget if gate.direction == "lower" else 1 - gate.budget
        metric = _judge_ratios(ratios, threshold, gate.direction)
        evidence[gate.name] = metric
        regression[gate.name], within_budget[gate.name] = (
            (metric.p_above, metric.p_below)
            if gate.direction == "lower"
            else (metric.p_below, metric.p_above)
        )

    adjusted_regression = _holm(regression)
    adjusted_within = _holm(within_budget)
    return {
        name: MetricVerdict(
            replace(
                metric, status=_status(adjusted_regression[name], adjusted_within[name])
            ),
            adjusted_regression[name],
            adjusted_within[name],
        )
        for name, metric in evidence.items()
    }
