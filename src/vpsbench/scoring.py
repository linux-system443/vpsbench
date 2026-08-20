"""Scoring system for VPSBench.

Calculates category scores (0-100) and overall Gaming VPS score
using transparent, configurable weighting.

Scoring Reference Ranges (documented):
========================================

CPU Single-Core (Synthetic Benchmark):
    0   = <80k ops/sec   (very slow, likely shared/throttled)
    25  = ~300k ops/sec   (low-end VPS)
    50  = ~400k ops/sec   (mid-range VPS)
    75  = ~800k ops/sec   (good dedicated core)
    100 = >1.2M ops/sec   (high-performance)

CPU Multi-Core:
    0   = <80k per worker total
    50  = ~400k per worker total
    100 = >1.2M per worker total

CPU Sustained:
    100 = 0% degradation
    50  = 25% degradation
    0   = 50%+ degradation

Memory (sysbench MiB/sec):
    0   = <2000 MiB/s
    50  = ~6000 MiB/s
    100 = >12000 MiB/s

Disk Sequential Read (MB/s):
    0   = <50 MB/s
    50  = ~500 MB/s
    100 = >2000 MB/s

Disk Random IOPS (4K):
    0   = <1000 IOPS
    50  = ~20000 IOPS
    100 = >100000 IOPS

Disk Latency (ms):
    100 = <0.1ms
    50  = ~1ms
    0   = >10ms

Network Latency (ms):
    100 = <5ms
    75  = ~25ms
    50  = ~50ms
    25  = ~100ms
    0   = >200ms

Network Jitter (ms):
    100 = <0.5ms
    50  = ~3ms
    0   = >10ms

Docker Overhead:
    100 = <2% overhead
    50  = ~15% overhead
    0   = >30% overhead

Minecraft TPS:
    20 TPS target
    MSPT < 50ms = acceptable
    MSPT < 30ms = good
    MSPT < 15ms = excellent
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ScoreWeights:
    """Weight configuration for scoring profiles.

    For gaming/Minecraft, single-core CPU and disk latency are
    most important. Network latency/jitter matter for player experience.
    """
    cpu: float = 0.25
    memory: float = 0.10
    disk: float = 0.25
    network: float = 0.20
    docker: float = 0.05
    minecraft: float = 0.15

    def normalized(self) -> dict[str, float]:
        """Return normalized weights (sum to 1.0)."""
        total = (self.cpu + self.memory + self.disk + self.network +
                 self.docker + self.minecraft)
        if total == 0:
            return {k: 0 for k in vars(self)}
        return {
            "cpu": self.cpu / total,
            "memory": self.memory / total,
            "disk": self.disk / total,
            "network": self.network / total,
            "docker": self.docker / total,
            "minecraft": self.minecraft / total,
        }


# Pre-defined profiles
PROFILES: dict[str, ScoreWeights] = {
    "gaming": ScoreWeights(
        cpu=0.25,
        memory=0.10,
        disk=0.25,
        network=0.20,
        docker=0.05,
        minecraft=0.15,
    ),
    "minecraft": ScoreWeights(
        cpu=0.20,
        memory=0.10,
        disk=0.20,
        network=0.20,
        docker=0.05,
        minecraft=0.25,
    ),
    "general": ScoreWeights(
        cpu=0.25,
        memory=0.15,
        disk=0.30,
        network=0.20,
        docker=0.10,
        minecraft=0.00,
    ),
}

# Classification thresholds
CLASSIFICATIONS = [
    (90, "EXCELLENT"),
    (80, "VERY GOOD"),
    (70, "GOOD"),
    (60, "AVERAGE"),
    (0, "POOR"),
]


def classify_score(score: int) -> str:
    """Get classification label for a score."""
    for threshold, label in CLASSIFICATIONS:
        if score >= threshold:
            return label
    return "POOR"


def calculate_overall_score(
    category_scores: dict[str, int],
    profile: str = "gaming",
) -> tuple[int, str, dict[str, float]]:
    """Calculate overall score from category scores.

    Args:
        category_scores: Dict of category name -> score (0-100).
        profile: Scoring profile name.

    Returns:
        Tuple of (overall_score, classification, applied_weights).
    """
    weights = PROFILES.get(profile, PROFILES["gaming"])
    normalized = weights.normalized()

    overall = 0.0
    total_weight = 0.0

    for category, weight in normalized.items():
        if category in category_scores:
            overall += category_scores[category] * weight
            total_weight += weight

    # Normalize if some categories are missing
    if total_weight > 0:
        overall = overall / total_weight

    overall = int(min(100, max(0, overall)))
    classification = classify_score(overall)

    return overall, classification, normalized


def get_tested_categories(benchmark_results: dict[str, Any]) -> list[str]:
    """Get list of categories that were actually tested (not skipped/failed)."""
    tested = []
    for name in ["cpu", "memory", "disk", "network", "docker", "minecraft"]:
        if name in benchmark_results:
            result = benchmark_results[name]
            if hasattr(result, 'status') and result.status not in ("SKIPPED", "FAIL"):
                tested.append(name)
    return tested


def format_score_breakdown(
    category_scores: dict[str, int],
    profile: str = "gaming",
    total_benchmarks: int = 0,
    completed_benchmarks: int = 0,
) -> str:
    """Format a score breakdown for terminal display.

    Clearly indicates partial vs complete benchmarks.
    """
    overall, classification, weights = calculate_overall_score(category_scores, profile)

    lines = []
    lines.append(f"  {'Category':<24s} {'Score':>6s}  {'Weight':>7s}")
    lines.append("  " + "─" * 40)

    category_display = {
        "cpu": "CPU",
        "memory": "Memory",
        "disk": "Disk",
        "network": "Network",
        "docker": "Docker",
        "minecraft": "Minecraft",
    }

    for cat_key in ["cpu", "memory", "disk", "network", "docker", "minecraft"]:
        display = category_display.get(cat_key, cat_key)
        score = category_scores.get(cat_key, 0)
        weight = weights.get(cat_key, 0) * 100

        if score > 0:
            lines.append(f"  {display:<24s} {score:>4d}/100  {weight:>5.0f}%")
        else:
            lines.append(f"  {display:<24s} {'N/A':>6s}  {weight:>5.0f}%")

    lines.append("  " + "─" * 40)

    # Show partial vs complete
    is_partial = completed_benchmarks < total_benchmarks and total_benchmarks > 0
    if is_partial:
        lines.append(f"  {'Status':<24s} Partial ({completed_benchmarks}/{total_benchmarks} categories)")
    else:
        lines.append(f"  {'Status':<24s} Complete ({completed_benchmarks}/{total_benchmarks} categories)")

    lines.append(f"  {'Overall':<24s} {overall:>4d}/100  100%")
    lines.append(f"  {classification}")

    return "\n".join(lines)
