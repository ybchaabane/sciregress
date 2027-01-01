# SPDX-License-Identifier: Apache-2.0

import json
import os
import subprocess
import sys

import pytest

from sciregress import read_report, run
from sciregress.cli import main
from sciregress.config import ConfigError


def _config(tmp_path, candidate, *, mode="exact"):
    path = tmp_path / "case.toml"
    reference = "from pathlib import Path; Path('result').write_text('reference')"
    comparison = '[comparison]\nmode = "none"'
    if mode != "none":
        comparison = '[comparison]\nmode = "exact"\npaths = ["result"]'
    path.write_text(
        f"version = 1\n[reference]\nargv = {json.dumps([sys.executable, '-c', reference])}\n"
        f"[candidate]\nargv = {json.dumps([sys.executable, '-c', candidate])}\n"
        "[timing]\npairs = 5\nwarmup_pairs = 1\nslowdown_budget = 10\n" + comparison
    )
    return path


def test_replays_saved_output_mismatch_through_cli(tmp_path, capsys):
    config = _config(
        tmp_path, "from pathlib import Path; Path('result').write_text('wrong')"
    )

    assert main(["run", str(config)]) == 1

    (directory,) = (tmp_path / "runs").iterdir()
    report = read_report(directory)
    assert report["status"] == "failed"
    assert report["comparison"]["status"] == "mismatch"
    assert report["comparison"]["policy"]["paths"] == ["result"]
    assert len(report["comparison"]["pairs"]) == 5
    assert len(report["timing"]["ratios"]) == 5
    assert len(report["attempts"]) == 12
    assert sum(item["phase"] == "warmup" for item in report["attempts"]) == 2
    assert (directory / "timed/1/candidate/work/result").read_text() == "wrong"
    summary = (directory / "summary.md").read_text()
    assert not (directory / ".summary.md.tmp").exists()
    assert not (directory / ".report.json.tmp").exists()
    assert "Measured pairs completed — 5/5" in summary
    assert "Warm-up (excluded from verdict) pairs completed — 1/1" in summary
    assert "timed pair 1, result: different" in summary
    capsys.readouterr()
    assert main(["report", str(directory), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == report


def test_timing_only_can_pass_and_reports_comparison_skipped(tmp_path):
    result = run(_config(tmp_path, "pass", mode="none"))

    assert result.exit_code == 0
    assert result.report["comparison"]["status"] == "skipped"
    assert read_report(result.directory)["status"] == "passed"


def test_child_error_stops_run_and_retains_logs(tmp_path):
    config = _config(
        tmp_path, "import sys; print('diagnostic', file=sys.stderr); sys.exit(9)"
    )
    result = run(config)
    report = read_report(result.directory)

    assert result.exit_code == 3
    assert report["timing"] is None
    assert len(report["attempts"]) <= 2
    failed = report["attempts"][-1]
    assert failed["returncode"] == 9
    assert (
        result.directory / failed["directory"] / "stderr.log"
    ).read_text() == "diagnostic\n"
    assert (
        f"Command logs — {failed['directory']}/"
        in (result.directory / "summary.md").read_text()
    )


@pytest.mark.parametrize("command", ["run", "validate"])
def test_real_cli_returns_error_for_bad_config(tmp_path, command):
    config = tmp_path / "version.toml"
    config.write_text("version = 9")
    environment = os.environ.copy()
    result = subprocess.run(
        ["sciregress", command, str(config)],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 3
    assert "version must be 1" in result.stderr
    assert not (tmp_path / "runs").exists()


def test_validate_reports_policy_without_launching_commands(tmp_path, capsys):
    config = _config(tmp_path, "raise SystemExit(99)")
    config.write_text(
        config.read_text().replace(sys.executable, "/no-such-sciregress-test-command")
    )

    assert main(["validate", str(config)]) == 0
    summary = capsys.readouterr().out
    assert "Comparison mode: exact" in summary
    assert "Pairs: 5 measured, 1 warm-up" in summary
    assert not (tmp_path / "runs").exists()


def test_validate_checks_optional_comparison_dependency(tmp_path, monkeypatch, capsys):
    config = _config(tmp_path, "pass")
    config.write_text(
        config.read_text().replace(
            'mode = "exact"\npaths = ["result"]',
            'mode = "npz"\npaths = ["result.npz"]\natol = 0\nrtol = 0',
        )
    )
    monkeypatch.setattr("sciregress.compare.find_spec", lambda name: None)

    assert main(["validate", str(config)]) == 3
    assert "requires the sciregress[numpy] extra" in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()


def test_missing_exact_artifact_is_an_operational_error(tmp_path):
    result = run(_config(tmp_path, "pass"))

    assert result.exit_code == 3
    pair = result.report["comparison"]["pairs"][0]
    assert pair["status"] == "error"
    assert pair["details"][0]["status"] == "unreadable_output"


def test_module_cli_requires_a_subcommand_and_documents_output_default():
    command = [sys.executable, "-m", "sciregress"]
    missing = subprocess.run(command, capture_output=True, text=True, check=False)
    help_result = subprocess.run(
        [*command, "run", "--help"], capture_output=True, text=True, check=True
    )
    assert missing.returncode == 2
    assert "required: command" in missing.stderr
    assert "<config_dir>/runs" in help_result.stdout


def test_progress_is_separate_from_summary(tmp_path, capsys):
    config = _config(
        tmp_path, "from pathlib import Path; Path('result').write_text('reference')"
    )
    assert main(["run", str(config)]) == 0
    captured = capsys.readouterr()
    assert "Measured pair 1/5:" in captured.err
    assert "reference " in captured.err and "candidate " in captured.err
    assert "Comparison: pending" in captured.err
    assert "Measured pair 1/5: comparison match." in captured.err
    assert captured.out.startswith("# Sciregress")


def test_validate_warns_about_missing_launchers_and_paths(tmp_path, capsys):
    config = _config(tmp_path, "pass")
    text = config.read_text().replace(
        "[candidate]\n", '[candidate]\nlauncher = ["{config_dir}/missing-mpi"]\n'
    )
    text = text.replace('"-c", "pass"]', '"-c", "pass", "{config_dir}/missing-input"]')
    config.write_text(text)

    assert main(["validate", str(config)]) == 0
    warnings = capsys.readouterr().err
    assert "candidate launcher" in warnings and "missing-mpi" in warnings
    assert "missing-input" in warnings
    assert main(["validate", str(config), "--strict"]) == 3
    assert not (tmp_path / "runs").exists()

    output = tmp_path / "custom-runs"
    capsys.readouterr()
    assert main(["run", str(config), "--strict", "--output", str(output)]) == 3
    assert "missing-mpi" in capsys.readouterr().err
    assert not output.exists()
    with pytest.raises(ConfigError, match="missing-mpi"):
        run(config, strict=True)
    assert not (tmp_path / "runs").exists()

    assert main(["run", str(config)]) == 3
    warnings, start, _ = capsys.readouterr().err.partition("Running")
    assert start and "warning: candidate launcher" in warnings
    assert (tmp_path / "runs").exists()


def test_preflight_explains_relative_executable_resolution(tmp_path, capsys):
    executable = tmp_path / "solver"
    executable.write_text("#!/bin/sh\nprintf '%s' reference > result\n")
    executable.chmod(0o755)
    config = _config(tmp_path, "pass")
    text = config.read_text().splitlines()
    candidate_argv = text.index("[candidate]") + 1
    text[candidate_argv] = 'argv = ["./solver"]'
    config.write_text("\n".join(text))

    assert main(["validate", str(config), "--strict"]) == 3
    error = capsys.readouterr().err
    assert "exists beside the config" in error
    assert "{config_dir}/solver" in error
    assert "stage 'solver' in inputs" in error

    text.insert(candidate_argv + 1, 'inputs = ["solver"]')
    config.write_text("\n".join(text))
    assert main(["validate", str(config), "--strict"]) == 0
    assert capsys.readouterr().err == ""
    assert run(config, strict=True).exit_code == 0


def test_stages_independent_input_copies(tmp_path):
    source = tmp_path / "mesh" / "input.txt"
    source.parent.mkdir()
    source.write_text("reference")
    config = _config(
        tmp_path,
        "from pathlib import Path; p=Path('mesh/input.txt'); p.rename('result')",
    )
    config.write_text(
        config.read_text().replace(
            "[candidate]\n", '[candidate]\ninputs = ["mesh/input.txt"]\n'
        )
    )

    result = run(config)

    assert result.exit_code == 0
    assert result.report["commands"]["candidate"]["inputs"] == ["mesh/input.txt"]
    assert source.read_text() == "reference"


def test_rejects_missing_staged_input_before_run(tmp_path, capsys):
    config = _config(tmp_path, "pass")
    config.write_text(
        config.read_text().replace(
            "[candidate]\n", '[candidate]\ninputs = ["missing.txt"]\n'
        )
    )

    assert main(["run", str(config)]) == 3
    assert "input missing.txt" in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()


@pytest.mark.parametrize("compare_warmups", [False, True])
def test_warmup_mismatch_is_opt_in(tmp_path, compare_warmups):
    config = _config(
        tmp_path,
        "from pathlib import Path; Path('result').write_text("
        "'wrong' if 'warmup' in Path.cwd().parts else 'reference')",
    )
    text = config.read_text().replace(
        "[timing]\n", f"[timing]\ncompare_warmups = {str(compare_warmups).lower()}\n"
    )
    config.write_text(text + '\n[artifacts]\nretention = "failures"\n')

    result = run(config)

    assert result.exit_code == int(compare_warmups)
    report = read_report(result.directory)
    assert len(report["timing"]["ratios"]) == 5
    assert len(report["comparison"]["pairs"]) == 5
    if compare_warmups:
        assert report["comparison"]["warmup_pairs"][0]["status"] == "mismatch"
        assert "warmup pair 1" in (result.directory / "summary.md").read_text()
    assert (
        result.directory / "warmup/1/candidate/work/result"
    ).exists() == compare_warmups
