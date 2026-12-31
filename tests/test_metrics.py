# SPDX-License-Identifier: Apache-2.0

from pathlib import Path

import pytest

from sciregress.metrics import Metric, read_metrics


def test_reads_application_phase_metrics():
    path = Path(__file__).parent / "fixtures" / "metrics-v1.json"

    assert read_metrics(path) == {
        "setup": Metric(0.28, "s"),
        "compute": Metric(1.87, "s", "Maximum rank duration of the solver loop"),
        "shutdown": Metric(0, "s"),
    }


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ('{"version": true, "metrics": {}}', "version must be 1"),
        ('{"version": 1, "metrics": {}}', "nonempty object"),
        ('{"version": 1, "version": 1, "metrics": {}}', "duplicate JSON key"),
        ('{"version": 1, "metrics": {"x": {"value": NaN, "unit": "s"}}}', "finite"),
        ('{"version": 1, "metrics": {"x": {"value": 1e500, "unit": "s"}}}', "finite"),
        ('{"version": 1, "metrics": {"x": {"value": true, "unit": "s"}}}', "finite"),
        ('{"version": 1, "metrics": {"x": {"value": 2, "unit": ""}}}', "nonempty unit"),
        (
            '{"version": 1, "metrics": {"wall_time": {"value": 2, "unit": "s"}}}',
            "reserved",
        ),
    ],
)
def test_invalid_sidecar_identifies_file(tmp_path, payload, message):
    path = tmp_path / "metrics.json"
    path.write_text(payload)

    with pytest.raises(ValueError, match=message) as error:
        read_metrics(path)

    assert str(path) in str(error.value)
