#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
set -eu

cd "$(dirname "$0")"
mkdir -p build
"${MPICC:-mpicc}" -std=c11 -DUSE_MPI -O0 -ffp-contract=off stencil.c -o build/reference-mpi
"${MPICC:-mpicc}" -std=c11 -DUSE_MPI -O3 -ffp-contract=off stencil.c -o build/candidate-mpi
