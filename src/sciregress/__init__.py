# SPDX-License-Identifier: Apache-2.0

"""Performance and numerical regression checks for scientific executables."""

from .experiment import RunResult, run
from .reports import read_report

__all__ = ["RunResult", "read_report", "run"]
