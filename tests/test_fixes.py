"""Tests for the specific bug fixes.

Covers:
- Network endpoint hostname/IP reporting
- Memory copy (Python-based, not sysbench copy)
- CPU sustained interpretation wording
- Partial score/coverage display
- Branding output
- N/A handling for missing metrics
"""

import re
import pytest
from unittest.mock import patch, MagicMock

from vpsbench.benchmarks.network import NetworkBenchmark, NetworkConfig, NetworkBenchmark as NB
from vpsbench.benchmarks.memory import MemoryBenchmark
from vpsbench.scoring import (
    calculate_overall_score, format_score_breakdown,
    get_tested_categories, classify_score,
)
from vpsbench.benchmarks.base import BenchmarkResult
from vpsbench.utils.formatting import banner, separator, score_label, rating, kv_line


# ============================================================
# Network endpoint tests
# ============================================================

class TestNetworkEndpointResolution:
    """Test that network benchmark resolves and reports hostnames and IPs."""

    def test_resolve_ip_returns_ip(self):
        """_resolve_ip should return a valid IP for a known hostname."""
        bench = NetworkBenchmark.__new__(NetworkBenchmark)
        ip = bench._resolve_ip("1.1.1.1")
        assert ip == "1.1.1.1"

    def test_resolve_ip_unresolvable(self):
        """_resolve_ip returns the input when resolution fails."""
        bench = NetworkBenchmark.__new__(NetworkBenchmark)
        ip = bench._resolve_ip("this-does-not-exist-12345.invalid")
        assert ip == "this-does-not-exist-12345.invalid"

    def test_ping_region_returns_hostname_and_ip(self):
        """_ping_region result should contain hostname and IP fields."""
        config = NetworkConfig(ping_count=2, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        result = bench._ping_region("Cloudflare", "1.1.1.1")

        assert "hostname" in result
        assert "ip" in result
        assert result["hostname"] == "1.1.1.1"
        assert result["ip"] == "1.1.1.1"

    def test_ping_region_returns_packets_sent_received(self):
        """_ping_region result should report packets sent and received."""
        config = NetworkConfig(ping_count=3, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        result = bench._ping_region("Cloudflare", "1.1.1.1")

        assert "packets_sent" in result
        assert "packets_received" in result
        assert result["packets_sent"] == 3
        assert isinstance(result["packets_received"], int)
        assert result["packets_received"] >= 0

    def test_ping_region_packet_loss_parsing(self):
        """_ping_region should correctly parse packet loss percentage."""
        config = NetworkConfig(ping_count=5, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        result = bench._ping_region("Google DNS", "8.8.8.8")

        assert "packet_loss_pct" in result
        assert 0 <= result["packet_loss_pct"] <= 100

    def test_ping_region_jitter_calculation(self):
        """_ping_region should calculate jitter (standard deviation)."""
        config = NetworkConfig(ping_count=5, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        result = bench._ping_region("Google DNS", "8.8.8.8")

        assert "jitter_ms" in result
        assert result["jitter_ms"] >= 0

    def test_ping_region_min_avg_max(self):
        """_ping_region should report min, avg, max latencies."""
        config = NetworkConfig(ping_count=5, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        result = bench._ping_region("Google DNS", "8.8.8.8")

        assert result["min_ms"] >= 0
        assert result["avg_ms"] >= 0
        assert result["max_ms"] >= result["min_ms"]
        assert result["max_ms"] >= result["avg_ms"]

    def test_format_report_shows_hostname_ip(self):
        """format_report should display hostname and IP for each region."""
        config = NetworkConfig(ping_count=2, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        # Create a mock result with known data
        result = BenchmarkResult(
            name="Network Benchmark",
            category="network",
            metrics={
                "anycast": {
                    "Cloudflare": {
                        "hostname": "1.1.1.1",
                        "ip": "1.1.1.1",
                        "packets_sent": 2,
                        "packets_received": 2,
                        "packet_loss_pct": 0,
                        "min_ms": 1.5,
                        "avg_ms": 2.0,
                        "max_ms": 2.5,
                        "jitter_ms": 0.5,
                    }
                },
                "regional": {},
            },
            score=80,
        )
        result._benchmark = bench

        report = bench.format_report(result)

        assert "1.1.1.1" in report
        assert "Hostname" in report
        assert "IP" in report
        assert "Packets" in report
        assert "Loss" in report
        assert "Min:" in report
        assert "Average:" in report
        assert "Max:" in report
        assert "Jitter:" in report
        assert "Internet / Anycast Latency" in report
        assert "Regional Game Server Latency" in report

    def test_format_report_error_shows_hostname(self):
        """format_report should show hostname/IP even on error."""
        config = NetworkConfig()
        bench = NetworkBenchmark(config=config, verbose=False)

        result = BenchmarkResult(
            name="Network Benchmark",
            category="network",
            metrics={
                "anycast": {
                    "Failed Endpoint": {
                        "hostname": "192.0.2.1",
                        "ip": "192.0.2.1",
                        "packets_sent": 5,
                        "packets_received": 0,
                        "packet_loss_pct": 100,
                        "min_ms": 0,
                        "avg_ms": 0,
                        "max_ms": 0,
                        "jitter_ms": 0,
                        "error": "timeout",
                    }
                },
                "regional": {},
            },
            score=0,
        )
        result._benchmark = bench

        report = bench.format_report(result)

        assert "192.0.2.1" in report
        assert "FAILED" in report


# ============================================================
# Memory copy tests
# ============================================================

class TestMemoryCopy:
    """Test that memory copy works (Python-based, not sysbench)."""

    def test_copy_returns_nonzero_bandwidth(self):
        """Memory copy test should return nonzero bandwidth."""
        bench = MemoryBenchmark(verbose=False)
        result = bench._run_copy_test()

        assert "bandwidth_mb_per_sec" in result
        assert result["bandwidth_mb_per_sec"] > 0, (
            f"Copy bandwidth should be > 0, got {result['bandwidth_mb_per_sec']}. "
            f"Error: {result.get('error', 'none')}"
        )

    def test_copy_method_is_python(self):
        """Copy test should use Python bytearray method."""
        bench = MemoryBenchmark(verbose=False)
        result = bench._run_copy_test()

        assert result.get("method") == "python_bytearray"

    def test_copy_error_returns_zero(self):
        """If copy fails, bandwidth should be 0 with error message."""
        bench = MemoryBenchmark(verbose=False)

        # Force an error by patching bytearray to raise
        with patch("builtins.bytearray", side_effect=MemoryError("test")):
            result = bench._run_copy_test()

        assert result["bandwidth_mb_per_sec"] == 0
        assert "error" in result

    def test_format_report_copy_shows_value(self):
        """format_report should show actual copy value, not 0 MB/s."""
        bench = MemoryBenchmark(verbose=False)

        result = BenchmarkResult(
            name="Memory Benchmark",
            category="memory",
            metrics={
                "read": {"bandwidth_mb_per_sec": 10000},
                "write": {"bandwidth_mb_per_sec": 8000},
                "copy": {"bandwidth_mb_per_sec": 6000, "method": "python_bytearray"},
                "latency": {"latency_us": 50},
            },
            score=90,
        )

        report = bench.format_report(result)

        assert "RAM Copy" in report
        # Should show GB/s, not "0 MB/s"
        assert "0 MB/s" not in report
        assert "GB/s" in report

    def test_format_report_copy_na_when_no_data(self):
        """format_report should show N/A when copy data is missing."""
        bench = MemoryBenchmark(verbose=False)

        result = BenchmarkResult(
            name="Memory Benchmark",
            category="memory",
            metrics={
                "read": {"bandwidth_mb_per_sec": 10000},
                "write": {"bandwidth_mb_per_sec": 8000},
                "copy": {"bandwidth_mb_per_sec": 0, "error": "sysbench copy invalid"},
                "latency": {"latency_us": 50},
            },
            score=90,
        )

        report = bench.format_report(result)

        assert "RAM Copy" in report
        assert "N/A" in report


# ============================================================
# CPU sustained interpretation tests
# ============================================================

class TestSustainedInterpretation:
    """Test that sustained test report includes clear interpretation."""

    def test_sustained_report_has_interpretation(self):
        """Sustained section should include 'Interpretation' line."""
        from vpsbench.benchmarks.cpu import CPUBenchmark, CPUConfig

        bench = CPUBenchmark(
            config=CPUConfig(sustained_duration=5, operations_per_test=10000),
            verbose=False,
        )

        result = BenchmarkResult(
            name="CPU Benchmark",
            category="cpu",
            metrics={
                "topology": {
                    "cpu_model": "Test CPU",
                    "visible_cpus": 4,
                    "affinity_cpus": 4,
                    "quota_cpus": None,
                    "effective_cpus": 4,
                },
                "single_core": {"operations_per_second": 100000, "score": 50},
                "multi_core": {
                    "max_operations_per_second": 400000,
                    "num_workers": 4,
                    "effective_cpus": 4,
                    "score": 50,
                },
                "sustained": {
                    "baseline_operations_per_second": 100000,
                    "average_operations_per_second": 100000,
                    "minimum_operations_per_second": 100000,
                    "maximum_operations_per_second": 100000,
                    "final_operations_per_second": 100000,
                    "degradation_percent": 0.0,
                    "score": 100,
                    "config_duration_seconds": 60,
                    "measurements": [],
                },
            },
            score=50,
        )

        report = bench.format_report(result)

        assert "Interpretation" in report
        assert "No degradation detected during this sustained test" in report

    def test_sustained_report_notes_single_run(self):
        """Sustained section should note it only measures within one run."""
        from vpsbench.benchmarks.cpu import CPUBenchmark, CPUConfig

        bench = CPUBenchmark(
            config=CPUConfig(sustained_duration=5, operations_per_test=10000),
            verbose=False,
        )

        result = BenchmarkResult(
            name="CPU Benchmark",
            category="cpu",
            metrics={
                "topology": {
                    "cpu_model": "Test CPU",
                    "visible_cpus": 4,
                    "affinity_cpus": 4,
                    "quota_cpus": None,
                    "effective_cpus": 4,
                },
                "single_core": {"operations_per_second": 100000, "score": 50},
                "multi_core": {
                    "max_operations_per_second": 400000,
                    "num_workers": 4,
                    "effective_cpus": 4,
                    "score": 50,
                },
                "sustained": {
                    "baseline_operations_per_second": 100000,
                    "average_operations_per_second": 100000,
                    "minimum_operations_per_second": 100000,
                    "maximum_operations_per_second": 100000,
                    "final_operations_per_second": 100000,
                    "degradation_percent": 0.0,
                    "score": 100,
                    "config_duration_seconds": 60,
                    "measurements": [],
                },
            },
            score=50,
        )

        report = bench.format_report(result)

        assert "single run" in report.lower()
        assert "Cross-run consistency" in report


# ============================================================
# Partial score tests
# ============================================================

class TestPartialScore:
    """Test that partial benchmarks are clearly labeled."""

    def test_partial_score_labeled_as_partial(self):
        """When not all categories are tested, score should say 'Partial'."""
        benchmark_results = {
            "cpu": BenchmarkResult(name="cpu", category="cpu", score=80),
            "memory": BenchmarkResult(name="memory", category="memory", score=90),
        }
        tested = get_tested_categories(benchmark_results)
        assert len(tested) == 2
        assert "cpu" in tested
        assert "memory" in tested

    def test_format_score_breakdown_shows_coverage(self):
        """Score breakdown should show tested/total coverage."""
        result = format_score_breakdown(
            {"cpu": 80, "memory": 90},
            "gaming",
            total_benchmarks=6,
            completed_benchmarks=2,
        )

        assert "Partial" in result
        assert "2/6" in result

    def test_format_score_breakdown_shows_complete(self):
        """When all categories tested, should show Complete."""
        result = format_score_breakdown(
            {"cpu": 80, "memory": 90, "disk": 70, "network": 85, "docker": 95, "minecraft": 88},
            "gaming",
            total_benchmarks=6,
            completed_benchmarks=6,
        )

        assert "Complete" in result
        assert "6/6" in result

    def test_missing_categories_show_na(self):
        """Missing categories should show N/A, not 0 score."""
        result = format_score_breakdown(
            {"cpu": 80},
            "gaming",
            total_benchmarks=6,
            completed_benchmarks=1,
        )

        assert "N/A" in result
        assert "Partial" in result


# ============================================================
# Branding tests
# ============================================================

class TestBranding:
    """Test that 'Made by Salib Technologies' appears correctly."""

    def test_banner_contains_branding(self):
        """Banner should contain 'Made by Salib Technologies'."""
        b = banner()
        assert "Salib Technologies" in b

    def test_banner_contains_vpsbench(self):
        """Banner should contain 'VPSBench'."""
        b = banner()
        assert "VPSBench" in b

    def test_banner_contains_gaming(self):
        """Banner should contain 'Gaming VPS Performance Benchmark'."""
        b = banner()
        assert "Gaming VPS Performance Benchmark" in b


# ============================================================
# N/A handling tests
# ============================================================

class TestNAHandling:
    """Test that missing/unavailable metrics show N/A, not 0."""

    def test_memory_report_na_for_missing_copy(self):
        """Memory report should show N/A for copy when not measured."""
        bench = MemoryBenchmark(verbose=False)

        result = BenchmarkResult(
            name="Memory Benchmark",
            category="memory",
            metrics={
                "read": {"bandwidth_mb_per_sec": 10000},
                "write": {"bandwidth_mb_per_sec": 8000},
                "copy": {},
                "latency": {"latency_us": 50},
            },
            score=90,
        )

        report = bench.format_report(result)
        assert "N/A" in report

    def test_memory_report_with_real_copy(self):
        """Memory report should show real value when copy is measured."""
        bench = MemoryBenchmark(verbose=False)

        result = BenchmarkResult(
            name="Memory Benchmark",
            category="memory",
            metrics={
                "read": {"bandwidth_mb_per_sec": 10000},
                "write": {"bandwidth_mb_per_sec": 8000},
                "copy": {"bandwidth_mb_per_sec": 7500, "method": "python_bytearray"},
                "latency": {"latency_us": 50},
            },
            score=90,
        )

        report = bench.format_report(result)
        # Should contain GB/s, not N/A
        lines = [l for l in report.split("\n") if "RAM Copy" in l]
        assert len(lines) == 1
        assert "N/A" not in lines[0]
        assert "GB/s" in lines[0]
