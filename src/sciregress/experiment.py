"""Orchestrate a pairwise regression experiment and preserve its artifacts."""

import os
import socket
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from .compare import check_available, compare
from .config import Config, load_config
from .execution import execute
from .reports import VERSION, save
from .timing import judge, plan_pairs

EXIT_CODES = {"passed": 0, "failed": 1, "inconclusive": 2, "error": 3}
PLACEMENT_VARIABLES = (
    "SLURM_JOB_ID",
    "SLURM_STEP_ID",
    "SLURM_JOB_NUM_NODES",
    "SLURM_NTASKS",
    "SLURM_CPUS_PER_TASK",
    "OMP_NUM_THREADS",
    "OMP_PLACES",
    "OMP_PROC_BIND",
    "CUDA_VISIBLE_DEVICES",
    "HIP_VISIBLE_DEVICES",
    "ROCR_VISIBLE_DEVICES",
)


@dataclass(frozen=True)
class RunResult:
    directory: Path
    report: dict

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.report["status"]]


def _placement(env: dict[str, str]) -> dict[str, str]:
    return {key: env[key] for key in PLACEMENT_VARIABLES if key in env}


def _verdict(report: dict) -> None:
    checks = report["comparison"]
    correctness = checks["status"]
    timing = report["timing"]["status"]
    if correctness == "error":
        report.update(
            status="error", detail="A numerical validator could not complete."
        )
    elif correctness == "mismatch" or timing == "regressed":
        report.update(
            status="failed", detail="An output check or the performance budget failed."
        )
    elif timing == "inconclusive":
        report.update(
            status="inconclusive",
            detail="The paired timings did not resolve the performance budget.",
        )
    else:
        report["status"] = "passed"


def validate_config(config_path: str | Path) -> Config:
    """Check configuration and comparison dependencies without running commands."""
    config = load_config(config_path)
    check_available(config.comparison)
    return config


def run(config_path: str | Path, *, output_root: str | Path | None = None) -> RunResult:
    """Execute an experiment and return its saved report and CI exit code."""
    config = validate_config(config_path)
    config_dir = config.source.parent
    root = (
        Path(output_root).expanduser().resolve()
        if output_root is not None
        else config_dir / "runs"
    )
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    directory = Path(tempfile.mkdtemp(prefix=f"{stamp}-", dir=root))
    commands = {"reference": config.reference, "candidate": config.candidate}
    planned = list(plan_pairs(config.timing))
    report = {
        "schema_version": VERSION,
        "status": "running",
        "detail": None,
        "config": str(config.source),
        "run_id": directory.name,
        "host": socket.gethostname(),
        "controller_cpu_affinity": sorted(os.sched_getaffinity(0)),
        "commands": {
            name: {
                "argv": command.resolve(config_dir),
                "environment_override_names": sorted(command.env),
                "placement_environment": _placement({**os.environ, **command.env}),
            }
            for name, command in commands.items()
        },
        "timing_policy": asdict(config.timing),
        "plan": [asdict(pair) for pair in planned],
        "attempts": [],
        "timing": None,
        "comparison": {
            "mode": config.comparison.mode,
            "policy": {
                "paths": [path.as_posix() for path in config.comparison.paths],
                "argv": config.comparison.argv,
                "atol": config.comparison.atol,
                "rtol": config.comparison.rtol,
                "allow_matching_nan": config.comparison.allow_matching_nan,
            },
            "status": "not_run",
            "pairs": [],
        },
    }
    result = RunResult(directory, report)
    save(directory, report)
    timed = []
    try:
        for pair in planned:
            pair_dir = directory / pair.phase / str(pair.index)
            attempts = {}
            for arm in pair.order:
                command = commands[arm]
                logs = pair_dir / arm
                work = logs / "work"
                work.mkdir(parents=True)
                execution = execute(
                    command.resolve(config_dir),
                    cwd=work,
                    logs=logs,
                    env=command.env,
                    timeout_seconds=config.timing.timeout_seconds,
                )
                attempted = {
                    "phase": pair.phase,
                    "pair": pair.index,
                    "arm": arm,
                    "directory": logs.relative_to(directory).as_posix(),
                    **asdict(execution),
                }
                report["attempts"].append(attempted)
                if execution.status != "ok":
                    report.update(
                        status="error",
                        detail=f"{pair.phase} pair {pair.index}, {arm}: {execution.detail}",
                    )
                    save(directory, report)
                    return result
                attempts[arm] = execution.elapsed_ns
                save(directory, report)
            if pair.phase == "timed":
                timed.append((attempts["reference"], attempts["candidate"]))

        report["timing"] = asdict(judge(timed, config.timing.slowdown_budget))
        checks = report["comparison"]
        for pair_index in range(1, len(timed) + 1):
            pair_dir = directory / "timed" / str(pair_index)
            checked = compare(
                config.comparison,
                pair_dir / "reference" / "work",
                pair_dir / "candidate" / "work",
                validation=pair_dir / "validator",
                config_dir=config_dir,
                timeout_seconds=config.timing.timeout_seconds,
            )
            checks["pairs"].append({"pair": pair_index, **asdict(checked)})
            save(directory, report)
            if checked.status == "error":
                break
        statuses = {check["status"] for check in checks["pairs"]}
        checks["status"] = next(
            status
            for status in ("error", "mismatch", "skipped", "match")
            if status in statuses
        )
        _verdict(report)
    except (OSError, KeyboardInterrupt) as error:
        report.update(status="error", detail=str(error) or "Interrupted.")
    save(directory, report)
    return result
