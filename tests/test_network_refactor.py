"""Tests for network benchmark anycast vs regional endpoint classification.

Covers:
- Anycast endpoint labeling
- Regional endpoint support (empty by default)
- Scoring uses regional when available, falls back to anycast
- Report shows 'Internet / Anycast Latency' and 'Regional Game Server Latency'
- Gaming interpretation distinguishes anycast vs regional
- Network config default endpoints
"""

import pytest
from unittest.mock import patch, MagicMock

from vpsbench.benchmarks.network import NetworkBenchmark, NetworkConfig
from vpsbench.benchmarks.base import BenchmarkResult
from vpsbench.scoring import format_score_breakdown, get_tested_categories


# ============================================================
# NetworkConfig defaults
# ============================================================

class TestNetworkConfigDefaults:
    """Test that default config uses correct endpoint structure."""

    def test_default_regions_are_anycast(self):
        """Default regions should use anycast DNS services."""
        config = NetworkConfig()
        assert "Cloudflare" in config.regions
        assert "Google DNS" in config.regions
        assert "OpenDNS" in config.regions
        assert "Quad9" in config.regions
        assert config.regions["Cloudflare"] == "1.1.1.1"

    def test_default_regional_endpoints_empty(self):
        """Regional endpoints should be empty by default."""
        config = NetworkConfig()
        assert config.regional_endpoints == {}

    def test_default_regions_not_labeled_geographic(self):
        """Default regions should NOT use geographic labels like 'India', 'US East'."""
        config = NetworkConfig()
        for name in config.regions:
            assert name not in ("India", "Singapore", "Europe", "US East", "US West"), (
                f"Default region '{name}' should not use a geographic label"
            )


# ============================================================
# Anycast vs regional classification
# ============================================================

