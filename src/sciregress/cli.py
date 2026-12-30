"""Command-line entry point."""

import argparse
from importlib.metadata import version


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sciregress",
        description="Check scientific executables for performance and numerical regressions.",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {version('sciregress')}"
    )
    parser.parse_args(argv)
    parser.print_help()
    return 0
