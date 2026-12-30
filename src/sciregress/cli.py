"""Command-line entry point."""

import argparse
import json
import signal
import sys
from importlib.metadata import version

from .experiment import run
from .reports import read_report, render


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
    subcommands = parser.add_subparsers(dest="command")
    runner = subcommands.add_parser("run", help="Execute a regression experiment")
    runner.add_argument("config")
    runner.add_argument(
        "--output", metavar="DIRECTORY", help="Root directory for run artifacts"
    )
    reporter = subcommands.add_parser(
        "report", help="Read a previously saved experiment"
    )
    reporter.add_argument("run_dir")
    reporter.add_argument(
        "--json", action="store_true", help="Print the versioned JSON report"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            previous = signal.signal(signal.SIGTERM, _interrupt)
            try:
                result = run(args.config, output_root=args.output)
            finally:
                signal.signal(signal.SIGTERM, previous)
            print(render(result.report), end="")
            print(f"Artifacts: {result.directory}")
            return result.exit_code
        if args.command == "report":
            report = read_report(args.run_dir)
            print(
                json.dumps(report, indent=2) if args.json else render(report).rstrip()
            )
            return 0
    except (OSError, ValueError, KeyboardInterrupt) as error:
        print(f"sciregress: {error or 'Interrupted.'}", file=sys.stderr)
        return 3
    parser.print_help()
    return 0
