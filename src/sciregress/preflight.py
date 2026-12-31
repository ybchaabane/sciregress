# SPDX-License-Identifier: Apache-2.0

"""Inspect paths that can be resolved without launching the experiment."""

import os
import shutil
from pathlib import Path

from .config import Config, ConfigError

CONFIG_DIR = "{config_dir}"


def input_source(config_dir: Path, path: Path) -> Path:
    try:
        source = (config_dir / path).resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise ConfigError(f"input {path}: {error}") from error
    if not source.is_relative_to(config_dir):
        raise ConfigError(f"input {path}: resolves outside the config directory")
    if not source.is_file() or not os.access(source, os.R_OK):
        raise ConfigError(f"input {path}: expected a readable file in {config_dir}")
    return source


def stage_inputs(inputs: tuple[Path, ...], config_dir: Path, work: Path) -> None:
    for path in inputs:
        source = input_source(config_dir, path)
        destination = work / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def _path_warnings(argv, label, config_dir, env, inputs=None):
    if not argv:
        return
    original = argv[0]
    executable = original.replace(CONFIG_DIR, str(config_dir))
    search = env.get("PATH", os.environ.get("PATH", os.defpath))
    # Work and validator directories are newly created. A relative PATH entry
    # only resolves a file if that file will actually be staged.
    candidates = []
    if not Path(executable).is_absolute():
        if "/" in executable:
            candidates = [Path(executable)]
        else:
            candidates = [
                Path(directory) / executable
                for directory in search.split(os.pathsep)
                if not Path(directory).is_absolute()
            ]
    staged = any(
        candidate in (inputs or ()) and os.access(config_dir / candidate, os.X_OK)
        for candidate in candidates
    )
    absolute_path = os.pathsep.join(
        directory
        for directory in search.split(os.pathsep)
        if Path(directory).is_absolute()
    )
    if not staged and (
        ("/" in executable and not Path(executable).is_absolute())
        or shutil.which(executable, path=absolute_path) is None
    ):
        path = Path(executable)
        if (
            "/" in executable
            and not path.is_absolute()
            and ".." not in path.parts
            and (config_dir / path).is_file()
        ):
            hint = f"Use {CONFIG_DIR}/{path.as_posix()}"
            if inputs is not None:
                hint += f" or stage {path.as_posix()!r} in inputs"
            yield (
                f"{label}: {executable!r} exists beside the config, but the command "
                f"starts in a fresh work directory. {hint}."
            )
        else:
            yield f"{label}: executable {executable!r} was not found or is not executable"
    for arg in argv[1:]:
        value = arg.partition("=")[2] if arg.startswith("-") and "=" in arg else arg
        if not value.startswith(f"{CONFIG_DIR}/"):
            continue
        path = Path(value.replace(CONFIG_DIR, str(config_dir)))
        if not path.exists():
            yield f"{label}: config-relative argument {str(path)!r} does not exist"


def preflight_warnings(config: Config) -> list[str]:
    """Return local availability warnings. A later compute node can differ."""
    config_dir = config.source.parent
    warnings = []
    for arm, command in (
        ("reference", config.reference),
        ("candidate", config.candidate),
    ):
        warnings.extend(
            _path_warnings(
                command.launcher,
                f"{arm} launcher",
                config_dir,
                command.env,
                command.inputs,
            )
        )
        warnings.extend(
            _path_warnings(
                command.argv, f"{arm} command", config_dir, command.env, command.inputs
            )
        )
        warnings.extend(
            _path_warnings(
                command.metrics_extractor, f"{arm} extractor", config_dir, {}
            )
        )
    for name, policy in config.comparisons:
        label = f"{name} validator" if name is not None else "validator"
        warnings.extend(_path_warnings(policy.argv, label, config_dir, {}))
    return warnings
