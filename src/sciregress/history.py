# SPDX-License-Identifier: Apache-2.0

"""Build a read-only index of saved reports and compatible timing series."""

import hashlib
import json
import math
import os
from datetime import datetime
from pathlib import Path

from .reports import read_report


def _directories(roots):
    seen = set()
    for root in roots:
        root = Path(root).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError(
                f"{root}: expected a run directory or a directory of saved runs"
            )
        for directory, children, files in os.walk(root, followlinks=False):
            children[:] = sorted(
                child for child in children if not child.startswith(".")
            )
            if "report.json" in files:
                children.clear()
                path = Path(directory)
                if path not in seen and not (path / "report.json").is_symlink():
                    seen.add(path)
                    yield path


def _compatibility(report):
    provenance = report.get("provenance")
    if not isinstance(provenance, dict) or provenance.get("version") != 1:
        raise ValueError("versioned provenance unavailable")
    declared = provenance["declared"]
    detected = provenance["detected"]
    if not all(declared.get(key) for key in ("experiment", "workload", "hardware")):
        raise ValueError("declare experiment, workload, and hardware identifiers")
    if not declared.get("reference_revision"):
        raise ValueError("declare the reference revision for longitudinal ratios")
    hardware = detected["hardware"]
    if not all(
        hardware.get(key)
        for key in ("cpu_model", "architecture", "logical_cpus", "controller_affinity")
    ):
        raise ValueError("controller hardware or affinity unavailable")
    if hardware.get("visible_drm_devices") is None:
        raise ValueError("controller device information unavailable")

    arms = {}
    for name in ("reference", "candidate"):
        arm = detected["arms"][name]
        launcher = arm["launcher_name"]
        if launcher and not (declared.get("mpi") and arm.get("requested_ranks")):
            raise ValueError(
                f"{name} launcher requires a declared MPI identity and explicit recorded ranks"
            )
        if not arm.get("arguments_sha256") or "staged_inputs" not in arm:
            raise ValueError(f"{name} arguments or input evidence unavailable")
        inputs = {}
        for path, identity in arm["staged_inputs"].items():
            if not identity or not identity.get("sha256"):
                raise ValueError(
                    f"{name} staged input fingerprint unavailable for {path}"
                )
            inputs[path] = identity["sha256"]
        arms[name] = {
            "launcher": launcher,
            "ranks": arm["requested_ranks"],
            "placement": {
                key: value
                for key, value in arm["placement"].items()
                if key
                not in {"SLURM_JOB_ID", "SLURM_STEP_ID", "PBS_JOBID", "LSB_JOBID"}
            },
            "arguments": arm["arguments_sha256"],
            "staged_inputs": inputs,
        }

    policy = report["timing_policy"]
    gates = report.get("metrics", {}).get("gates", [])
    verdicts = report.get("metrics", {}).get("verdicts", {})
    if not gates:
        gates = [
            {
                "name": "wall_time",
                "direction": "lower",
                "budget": policy["slowdown_budget"],
            }
        ]
        verdicts = {"wall_time": {"unit": "ns", "evidence": report["timing"]}}
    metric_ids = declared.get("metrics", {})
    definitions = {}
    ratios = {}
    for gate in gates:
        name = gate["name"]
        identity = (
            "command-wall-time-v1" if name == "wall_time" else metric_ids.get(name)
        )
        if not identity:
            raise ValueError(f"declare a definition identifier for metric {name}")
        if name not in verdicts:
            raise ValueError(f"no completed measurement for metric {name}")
        verdict = verdicts[name]
        evidence = verdict["evidence"]
        ratios[name] = evidence["median_ratio"]
        if not math.isfinite(ratios[name]) or ratios[name] <= 0:
            raise ValueError(f"no positive finite ratio for metric {name}")
        definitions[name] = {
            "definition": identity,
            "unit": verdict["unit"],
            "direction": gate["direction"],
            "budget": gate["budget"],
        }

    checks = report["comparison"]
    comparison = (
        checks.get("checks")
        if checks["mode"] == "named"
        else {"mode": checks["mode"], "policy": checks.get("policy")}
    )
    comparison_key = hashlib.sha256(
        json.dumps(comparison, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    signature = {
        "experiment": declared["experiment"],
        "workload": declared["workload"],
        "hardware_label": declared["hardware"],
        "reference_revision": declared["reference_revision"],
        "hardware": hardware,
        "software": detected["software"],
        "scheduler": detected["scheduler"],
        "mpi": declared.get("mpi"),
        "arms": arms,
        "metrics": definitions,
        "comparison": comparison_key,
        "timing": {
            key: policy.get(key) for key in ("pairs", "warmup_pairs", "compare_warmups")
        },
        "retention": report.get("artifacts", {}).get("retention", "all"),
    }
    return signature, ratios


def _completed_entry(directory, report):
    provenance = report.get("provenance") or {}
    declared = provenance["declared"]
    detected = provenance["detected"]
    timestamp = datetime.fromisoformat(detected["started_at"])
    if timestamp.utcoffset() is None:
        raise ValueError("start time lacks a timezone")
    return {
        "path": str(directory),
        "run_id": report.get("run_id", directory.name),
        "status": report["status"],
        "started_at": timestamp.isoformat(),
        "config_git_head": detected.get("config_git_head"),
        "reference_revision": declared.get("reference_revision"),
        "candidate_revision": declared.get("candidate_revision"),
    }


def collect_history(roots):
    """Index snapshots from disk without running experiments or recomputing verdicts."""
    series = {}
    excluded = []
    for directory in _directories(roots):
        record = {"path": str(directory), "status": "unreadable"}
        try:
            report = read_report(directory)
            record["status"] = report["status"]
            if report["status"] in {"running", "error"} or report["timing"] is None:
                raise ValueError("experiment did not complete with timing evidence")
            signature, ratios = _compatibility(report)
            entry = _completed_entry(directory, report)
            entry["median_ratios"] = ratios
            canonical = json.dumps(signature, sort_keys=True, allow_nan=False)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
        ) as error:
            reason = (
                str(error)
                if isinstance(error, (ValueError, OSError))
                else "compatibility metadata incomplete"
            )
            excluded.append({**record, "reason": reason})
            continue
        series.setdefault(canonical, []).append(entry)

    groups = []
    for canonical, entries in sorted(series.items()):
        group = json.loads(canonical)
        label = hashlib.sha256(canonical.encode()).hexdigest()[:12]
        entries.sort(
            key=lambda item: (datetime.fromisoformat(item["started_at"]), item["path"])
        )
        summary = {
            metric: {
                "first_median_ratio": entries[0]["median_ratios"][metric],
                "latest_median_ratio": entries[-1]["median_ratios"][metric],
            }
            for metric in group["metrics"]
        }
        groups.append(
            {"id": label, "compatibility": group, "runs": entries, "summary": summary}
        )
    return {"version": 1, "series": groups, "excluded": excluded}


def render_history(history):
    lines = ["# Sciregress local history", ""]
    if not history["series"]:
        lines += ["No comparable series.", ""]
    for group in history["series"]:
        key = group["compatibility"]
        other_groups = [
            item["compatibility"]
            for item in history["series"]
            if item["id"] != group["id"]
            and item["compatibility"]["experiment"] == key["experiment"]
        ]
        changes = [
            field
            for field in key
            if any(other[field] != key[field] for other in other_groups)
        ]
        lines += [
            f"## {key['experiment']} · {group['id']}",
            f"Workload {key['workload']} · hardware {key['hardware_label']} · reference {key['reference_revision']} · {len(group['runs'])} run(s)",
        ]
        if changes:
            lines.append(
                "Separated from other series for this experiment by "
                + ", ".join(changes)
                + "."
            )
        lines.append("")
        if len(group["runs"]) > 1:
            for metric, sample in group["summary"].items():
                lines.append(
                    f"{metric} first / latest median ratio — {sample['first_median_ratio']:.4g} / {sample['latest_median_ratio']:.4g}"
                )
            lines.append("")
        for entry in group["runs"]:
            revision = (
                entry["candidate_revision"]
                or entry["config_git_head"]
                or entry["run_id"]
            )
            metrics = ", ".join(
                f"{name} {value:.4g}" for name, value in entry["median_ratios"].items()
            )
            lines.append(
                f"- {entry['started_at']} · {revision} · **{entry['status']}** · {metrics} · {entry['path']}"
            )
        lines.append("")
    if history["excluded"]:
        lines += ["## Outside comparable series", ""]
        for entry in history["excluded"]:
            lines.append(f"- {entry['path']} · {entry['status']} · {entry['reason']}")
    return "\n".join(lines).rstrip() + "\n"
