"""Memory benchmark module for VPSBench.

Uses sysbench for reliable memory bandwidth testing.

Reference Ranges (MiB/sec from sysbench):
    0   = <500 MiB/s     (very slow, likely throttled)
    25  = ~2000 MiB/s     (low-end VPS)
    50  = ~6000 MiB/s     (mid-range VPS)
    75  = ~10000 MiB/s    (good VPS)
    100 = >15000 MiB/s    (high-performance)
"""

import re

from vpsbench.benchmarks.base import BaseBenchmark, BenchmarkResult
from vpsbench.utils.shell import run_command


class MemoryBenchmark(BaseBenchmark):
    """Memory benchmark using sysbench."""

    name = "memory"
    category = "memory"

    def is_available(self, dependencies: dict | None = None) -> bool:
        """Check if sysbench is available."""
        if dependencies:
            return dependencies.get("sysbench", False)
        return run_command("which sysbench", timeout=5).success

    def run(self) -> BenchmarkResult:
        """Run memory benchmarks using sysbench."""
        if not self.is_available():
            return BenchmarkResult(
                name="Memory Benchmark",
                category="memory",
                status="SKIPPED",
                error="sysbench not available",
            )

        self._timer_start()
        results = {
            "read": self._run_test("read"),
            "write": self._run_test("write"),
            "copy": self._run_copy_test(),
            "latency": self._run_latency_test(),
        }

        score = self._calculate_score(results)

        result = BenchmarkResult(
            name="Memory Benchmark",
            category="memory",
            metrics=results,
            score=score,
            duration=self._timer_elapsed(),
        )
        result._benchmark = self
        return result

    def _run_test(self, mode: str) -> dict:
        """Run a sysbench memory test."""
        self._log(f"Running memory {mode} test...")

        # Run sysbench memory test
        cmd = (
            f"sysbench memory "
            f"--memory-block-size=1M "
            f"--memory-total-size=10G "
            f"--memory-oper={mode} "
            f"--threads=1 "
            f"run 2>&1"
        )

        result = run_command(cmd, timeout=120)

        if not result.success:
            self._log(f"  sysbench failed: {result.error}")
            return {"bandwidth_mb_per_sec": 0, "error": result.error}

        output = result.output
        bandwidth = self._parse_sysbench_throughput(output)

        return {
            "bandwidth_mb_per_sec": bandwidth,
            "mode": mode,
        }

    def _run_copy_test(self) -> dict:
        """Run a memory copy test using Python.

        sysbench does not support memory-oper=copy, so we use Python's
        built-in memory copy via the `bytes` type and time it.
        """
        self._log("Running memory copy test...")
        import time
        import mmap

        # Allocate two 64MB buffers and copy
        size = 64 * 1024 * 1024  # 64 MB
        iterations = 20  # Total: 1.28 GB transferred

        try:
            src = bytearray(size)
            dst = bytearray(size)
            # Initialize source data
            for i in range(0, min(1024, size)):
                src[i] = i & 0xFF

            start = time.monotonic()
            for _ in range(iterations):
                dst[:] = src
            elapsed = time.monotonic() - start

            if elapsed <= 0:
                return {"bandwidth_mb_per_sec": 0, "error": "copy too fast to measure"}

            total_mib = (size * iterations) / (1024 * 1024)
            bw_mib = total_mib / elapsed

            return {
                "bandwidth_mb_per_sec": round(bw_mib, 2),
                "mode": "copy",
                "method": "python_bytearray",
                "total_mib": round(total_mib, 1),
                "elapsed_sec": round(elapsed, 2),
            }
        except Exception as e:
            return {"bandwidth_mb_per_sec": 0, "error": str(e), "mode": "copy"}

    def _run_latency_test(self) -> dict:
        """Run sysbench memory latency test."""
        self._log("Running memory latency test...")

        cmd = (
            f"sysbench memory "
            f"--memory-block-size=4K "
            f"--memory-total-size=1G "
            f"--memory-oper=read "
            f"--threads=1 "
            f"run 2>&1"
        )

        result = run_command(cmd, timeout=60)

        if not result.success:
            return {"latency_us": 0, "error": result.error}

        output = result.output
        latency = self._parse_sysbench_latency(output)

        return {
            "latency_us": latency,
        }

    def _parse_sysbench_throughput(self, output: str) -> float:
        """Parse sysbench output for throughput in MiB/sec."""
        # Look for "transferred" line: "10240.00 MiB transferred (35769.37 MiB/sec)"
        match = re.search(r"([\d.]+)\s*MiB/sec\)", output)
        if match:
            return float(match.group(1))

        # Fallback: look for MB/sec
        match = re.search(r"([\d.]+)\s*MB/sec\)", output)
        if match:
            return float(match.group(1))

        # Alternative: look for "total" throughput
        match = re.search(r"total:\s*([\d.]+)", output)
        if match:
            return float(match.group(1))

        return 0.0

    def _parse_sysbench_latency(self, output: str) -> float:
        """Parse sysbench output for latency in microseconds."""
        # Look for "avg:" in latency section
        match = re.search(r"min:\s*([\d.]+).*avg:\s*([\d.]+).*max:\s*([\d.]+)", output, re.DOTALL)
        if match:
            return float(match.group(2))

        # Fallback: look for any latency pattern
        match = re.search(r"latency.*?([\d.]+)\s*ms", output)
        if match:
            return float(match.group(1)) * 1000  # Convert ms to us

        return 0.0

    def _calculate_score(self, results: dict) -> int:
        """Calculate memory score (0-100).

        Reference ranges (MiB/sec from sysbench):
            0   = <500 MiB/s     (very slow)
            25  = ~2000 MiB/s    (low-end VPS)
            50  = ~6000 MiB/s    (mid-range)
            75  = ~10000 MiB/s   (good)
            100 = >15000 MiB/s   (excellent)
        """
        read_bw = results.get("read", {}).get("bandwidth_mb_per_sec", 0)
        write_bw = results.get("write", {}).get("bandwidth_mb_per_sec", 0)

        # Score read: 500=0, 15000=100
        if read_bw <= 500:
            read_score = 0
        elif read_bw >= 15000:
            read_score = 100
        else:
            read_score = int((read_bw - 500) / 14500 * 100)

        # Score write: 500=0, 12000=100
        if write_bw <= 500:
            write_score = 0
        elif write_bw >= 12000:
            write_score = 100
        else:
            write_score = int((write_bw - 500) / 11500 * 100)

        # Weighted: 60% read, 40% write
        return int(read_score * 0.6 + write_score * 0.4)

    def format_report(self, result: BenchmarkResult) -> str:
        """Format memory results for terminal display."""
        lines = []
        metrics = result.metrics

        read_bw = metrics.get("read", {}).get("bandwidth_mb_per_sec", 0)
        write_bw = metrics.get("write", {}).get("bandwidth_mb_per_sec", 0)
        copy_data = metrics.get("copy", {})
        copy_bw = copy_data.get("bandwidth_mb_per_sec", 0)
        copy_method = copy_data.get("method", "")
        copy_error = copy_data.get("error", "")
        latency = metrics.get("latency", {}).get("latency_us", 0)

        # Format bandwidth nicely (values are in MiB/s from sysbench)
        if read_bw >= 1024:
            read_str = f"{read_bw/1024:.1f} GB/s"
        else:
            read_str = f"{read_bw:.0f} MB/s"

        if write_bw >= 1024:
            write_str = f"{write_bw/1024:.1f} GB/s"
        else:
            write_str = f"{write_bw:.0f} MB/s"

        # Memory copy: show N/A if not measured, show value if measured
        if copy_bw > 0:
            if copy_bw >= 1024:
                copy_str = f"{copy_bw/1024:.1f} GB/s"
            else:
                copy_str = f"{copy_bw:.0f} MB/s"
            if copy_method:
                copy_str += f" ({copy_method})"
        elif copy_error:
            copy_str = f"N/A ({copy_error})"
        else:
            copy_str = "N/A"

        lines.append(self._format_report_line("RAM Read", read_str))
        lines.append(self._format_report_line("RAM Write", write_str))
        lines.append(self._format_report_line("RAM Copy", copy_str))

        if latency > 0:
            lines.append(self._format_report_line("Latency", f"{latency:.1f} µs"))

        return "\n".join(lines)
