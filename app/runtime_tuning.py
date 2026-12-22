"""CPU thread sizing for containerised inference.

PyTorch sizes its intra-op thread pool from the host's core count, not the
container's CPU quota. Under ``docker run --cpus=2`` on a 12-core host it ran
12 threads on a 2-CPU budget, so the kernel throttled the process for most of
every scheduling period. This module sizes the pool to the CPUs actually
available. It changes scheduling only, not models or inference settings.
"""
from __future__ import annotations

import logging
import math
import os
from pathlib import Path

_LOG = logging.getLogger("pitchsense")
_CGROUP_CPU_MAX = Path("/sys/fs/cgroup/cpu.max")  # cgroup v2


def effective_cpus(cpu_max_path: Path = _CGROUP_CPU_MAX) -> int:
    """CPUs this process may use: the cgroup quota if set, else CPU affinity."""
    try:
        affinity = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):  # macOS has no sched_getaffinity
        affinity = os.cpu_count() or 1
    try:
        quota, period = cpu_max_path.read_text().split()[:2]
        if quota != "max":
            return max(1, min(affinity, math.ceil(int(quota) / int(period))))
    except (OSError, ValueError):
        pass
    return max(1, affinity)


def configure_threads() -> int:
    """Set torch/OpenCV thread counts once. ``PITCHSENSE_TORCH_THREADS`` overrides."""
    override = os.environ.get("PITCHSENSE_TORCH_THREADS", "").strip()
    n = int(override) if override.isdigit() and int(override) > 0 else effective_cpus()
    try:
        import torch
        if torch.get_num_threads() != n:
            torch.set_num_threads(n)
    except ImportError:
        pass
    try:
        import cv2
        cv2.setNumThreads(n)
    except ImportError:
        pass
    _LOG.info("inference threads: %d", n)
    return n
