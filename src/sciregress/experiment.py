# SPDX-License-Identifier: Apache-2.0

"""Orchestrate a pairwise regression experiment and preserve its artifacts."""

import math
import os
import socket
import statistics
import tempfile
import warnings
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from .artifacts import discard_pair_work
from .compare import check_available, compare
from .config import Command, Comparison, Config, ConfigError, load_config
from .execution import execute
from .metrics import read_metrics
from .preflight import input_source, preflight_warnings, stage_inputs
from .reports import EXIT_CODES, VERSION, save
from .timing import judge, judge_gates, plan_pairs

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
    metrics = report.get("metrics", {})
    timing = metrics.get("gate_status") or (report["timing"] or {}).get("status")
    if timing == "error":
        report.update(status="error", detail=metrics["gate_error"])
    elif correctness == "error":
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


def _arm_metrics(
    command: Command, arm_dir: Path, config_dir: Path, timeout_seconds: float
) -> dict:
    work = arm_dir / "work"
    record = {"values": {}}
    try:
        if command.metrics_extractor:
            logs = arm_dir / "metrics-extractor"
            logs.mkdir()
            path = logs / "metrics.json"
            argv = tuple(
                argument.replace("{config_dir}", str(config_dir))
                for argument in command.metrics_extractor
            )
            execution = execute(
                (*argv, str(work), str(path)),
                cwd=logs,
                logs=logs,
                env={},
                timeout_seconds=timeout_seconds,
            )
            record["extractor"] = asdict(execution)
            if execution.status == "interrupted":
                raise KeyboardInterrupt(
                    f"Interrupted during metric extraction. Logs: {logs}"
                )
            if execution.status != "ok":
                raise ValueError(
                    f"metric extractor {execution.status}: {execution.detail}"
                )
            parent = logs
        elif command.metrics_path is not None:
            path = work / command.metrics_path
            parent = work
        else:
            return record

        source = path.resolve()
        if not source.is_relative_to(parent.resolve()) or not source.is_file():
            raise ValueError(f"{path}: expected a metric file inside {parent}")
        record["values"] = {
            name: asdict(value) for name, value in read_metrics(source).items()
        }
    except (OSError, RuntimeError, ValueError) as error:
        record["error"] = str(error)
    return record


def _pair_metric_values(config: Config, pair: dict, units: dict) -> dict:
    samples = {}
    pair_units = units.copy()
    for gate in config.metric_gates:
        if gate.name == "wall_time":
            continue
        values = []
        for arm in ("reference", "candidate"):
            record = pair[arm]
            metric = record["values"].get(gate.name)
            location = f"timed pair {pair['pair']}, {arm}, metric {gate.name!r}"
            if metric is None:
                reason = record.get("error", "required value is missing")
                raise ValueError(f"{location}: {reason}")
            expected = pair_units.setdefault(gate.name, metric["unit"])
            if metric["unit"] != expected:
                raise ValueError(
                    f"{location}: unit {metric['unit']!r} differs from {expected!r}"
                )
            if metric["value"] <= 0:
                raise ValueError(f"{location}: gate values must be positive")
            values.append(metric["value"])
        reference, candidate = values
        ratio = candidate / reference
        if not (ratio > 0 and math.isfinite(ratio)):
            raise ValueError(
                f"timed pair {pair['pair']}, metric {gate.name!r}: candidate/reference ratio is out of range"
            )
        samples[gate.name] = (reference, candidate)
    units.update(pair_units)
    return samples


def _evaluate_metrics(
    config: Config, timed: list[tuple[int, int]], metrics: dict
) -> None:
    samples = {gate.name: [] for gate in config.metric_gates}
    units = {}
    if "wall_time" in samples:
        samples["wall_time"] = timed
        units["wall_time"] = "ns"
    for pair in metrics["pairs"]:
        for name, values in _pair_metric_values(config, pair, units).items():
            samples[name].append(values)

    verdicts = judge_gates(config.metric_gates, samples)
    metrics["verdicts"] = {
        name: {"unit": units[name], **asdict(verdict)}
        for name, verdict in verdicts.items()
    }
    statuses = {verdict.evidence.status for verdict in verdicts.values()}
    metrics["gate_status"] = next(
        status
        for status in ("regressed", "inconclusive", "within_budget")
        if status in statuses
    )


