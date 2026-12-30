import pytest

from sciregress.config import Timing
from sciregress.timing import judge, plan_pairs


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
