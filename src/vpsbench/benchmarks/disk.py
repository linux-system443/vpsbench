"""Disk benchmark module for VPSBench.

Uses fio for comprehensive disk I/O testing including sequential read/write,
random IOPS, mixed workload, and fsync latency.

Reference Ranges:
    Sequential Read (MB/s):
        0   = <50 MB/s    (very slow)
        50  = ~500 MB/s    (HDD-class)
        100 = >2000 MB/s   (NVMe-class)

    Random 4K Read IOPS:
        0   = <1000 IOPS  (HDD)
        50  = ~20000 IOPS  (SATA SSD)
        100 = >100000 IOPS (NVMe SSD)

    Latency (ms):
        100 = <0.1ms
        50  = ~1ms
        0   = >10ms
"""

import json
import os
import shutil
from dataclasses import dataclass

from vpsbench.benchmarks.base import BaseBenchmark, BenchmarkResult
from vpsbench.utils.shell import run_command


@dataclass
class DiskConfig:
    """Disk benchmark configuration."""
    test_dir: str = "/tmp/vpsbench_disk_test"
    test_size: str = "256M"
    sequential_block_size: str = "1M"
    random_block_size: str = "4K"
    random_iodepth: int = 32
    random_numjobs: int = 4
    mixed_read_pct: int = 70
    fsync_count: int = 1000
    fsync_block_size: str = "4K"
    ioengine: str = "libaio"
    direct_io: bool = True
    skip_mixed: bool = False


