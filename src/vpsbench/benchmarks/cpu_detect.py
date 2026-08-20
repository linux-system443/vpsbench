"""CPU topology detection for VPSBench.

Detects host-visible CPUs, process CPU affinity, cgroup CPU quota,
and calculates effective CPU capacity.
"""

import os
import pathlib
import re


def _read_file(path: str) -> str | None:
    """Read a file, returning None on any error."""
    try:
        return pathlib.Path(path).read_text().strip()
    except (OSError, PermissionError, IOError):
        return None


def _detect_visible_cpus() -> int:
    """Detect the number of host-visible logical CPUs."""
    count = os.cpu_count()
    return count if count is not None else 1


def _detect_affinity() -> int | None:
    """Detect process CPU affinity.

    Returns the number of CPUs the process is allowed to run on,
    or None if affinity cannot be determined.
    """
    if hasattr(os, "sched_getaffinity"):
        try:
            return len(os.sched_getaffinity(0))
        except OSError:
            return None
    return None


def _parse_cgroup_v2_quota() -> float | None:
    """Parse cgroup v2 CPU quota from /sys/fs/cgroup/cpu.max.

    Format: "<quota> <period>" or "max <period>"
    Returns effective CPUs (quota/period), or None.
    """
    content = _read_file("/sys/fs/cgroup/cpu.max")
    if content is None:
        return None

    parts = content.split()
    if len(parts) < 2:
        return None

    quota_str, period_str = parts[0], parts[1]
    if quota_str == "max":
        return None  # No limit

    try:
        quota = int(quota_str)
        period = int(period_str)
        if period <= 0:
            return None
        return quota / period
    except (ValueError, ZeroDivisionError):
        return None


def _parse_cgroup_v1_quota() -> float | None:
    """Parse cgroup v1 CPU quota from cpu.cfs_quota_us / cpu.cfs_period_us.

    Returns effective CPUs (quota/period), or None.
    """
    quota_str = _read_file("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
    period_str = _read_file("/sys/fs/cgroup/cpu/cpu.cfs_period_us")

    if quota_str is None or period_str is None:
        return None

    try:
        quota = int(quota_str)
        period = int(period_str)
        if quota < 0:
            return None  # quota < 0 means no limit
        if period <= 0:
            return None
        return quota / period
    except (ValueError, ZeroDivisionError):
        return None


def detect_cpu_quota() -> float | None:
    """Detect CPU quota from cgroup (v2 or v1).

    Returns effective CPUs as a float, or None if no quota is set.
    """
    # Try cgroup v2 first
    v2 = _parse_cgroup_v2_quota()
    if v2 is not None:
        return v2

    # Fall back to cgroup v1
    v1 = _parse_cgroup_v1_quota()
    if v1 is not None:
        return v1

    return None


def _detect_cpu_model() -> str:
    """Detect CPU model from /proc/cpuinfo."""
    content = _read_file("/proc/cpuinfo")
    if content is None:
        return "Unknown CPU"

    for line in content.splitlines():
        if line.lower().startswith("model name"):
            parts = line.split(":", 1)
            if len(parts) == 2:
                return parts[1].strip()
    return "Unknown CPU"


def detect_cpu_topology() -> dict:
    """Detect full CPU topology.

    Returns a dict with:
        visible_cpus: Number of host-visible logical CPUs
        affinity_cpus: Number of CPUs available to this process (or None)
        quota_cpus: CPU quota from cgroup (or None)
        effective_cpus: Effective CPU capacity for benchmarking
        cpu_model: CPU model string
    """
    visible = _detect_visible_cpus()
    affinity = _detect_affinity()
    quota = detect_cpu_quota()
    model = _detect_cpu_model()

    # Effective CPUs: use the most restrictive limit
    candidates = [float(visible)]
    if affinity is not None:
        candidates.append(float(affinity))
    if quota is not None:
        candidates.append(quota)

    effective = min(candidates)

    return {
        "visible_cpus": visible,
        "affinity_cpus": affinity,
        "quota_cpus": quota,
        "effective_cpus": effective,
        "cpu_model": model,
    }


def format_cpu_topology(topology: dict) -> str:
    """Format CPU topology for display."""
    lines = []
    lines.append(f"  CPU Model:           {topology['cpu_model']}")
    lines.append(f"  Visible CPUs:        {topology['visible_cpus']}")
    if topology["affinity_cpus"] is not None:
        lines.append(f"  CPU Affinity:        {topology['affinity_cpus']}")
    if topology["quota_cpus"] is not None:
        lines.append(f"  CPU Quota:           {topology['quota_cpus']:.1f} CPU")
    else:
        lines.append(f"  CPU Quota:           unknown")
    lines.append(f"  Effective CPUs:      {topology['effective_cpus']:.1f}")
    return "\n".join(lines)