def validate_config(config_path: str | Path, *, strict: bool = False) -> Config:
    """Check configuration and comparison dependencies without running commands."""
    config = load_config(config_path)
    for _, policy in config.comparisons:
        check_available(policy)
    for command in (config.reference, config.candidate):
        for path in command.inputs:
            input_source(config.source.parent, path)
    if strict and (warnings := preflight_warnings(config)):
        raise ConfigError("\n".join(warnings))
    return config


def _comparison_policy(policy: Comparison) -> dict:
    fields = {**asdict(policy), "paths": [path.as_posix() for path in policy.paths]}
    for key in ("datasets", "variables", "steps"):
        if not fields[key]:
            del fields[key]
    return fields


def _comparison_report(config: Config) -> dict:
    report = {"status": "not_run", "pairs": []}
    if config.timing.compare_warmups:
        report["warmup_pairs"] = []
    if config.comparison is not None:
        policy = _comparison_policy(config.comparison)
        report.update(mode=policy.pop("mode"), policy=policy)
    else:
        report.update(
            mode="named",
            checks={
                name: _comparison_policy(policy) for name, policy in config.named_checks
            },
        )
    return report


def _check_status(records: list[dict]) -> str:
    statuses = {record["status"] for record in records}
    return next(
        status
        for status in ("error", "mismatch", "skipped", "match")
        if status in statuses
    )


def _check_output_pair(config: Config, pair_dir: Path, index: int, report: dict) -> str:
    validation = pair_dir / "validator"
    results = {}
    for name, policy in config.comparisons:
        results[name] = asdict(
            compare(
                policy,
                pair_dir / "reference" / "work",
                pair_dir / "candidate" / "work",
                validation=validation / name if name is not None else validation,
                config_dir=config.source.parent,
                timeout_seconds=config.timing.timeout_seconds,
            )
        )
    if config.named_checks:
        pair = {"status": _check_status(list(results.values())), "checks": results}
    else:
        pair = results[None]
    key = "warmup_pairs" if pair_dir.parent.name == "warmup" else "pairs"
    checks = report["comparison"]
    checks[key].append({"pair": index, **pair})
    return pair["status"]


def _update_check_status(report: dict) -> None:
    checks = report["comparison"]
    checks["status"] = _check_status(checks.get("warmup_pairs", []) + checks["pairs"])


def _record_metrics(
    config: Config, pair_dir: Path, index: int, report: dict
) -> dict | None:
    if metrics := report.get("metrics"):
        pair = {
            "pair": index,
            **{
                name: _arm_metrics(
                    command,
                    pair_dir / name,
                    config.source.parent,
                    config.timing.timeout_seconds,
                )
                for name, command in (
                    ("reference", config.reference),
                    ("candidate", config.candidate),
                )
            },
        }
        metrics["pairs"].append(pair)
        return pair
    return None


def _metrics_safe_to_discard(config: Config, pair: dict | None, units: dict) -> bool:
    if pair is None:
        return True
    try:
        _pair_metric_values(config, pair, units)
    except ValueError:
        return False
    return not any("error" in pair[arm] for arm in ("reference", "candidate"))


