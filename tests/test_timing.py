# SPDX-License-Identifier: Apache-2.0

import pytest

from sciregress.config import Timing
from sciregress.metrics import MetricGate
from sciregress.timing import judge, judge_gates, plan_pairs


def test_plan_repeats_and_separates_warmups():
    timing = Timing(pairs=12, warmup_pairs=2, seed=42)
    pairs = list(plan_pairs(timing))

    assert list(plan_pairs(timing)) == pairs
    assert [pair.phase for pair in pairs] == ["warmup"] * 2 + ["timed"] * 12
    assert {pair.order for pair in pairs} == {
        ("reference", "candidate"),
        ("candidate", "reference"),
    }


@pytest.mark.parametrize(
    ("fast", "slow", "boundary", "expected"),
    [
        (10, 2, 0, "within_budget"),
        (2, 10, 0, "regressed"),
        (9, 3, 0, "inconclusive"),
        (9, 0, 3, "inconclusive"),
        (0, 0, 12, "inconclusive"),
    ],
)
def test_verdict_tests_the_budget(fast, slow, boundary, expected):
    verdict = judge(
        [(100, 100)] * fast + [(100, 110)] * slow + [(100, 105)] * boundary, 0.05
    )

    assert verdict.status == expected
    assert verdict.on_boundary == boundary
    if slow == 10:
        assert verdict.p_above == pytest.approx(79 / 4096)


def test_single_wall_gate_preserves_existing_verdict():
    pairs = [(100, 100)] * 10 + [(100, 110)] * 2
    gate = MetricGate("wall_time", "lower", 0.05)

    verdict = judge_gates([gate], {"wall_time": pairs})["wall_time"]

    assert verdict.evidence == judge(pairs, 0.05)
    assert verdict.p_regression_adjusted == verdict.evidence.p_above
    assert verdict.p_within_budget_adjusted == verdict.evidence.p_below


def test_metric_gates_keep_separate_directions_and_adjusted_evidence():
    gates = [
        MetricGate("compute", "lower", 0.05),
        MetricGate("shutdown", "lower", 0.05),
        MetricGate("throughput", "higher", 0.05),
    ]
    samples = {
        "compute": [(100, 85)] * 12,
        "shutdown": [(100, 120)] * 10 + [(100, 100)] * 2,
        "throughput": [(100, 90)] * 12,
    }

    verdicts = judge_gates(gates, samples)

    assert verdicts["compute"].evidence.status == "within_budget"
    assert verdicts["compute"].p_within_budget_adjusted == 3 / 4096
    assert verdicts["shutdown"].evidence.status == "regressed"
    assert verdicts["shutdown"].p_regression_adjusted == 2 * 79 / 4096
    assert verdicts["throughput"].evidence.status == "regressed"
    assert verdicts["throughput"].evidence.threshold == 0.95
    assert verdicts["throughput"].p_regression_adjusted == 3 / 4096


def test_four_required_gates_cannot_resolve_six_unanimous_pairs():
    gates = [
        MetricGate(name, "lower", 0.05) for name in ("wall", "setup", "step", "io")
    ]
    samples = {gate.name: [(100, 100)] * 6 for gate in gates}

    verdicts = judge_gates(gates, samples)

    assert all(result.evidence.status == "inconclusive" for result in verdicts.values())
    assert {result.p_within_budget_adjusted for result in verdicts.values()} == {4 / 64}


def test_gates_keep_boundary_ties_and_reject_invalid_samples():
    gate = MetricGate("throughput", "higher", 0.05)

    result = judge_gates([gate], {"throughput": [(100, 95)] * 6})["throughput"]
    assert result.evidence.on_boundary == 6
    assert result.evidence.status == "inconclusive"
    with pytest.raises(ValueError, match="positive finite values"):
        judge_gates([gate], {"throughput": [(100, 0)] * 6})
    with pytest.raises(ValueError, match="out of range"):
        judge_gates([gate], {"throughput": [(1e-300, 1e300)] * 6})


def test_gate_median_can_be_serialized_for_extreme_finite_ratios():
    gate = MetricGate("throughput", "higher", 0.05)
    verdict = judge_gates([gate], {"throughput": [(1, 1e308)] * 6})["throughput"]

    assert verdict.evidence.median_ratio == 1e308
