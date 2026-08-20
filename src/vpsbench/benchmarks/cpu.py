"""CPU benchmark module for VPSBench.

Implements single-core, multi-core, and sustained CPU performance testing
using a deterministic CPU workload implemented in pure Python.
"""

import hashlib
import math
import multiprocessing
import os
import time
from dataclasses import dataclass, field

from vpsbench.benchmarks.base import BaseBenchmark, BenchmarkResult
from vpsbench.benchmarks.cpu_detect import detect_cpu_topology, format_cpu_topology


def _cpu_workload(iterations: int = 100000) -> float:
    """Run a deterministic CPU workload.

    Performs a mix of integer, floating-point, and cryptographic operations
    to stress various CPU subsystems.

    Returns:
        Operations per second achieved.
    """
    start = time.monotonic()
    result = 0.0

    for i in range(iterations):
        # Integer operations
        x = i * 7 + 13
        x = (x ^ (x >> 3)) & 0xFFFF

        # Floating-point operations
        y = math.sin(i * 0.001) * math.cos(i * 0.002) + math.sqrt(abs(i) + 1)

        # String hashing (simulates real workloads)
        if i % 1000 == 0:
            h = hashlib.sha256(str(i).encode()).hexdigest()
            result += len(h)

        result += y + x

    duration = time.monotonic() - start
    ops_per_sec = iterations / duration if duration > 0 else 0
    return ops_per_sec


def _sustained_worker(
    iterations_per_interval: int,
    stop_event: multiprocessing.Event,
    result_queue: multiprocessing.Queue,
    measurements_queue: multiprocessing.Queue,
) -> None:
    """Persistent worker for sustained CPU test.

    Runs the workload continuously until stop_event is set.
    Reports ops/sec per interval to measurements_queue.
    """
    total_ops = 0
    interval_start = time.monotonic()

    while not stop_event.is_set():
        ops = _cpu_workload(iterations_per_interval)
        total_ops += ops

        now = time.monotonic()
        elapsed = now - interval_start
        measurements_queue.put({
            "timestamp": round(elapsed, 1),
            "operations_per_second": round(ops, 0),
        })

        interval_start = now

    result_queue.put(total_ops)


# Duration profiles: (single_core, multi_core, sustained)
# Note: sustained_interval is computed dynamically from sustained_duration
DURATION_PROFILES: dict[str, tuple[int, int, int]] = {
    "quick": (5, 5, 15),
    "normal": (10, 10, 60),
    "full": (10, 10, 300),
}


# Configurable scoring reference points (ops/sec)
# These represent realistic single-core performance on common hardware:
#   - Low-end VPS / shared CPU: ~100k-300k ops/sec
#   - Mid-range VPS / dedicated core: ~300k-800k ops/sec
#   - High-end / modern desktop: ~800k-1.5M ops/sec
#   - Server / high-perf: ~1.5M+ ops/sec
@dataclass
class ScoringReferences:
    """Reference points for CPU score normalization.

    These are single-core operations per second values that map to
    specific score levels:
        poor_reference -> score 0
        good_reference -> score 50
        excellent_reference -> score 100
    """
    poor_reference: float = 80_000       # ~80k ops/sec = 0
    good_reference: float = 400_000      # ~400k ops/sec = 50
    excellent_reference: float = 1_200_000  # ~1.2M ops/sec = 100

    def normalize(self, ops_per_sec: float) -> int:
        """Normalize ops/sec to a 0-100 score using linear interpolation."""
        if ops_per_sec <= self.poor_reference:
            return 0
        if ops_per_sec >= self.excellent_reference:
            return 100
        # Linear interpolation between poor and excellent
        fraction = (ops_per_sec - self.poor_reference) / (
            self.excellent_reference - self.poor_reference
        )
        return max(0, min(100, int(fraction * 100)))