def run(
    config_path: str | Path,
    *,
    output_root: str | Path | None = None,
    progress: Callable[[str], None] | None = None,
    strict: bool = False,
) -> RunResult:
    """Execute an experiment and return its saved report and CI exit code."""
    config = validate_config(config_path, strict=strict)
    if not strict:
        for warning in preflight_warnings(config):
            if progress is None:
                warnings.warn(warning, stacklevel=2)
            else:
                progress(f"warning: {warning}")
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
    timing_policy = asdict(config.timing)
    if config.metric_gates:
        timing_policy["metric_gates"] = [asdict(gate) for gate in config.metric_gates]
        timing_policy["slowdown_budget"] = next(
            (gate.budget for gate in config.metric_gates if gate.name == "wall_time"),
            None,
        )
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
                **(
                    {"inputs": [str(path) for path in command.inputs]}
                    if command.inputs
                    else {}
                ),
                "environment_override_names": sorted(command.env),
                "placement_environment": _placement({**os.environ, **command.env}),
            }
            for name, command in commands.items()
        },
        "timing_policy": timing_policy,
        "plan": [asdict(pair) for pair in planned],
        "attempts": [],
        "timing": None,
        "comparison": _comparison_report(config),
    }
    if config.metric_gates or any(
        command.metrics_path is not None or command.metrics_extractor
        for command in commands.values()
    ):
        report["metrics"] = {
            "gates": [asdict(gate) for gate in config.metric_gates],
            "gate_status": None,
            "sources": {
                name: {
                    "path": str(command.metrics_path)
                    if command.metrics_path is not None
                    else None,
                    "extractor": command.metrics_extractor,
                }
                for name, command in commands.items()
            },
            "pairs": [],
            "verdicts": {},
        }
    compact = config.retention == "failures"
    if compact:
        report["artifacts"] = {"retention": config.retention, "cleanup": []}
    retention_units = {}
    result = RunResult(directory, report)
    save(directory, report)
    if progress:
        progress(
            f"Running {config.timing.warmup_pairs} warm-up and {config.timing.pairs} measured pairs. Artifacts: {directory}"
        )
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
                stage_inputs(command.inputs, config_dir, work)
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
                    if progress:
                        progress(report["detail"])
                    return result
                attempts[arm] = execution.elapsed_ns
                save(directory, report)
            checked = "skipped" if pair.phase == "warmup" else "pending"
            if pair.phase == "warmup":
                if config.timing.compare_warmups:
                    checked = _check_output_pair(config, pair_dir, pair.index, report)
                    _update_check_status(report)
                    save(directory, report)
                if compact and checked in {"match", "skipped"}:
                    discard_pair_work(directory, pair_dir, report)
            else:
                timed.append((attempts["reference"], attempts["candidate"]))
                if compact:
                    metric_pair = _record_metrics(config, pair_dir, pair.index, report)
                    checked = _check_output_pair(config, pair_dir, pair.index, report)
                    _update_check_status(report)
                    valid_metrics = _metrics_safe_to_discard(
                        config, metric_pair, retention_units
                    )
                    if checked in {"match", "skipped"} and valid_metrics:
                        discard_pair_work(directory, pair_dir, report)
                    else:
                        save(directory, report)
            if progress:
                total = (
                    config.timing.warmup_pairs
                    if pair.phase == "warmup"
                    else config.timing.pairs
                )
                label = "Warm-up" if pair.phase == "warmup" else "Measured"
                elapsed = ", ".join(
                    f"{arm} {attempts[arm] / 1e9:.6g}s" for arm in pair.order
                )
                progress(
                    f"{label} pair {pair.index}/{total}: {elapsed}. Comparison: {checked}."
                )
            if checked == "error":
                break

        if len(timed) != config.timing.pairs:
            _verdict(report)
            save(directory, report)
            return result
        if config.metric_gates:
            ratios = [candidate / reference for reference, candidate in timed]
            report["timing"] = {
                "status": "informational",
                "ratios": ratios,
                "median_ratio": statistics.median(ratios),
            }
        else:
            report["timing"] = asdict(judge(timed, config.timing.slowdown_budget))
        if not compact and "metrics" in report:
            for index in range(1, len(timed) + 1):
                _record_metrics(config, directory / "timed" / str(index), index, report)
                save(directory, report)
        if config.metric_gates:
            try:
                _evaluate_metrics(config, timed, report["metrics"])
                if wall := report["metrics"]["verdicts"].get("wall_time"):
                    report["timing"] = wall["evidence"]
            except ValueError as error:
                report["metrics"].update(gate_status="error", gate_error=str(error))
        if not compact:
            for index in range(1, len(timed) + 1):
                checked = _check_output_pair(
                    config, directory / "timed" / str(index), index, report
                )
                save(directory, report)
                if progress:
                    progress(
                        f"Measured pair {index}/{len(timed)}: comparison {checked}."
                    )
                if checked == "error":
                    break
            _update_check_status(report)
        _verdict(report)
    except (ConfigError, OSError, KeyboardInterrupt) as error:
        report.update(status="error", detail=str(error) or "Interrupted.")
    save(directory, report)
    return result
