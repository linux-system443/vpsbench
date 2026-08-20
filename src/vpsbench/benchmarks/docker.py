"""Docker benchmark module for VPSBench.

Compares host vs container performance to measure Docker overhead.
"""

import json
import os
import time
from dataclasses import dataclass

from vpsbench.benchmarks.base import BaseBenchmark, BenchmarkResult
from vpsbench.utils.shell import run_command


@dataclass
class DockerConfig:
    """Docker benchmark configuration."""
    container_image: str = "python:3.12-slim"
    container_name: str = "vpsbench_test_container"
    test_duration: int = 10
    enabled: bool = True


class DockerBenchmark(BaseBenchmark):
    """Docker benchmark measuring overhead vs host."""

    name = "docker"
    category = "docker"

    def __init__(self, config: DockerConfig | None = None, verbose: bool = False) -> None:
        super().__init__(config=config, verbose=verbose)
        self.config = config or DockerConfig()

    def is_available(self, dependencies: dict | None = None) -> bool:
        """Check if Docker is available."""
        if dependencies:
            return dependencies.get("docker", False)
        return run_command("which docker", timeout=5).success

    def run(self) -> BenchmarkResult:
        """Run Docker benchmark."""
        if not self.is_available():
            return BenchmarkResult(
                name="Docker Benchmark",
                category="docker",
                status="SKIPPED",
                error="Docker not available",
            )

        self._timer_start()

        try:
            # Ensure container is cleaned up
            self._cleanup_container()

            # Pull image if needed
            self._pull_image()

            results = {
                "cpu": self._test_cpu_overhead(),
                "memory": self._test_memory_overhead(),
                "disk": self._test_disk_overhead(),
                "network": self._test_network_overhead(),
            }
        finally:
            self._cleanup_container()

        score = self._calculate_score(results)

        result = BenchmarkResult(
            name="Docker Benchmark",
            category="docker",
            metrics=results,
            score=score,
            duration=self._timer_elapsed(),
        )
        result._benchmark = self
        return result

    def _cleanup_container(self) -> None:
        """Clean up the test container."""
        run_command(
            f"docker rm -f {self.config.container_name} 2>/dev/null",
            timeout=30,
        )

    def _pull_image(self) -> None:
        """Pull the Docker image if not available."""
        self._log(f"Pulling {self.config.container_image}...")
        run_command(
            f"docker pull {self.config.container_image}",
            timeout=120,
        )

    def _test_cpu_overhead(self) -> dict:
        """Compare CPU performance in host vs container."""
        self._log("Testing CPU overhead...")

        # Host CPU test
        host_start = time.monotonic()
        run_command(
            f"timeout {self.config.test_duration} python3 -c "
            f"'import hashlib; [hashlib.sha256(str(i).encode()).hexdigest() for i in range(500000)]'",
            timeout=self.config.test_duration + 10,
        )
        host_duration = time.monotonic() - host_start

        # Container CPU test
        container_start = time.monotonic()
        run_command(
            f"docker run --rm --name {self.config.container_name} "
            f"{self.config.container_image} "
            f"python3 -c "
            f"'import hashlib; [hashlib.sha256(str(i).encode()).hexdigest() for i in range(500000)]'",
            timeout=self.config.test_duration + 30,
        )
        container_duration = time.monotonic() - container_start

        overhead_pct = ((container_duration - host_duration) / host_duration * 100) if host_duration > 0 else 0

        return {
            "host_seconds": round(host_duration, 2),
            "container_seconds": round(container_duration, 2),
            "overhead_percent": round(overhead_pct, 1),
        }

    def _test_memory_overhead(self) -> dict:
        """Compare memory usage: host vs container."""
        self._log("Testing memory overhead...")

        # Get host memory info
        host_result = run_command("free -m | grep Mem | awk '{print $3}'", timeout=5)
        host_used_mb = 0
        if host_result.success:
            try:
                host_used_mb = int(host_result.output.strip())
            except ValueError:
                pass

        # Run container and check memory
        container_result = run_command(
            f"docker run --rm --name {self.config.container_name} "
            f"--memory=512m --memory-swap=512m "
            f"{self.config.container_image} "
            f"python3 -c 'data = bytearray(100*1024*1024); print(len(data))'",
            timeout=30,
        )

        # Check container stats
        stats_result = run_command(
            f"docker stats --no-stream --format '{{{{.MemUsage}}}}' {self.config.container_name} 2>/dev/null",
            timeout=10,
        )

        return {
            "host_used_mb": host_used_mb,
            "container_stats": stats_result.output if stats_result.success else "N/A",
        }

    def _test_disk_overhead(self) -> dict:
        """Compare disk I/O in host vs container."""
        self._log("Testing disk overhead...")

        # Host disk test
        host_cmd = (
            f"dd if=/dev/zero of=/tmp/vpsbench_docker_host_test bs=1M count=128 2>&1 | "
            f"grep -oP '[\\d.]+ [MG]B/s'"
        )
        host_result = run_command(host_cmd, timeout=30)
        host_bw = host_result.output.strip() if host_result.success else "N/A"

        # Cleanup
        run_command("rm -f /tmp/vpsbench_docker_host_test", timeout=5)

        # Container disk test
        container_cmd = (
            f"docker run --rm --name {self.config.container_name} "
            f"{self.config.container_image} "
            f"sh -c 'dd if=/dev/zero of=/tmp/test bs=1M count=128 2>&1 && rm /tmp/test'"
        )
        container_result = run_command(container_cmd, timeout=60)
        container_bw = "N/A"

        if container_result.success:
            # Extract bandwidth from container output
            for line in container_result.output.split("\n"):
                if "MB/s" in line or "GB/s" in line:
                    import re
                    match = re.search(r"([\d.]+\s*[MG]B/s)", line)
                    if match:
                        container_bw = match.group(1)
                        break

        return {
            "host_bandwidth": host_bw,
            "container_bandwidth": container_bw,
        }

    def _test_network_overhead(self) -> dict:
        """Compare network performance in host vs container."""
        self._log("Testing network overhead...")

        # Simple network test using Python
        test_script = (
            "python3 -c \""
            "import socket, time; "
            "s = socket.socket(); s.settimeout(2); "
            "start = time.monotonic(); "
            "s.connect(('8.8.8.8', 53)); "
            "elapsed = time.monotonic() - start; "
            "print(f'{elapsed*1000:.2f}'); s.close()\""
        )

        # Host
        host_result = run_command(test_script, timeout=10)
        host_ms = 0.0
        if host_result.success:
            try:
                host_ms = float(host_result.output.strip())
            except ValueError:
                pass

        # Container
        container_result = run_command(
            f"docker run --rm --name {self.config.container_name} "
            f"{self.config.container_image} {test_script}",
            timeout=30,
        )
        container_ms = 0.0
        if container_result.success:
            try:
                container_ms = float(container_result.output.strip())
            except ValueError:
                pass

        overhead_pct = ((container_ms - host_ms) / host_ms * 100) if host_ms > 0 else 0

        return {
            "host_connect_ms": round(host_ms, 2),
            "container_connect_ms": round(container_ms, 2),
            "overhead_percent": round(overhead_pct, 1),
        }

    def _calculate_score(self, results: dict) -> int:
        """Calculate Docker score (0-100)."""
        cpu_overhead = results.get("cpu", {}).get("overhead_percent", 0)
        net_overhead = results.get("network", {}).get("overhead_percent", 0)

        # Low overhead = high score
        # CPU overhead: 0% = 100, 20% = 50, 50%+ = 0
        cpu_score = max(0, min(100, 100 - cpu_overhead * 2))

        # Network overhead: 0% = 100, 30% = 50, 60%+ = 0
        net_score = max(0, min(100, 100 - net_overhead * 1.67))

        return int(cpu_score * 0.6 + net_score * 0.4)

    def format_report(self, result: BenchmarkResult) -> str:
        """Format Docker results for terminal display."""
        lines = []
        metrics = result.metrics

        cpu = metrics.get("cpu", {})
        lines.append(self._format_report_line(
            "CPU Overhead",
            f"{cpu.get('overhead_percent', 0):.1f}%"
        ))

        net = metrics.get("network", {})
        lines.append(self._format_report_line(
            "Network Overhead",
            f"{net.get('overhead_percent', 0):.1f}%"
        ))

        disk = metrics.get("disk", {})
        lines.append(self._format_report_line(
            "Host Disk",
            disk.get("host_bandwidth", "N/A")
        ))
        lines.append(self._format_report_line(
            "Container Disk",
            disk.get("container_bandwidth", "N/A")
        ))

        return "\n".join(lines)
