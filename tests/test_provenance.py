# SPDX-License-Identifier: Apache-2.0

import json
import sys

import pytest

from sciregress import read_report, run, validate_config
from sciregress.config import ConfigError


def _experiment(path):
    argv = json.dumps([sys.executable, "-c", "pass"])
    path.write_text(
        f"""
version = 1
[reference]
argv = {argv}
[candidate]
argv = {argv}
env = {{ OMP_NUM_THREADS = "2", PRIVATE_TOKEN = "private-override" }}
[comparison]
mode = "none"
[timing]
pairs = 5
warmup_pairs = 0
slowdown_budget = 10
[provenance]
experiment = "stencil"
workload = "fixed-v1"
hardware = "local-node-v1"
[provenance.metrics]
compute = "loop-v1"
"""
    )
    return path


def test_run_separates_declared_and_detected_metadata(tmp_path, monkeypatch):
    config = _experiment(tmp_path / "experiment.toml")
    monkeypatch.setenv("PRIVATE_TOKEN", "inherited-secret")
    monkeypatch.setenv("OMP_NUM_THREADS", "also-a-secret")
    monkeypatch.setenv("SLURM_JOB_NUM_NODES", "2")
    monkeypatch.setenv("SLURM_CPUS_PER_TASK", "8")
    result = run(config, strict=True)
    report = read_report(result.directory)
    metadata = report["provenance"]

    assert metadata["version"] == 1
    assert metadata["declared"]["metrics"] == {"compute": "loop-v1"}
    assert metadata["detected"]["scheduler"] == "slurm"
    assert metadata["detected"]["environment"]["SLURM_CPUS_PER_TASK"] == "8"
    assert (
        metadata["detected"]["hardware"]["controller_affinity"]
        == report["controller_cpu_affinity"]
    )
    expected = metadata["detected"]["arms"]["candidate"]
    assert expected["placement"]["OMP_NUM_THREADS"] == "2"
    assert expected["executable"]["size_bytes"] > 0
    serialized = json.dumps(report)
    assert "private-override" not in serialized
    assert "inherited-secret" not in serialized
    assert "also-a-secret" not in serialized


def test_provenance_rejects_unsupported_identifiers(tmp_path):
    path = _experiment(tmp_path / "experiment.toml")
    path.write_text(path.read_text().replace("fixed-v1", "invalid value with spaces"))
    with pytest.raises(ConfigError, match=r"provenance\.workload"):
        validate_config(path)
