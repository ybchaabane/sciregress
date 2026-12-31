# SPDX-License-Identifier: Apache-2.0

"""Command-line entry point."""

import argparse
import json
import signal
import sys
from importlib.metadata import version
from importlib.resources import files

from .experiment import run, validate_config
from .history import collect_history, render_history
from .html_report import render_html
from .preflight import preflight_warnings
from .reports import EXIT_CODES, read_report, render
from .timing import minimum_gate_pairs


def _interrupt(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sciregress",
        description="Check scientific executables for performance and numerical regressions.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('sciregress')}"
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    runner = subcommands.add_parser("run", help="Execute a regression experiment")
    runner.add_argument("config")
    runner.add_argument(
        "--output",
        metavar="DIRECTORY",
        help="Root for run artifacts (default: <config_dir>/runs)",
    )
    validator = subcommands.add_parser(
        "validate", help="Check an experiment configuration without running commands"
    )
    validator.add_argument("config")
    for subcommand in (runner, validator):
        subcommand.add_argument(
            "--strict",
            action="store_true",
            help="Treat local executable and path warnings as errors",
        )
    reporter = subcommands.add_parser(
        "report", help="Read a previously saved experiment"
    )
    reporter.add_argument("run_dir")
    report_format = reporter.add_mutually_exclusive_group()
    report_format.add_argument(
        "--json", action="store_true", help="Print the versioned JSON report"
    )
    report_format.add_argument(
        "--html", action="store_true", help="Print a self-contained HTML report"
    )
    reporter.add_argument(
        "--exit-code",
        action="store_true",
        help="Return the saved experiment's exit code",
    )
    history = subcommands.add_parser("history", help="Summarize compatible saved runs")
    history.add_argument("roots", nargs="+", metavar="DIRECTORY")
    history.add_argument(
        "--json", action="store_true", help="Print the versioned history index"
    )
    schemas = subcommands.add_parser("schema", help="Print a bundled JSON Schema")
    schemas.add_argument("format", choices=("experiment", "report", "metrics"))
    schemas.add_argument("--version", type=int, choices=(1,), default=1)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            previous = signal.signal(signal.SIGTERM, _interrupt)
            try:
                result = run(
                    args.config,
                    output_root=args.output,
                    strict=args.strict,
                    progress=lambda message: print(
                        message, file=sys.stderr, flush=True
                    ),
                )
            finally:
                signal.signal(signal.SIGTERM, previous)
            print(render(result.report), end="")
            print(f"Artifacts: {result.directory}")
            return result.exit_code
        if args.command == "validate":
            config = validate_config(args.config, strict=args.strict)
            if not args.strict:
                for warning in preflight_warnings(config):
                    print(f"warning: {warning}", file=sys.stderr)
            print(f"Valid configuration: {config.source}")
            if config.comparison is not None:
                print(f"Comparison mode: {config.comparison.mode}")
            else:
                checks = ", ".join(
                    f"{name} ({policy.mode})" for name, policy in config.named_checks
                )
                print(f"Comparison checks: {checks}")
            print(
                f"Pairs: {config.timing.pairs} measured, "
                f"{config.timing.warmup_pairs} warm-up"
            )
            if config.metric_gates:
                print(
                    "Metric gates: "
                    + ", ".join(gate.name for gate in config.metric_gates)
                )
                minimum = minimum_gate_pairs(len(config.metric_gates))
                if config.timing.pairs < minimum:
                    print(
                        f"warning: at least {minimum} pairs are needed to resolve "
                        "these gates even with unanimous evidence.",
                        file=sys.stderr,
                    )
            return 0
        if args.command == "history":
            index = collect_history(args.roots)
            print(
                json.dumps(index, indent=2)
                if args.json
                else render_history(index).rstrip()
            )
            return 0
        if args.command == "schema":
            resource = files("sciregress").joinpath(
                "schemas", f"{args.format}-v{args.version}.json"
            )
            print(resource.read_text(encoding="utf-8"), end="")
            return 0
        report = read_report(args.run_dir)
        if args.html:
            print(render_html(report, args.run_dir), end="")
        else:
            print(
                json.dumps(report, indent=2) if args.json else render(report).rstrip()
            )
        return EXIT_CODES.get(report["status"], 3) if args.exit_code else 0
    except (OSError, ValueError, KeyboardInterrupt) as error:
        print(f"sciregress: {error or 'Interrupted.'}", file=sys.stderr)
        return 3
