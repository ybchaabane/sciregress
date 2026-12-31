# SPDX-License-Identifier: Apache-2.0

"""Best-effort controller and executable metadata, outside measured execution."""

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .preflight import CONFIG_DIR

NUMBER = r"[0-9]+"
IDENTITY_LIMIT = 64 * 1024 * 1024
PLACEMENT_PATTERNS = {
    "SLURM_JOB_ID": NUMBER,
    "SLURM_STEP_ID": r"[0-9]+|batch|extern|interactive",
    "SLURM_JOB_NUM_NODES": NUMBER,
    "SLURM_NTASKS": NUMBER,
    "SLURM_CPUS_PER_TASK": NUMBER,
    "PBS_JOBID": r"[0-9]+(?:\.[A-Za-z0-9.-]+)?",
    "PBS_NP": NUMBER,
    "PBS_NUM_NODES": NUMBER,
    "LSB_JOBID": NUMBER,
    "LSB_DJOB_NUMPROC": NUMBER,
    "OMP_NUM_THREADS": r"[0-9, ]+",
    "OMP_PLACES": r"[0-9{},:! -]+|(?:threads|cores|sockets|numa_domains|ll_caches)(?:\([0-9]+\))?",
    "OMP_PROC_BIND": r"(?:true|false|primary|master|close|spread)(?: *, *(?:primary|master|close|spread))*",
    "OMP_DYNAMIC": r"true|false",
    "OMPI_COMM_WORLD_SIZE": NUMBER,
    "PMI_SIZE": NUMBER,
    **dict.fromkeys(
        ("CUDA_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES"),
        r"(?:-1|none|void|(?:[0-9]+|(?:GPU|MIG)-[0-9a-f-]+)(?:,(?:[0-9]+|(?:GPU|MIG)-[0-9a-f-]+))*)?",
    ),
}


def placement(env):
    return {
        key: env[key]
        for key, pattern in PLACEMENT_PATTERNS.items()
        if key in env and len(env[key]) <= 256 and re.fullmatch(pattern, env[key], re.I)
    }


def affinity():
    try:
        return sorted(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return None


def _cpu_model():
    try:
        with Path("/proc/cpuinfo").open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                key, _, value = line.partition(":")
                if key.strip() in {"model name", "Hardware"} and value.strip():
                    return value.strip()
    except OSError:
        pass
    return platform.processor() or None


def _accelerators():
    # Cards are visible to the controller, not necessarily to ranks or containers.
    devices = []
    try:
        cards = sorted(Path("/sys/class/drm").glob("card[0-9]*"))
    except OSError:
        return None
    for card in cards:
        if not re.fullmatch(r"card[0-9]+", card.name):
            continue
        try:
            vendor = (card / "device/vendor").read_text().strip()
            device = (card / "device/device").read_text().strip()
        except OSError:
            continue
        if re.fullmatch(r"0x[0-9a-fA-F]{4}", vendor) and re.fullmatch(
            r"0x[0-9a-fA-F]{4}", device
        ):
            devices.append(f"{vendor.lower()}:{device.lower()}")
    return sorted(devices)


def _git_revision(directory):
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=directory,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=1,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    revision = result.stdout.strip()
    return (
        revision.decode("ascii")
        if result.returncode == 0
        and re.fullmatch(rb"[0-9a-f]{40}|[0-9a-f]{64}", revision)
        else None
    )


def _identity(path):
    try:
        path = Path(path).resolve(strict=True)
        info = path.stat()
    except (OSError, RuntimeError, ValueError):
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    return {
        "path": str(path),
        "size_bytes": info.st_size,
        "mtime_ns": info.st_mtime_ns,
        "device": info.st_dev,
        "inode": info.st_ino,
    }


def _resolve_executable(token, command, directory, env):
    executable = token.replace(CONFIG_DIR, str(directory))
    path = Path(executable)
    if path.is_absolute():
        return _identity(path)
    if "/" in executable:
        return _identity(directory / path) if path in command.inputs else None
    for entry in env.get("PATH", os.defpath).split(os.pathsep):
        path = Path(entry) / executable
        if path.is_absolute():
            resolved = shutil.which(str(path))
            if resolved:
                return _identity(resolved)
        elif path in command.inputs and os.access(directory / path, os.X_OK):
            return _identity(directory / path)
    return None


def _rank_request(launcher):
    if not launcher or not re.fullmatch(
        r"mpiexec(?:[.-].+)?|mpirun(?:[.-].+)?|srun|orterun|aprun",
        Path(launcher[0]).name,
    ):
        return None
    for index, value in enumerate(launcher[1:], 1):
        option, sep, requested = value.partition("=")
        if option not in {"-n", "-np", "--np", "--ntasks"}:
            continue
        if not sep and index + 1 < len(launcher):
            requested = launcher[index + 1]
        if re.fullmatch(r"[1-9][0-9]{0,8}", requested):
            return int(requested)
    return None


def capture(config, commands, cpu_affinity, started):
    try:
        sciregress = version("sciregress")
    except PackageNotFoundError:
        sciregress = None
    environment = placement(os.environ)
    scheduler = next(
        (
            name
            for name, prefix in (("slurm", "SLURM_"), ("pbs", "PBS_"), ("lsf", "LSB_"))
            if any(key.startswith(prefix) for key in environment)
        ),
        None,
    )
    directory = config.source.parent
    arms = {}
    for arm, command in commands.items():
        env = {**os.environ, **command.env}
        arms[arm] = {
            "executable": _resolve_executable(command.argv[0], command, directory, env),
            "launcher": _resolve_executable(
                command.launcher[0], command, directory, env
            )
            if command.launcher
            else None,
            "launcher_name": Path(command.launcher[0]).name
            if command.launcher
            else None,
            "requested_ranks": _rank_request(command.launcher),
            "placement": placement(env),
            "arguments_sha256": hashlib.sha256(
                json.dumps(
                    [command.launcher[1:], command.argv[1:]], ensure_ascii=True
                ).encode()
            ).hexdigest(),
            "staged_inputs": {
                str(path): _identity(directory / path) for path in command.inputs
            },
        }
    return {
        "version": 1,
        "declared": config.provenance,
        "detected": {
            "started_at": started.isoformat(),
            "config_git_head": _git_revision(directory),
            "hardware": {
                "architecture": platform.machine() or None,
                "cpu_model": _cpu_model(),
                "logical_cpus": os.cpu_count(),
                "controller_affinity": cpu_affinity,
                "visible_drm_devices": _accelerators(),
            },
            "software": {
                "system": platform.system() or None,
                "kernel": platform.release() or None,
                "python": platform.python_version(),
                "sciregress": sciregress,
            },
            "scheduler": scheduler,
            "environment": environment,
            "arms": arms,
        },
    }


def finish(provenance):
    """Hash small stable files after the measured commands finish."""
    for arm in provenance["detected"]["arms"].values():
        for identity in (
            arm["executable"],
            arm["launcher"],
            *arm["staged_inputs"].values(),
        ):
            if not identity or identity["size_bytes"] > IDENTITY_LIMIT:
                continue
            try:
                path = Path(identity["path"])
                if _identity(path) != identity:
                    continue
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if _identity(path) == identity:
                    identity["sha256"] = digest
            except OSError:
                continue
