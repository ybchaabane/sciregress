/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>

#ifdef USE_MPI
#include <mpi.h>
#endif

enum { CELLS_PER_RANK = 4096 };

static int write_result(const double *values, size_t count)
{
    FILE *output = fopen("result.bin", "wb");
    if (output == NULL) {
        perror("result.bin");
        return 1;
    }
    size_t written = fwrite(values, sizeof(*values), count, output);
    int close_status = fclose(output);
    if (written != count || close_status != 0) {
        fprintf(stderr, "Could not write all stencil cells\n");
        return 1;
    }
    return 0;
}

int main(int argc, char **argv)
{
    char *end = NULL;
    errno = 0;
    long steps = argc == 2 ? strtol(argv[1], &end, 10) : 0;
    if (errno || steps <= 0 || *end != '\0') {
        fprintf(stderr, "Usage: %s STEPS\n", argv[0]);
        return 2;
    }
    int rank = 0;
#ifdef USE_MPI
    int ranks = 1;
    MPI_Init(&argc, &argv);
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &ranks);
#endif

    double first[CELLS_PER_RANK + 2];
    double second[CELLS_PER_RANK + 2];
    double *current = first;
    double *next = second;
    for (int i = 1; i <= CELLS_PER_RANK; ++i) {
        size_t index = (size_t)rank * CELLS_PER_RANK + (size_t)(i - 1);
        current[i] = (double)(index % 127) / 128.0;
    }
    for (long step = 0; step < steps; ++step) {
#ifdef USE_MPI
        int left = rank == 0 ? ranks - 1 : rank - 1;
        int right = rank == ranks - 1 ? 0 : rank + 1;
        MPI_Sendrecv(&current[1], 1, MPI_DOUBLE, left, 0,
                     &current[CELLS_PER_RANK + 1], 1, MPI_DOUBLE, right, 0,
                     MPI_COMM_WORLD, MPI_STATUS_IGNORE);
        MPI_Sendrecv(&current[CELLS_PER_RANK], 1, MPI_DOUBLE, right, 1,
                     &current[0], 1, MPI_DOUBLE, left, 1, MPI_COMM_WORLD, MPI_STATUS_IGNORE);
#else
        current[0] = current[CELLS_PER_RANK];
        current[CELLS_PER_RANK + 1] = current[1];
#endif
#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
        for (int i = 1; i <= CELLS_PER_RANK; ++i) {
            next[i] = 0.25 * (current[i - 1] + current[i + 1]) + 0.5 * current[i];
        }
        double *previous = current;
        current = next;
        next = previous;
    }

    int status = 0;
#ifdef USE_MPI
    size_t cells = (size_t)ranks * CELLS_PER_RANK;
    double *gathered = rank == 0 ? calloc(cells, sizeof(*gathered)) : NULL;
    if (rank == 0 && gathered == NULL) {
        perror("calloc");
        MPI_Abort(MPI_COMM_WORLD, 1);
    }
    MPI_Gather(&current[1], CELLS_PER_RANK, MPI_DOUBLE, gathered, CELLS_PER_RANK,
               MPI_DOUBLE, 0, MPI_COMM_WORLD);
    if (rank == 0) {
        status = write_result(gathered, cells);
        free(gathered);
    }
    MPI_Bcast(&status, 1, MPI_INT, 0, MPI_COMM_WORLD);
    MPI_Finalize();
#else
    status = write_result(&current[1], CELLS_PER_RANK);
#endif
    return status;
}
