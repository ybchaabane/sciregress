# SPDX-License-Identifier: Apache-2.0

"""Run a command in its own Linux process group with file-backed logs."""

import os
import signal
import subprocess
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Execution:
    status: str
    elapsed_ns: int
    returncode: int | None
    detail: str | None = None


def _group_exists(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    return True


def _signal_group(pgid: int, sig: signal.Signals) -> None:
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        pass


def _stop_group(process: subprocess.Popen, grace_seconds: float) -> None:
    _signal_group(process.pid, signal.SIGTERM)
    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        process.poll()
        if not _group_exists(process.pid):
            return
        time.sleep(min(0.02, max(0.0, deadline - time.monotonic())))
    _signal_group(process.pid, signal.SIGKILL)
    try:
        process.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        # A process stuck in uninterruptible kernel sleep can outlive SIGKILL.
        return


def execute(
    argv: tuple[str, ...],
    *,
    cwd: Path,
    logs: Path,
    env: Mapping[str, str],
    timeout_seconds: float,
    grace_seconds: float = 1.0,
) -> Execution:
    """Measure launch through exit, preserving stdout and stderr on failure."""
    with (
        (logs / "stdout.log").open("xb") as stdout,
        (logs / "stderr.log").open("xb") as stderr,
    ):
        started = time.monotonic_ns()
        try:
            process = subprocess.Popen(
                argv,
                cwd=cwd,
                env={**os.environ, **env},
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                start_new_session=True,
            )
        except OSError as error:
            return Execution(
                "launch_error", time.monotonic_ns() - started, None, str(error)
            )

        completed: list[tuple[int, int]] = []

        def wait() -> None:
            # An untimed wait avoids subprocess's timeout polling in the measurement.
            returncode = process.wait()
            completed.append((returncode, time.monotonic_ns()))

        waiter = threading.Thread(target=wait, daemon=True)
        try:
            waiter.start()
            remaining = max(
                0.0, timeout_seconds - (time.monotonic_ns() - started) / 1e9
            )
            waiter.join(remaining)
        except KeyboardInterrupt:
            elapsed = time.monotonic_ns() - started
            _stop_group(process, grace_seconds)
            return Execution(
                "interrupted",
                elapsed,
                process.returncode,
                "Interrupted during execution",
            )

        finished = completed[0] if completed else None
        elapsed = (finished[1] if finished else time.monotonic_ns()) - started
        if finished is None or elapsed / 1e9 > timeout_seconds:
            _stop_group(process, grace_seconds)
            return Execution(
                "timeout",
                elapsed,
                process.returncode,
                f"Exceeded {timeout_seconds:g} s",
            )
        returncode = finished[0]
        if _group_exists(process.pid):
            _stop_group(process, grace_seconds)
            return Execution(
                "lingering_processes",
                elapsed,
                returncode,
                "Command exited with a live process group",
            )
        if returncode != 0:
            return Execution(
                "failed",
                elapsed,
                returncode,
                f"Command exited with status {returncode}",
            )
        if elapsed <= 0:
            return Execution(
                "invalid_duration",
                elapsed,
                returncode,
                "Command duration was non-positive",
            )
        return Execution("ok", elapsed, returncode)
