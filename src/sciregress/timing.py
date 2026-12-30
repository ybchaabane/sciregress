"""Plan paired runs and evaluate their runtime against a practical threshold."""

import math
import random
import statistics
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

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


def judge(samples: Sequence[tuple[int, int]], slowdown_budget: float) -> TimingVerdict:
    """Classify complete (reference, candidate) durations in nanoseconds."""
    threshold = 1 + slowdown_budget
    ratios = tuple(candidate / reference for reference, candidate in samples)
    above = sum(ratio > threshold for ratio in ratios)
    below = sum(ratio < threshold for ratio in ratios)
    total = len(ratios)
    p_above = _upper_tail(above, total)
    p_below = _upper_tail(below, total)
    status = "inconclusive"
    if p_above <= ALPHA:
        status = "regressed"
    elif p_below <= ALPHA:
        status = "within_budget"
    return TimingVerdict(
        status,
        statistics.median(ratios),
        ratios,
        threshold,
        above,
        below,
        total - above - below,
        p_above,
        p_below,
    )
