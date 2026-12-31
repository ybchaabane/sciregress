# SPDX-License-Identifier: Apache-2.0

"""Discard completed command work trees while retaining report evidence."""

import os
import shutil
from contextlib import ExitStack
from pathlib import Path

from .reports import save


def _remove_work(directory: Path, parent: Path) -> None:
    # Avoid traversing symbolic links, including a replaced parent directory.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        descriptor = os.open(directory, flags)
        stack.callback(os.close, descriptor)
        for component in parent.parts:
            descriptor = os.open(component, flags, dir_fd=descriptor)
            stack.callback(os.close, descriptor)
        shutil.rmtree("work", dir_fd=descriptor)


def discard_pair_work(directory: Path, pair: Path, report: dict) -> None:
    """Checkpoint both cleanup intents before removing any command output."""
    relative = pair.relative_to(directory)
    work = {
        arm: {"path": (relative / arm / "work").as_posix(), "status": "pending"}
        for arm in ("reference", "candidate")
    }
    report["artifacts"]["cleanup"].extend(work.values())
    save(directory, report)
    for arm, entry in work.items():
        try:
            _remove_work(directory, relative / arm)
        except FileNotFoundError:
            entry["status"] = "missing"
        except OSError as error:
            entry.update(status="error", detail=str(error))
        else:
            entry["status"] = "removed"
        save(directory, report)