class DiskBenchmark(BaseBenchmark):
    """Disk benchmark using fio."""

    name = "disk"
    category = "disk"

    def __init__(self, config: DiskConfig | None = None, verbose: bool = False) -> None:
        super().__init__(config=config, verbose=verbose)
        self.config = config or DiskConfig()

    def is_available(self, dependencies: dict | None = None) -> bool:
        """Check if fio is available."""
        if dependencies:
            return dependencies.get("fio", False)
        return run_command("which fio", timeout=5).success

    def run(self) -> BenchmarkResult:
        """Run all disk benchmarks."""
        if not self.is_available():
            return BenchmarkResult(
                name="Disk Benchmark",
                category="disk",
                status="SKIPPED",
                error="fio not available",
            )

        self._timer_start()

        # Ensure test directory exists
        os.makedirs(self.config.test_dir, exist_ok=True)

        try:
            results = {
                "sequential_read": self._run_sequential_read(),
                "sequential_write": self._run_sequential_write(),
                "random_read": self._run_random_read(),
                "random_write": self._run_random_write(),
                "fsync": self._run_fsync(),
            }
            if not self.config.skip_mixed:
                results["mixed"] = self._run_mixed()
        finally:
            # Always clean up
            self._cleanup()

        score = self._calculate_score(results)

        result = BenchmarkResult(
            name="Disk Benchmark",
            category="disk",
            metrics=results,
            score=score,
            duration=self._timer_elapsed(),
        )
        result._benchmark = self
        return result

    def _cleanup(self) -> None:
        """Clean up test files."""
        self._log("Cleaning up disk test files...")
        try:
            if os.path.exists(self.config.test_dir):
                shutil.rmtree(self.config.test_dir, ignore_errors=True)
        except Exception as e:
            self._log(f"Warning: cleanup failed: {e}")

    def _run_fio_test(self, name: str, fio_args: str) -> dict:
        """Run a fio test and parse results."""
        test_file = os.path.join(self.config.test_dir, f"vpsbench_{name}")

        cmd = (
            f"fio --name={name} "
            f"--filename={test_file} "
            f"--size={self.config.test_size} "
            f"--output-format=json "
            f"{fio_args}"
        )

        self._log(f"Running fio {name} test...")
        result = run_command(cmd, timeout=300)

        if not result.success:
            self._log(f"  fio failed: {result.error}")
            return {"error": result.error}

        try:
            data = json.loads(result.output)
            return self._parse_fio_result(data)
        except (json.JSONDecodeError, KeyError) as e:
            self._log(f"  Failed to parse fio output: {e}")
            return {"error": str(e)}

    def _parse_fio_result(self, data: dict) -> dict:
        """Parse fio JSON output into standardized metrics."""
        jobs = data.get("jobs", [])
        if not jobs:
            return {"error": "No job results"}

        job = jobs[0]
        read_io = job.get("read", {})
        write_io = job.get("write", {})

        return {
            "bandwidth_kbps": read_io.get("bw", 0) + write_io.get("bw", 0),
            "iops": read_io.get("iops", 0) + write_io.get("iops", 0),
            "latency_avg_us": (
                read_io.get("lat_ns", {}).get("mean", 0)
                + write_io.get("lat_ns", {}).get("mean", 0)
            ) / 1000,  # Convert ns to us
            "latency_p99_us": (
                read_io.get("clat_ns", {}).get("percentile", {}).get("99.000000", 0)
                + write_io.get("clat_ns", {}).get("percentile", {}).get("99.000000", 0)
            ) / 2000,  # Average and convert ns to us
        }

    def _run_sequential_read(self) -> dict:
        """Run sequential read test."""
        direct = "--direct=1" if self.config.direct_io else "--direct=0"
        fio_args = (
            f"--rw=read "
            f"--bs={self.config.sequential_block_size} "
            f"--iodepth=1 "
            f"--numjobs=1 "
            f"--ioengine={self.config.ioengine} "
            f"{direct}"
        )
        result = self._run_fio_test("seqread", fio_args)
        return {
            "bandwidth_mbps": result.get("bandwidth_kbps", 0) / 1024,
            **result,
        }

    def _run_sequential_write(self) -> dict:
        """Run sequential write test."""
        direct = "--direct=1" if self.config.direct_io else "--direct=0"
        fio_args = (
            f"--rw=write "
            f"--bs={self.config.sequential_block_size} "
            f"--iodepth=1 "
            f"--numjobs=1 "
            f"--ioengine={self.config.ioengine} "
            f"{direct}"
        )
        result = self._run_fio_test("seqwrite", fio_args)
        return {
            "bandwidth_mbps": result.get("bandwidth_kbps", 0) / 1024,
            **result,
        }

    def _run_random_read(self) -> dict:
        """Run random 4K read test."""
        direct = "--direct=1" if self.config.direct_io else "--direct=0"
        fio_args = (
            f"--rw=randread "
            f"--bs={self.config.random_block_size} "
            f"--iodepth={self.config.random_iodepth} "
            f"--numjobs={self.config.random_numjobs} "
            f"--ioengine={self.config.ioengine} "
            f"--group_reporting "
            f"{direct}"
        )
        result = self._run_fio_test("randread", fio_args)
        return {
            "iops": result.get("iops", 0),
            "bandwidth_mbps": result.get("bandwidth_kbps", 0) / 1024,
            **result,
        }

    def _run_random_write(self) -> dict:
        """Run random 4K write test."""
        direct = "--direct=1" if self.config.direct_io else "--direct=0"
        fio_args = (
            f"--rw=randwrite "
            f"--bs={self.config.random_block_size} "
            f"--iodepth={self.config.random_iodepth} "
            f"--numjobs={self.config.random_numjobs} "
            f"--ioengine={self.config.ioengine} "
            f"--group_reporting "
            f"{direct}"
        )
        result = self._run_fio_test("randwrite", fio_args)
        return {
            "iops": result.get("iops", 0),
            "bandwidth_mbps": result.get("bandwidth_kbps", 0) / 1024,
            **result,
        }

    def _run_mixed(self) -> dict:
        """Run mixed random read/write test."""
        direct = "--direct=1" if self.config.direct_io else "--direct=0"
        rw_ratio = f"rwmixread={self.config.mixed_read_pct}"
        fio_args = (
            f"--rw=randrw "
            f"--bs={self.config.random_block_size} "
            f"--iodepth={self.config.random_iodepth} "
            f"--numjobs={self.config.random_numjobs} "
            f"--ioengine={self.config.ioengine} "
            f"--group_reporting "
            f"--{rw_ratio} "
            f"{direct}"
        )
        result = self._run_fio_test("mixed", fio_args)
        return {
            "read_iops": result.get("iops", 0) * self.config.mixed_read_pct / 100,
            "write_iops": result.get("iops", 0) * (100 - self.config.mixed_read_pct) / 100,
            **result,
        }

    def _run_fsync(self) -> dict:
        """Run fsync latency test."""
        test_file = os.path.join(self.config.test_dir, "fsync_test")

        cmd = (
            f"fio --name=fsync "
            f"--filename={test_file} "
            f"--size=128k "
            f"--rw=write "
            f"--fsync=1 "
            f"--bs={self.config.fsync_block_size} "
            f"--output-format=json"
        )

        self._log("Running fsync latency test...")
        result = run_command(cmd, timeout=60)

        if not result.success:
            return {"fsync_latency_us": 0, "error": result.error}

        try:
            data = json.loads(result.output)
            jobs = data.get("jobs", [])
            if jobs:
                write_io = jobs[0].get("write", {})
                # fsync latency from completion latency
                latency_ns = write_io.get("clat_ns", {}).get("mean", 0)
                fsync_us = latency_ns / 1000 if latency_ns else 0
                return {"fsync_latency_us": round(fsync_us, 2)}
        except (json.JSONDecodeError, KeyError):
            pass

        return {"fsync_latency_us": 0}

    def _calculate_score(self, results: dict) -> int:
        """Calculate disk score (0-100).

        Reference ranges:
            Sequential Read: 50=0, 500=50, 2000=100 (MB/s)
            Random Read IOPS: 1000=0, 20000=50, 100000=100
            Latency: <0.1ms=100, 1ms=50, >10ms=0
        """
        # Sequential read score
        seq_read = results.get("sequential_read", {}).get("bandwidth_mbps", 0)
        if seq_read <= 50:
            seq_read_score = 0
        elif seq_read >= 2000:
            seq_read_score = 100
        else:
            seq_read_score = int((seq_read - 50) / 1950 * 100)

        # Random read IOPS score
        rand_read_iops = results.get("random_read", {}).get("iops", 0)
        if rand_read_iops <= 1000:
            rand_score = 0
        elif rand_read_iops >= 100000:
            rand_score = 100
        else:
            rand_score = int((rand_read_iops - 1000) / 99000 * 100)

        # Latency score (lower is better)
        latency = results.get("random_read", {}).get("latency_avg_us", 0)
        latency_ms = latency / 1000
        if latency_ms <= 0:
            latency_score = 50  # Can't measure, assume average
        elif latency_ms <= 0.1:
            latency_score = 100
        elif latency_ms >= 10:
            latency_score = 0
        else:
            latency_score = int(100 - (latency_ms - 0.1) / 9.9 * 100)

        # Weighted: 35% sequential, 40% random IOPS, 25% latency
        # For gaming/Minecraft: random IOPS and latency matter most
        return int(seq_read_score * 0.35 + rand_score * 0.40 + latency_score * 0.25)

    def format_report(self, result: BenchmarkResult) -> str:
        """Format disk results for terminal display."""
        lines = []
        metrics = result.metrics

        seq_read = metrics.get("sequential_read", {}).get("bandwidth_mbps", 0)
        seq_write = metrics.get("sequential_write", {}).get("bandwidth_mbps", 0)
        rand_read = metrics.get("random_read", {}).get("iops", 0)
        rand_write = metrics.get("random_write", {}).get("iops", 0)
        latency = metrics.get("random_read", {}).get("latency_avg_us", 0) / 1000

        lines.append(self._format_report_line("Sequential Read", f"{seq_read:.0f} MB/s"))
        lines.append(self._format_report_line("Sequential Write", f"{seq_write:.0f} MB/s"))
        lines.append(self._format_report_line("Random Read", f"{rand_read/1000:.0f}k IOPS"))
        lines.append(self._format_report_line("Random Write", f"{rand_write/1000:.0f}k IOPS"))
        lines.append(self._format_report_line("Read Latency", f"{latency:.2f} ms"))

        fsync = metrics.get("fsync", {}).get("fsync_latency_us", 0)
        if fsync > 0:
            lines.append(self._format_report_line("fsync Latency", f"{fsync:.0f} µs"))

        return "\n".join(lines)
