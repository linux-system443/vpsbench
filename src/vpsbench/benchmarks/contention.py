"""Contention benchmark module for VPSBench.

Measures performance degradation under CPU and disk contention
to help identify potential noisy-neighbor issues.
"""

import os
import re
import time
from dataclasses import dataclass

from vpsbench.benchmarks.base import BaseBenchmark, BenchmarkResult
from vpsbench.utils.shell import run_command, run_background


@dataclass
class ContentionConfig:
    """Contention test configuration."""
    cpu_stress_workers: int = 0  # 0 = auto-detect
    disk_stress_workers: int = 2
    disk_stress_size: str = "128M"
    pre_test_duration: int = 30
    stress_duration: int = 60


class ContentionBenchmark(BaseBenchmark):
    """Contention benchmark comparing normal vs stressed performance."""

    name = "contention"
    category = "contention"

    def __init__(self, config: ContentionConfig | None = None, verbose: bool = False) -> None:
        super().__init__(config=config, verbose=verbose)
        self.config = config or ContentionConfig()

    def is_available(self, dependencies: dict | None = None) -> bool:
        """Check if stress-ng is available."""
        if dependencies:
            return dependencies.get("stress_ng", False)
        return run_command("which stress-ng", timeout=5).success

    def run(self) -> BenchmarkResult:
        """Run contention benchmark."""
        if not self.is_available():
            return BenchmarkResult(
                name="Contention Benchmark",
                category="contention",
                status="SKIPPED",
                error="stress-ng not available",
            )

        self._timer_start()

        try:
            # Phase 1: Baseline (no stress)
            self._log("Phase 1: Baseline measurement...")
            baseline = self._measure_performance("baseline")

            # Phase 2: Under stress
            self._log("Phase 2: Under CPU/disk stress...")
            stress_processes = self._start_stress()
            time.sleep(5)  # Let stress settle
            stressed = self._measure_performance("stressed")
            self._stop_stress(stress_processes)

            results = {
                "baseline": baseline,
                "stressed": stressed,
                "degradation": self._calculate_degradation(baseline, stressed),
            }
        except Exception as e:
            return BenchmarkResult(
                name="Contention Benchmark",
                category="contention",
                status="FAIL",
                error=str(e),
                duration=self._timer_elapsed(),
            )

        score = self._calculate_score(results)

        result = BenchmarkResult(
            name="Contention Benchmark",
            category="contention",
            metrics=results,
            score=score,
            duration=self._timer_elapsed(),
        )
        result._benchmark = self
        return result

    def _start_stress(self) -> tuple:
        """Start stress-ng in the background."""
        num_workers = self.config.cpu_stress_workers
        if num_workers <= 0:
            num_workers = os.cpu_count() or 1

        # CPU stress
        self._log(f"Starting CPU stress with {num_workers} workers...")
        cpu_stress_cmd = (
            f"stress-ng --cpu {num_workers} "
            f"--cpu-load 90 "
            f"--timeout {self.config.stress_duration}s "
            f"--quiet"
        )
        cpu_process = run_background(cpu_stress_cmd)

        # Disk stress
        self._log("Starting disk stress...")
        disk_stress_cmd = (
            f"stress-ng --iomix 2 "
            f"--iomix-bytes {self.config.disk_stress_size} "
            f"--timeout {self.config.stress_duration}s "
            f"--quiet"
        )
        disk_process = run_background(disk_stress_cmd)

        return cpu_process, disk_process

    def _stop_stress(self, processes: tuple) -> None:
        """Stop stress processes."""
        for proc in processes:
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except Exception:
                    proc.kill()

    def _measure_performance(self, phase: str) -> dict:
        """Measure CPU and disk performance."""
        # CPU measurement
        cpu_result = run_command(
            "python3 -c '"
            "import hashlib, time; "
            "start = time.monotonic(); "
            "[hashlib.sha256(str(i).encode()).hexdigest() for i in range(500000)]; "
            "print(time.monotonic() - start)'",
            timeout=60,
        )
        cpu_duration = 0.0
        if cpu_result.success:
            try:
                cpu_duration = float(cpu_result.output.strip())
            except ValueError:
                pass

        # Disk measurement
        disk_test_file = f"/tmp/vpsbench_contention_{phase}"
        disk_result = run_command(
            f"dd if=/dev/zero of={disk_test_file} bs=1M count=64 2>&1",
            timeout=60,
        )

        disk_bw_mbps = 0.0
        if disk_result.success:
            match = re.search(r"([\d.]+)\s*[MG]B/s", disk_result.output)
            if match:
                bw_str = match.group(1)
                if "GB/s" in disk_result.output:
                    disk_bw_mbps = float(bw_str) * 1024
                else:
                    disk_bw_mbps = float(bw_str)

        # Cleanup
        run_command(f"rm -f {disk_test_file}", timeout=5)

        return {
            "cpu_seconds": round(cpu_duration, 2),
            "disk_mbps": round(disk_bw_mbps, 1),
        }

    def _calculate_degradation(self, baseline: dict, stressed: dict) -> dict:
        """Calculate performance degradation percentages."""
        # CPU: higher time = worse performance
        base_cpu = baseline.get("cpu_seconds", 1)
        stress_cpu = stressed.get("cpu_seconds", 1)
        cpu_degradation = ((stress_cpu - base_cpu) / base_cpu * 100) if base_cpu > 0 else 0

        # Disk: lower bandwidth = worse performance
        base_disk = baseline.get("disk_mbps", 1)
        stress_disk = stressed.get("disk_mbps", 1)
        disk_degradation = ((base_disk - stress_disk) / base_disk * 100) if base_disk > 0 else 0

        return {
            "cpu_degradation_percent": round(cpu_degradation, 1),
            "disk_degradation_percent": round(disk_degradation, 1),
        }

    def _calculate_score(self, results: dict) -> int:
        """Calculate contention score (0-100).

        Lower degradation = higher score.
        """
        degradation = results.get("degradation", {})
        cpu_deg = degradation.get("cpu_degradation_percent", 0)
        disk_deg = degradation.get("disk_degradation_percent", 0)

        # CPU degradation: 0% = 100, 20% = 50, 50%+ = 0
        cpu_score = max(0, min(100, 100 - cpu_deg * 2))

        # Disk degradation: 0% = 100, 30% = 50, 60%+ = 0
        disk_score = max(0, min(100, 100 - disk_deg * 1.67))

        return int(cpu_score * 0.5 + disk_score * 0.5)

    def format_report(self, result: BenchmarkResult) -> str:
        """Format contention results for terminal display."""
        lines = []
        metrics = result.metrics

        baseline = metrics.get("baseline", {})
        stressed = metrics.get("stressed", {})
        degradation = metrics.get("degradation", {})

        lines.append(self._format_report_line(
            "CPU (baseline)",
            f"{baseline.get('cpu_seconds', 0):.2f}s"
        ))
        lines.append(self._format_report_line(
            "CPU (stressed)",
            f"{stressed.get('cpu_seconds', 0):.2f}s"
        ))
        lines.append(self._format_report_line(
            "CPU Degradation",
            f"{degradation.get('cpu_degradation_percent', 0):.1f}%"
        ))

        lines.append("")

        lines.append(self._format_report_line(
            "Disk (baseline)",
            f"{baseline.get('disk_mbps', 0):.0f} MB/s"
        ))
        lines.append(self._format_report_line(
            "Disk (stressed)",
            f"{stressed.get('disk_mbps', 0):.0f} MB/s"
        ))
        lines.append(self._format_report_line(
            "Disk Degradation",
            f"{degradation.get('disk_degradation_percent', 0):.1f}%"
        ))

        return "\n".join(lines)
