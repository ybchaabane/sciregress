# SPDX-License-Identifier: Apache-2.0

import json
import sys
from pathlib import Path

import pytest

from sciregress import read_report, run
from sciregress.compare import compare
from sciregress.config import Comparison

PRODUCER = """
import sys
from pathlib import Path

import h5py
import netCDF4
import numpy as np

arm = sys.argv[1]
values = np.arange(6, dtype=np.float64).reshape(2, 3)
if arm == "candidate":
    values[1, 2] += 2
Path("visual").mkdir()
with h5py.File(f"{arm}.h5", "w") as archive:
    archive.create_dataset(arm, data=values)
Path("visual/mesh.xmf").write_text(
    '<!DOCTYPE Xdmf SYSTEM "Xdmf.dtd">'
    '<Xdmf><Domain><Grid><Time Value="1"/>'
    '<Attribute Name="field" Center="Node">'
    f'<DataItem Dimensions="2 3" Format="HDF">../{arm}.h5:/{arm}</DataItem>'
    '</Attribute></Grid></Domain></Xdmf>'
)
with netCDF4.Dataset("results.nc", "w") as archive:
    group = archive.createGroup("fields")
    group.createDimension("i", 2)
    group.createDimension("j", 3)
    field = group.createVariable("temperature", "f8", ("i", "j"))
    field.units = "K"
    field[:] = values
"""


def _check(tmp_path, policy, left, right):
    return compare(
        policy,
        left,
        right,
        validation=tmp_path / "validator",
        config_dir=tmp_path,
        timeout_seconds=5,
    )


def test_xdmf_and_netcdf_named_checks_through_cli_entry_points(tmp_path):
    pytest.importorskip("h5py")
    pytest.importorskip("defusedxml")
    pytest.importorskip("netCDF4")
    (tmp_path / "produce.py").write_text(PRODUCER)
    config = tmp_path / "experiment.toml"
    base = [sys.executable, "{config_dir}/produce.py"]
    reference = json.dumps([*base, "reference"])
    candidate = json.dumps([*base, "candidate"])
    config.write_text(
        f"version = 1\n[reference]\nargv = {reference}\n[candidate]\nargv = {candidate}\n"
        "[timing]\npairs = 5\nwarmup_pairs = 0\nslowdown_budget = 20\n"
        '[[comparison.check]]\nname = "visualization"\nmode = "xdmf"\n'
        'path = "visual/mesh.xmf"\natol = 0\nrtol = 0\n'
        '[[comparison.check]]\nname = "scientific"\nmode = "netcdf"\n'
        'path = "results.nc"\nvariables = ["/fields/temperature"]\natol = 0\nrtol = 0\n'
    )

    result = run(config)

    assert result.exit_code == 1
    comparison = read_report(result.directory)["comparison"]
    checks = comparison["pairs"][0]["checks"]
    (xdmf,) = checks["visualization"]["details"]
    (netcdf,) = checks["scientific"]["details"]
    assert xdmf["reference_file"] == "reference.h5"
    assert xdmf["candidate_dataset"] == "/candidate"
    assert netcdf["dataset"] == "/fields/temperature"
    assert xdmf["mismatches"] == netcdf["mismatches"] == 1


@pytest.mark.parametrize(
    ("change", "expected", "detail"),
    [
        ("layout", "match", "match"),
        ("time", "mismatch", "metadata_mismatch"),
        ("shape", "mismatch", "dimension_mismatch"),
        ("outside", "error", "unreadable_output"),
        ("indirect", "error", "unreadable_output"),
    ],
)
def test_xdmf_resolves_direct_local_references(tmp_path, change, expected, detail):
    h5py = pytest.importorskip("h5py")
    pytest.importorskip("defusedxml")
    arms = [tmp_path / name for name in ("left", "right")]
    for arm in arms:
        arm.mkdir()
        (arm / "visual").mkdir()
        with h5py.File(arm / "heavy.h5", "w") as archive:
            archive["field"] = [1, 2]
    with h5py.File(tmp_path / "outside.h5", "w") as archive:
        archive["field"] = [1, 2]

    sidecar = (
        '<Xdmf><Domain><Grid><Time Value="0"/>'
        '<DataItem Dimensions="2" Format="HDF">../heavy.h5:/field</DataItem>'
        "</Grid></Domain></Xdmf>"
    )
    left, right = arms
    (left / "visual/mesh.xmf").write_text(
        sidecar.replace('Dimensions="2"', 'Dimensions="3"')
        if change == "shape"
        else sidecar
    )
    modified = {
        "layout": sidecar.replace(
            'Dimensions="2" Format="HDF"', 'Format="HDF" Dimensions=" 2 "'
        ).replace(">../heavy.h5:", ">\n  ../heavy.h5:"),
        "time": sidecar.replace('<Time Value="0"/>', '<Time Value="1"/>'),
        "shape": sidecar.replace('Dimensions="2"', 'Dimensions="3"'),
        "outside": sidecar.replace("../heavy.h5", "../../outside.h5"),
        "indirect": sidecar.replace(
            'Format="HDF"', 'Format="HDF" ItemType="HyperSlab"'
        ),
    }[change]
    (right / "visual/mesh.xmf").write_text(modified)
    policy = Comparison("xdmf", paths=(Path("visual/mesh.xmf"),))

    result = _check(tmp_path, policy, left, right)

    assert result.status == expected
    assert result.details[0]["status"] == detail


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ("packed", "match"),
        ("units", "metadata_mismatch"),
        ("mask", "missing_mask_mismatch"),
    ],
)
def test_netcdf_decodes_values_and_validates_masks(
    tmp_path, monkeypatch, change, status
):
    netcdf = pytest.importorskip("netCDF4")
    np = pytest.importorskip("numpy")
    monkeypatch.setattr("sciregress.numeric.TILE_BYTES", 32)
    left, right = [tmp_path / name for name in ("left", "right")]
    for arm in (left, right):
        arm.mkdir()
        layout = "NETCDF4" if arm == right else "NETCDF3_CLASSIC"
        with netcdf.Dataset(arm / "results.nc", "w", format=layout) as archive:
            archive.createDimension("x", 4)
            packed = arm == right
            field = archive.createVariable("temp", "i2" if packed else "f8", ("x",))
            field.units = "C" if packed and change == "units" else "K"
            if packed:
                field.scale_factor = np.float64(0.5)
            field[:] = np.ma.array(
                [1, 2, 3, 4],
                mask=[False, False, False, not (packed and change == "mask")],
            )
    policy = Comparison("netcdf", paths=(Path("results.nc"),), variables=("/temp",))

    result = _check(tmp_path, policy, left, right)

    (detail,) = result.details
    assert detail["status"] == status
    if change == "packed":
        assert detail["missing"] == 1
    if change == "mask":
        assert detail["first_failing_slice"] == [[2, 4]]


@pytest.mark.parametrize(
    ("values", "status"), [("1\n 2", "match"), ("1 3", "mismatch")]
)
def test_xdmf_compares_inline_only_sidecars(tmp_path, values, status):
    pytest.importorskip("h5py")
    pytest.importorskip("defusedxml")
    left, right = [tmp_path / name for name in ("left", "right")]
    for directory, data in ((left, "1 2"), (right, values)):
        directory.mkdir()
        (directory / "mesh.xmf").write_text(
            f'<Xdmf><Domain><DataItem Dimensions="2">{data}</DataItem></Domain></Xdmf>'
        )

    result = _check(
        tmp_path, Comparison("xdmf", paths=(Path("mesh.xmf"),)), left, right
    )

    assert result.status == status
