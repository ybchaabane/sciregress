# SPDX-License-Identifier: Apache-2.0

import json
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from sciregress import read_report, run
from sciregress.artifacts import _remove_work

PROGRAM = """
import sys
from pathlib import Path
arm, behavior = sys.argv[1:]
work = Path.cwd()
index = int(work.parents[1].name)
phase = work.parents[2].name
with Path('large-output').open('wb') as stream:
    for _ in range(8):
        stream.write(b'a' * 262144)
print(arm, 'logs remain')
if behavior == 'bad-metrics':
    unit = 'ms' if index == 3 and arm == 'candidate' else 's'
    Path('metrics.json').write_text(
        '{"version": 1, "metrics": {"compute": {"value": 2, "unit": "' + unit + '"}}}'
    )
if phase == 'timed' and index == 3 and arm == 'candidate':
    if behavior == 'command-failure':
        raise SystemExit(4)
    if behavior == 'mismatch':
        with Path('large-output').open('ab') as stream:
            stream.write(b'changed')
"""


def _config(tmp_path, retention="failures", behavior="mismatch"):
    program = tmp_path / "produce.py"
    program.write_text(PROGRAM)
    base = [sys.executable, "{config_dir}/produce.py"]
    reference = json.dumps([*base, "reference", behavior])
    candidate = json.dumps([*base, "candidate", behavior])
    config = tmp_path / "experiment.toml"
    comparison = 'mode = "exact"\npaths = ["large-output"]\n'
    if behavior == "timing-only":
        comparison = 'mode = "none"\n'
    config.write_text(
        f"version = 1\n[reference]\nargv = {reference}\n[candidate]\nargv = {candidate}\n"
        "[timing]\npairs = 5\nwarmup_pairs = 1\nslowdown_budget = 20\n"
        f"[comparison]\n{comparison}[artifacts]\nretention = {retention!r}\n"
    )
    return config


def test_compact_retention_reclaims_large_outputs_and_keeps_mismatch(tmp_path):
    full = run(_config(tmp_path, "all"))
    compact = run(_config(tmp_path))

    assert full.exit_code == compact.exit_code == 1
    assert full.report["comparison"] == compact.report["comparison"]
    assert full.report["timing"]["status"] == compact.report["timing"]["status"]
    assert len(full.report["attempts"]) == len(compact.report["attempts"]) == 12
    assert (
        full.directory / "timed/1/reference/work/large-output"
    ).stat().st_size == 2**21
    assert not (compact.directory / "timed/1/reference/work").exists()
    assert not (compact.directory / "warmup/1/reference/work").exists()
    assert (compact.directory / "timed/3/candidate/work/large-output").exists()
    assert (compact.directory / "timed/1/reference/stdout.log").exists()
    rows = read_report(compact.directory)["artifacts"]["cleanup"]
    assert len(rows) == 10
    assert {row["status"] for row in rows} == {"removed"}


def test_incomplete_pair_stays_available(tmp_path):
    result = run(_config(tmp_path, behavior="command-failure"))

    assert result.exit_code == 3
    assert (result.directory / "timed/3/candidate/work/large-output").exists()
    assert not (result.directory / "timed/2/candidate/work").exists()
    assert not (result.directory / "timed/4").exists()


def test_compact_keeps_pair_with_invalid_required_metric(tmp_path):
    config = _config(tmp_path, behavior="bad-metrics")
    text = config.read_text().replace(
        "\nargv = ", '\nmetrics_path = "metrics.json"\nargv = '
    )
    text = text.replace("slowdown_budget = 20\n", "")
    config.write_text(
        text
        + '[[metrics.gate]]\nname = "compute"\ndirection = "lower"\nbudget = 0.05\n'
    )

    result = run(config)

    assert result.exit_code == 3
    assert "timed pair 3" in result.report["detail"]
    assert (result.directory / "timed/3/candidate/work/metrics.json").is_file()
    assert not (result.directory / "timed/4/candidate/work").exists()
    assert (
        result.report["metrics"]["pairs"][3]["candidate"]["values"]["compute"]["unit"]
        == "s"
    )


def test_cleanup_failure_records_warning_without_changing_verdict(
    tmp_path, monkeypatch
):
    def failed_cleanup(directory, parent):
        raise PermissionError(f"unable to remove {parent}")

    monkeypatch.setattr("sciregress.artifacts._remove_work", failed_cleanup)
    result = run(_config(tmp_path, behavior="timing-only"))

    assert result.exit_code == 0
    assert {row["status"] for row in result.report["artifacts"]["cleanup"]} == {"error"}
    assert "Artifact cleanup warning" in (result.directory / "summary.md").read_text()


def test_cleanup_refuses_replaced_parent(tmp_path):
    external = tmp_path / "external"
    (external / "work").mkdir(parents=True)
    (external / "work/keep").write_text("outside run")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "candidate").symlink_to(external, target_is_directory=True)

    with pytest.raises(OSError):
        _remove_work(run_dir, (run_dir / "candidate").relative_to(run_dir))
    assert (external / "work/keep").read_text() == "outside run"


def test_cleanup_intent_is_checkpointed_before_interruption(tmp_path, monkeypatch):
    def interrupted(directory, parent):
        report = read_report(directory)
        assert [row["status"] for row in report["artifacts"]["cleanup"]] == [
            "pending",
            "pending",
        ]
        assert (directory / parent / "work").is_dir()
        raise KeyboardInterrupt

    monkeypatch.setattr("sciregress.artifacts._remove_work", interrupted)
    result = run(_config(tmp_path))

    assert result.exit_code == 3
    assert (result.directory / "warmup/1/reference/work").exists()
    assert (
        "Artifact cleanup interrupted" in (result.directory / "summary.md").read_text()
    )


def test_concurrent_timing_only_runs_prune_only_their_own_outputs(tmp_path):
    config = _config(tmp_path, behavior="timing-only")
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(run, (config, config))

    assert first.directory != second.directory
    assert first.exit_code == second.exit_code == 0
    for result in (first, second):
        assert len(result.report["artifacts"]["cleanup"]) == 12
        assert (result.directory / "timed/5/candidate/stdout.log").is_file()
        assert not list(result.directory.glob("*/*/*/work"))
