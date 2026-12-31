# SPDX-License-Identifier: Apache-2.0

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np

SIZE = 1 << 20
STEPS = 32

KERNEL = """
__kernel void smooth(__global const float *current, __global float *next,
                     const int count) {
    int i = get_global_id(0);
    int left = i == 0 ? count - 1 : i - 1;
    int right = i + 1 == count ? 0 : i + 1;
    next[i] = 0.25f * (current[left] + current[right]) + 0.5f * current[i];
}
"""


def cpu(field):
    start = perf_counter()
    for _ in range(STEPS):
        field = (
            np.float32(0.25) * (np.roll(field, 1) + np.roll(field, -1))
            + np.float32(0.5) * field
        )
    return field, perf_counter() - start


def gpu(field):
    import pyopencl as cl

    selected = os.environ.get("SCIREGRESS_OPENCL_DEVICE", "").casefold()
    devices = [
        device
        for platform in cl.get_platforms()
        for device in platform.get_devices()
        if device.type & cl.device_type.GPU and selected in device.name.casefold()
    ]
    if len(devices) != 1:
        raise SystemExit("Select one OpenCL GPU with SCIREGRESS_OPENCL_DEVICE.")
    context = cl.Context(devices)
    queue = cl.CommandQueue(context)
    program = cl.Program(context, KERNEL).build()
    smooth = cl.Kernel(program, "smooth")
    current = cl.Buffer(
        context, cl.mem_flags.READ_WRITE | cl.mem_flags.COPY_HOST_PTR, hostbuf=field
    )
    following = cl.Buffer(context, cl.mem_flags.READ_WRITE, size=field.nbytes)

    start = perf_counter()
    for _ in range(STEPS):
        smooth(queue, (field.size,), None, current, following, np.int32(field.size))
        current, following = following, current
    queue.finish()
    elapsed = perf_counter() - start
    cl.enqueue_copy(queue, field, current).wait()
    print(f"OpenCL GPU: {devices[0].name}")
    return field, elapsed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=("cpu", "gpu"))
    args = parser.parse_args()
    field = (np.arange(SIZE, dtype=np.int32) % 127).astype(np.float32) / np.float32(128)
    result, elapsed = (cpu if args.backend == "cpu" else gpu)(field)
    np.savez("field.npz", field=result)
    Path("metrics.json").write_text(
        json.dumps(
            {"version": 1, "metrics": {"smoothing": {"value": elapsed, "unit": "s"}}}
        )
    )


if __name__ == "__main__":
    main()