@dataclass
class MultiCoreScoringReferences:
    """Reference points for multi-core score normalization.

    Uses total throughput (all workers combined) relative to
    single-core excellent reference * number of workers.
    """
    poor_per_worker: float = 80_000      # poor single-core throughput per worker
    excellent_per_worker: float = 1_200_000  # excellent single-core throughput per worker

    def normalize(self, total_ops_per_sec: float, num_workers: int) -> int:
        """Normalize total multi-core ops/sec to 0-100."""
        poor_total = self.poor_per_worker * num_workers
        excellent_total = self.excellent_per_worker * num_workers

        if total_ops_per_sec <= poor_total:
            return 0
        if total_ops_per_sec >= excellent_total:
            return 100

        fraction = (total_ops_per_sec - poor_total) / (excellent_total - poor_total)
        return max(0, min(100, int(fraction * 100)))


@dataclass
class CPUConfig:
    """CPU benchmark configuration."""
    single_core_duration: int = 10
    multi_core_duration: int = 10
    sustained_duration: int = 300
    sustained_interval: int = 30
    operations_per_test: int = 1_000_000
    single_core_ref: ScoringReferences = field(default_factory=ScoringReferences)
    multi_core_ref: MultiCoreScoringReferences = field(
        default_factory=MultiCoreScoringReferences
    )


