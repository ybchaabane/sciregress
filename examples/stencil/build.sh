#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu

cd "$(dirname "$0")"
mkdir -p build
"${CC:-cc}" -std=c11 -O0 -ffp-contract=off stencil.c -o build/reference
"${CC:-cc}" -std=c11 -O3 -ffp-contract=off stencil.c -o build/candidate
