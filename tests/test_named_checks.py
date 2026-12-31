# SPDX-License-Identifier: Apache-2.0

import json
import sys

import pytest

from sciregress import read_report, run
from sciregress.cli import main


def _config(tmp_path, *, wrong_pair=False, validator_code=0):
    reference = "from pathlib import Path; Path('result').write_text('same')"
    candidate = reference
    if wrong_pair:
        candidate += (
            "; Path('result').write_text("
            "'different' if Path.cwd().parents[1].name == '5' else 'same')"
        )
    executable = json.dumps(sys.executable)

    def call(code):
        return json.dumps([sys.executable, "-c", code])

    path = tmp_path / "experiment.toml"
    path.write_text(
        f"version = 1\n[reference]\nargv = {call(reference)}\n"
        f"[candidate]\nargv = {call(candidate)}\n"
        "[timing]\npairs = 5\nwarmup_pairs = 0\nslowdown_budget = 20.0\n"
        '[[comparison.check]]\nname = "bytes"\nmode = "exact"\npaths = ["result"]\n'
        '[[comparison.check]]\nname = "physics"\nmode = "external"\n'
        f'argv = [{executable}, "-c", "print(42); raise SystemExit({validator_code})"]\n'
        '[[comparison.check]]\nname = "conservation"\nmode = "external"\n'
        f'argv = [{executable}, "-c", "print(24)"]\n'
    )
    return path


@pytest.mark.parametrize(
    ("wrong_pair", "validator_code", "exit_code", "status", "pairs"),
    [
        (False, 0, 0, "match", 5),
        (True, 0, 1, "mismatch", 5),
        (False, 1, 1, "mismatch", 5),
        (False, 2, 3, "error", 1),
    ],
)
def test_named_checks_run_together(
    tmp_path, capsys, wrong_pair, validator_code, exit_code, status, pairs
):
    config = _config(tmp_path, wrong_pair=wrong_pair, validator_code=validator_code)

    assert main(["validate", str(config)]) == 0
    assert (
        "Comparison checks: bytes (exact), physics (external), conservation (external)"
        in (capsys.readouterr().out)
    )
    result = run(config)

    assert result.exit_code == exit_code
    comparison = read_report(result.directory)["comparison"]
    assert comparison["mode"] == "named"
    assert comparison["status"] == status
    assert len(comparison["pairs"]) == pairs
    assert comparison["pairs"][-1]["checks"]["conservation"]["status"] == "match"
    logs = result.directory / "timed/1/validator"
    assert (logs / "physics/stdout.log").read_text() == "42\n"
    assert (logs / "conservation/stdout.log").read_text() == "24\n"
    assert main(["report", str(result.directory)]) == 0
    summary = capsys.readouterr().out
    assert "Required output checks: bytes, physics, conservation" in summary
    if wrong_pair:
        assert "timed pair 5, bytes (result): different" in summary
    if validator_code:
        assert "Validator logs — timed/1/validator/physics/" in summary


@pytest.mark.parametrize(
    ("original", "replacement", "message"),
    [
        ('name = "conservation"', 'name = "physics"', "duplicates check"),
        ('name = "physics"', 'name = "../physics"', "must use letters"),
        ('mode = "external"\nargv = [', 'mode = "none"\nargv = [', "unknown keys"),
        (
            "[[comparison.check]]",
            '[comparison]\nmode = "none"\n[[comparison.check]]',
            "unknown keys: mode",
        ),
    ],
)
def test_preflight_rejects_bad_named_checks(
    tmp_path, capsys, original, replacement, message
):
    config = _config(tmp_path)
    config.write_text(config.read_text().replace(original, replacement, 1))

    assert main(["validate", str(config)]) == 3
    assert message in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()
