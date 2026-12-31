# SPDX-License-Identifier: Apache-2.0

"""Support invoking the CLI with python -m sciregress."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