def _compute_sustained_interval(sustained_duration: int) -> int:
    """Compute a sensible measurement interval for sustained tests.

    We want approximately 5-10 measurements during the sustained test,
    but never less than 3 seconds per interval.
    """
    target_measurements = 6
    interval = max(3, sustained_duration // target_measurements)
    return interval


class CPUBenchmark(BaseBenchmark):
    """CPU benchmark with single-core, multi-core, and sustained tests."""

    name = "cpu"
    category = "cpu"

    def __init__(
        self,
        config: CPUConfig | None = None,
        verbose: bool = False,
        duration_profile: str | None = None,
    ) -> None:
        super().__init__(config=config, verbose=verbose)
        self.config = config or CPUConfig()
        self.topology = detect_cpu_topology()
        self.effective_cpus = int(self.topology["effective_cpus"])

        # Apply duration profile if specified
        if duration_profile and duration_profile in DURATION_PROFILES:
            sc, mc, sus = DURATION_PROFILES[duration_profile]
            self.config.single_core_duration = sc
            self.config.multi_core_duration = mc
            self.config.sustained_duration = sus

        # Compute sustained interval dynamically based on duration
        self.config.sustained_interval = _compute_sustained_interval(
            self.config.sustained_duration
        )

        # Track child processes for cleanup
        self._child_processes: list[multiprocessing.Process] = []

    def _cleanup_children(self) -> None:
        """Terminate and join all tracked child processes."""
        for proc in self._child_processes:
            if proc.is_alive():
                try:
                    proc.terminate()
                    proc.join(timeout=5)
                    if proc.is_alive():
                        proc.kill()
                        proc.join(timeout=2)
                except (OSError, ValueError):
                    pass
        self._child_processes.clear()

    def run(self) -> BenchmarkResult:
        """Run all CPU benchmarks with proper cleanup."""
        self._timer_start()

        try:
            results = {
                "topology": self.topology,
                "single_core": self._run_single_core(),
                "multi_core": self._run_multi_core(),
                "sustained": self._run_sustained(),
            }
        finally:
            self._cleanup_children()

        # Calculate normalized score (0-100)
        score = self._calculate_score(results)

        result = BenchmarkResult(
            name="CPU Benchmark",
            category="cpu",
            metrics=results,
            score=score,
            duration=self._timer_elapsed(),
        )
        result._benchmark = self
        return result

    def _run_single_core(self) -> dict:
        """Run single-core CPU benchmark."""
        self._log("Running single-core test...")
        self._timer_start()

        iterations = self.config.operations_per_test
        ops_per_sec = _cpu_workload(iterations)

        duration = self._timer_elapsed()
        normalized = self.config.single_core_ref.normalize(ops_per_sec)

        return {
            "operations_per_second": round(ops_per_sec, 0),
            "iterations": iterations,
            "duration_seconds": round(duration, 2),
            "score": normalized,
        }

    def _run_multi_core(self) -> dict:
        """Run multi-core CPU benchmark with worker count based on effective CPUs."""
        self._log("Running multi-core test...")
        self._timer_start()

        # Use effective CPUs for worker count, minimum 2
        num_workers = max(2, self.effective_cpus)
        thread_counts = sorted(set([2, num_workers]))

        results_by_threads = {}
        max_ops = 0

        for threads in thread_counts:
            self._log(f"  Testing with {threads} workers...")
            iterations = self.config.operations_per_test
            iters_per_thread = max(1, iterations // threads)

            with multiprocessing.Pool(processes=threads) as pool:
                start = time.monotonic()
                ops_results = pool.map(_cpu_workload, [iters_per_thread] * threads)
                duration = time.monotonic() - start

            total_ops = sum(ops_results)
            ops_per_sec = total_ops / duration if duration > 0 else 0
            max_ops = max(max_ops, ops_per_sec)

            results_by_threads[str(threads)] = {
                "operations_per_second": round(ops_per_sec, 0),
                "duration_seconds": round(duration, 2),
            }

        # Score based on multi-core throughput
        normalized = self.config.multi_core_ref.normalize(max_ops, num_workers)

        total_duration = self._timer_elapsed()
        return {
            "results_by_threads": results_by_threads,
            "max_operations_per_second": round(max_ops, 0),
            "num_workers": num_workers,
            "effective_cpus": self.effective_cpus,
            "duration_seconds": round(total_duration, 2),
            "score": normalized,
        }

    def _run_sustained(self) -> dict:
        """Run sustained CPU test to detect throttling.

        Uses a single persistent worker process instead of spawning
        a new process for every interval.
        """
        self._log("Running sustained CPU test...")
        self._timer_start()

        duration = self.config.sustained_duration
        interval = self.config.sustained_interval
        iterations_per_interval = self.config.operations_per_test

        self._log(f"  Duration: {duration}s, interval: {interval}s")

        queue = multiprocessing.Queue()
        measurements_queue = multiprocessing.Queue()
        stop_event = multiprocessing.Event()

        process = multiprocessing.Process(
            target=_sustained_worker,
            args=(iterations_per_interval, stop_event, queue, measurements_queue),
            daemon=True,
        )
        process.start()
        self._child_processes.append(process)

        measurements = []
        baseline_ops = None
        start_time = time.monotonic()

        try:
            while True:
                elapsed = time.monotonic() - start_time
                if elapsed >= duration:
                    break

                # Wait for next measurement or timeout
                try:
                    measurement = measurements_queue.get(
                        timeout=min(interval, duration - elapsed) + 5
                    )
                    measurements.append(measurement)
                    if baseline_ops is None:
                        baseline_ops = measurement["operations_per_second"]
                    self._log(
                        f"  Interval {len(measurements)}: "
                        f"{measurement['operations_per_second']:.0f} ops/sec"
                    )
                except Exception:
                    # Queue timeout or empty - check if process died
                    if not process.is_alive():
                        self._log("  Sustained worker terminated unexpectedly")
                        break
        finally:
            # Always clean up the worker
            stop_event.set()
            process.join(timeout=10)
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
                if process.is_alive():
                    process.kill()
                    process.join(timeout=2)
            if process in self._child_processes:
                self._child_processes.remove(process)

        # Calculate throttling statistics
        stats = self._calculate_sustained_stats(measurements, baseline_ops)

        total_duration = self._timer_elapsed()
        return {
            **stats,
            "total_duration_seconds": round(total_duration, 2),
            "config_duration_seconds": duration,
        }

    def _calculate_sustained_stats(
        self,
        measurements: list[dict],
        baseline_ops: float | None,
    ) -> dict:
        """Calculate sustained test statistics."""
        if not measurements:
            return {
                "baseline_operations_per_second": 0,
                "average_operations_per_second": 0,
                "minimum_operations_per_second": 0,
                "maximum_operations_per_second": 0,
                "final_operations_per_second": 0,
                "degradation_percent": 0,
                "score": 100,
                "measurements": [],
            }

        ops_values = [m["operations_per_second"] for m in measurements]
        baseline = baseline_ops or ops_values[0]
        average = sum(ops_values) / len(ops_values)
        minimum = min(ops_values)
        maximum = max(ops_values)
        final = ops_values[-1]

        # Degradation = how much worse the final reading is compared to baseline
        if baseline > 0:
            degradation_pct = max(0, ((baseline - final) / baseline) * 100)
        else:
            degradation_pct = 0

        # Score: 0% degradation = 100, 50%+ degradation = 0
        score = max(0, min(100, int(100 - degradation_pct * 2)))

        return {
            "baseline_operations_per_second": round(baseline, 0),
            "average_operations_per_second": round(average, 0),
            "minimum_operations_per_second": round(minimum, 0),
            "maximum_operations_per_second": round(maximum, 0),
            "final_operations_per_second": round(final, 0),
            "degradation_percent": round(degradation_pct, 1),
            "score": score,
            "measurements": measurements,
        }

    def _calculate_score(self, results: dict) -> int:
        """Calculate overall CPU score from sub-results.

        Weighting for gaming/Minecraft:
        - Single-core: 50% (most important for Minecraft)
        - Multi-core: 25% (important for many servers)
        - Sustained: 25% (detects throttling)
        """
        single = results.get("single_core", {}).get("score", 0)
        multi = results.get("multi_core", {}).get("score", 0)
        sustained = results.get("sustained", {}).get("score", 0)

        return int(single * 0.50 + multi * 0.25 + sustained * 0.25)

    def format_report(self, result: BenchmarkResult) -> str:
        """Format CPU benchmark results for terminal display."""
        lines = []
        metrics = result.metrics
        topology = metrics.get("topology", {})

        # Topology
        lines.append(format_cpu_topology(topology))
        lines.append("")

        # Single core
        sc = metrics.get("single_core", {})
        lines.append(self._format_report_line("Single Core", ""))
        lines.append(self._format_report_line(
            "  Ops/sec",
            f"{sc.get('operations_per_second', 0):,.0f}",
            indent=4,
        ))
        lines.append(self._format_report_line(
            "  Score",
            f"{sc.get('score', 0)}/100 (Synthetic CPU Score)",
            indent=4,
        ))
        lines.append("")

        # Multi core
        mc = metrics.get("multi_core", {})
        lines.append(self._format_report_line("Multi Core", ""))
        lines.append(self._format_report_line(
            "  Workers",
            f"{mc.get('num_workers', 0)} "
            f"(effective CPUs: {mc.get('effective_cpus', 0)})",
            indent=4,
        ))
        lines.append(self._format_report_line(
            "  Ops/sec",
            f"{mc.get('max_operations_per_second', 0):,.0f}",
            indent=4,
        ))
        lines.append(self._format_report_line(
            "  Score",
            f"{mc.get('score', 0)}/100 (Synthetic CPU Score)",
            indent=4,
        ))
        lines.append("")

        # Sustained
        sus = metrics.get("sustained", {})
        degradation = sus.get("degradation_percent", 0)
        config_dur = sus.get("config_duration_seconds", 0)
        lines.append(self._format_report_line("Sustained", ""))
        lines.append(self._format_report_line(
            "  Duration",
            f"{config_dur}s",
            indent=4,
        ))
        lines.append(self._format_report_line(
            "  Degradation",
            f"{degradation:.1f}%",
            indent=4,
        ))
        # Clear interpretation of what sustained degradation means
        if degradation <= 5:
            sus_note = "No degradation detected during this sustained test."
        elif degradation <= 20:
            sus_note = "Minor degradation detected."
        else:
            sus_note = "Significant degradation detected."
        lines.append(self._format_report_line(
            "  Interpretation",
            sus_note,
            indent=4,
        ))
        lines.append(self._format_report_line(
            "  Note",
            "This measures degradation within this single run only.",
            indent=4,
        ))
        lines.append(self._format_report_line(
            "",
            "Cross-run consistency is not measured.",
            indent=4,
        ))
        lines.append(self._format_report_line(
            "  Score",
            f"{sus.get('score', 0)}/100 (Synthetic CPU Score)",
            indent=4,
        ))

        return "\n".join(lines)