class TestAnycastVsRegional:
    """Test that anycast and regional endpoints are properly classified."""

    def test_has_regional_endpoints_false_by_default(self):
        """has_regional_endpoints should be False when no regional endpoints configured."""
        config = NetworkConfig()
        bench = NetworkBenchmark(config=config, verbose=False)
        assert not bench.has_regional_endpoints()

    def test_has_regional_endpoints_true_when_configured(self):
        """has_regional_endpoints should be True when regional endpoints are configured."""
        config = NetworkConfig(regional_endpoints={"Singapore": "1.2.3.4"})
        bench = NetworkBenchmark(config=config, verbose=False)
        assert bench.has_regional_endpoints()

    def test_anycast_results_separate_from_regional(self):
        """Anycast and regional results should be in separate keys."""
        config = NetworkConfig(ping_count=2, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        # Run just the anycast test
        anycast = bench._run_anycast_tests()
        regional = bench._run_regional_tests()

        assert isinstance(anycast, dict)
        assert isinstance(regional, dict)
        assert len(anycast) == 4  # 4 default anycast endpoints
        assert len(regional) == 0  # No regional by default

    def test_regional_results_populated_when_configured(self):
        """Regional results should contain data when regional endpoints are configured."""
        # Use a known responding endpoint for testing
        config = NetworkConfig(
            ping_count=2,
            ping_timeout=2,
            regional_endpoints={"Test Endpoint": "8.8.8.8"},
        )
        bench = NetworkBenchmark(config=config, verbose=False)

        regional = bench._run_regional_tests()
        assert "Test Endpoint" in regional
        assert regional["Test Endpoint"]["hostname"] == "8.8.8.8"


# ============================================================
# Scoring: anycast vs regional
# ============================================================

class TestNetworkScoring:
    """Test that network scoring prefers regional endpoints over anycast."""

    def _make_anycast_results(self, avg_ms: float = 50.0):
        """Create mock anycast results."""
        return {
            "anycast": {
                "Cloudflare": {
                    "hostname": "1.1.1.1",
                    "ip": "1.1.1.1",
                    "avg_ms": avg_ms,
                    "jitter_ms": 3.0,
                    "packet_loss_pct": 0,
                    "packets_sent": 10,
                    "packets_received": 10,
                }
            },
            "regional": {},
        }

    def _make_regional_results(self, avg_ms: float = 10.0):
        """Create mock regional results."""
        return {
            "anycast": {
                "Cloudflare": {
                    "hostname": "1.1.1.1",
                    "ip": "1.1.1.1",
                    "avg_ms": 50.0,
                    "jitter_ms": 3.0,
                    "packet_loss_pct": 0,
                    "packets_sent": 10,
                    "packets_received": 10,
                }
            },
            "regional": {
                "Singapore": {
                    "hostname": "1.2.3.4",
                    "ip": "1.2.3.4",
                    "avg_ms": avg_ms,
                    "jitter_ms": 1.0,
                    "packet_loss_pct": 0,
                    "packets_sent": 10,
                    "packets_received": 10,
                }
            },
        }

    def test_scoring_uses_anycast_when_no_regional(self):
        """Score should be based on anycast when no regional endpoints configured."""
        config = NetworkConfig(ping_count=2, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        # 50ms avg, 3ms jitter, 0% loss
        # Latency: 50ms → 76, Jitter: 3ms → 73, Loss: 0% → 100
        # Weighted: 76*0.5 + 73*0.3 + 100*0.2 = 79
        results = self._make_anycast_results(avg_ms=50.0)
        score = bench._calculate_score(results)

        assert score == 79

    def test_scoring_uses_regional_when_available(self):
        """Score should be based on regional endpoints when available."""
        config = NetworkConfig(
            ping_count=2,
            ping_timeout=2,
            regional_endpoints={"Singapore": "1.2.3.4"},
        )
        bench = NetworkBenchmark(config=config, verbose=False)

        results = self._make_regional_results(avg_ms=10.0)
        score = bench._calculate_score(results)

        # 10ms should give a much higher score than 50ms anycast
        assert score >= 70

    def test_scoring_ignores_anycast_when_regional_available(self):
        """When regional is available, anycast should not affect the score."""
        config = NetworkConfig(
            ping_count=2,
            ping_timeout=2,
            regional_endpoints={"Singapore": "1.2.3.4"},
        )
        bench = NetworkBenchmark(config=config, verbose=False)

        # Bad anycast, good regional
        results = self._make_regional_results(avg_ms=5.0)
        score = bench._calculate_score(results)

        # Should get a high score (5ms = ~100)
        assert score >= 90


# ============================================================
# Report formatting
# ============================================================

class TestNetworkReportFormatting:
    """Test that report correctly labels anycast vs regional sections."""

    def test_report_shows_anycast_section(self):
        """Report should show 'Internet / Anycast Latency' for anycast endpoints."""
        config = NetworkConfig(ping_count=2, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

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
                        "min_ms": 1.0,
                        "avg_ms": 2.0,
                        "max_ms": 3.0,
                        "jitter_ms": 0.5,
                    }
                },
                "regional": {},
            },
            score=80,
        )
        result._benchmark = bench

        report = bench.format_report(result)

        assert "Internet / Anycast Latency" in report
        assert "Regional Game Server Latency" in report
        assert "Not configured" in report

    def test_report_shows_regional_endpoints(self):
        """Report should show regional endpoints under 'Regional Game Server Latency'."""
        config = NetworkConfig(
            ping_count=2,
            ping_timeout=2,
            regional_endpoints={"Singapore": "1.2.3.4"},
        )
        bench = NetworkBenchmark(config=config, verbose=False)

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
                        "min_ms": 50.0,
                        "avg_ms": 50.0,
                        "max_ms": 50.0,
                        "jitter_ms": 3.0,
                    }
                },
                "regional": {
                    "Singapore": {
                        "hostname": "1.2.3.4",
                        "ip": "1.2.3.4",
                        "packets_sent": 2,
                        "packets_received": 2,
                        "packet_loss_pct": 0,
                        "min_ms": 5.0,
                        "avg_ms": 6.0,
                        "max_ms": 7.0,
                        "jitter_ms": 0.5,
                    }
                },
            },
            score=90,
        )
        result._benchmark = bench

        report = bench.format_report(result)

        assert "Internet / Anycast Latency" in report
        assert "Regional Game Server Latency" in report
        assert "Singapore" in report
        assert "1.2.3.4" in report

    def test_report_endpoint_shows_all_fields(self):
        """Each endpoint should show hostname, IP, packets, loss, min, avg, max, jitter."""
        config = NetworkConfig(ping_count=2, ping_timeout=2)
        bench = NetworkBenchmark(config=config, verbose=False)

        result = BenchmarkResult(
            name="Network Benchmark",
            category="network",
            metrics={
                "anycast": {
                    "Cloudflare": {
                        "hostname": "1.1.1.1",
                        "ip": "1.1.1.1",
                        "packets_sent": 10,
                        "packets_received": 10,
                        "packet_loss_pct": 0,
                        "min_ms": 1.4,
                        "avg_ms": 2.3,
                        "max_ms": 8.2,
                        "jitter_ms": 2.1,
                    }
                },
                "regional": {},
            },
            score=80,
        )
        result._benchmark = bench

        report = bench.format_report(result)

        assert "Hostname:" in report
        assert "IP:" in report
        assert "Packets:" in report
        assert "Loss:" in report
        assert "Min:" in report
        assert "Average:" in report
        assert "Max:" in report
        assert "Jitter:" in report

    def test_report_error_endpoint_shows_hostname(self):
        """Failed endpoint should still show hostname and IP."""
        config = NetworkConfig()
        bench = NetworkBenchmark(config=config, verbose=False)

        result = BenchmarkResult(
            name="Network Benchmark",
            category="network",
            metrics={
                "anycast": {
                    "Cloudflare": {
                        "hostname": "1.1.1.1",
                        "ip": "1.1.1.1",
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

        assert "FAILED" in report
        assert "1.1.1.1" in report


# ============================================================
# Gaming interpretation with network context
# ============================================================

class TestGamingInterpretationNetwork:
    """Test that gaming interpretation properly labels network data source."""

    def test_gaming_interpretation_notes_anycast(self):
        """Gaming interpretation should note when based on anycast latency."""
        from vpsbench.report import _generate_gaming_interpretation

        benchmark_results = {
            "network": BenchmarkResult(
                name="Network Benchmark",
                category="network",
                metrics={
                    "anycast": {
                        "Cloudflare": {
                            "avg_ms": 5.0,
                            "jitter_ms": 1.0,
                        }
                    },
                    "regional": {},
                },
                score=90,
            ),
        }
        benchmark_results["network"]._benchmark = NetworkBenchmark(verbose=False)

        interpretation = _generate_gaming_interpretation(
            None, benchmark_results, ["network"], "gaming"
        )

        assert "anycast" in interpretation.lower() or "Internet" in interpretation

    def test_gaming_interpretation_labels_regional(self):
        """Gaming interpretation should say 'regional' when regional data exists."""
        from vpsbench.report import _generate_gaming_interpretation

        benchmark_results = {
            "network": BenchmarkResult(
                name="Network Benchmark",
                category="network",
                metrics={
                    "anycast": {
                        "Cloudflare": {"avg_ms": 50.0, "jitter_ms": 3.0},
                    },
                    "regional": {
                        "Singapore": {"avg_ms": 5.0, "jitter_ms": 1.0},
                    },
                },
                score=90,
            ),
        }
        benchmark_results["network"]._benchmark = NetworkBenchmark(
            config=NetworkConfig(regional_endpoints={"Singapore": "1.2.3.4"}),
            verbose=False,
        )

        interpretation = _generate_gaming_interpretation(
            None, benchmark_results, ["network"], "gaming"
        )

        assert "Regional" in interpretation or "regional" in interpretation.lower()
