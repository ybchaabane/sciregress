# SPDX-License-Identifier: Apache-2.0

import pytest

from sciregress.config import ConfigError, Timing, load_config

EXPERIMENT = """
version = 1

[reference]
argv = ["{config_dir}/reference", "argument with spaces", ""]
launcher = ["mpiexec", "-n", "2"]
env = { OMP_NUM_THREADS = "1" }

[candidate]
argv = ["{config_dir}/candidate"]

[comparison]
mode = "exact"
paths = ["result.bin"]
"""


def test_loads_version_one_and_resolves_command_paths(tmp_path):
    path = tmp_path / "experiment.toml"
    path.write_text(EXPERIMENT)

    config = load_config(path)

    assert config.reference.resolve(tmp_path) == (
        "mpiexec",
        "-n",
        "2",
        str(tmp_path / "reference"),
        "argument with spaces",
        "",
    )
    assert config.reference.env == {"OMP_NUM_THREADS": "1"}
    assert config.timing == Timing()
    assert config.comparison.paths[0].as_posix() == "result.bin"


@pytest.mark.parametrize(
    ("original", "replacement", "message"),
    [
        ("version = 1", "version = true", "version must be 1"),
        ("version = 1", "version = 2", "version must be 1"),
        ('mode = "exact"', 'mode = "none"', "unknown keys: paths"),
        ('mode = "exact"', 'mode = "npz"', "must have the .npz suffix"),
        ('paths = ["result.bin"]', 'paths = ["../escape"]', "relative"),
        (
            "[candidate]",
            '[candidate]\ninputs = ["../secret"]',
            "relative to the config directory",
        ),
        (
            "[comparison]",
            '[timing]\ncompare_warmups = "true"\n[comparison]',
            "compare_warmups must be a boolean",
        ),
        (
            'paths = ["result.bin"]',
            'paths = ["result.bin", "./result.bin"]',
            "duplicate",
        ),
        (
            'argv = ["{config_dir}/candidate"]',
            'argv = [""]',
            "start with an executable",
        ),
        (
            'env = { OMP_NUM_THREADS = "1" }',
            "env = { OMP_NUM_THREADS = 1 }",
            "environment",
        ),
    ],
)
def test_rejects_invalid_experiment(tmp_path, original, replacement, message):
    path = tmp_path / "experiment.toml"
    path.write_text(EXPERIMENT.replace(original, replacement))

    with pytest.raises(ConfigError, match=message):
        load_config(path)


def test_timing_only_must_be_explicit(tmp_path):
    path = tmp_path / "experiment.toml"
    path.write_text(EXPERIMENT.split("[comparison]")[0])
    with pytest.raises(ConfigError, match="comparison.mode is required"):
        load_config(path)
    with path.open("a") as stream:
        stream.write('[comparison]\nmode = "none"\n')
    assert load_config(path).comparison.mode == "none"
