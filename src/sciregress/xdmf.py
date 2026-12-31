# SPDX-License-Identifier: Apache-2.0

"""Compare XDMF metadata and direct HDF5 DataItems inside each arm's output."""

from dataclasses import dataclass
from itertools import zip_longest
from pathlib import Path
from xml.etree.ElementTree import ParseError

from .config import Comparison
from .hdf5 import compare_dataset_pair


@dataclass(frozen=True)
class HdfReference:
    file: Path
    dataset: str
    dimensions: tuple[int, ...] | None


def _reference(text, sidecar: Path, work: Path, dimensions) -> HdfReference:
    filename, separator, dataset = text.partition(":")
    filename = filename.strip()
    dataset = dataset.strip()
    if not filename or not separator or Path(filename).is_absolute():
        raise ValueError(
            f"{sidecar}: HDF DataItem must use a relative file and absolute dataset"
        )
    if not dataset.startswith("/") or any(
        part in {"", ".", ".."} for part in dataset[1:].split("/")
    ):
        raise ValueError(f"{sidecar}: invalid HDF dataset path {dataset!r}")
    path = (sidecar.parent / filename).resolve()
    if not path.is_relative_to(work.resolve()) or not path.is_file():
        raise ValueError(
            f"{sidecar}: HDF reference must be a regular file inside the work directory: {filename}"
        )
    return HdfReference(path, dataset, dimensions)


def _tree(sidecar: Path, work: Path):
    from defusedxml.ElementTree import parse

    try:
        root = parse(sidecar).getroot()
    except ParseError as error:
        raise ValueError(f"{sidecar}: {error}") from error
    if root.tag != "Xdmf":
        raise ValueError(f"{sidecar}: expected an Xdmf document root")
    records = []
    references = []

    def visit(element, location):
        attrs = {key: value.strip() for key, value in element.attrib.items()}
        text = (element.text or "").strip()
        tail = (element.tail or "").strip()
        if (
            "Reference" in attrs
            or element.tag == "{http://www.w3.org/2001/XInclude}include"
        ):
            raise ValueError(
                f"{sidecar}, {location}: XML references and XInclude are unsupported"
            )
        if element.tag == "DataItem":
            format_ = attrs.get("Format", "XML")
            kind = attrs.get("ItemType", attrs.get("Type", "Uniform"))
            if kind != "Uniform" or len(element) or format_ not in {"HDF", "XML"}:
                raise ValueError(
                    f"{sidecar}, {location}: expected a direct HDF or inline XML DataItem"
                )
            dimensions = None
            if "Dimensions" in attrs:
                dimensions = tuple(int(axis) for axis in attrs["Dimensions"].split())
                if not dimensions or any(axis < 1 for axis in dimensions):
                    raise ValueError(
                        f"{sidecar}, {location}: DataItem dimensions must be positive"
                    )
                attrs["Dimensions"] = " ".join(map(str, dimensions))
            if format_ == "HDF":
                references.append(
                    (location, _reference(text, sidecar, work, dimensions))
                )
                text = ""
            else:
                text = " ".join(text.split())
        records.append((location, attrs, text, tail))
        for index, child in enumerate(element, 1):
            visit(child, f"{location}/{child.tag}[{index}]")

    visit(root, "/Xdmf")
    if next(root.iter("DataItem"), None) is None:
        raise ValueError(f"{sidecar}: expected at least one DataItem")
    return records, references


def compare_xdmf(
    reference: Path, candidate: Path, policy: Comparison, work_dirs
) -> list[dict]:
    import h5py
    import numpy as np

    left_tree, left_refs = _tree(reference, work_dirs[0])
    right_tree, right_refs = _tree(candidate, work_dirs[1])
    for left, right in zip_longest(left_tree, right_tree):
        if left != right:
            present = left if left is not None else right
            field = "element structure"
            if left is not None and right is not None and left[0] == right[0]:
                left_attrs, right_attrs = left[1], right[1]
                field = next(
                    (
                        key
                        for key in sorted(left_attrs.keys() | right_attrs.keys())
                        if left_attrs.get(key) != right_attrs.get(key)
                    ),
                    "element text",
                )
            return [
                {"status": "metadata_mismatch", "dataset": present[0], "field": field}
            ]

    if not left_refs:
        return [{"status": "match", "dataset": "inline XML"}]
    details = []
    for (location, first), (_, second) in zip(left_refs, right_refs, strict=True):
        try:
            with (
                h5py.File(first.file, "r") as left,
                h5py.File(second.file, "r") as right,
            ):
                outcome = compare_dataset_pair(
                    left,
                    right,
                    first.dataset,
                    second.dataset,
                    policy,
                    h5py,
                    np,
                    dimensions=first.dimensions,
                )
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            outcome = {"status": "unreadable_dataset", "detail": str(error)}
        details.append(
            {
                "dataset": location,
                "reference_dataset": first.dataset,
                "candidate_dataset": second.dataset,
                "reference_file": first.file.relative_to(
                    work_dirs[0].resolve()
                ).as_posix(),
                "candidate_file": second.file.relative_to(
                    work_dirs[1].resolve()
                ).as_posix(),
                **outcome,
            }
        )
    return details
