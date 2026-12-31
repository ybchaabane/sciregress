# SPDX-License-Identifier: Apache-2.0

import sys
from pathlib import Path

from sciregress.execution import execute


def test_logs_and_cwd_are_isolated(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    logs = tmp_path / "logs"
    logs.mkdir()
    script = (
        "import os, pathlib, sys; "
        "print(sys.argv[1]); print(os.environ['SCIREGRESS_TEST'], file=sys.stderr); "
        "pathlib.Path('result').write_text('ok')"
    )

    result = execute(
        (sys.executable, "-c", script, "a b"),
        cwd=work,
        logs=logs,
        env={"SCIREGRESS_TEST": "example"},
        timeout_seconds=5,
    )

    assert result.status == "ok"
    assert result.elapsed_ns > 0
    assert (work / "result").read_text() == "ok"
    assert (logs / "stdout.log").read_text() == "a b\n"
    assert (logs / "stderr.log").read_text() == "example\n"


def test_timeout_keeps_partial_logs_and_terminates_descendant(tmp_path):
    script = (
        "import subprocess, sys, time; "
        "child = subprocess.Popen([sys.executable, '-c', "
        "\"import pathlib, time; time.sleep(1.5); pathlib.Path('escaped').touch()\"]); "
        "print(child.pid, flush=True); time.sleep(20)"
    )
    result = execute(
        (sys.executable, "-c", script),
        cwd=tmp_path,
        logs=tmp_path,
        env={},
        timeout_seconds=0.5,
    )

    assert result.status == "timeout"
    assert result.returncode is not None
    pid = (tmp_path / "stdout.log").read_text().strip()
    assert pid.isdigit()
    state = Path(f"/proc/{pid}/stat")
    try:
        assert state.read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except FileNotFoundError:
        pass
    assert not (tmp_path / "escaped").exists()


def test_launch_failure_has_an_error_result(tmp_path):
    result = execute(
        (str(tmp_path / "missing"),),
        cwd=tmp_path,
        logs=tmp_path,
        env={},
        timeout_seconds=1,
    )

    assert result.status == "launch_error"
    assert result.returncode is None
    assert (tmp_path / "stderr.log").exists()


def test_successful_timing_does_not_poll_wait(tmp_path, monkeypatch):
    import subprocess

    waits = []
    wait = subprocess.Popen.wait

    def record(process, timeout=None):
        waits.append(timeout)
        return wait(process, timeout=timeout)

    monkeypatch.setattr(subprocess.Popen, "wait", record)
    result = execute(
        (sys.executable, "-c", "pass"),
        cwd=tmp_path,
        logs=tmp_path,
        env={},
        timeout_seconds=5,
    )

    assert result.status == "ok"
    assert waits == [None]


def test_nonpositive_command_duration_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr("sciregress.execution.time.monotonic_ns", lambda: 10)

    result = execute(
        (sys.executable, "-c", "pass"),
        cwd=tmp_path,
        logs=tmp_path,
        env={},
        timeout_seconds=5,
    )

    assert result.status == "invalid_duration"
    assert result.elapsed_ns == 0
