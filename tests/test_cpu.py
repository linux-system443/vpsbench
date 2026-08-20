"""Unit tests for CPU benchmark module.

Tests CPU detection, affinity, quota parsing (cgroup v1/v2),
scoring normalization, sustained degradation calculation,
and Ctrl+C cleanup behavior.
"""

import multiprocessing
import os
import signal
import tempfile
import time
from unittest import mock

import pytest

from vpsbench.benchmarks.cpu_detect import (
    _detect_affinity,
    _detect_visible_cpus,
    _detect_cpu_model,
    _parse_cgroup_v1_quota,
    _parse_cgroup_v2_quota,
    detect_cpu_quota,
    detect_cpu_topology,
    format_cpu_topology,
)
from vpsbench.benchmarks.cpu import (
    CPUBenchmark,
    CPUConfig,
    ScoringReferences,
    MultiCoreScoringReferences,
    DURATION_PROFILES,
    _cpu_workload,
    _compute_sustained_interval,
)


# ── CPU Detection ────────────────────────────────────────────────


class TestVisibleCPUs:
    def test_returns_positive_integer(self):
        result = _detect_visible_cpus()
        assert isinstance(result, int)
        assert result >= 1

    def test_matches_os_cpu_count(self):
        result = _detect_visible_cpus()
        assert result == os.cpu_count()


class TestCPUAffinity:
    def test_returns_int_or_none(self):
        result = _detect_affinity()
        assert result is None or isinstance(result, int)

    @pytest.mark.skipif(
        not hasattr(os, "sched_getaffinity"),
        reason="os.sched_getaffinity not available",
    )
    def test_affinity_matches_sched_getaffinity(self):
        result = _detect_affinity()
        expected = len(os.sched_getaffinity(0))
        assert result == expected

    def test_affinity_with_mock(self):
        with mock.patch("os.sched_getaffinity", return_value={0, 1, 2, 3}):
            result = _detect_affinity()
            assert result == 4


# ── cgroup v2 Quota Parsing ──────────────────────────────────────


class TestCgroupV2Quota:
    def test_normal_quota(self, tmp_path):
        cpu_max = tmp_path / "cpu.max"
        cpu_max.write_text("100000 100000\n")
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._read_file",
            side_effect=lambda p: cpu_max.read_text().strip() if "cpu.max" in p else None,
        ):
            result = _parse_cgroup_v2_quota()
            assert result == 1.0

    def test_two_cpu_quota(self, tmp_path):
        cpu_max = tmp_path / "cpu.max"
        cpu_max.write_text("200000 100000\n")
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._read_file",
            side_effect=lambda p: cpu_max.read_text().strip() if "cpu.max" in p else None,
        ):
            result = _parse_cgroup_v2_quota()
            assert result == 2.0

    def test_half_cpu_quota(self, tmp_path):
        cpu_max = tmp_path / "cpu.max"
        cpu_max.write_text("50000 100000\n")
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._read_file",
            side_effect=lambda p: cpu_max.read_text().strip() if "cpu.max" in p else None,
        ):
            result = _parse_cgroup_v2_quota()
            assert result == 0.5

    def test_max_means_no_limit(self):
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._read_file",
            side_effect=lambda p: "max 100000" if "cpu.max" in p else None,
        ):
            result = _parse_cgroup_v2_quota()
            assert result is None

    def test_missing_file(self):
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._read_file", return_value=None
        ):
            result = _parse_cgroup_v2_quota()
            assert result is None

    def test_malformed_content(self):
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._read_file",
            side_effect=lambda p: "not_a_number" if "cpu.max" in p else None,
        ):
            result = _parse_cgroup_v2_quota()
            assert result is None


# ── cgroup v1 Quota Parsing ──────────────────────────────────────


class TestCgroupV1Quota:
    def test_normal_quota(self):
        def mock_read(path):
            if "cfs_quota_us" in path:
                return "100000"
            if "cfs_period_us" in path:
                return "100000"
            return None

        with mock.patch("vpsbench.benchmarks.cpu_detect._read_file", side_effect=mock_read):
            result = _parse_cgroup_v1_quota()
            assert result == 1.0

    def test_two_cpu_quota(self):
        def mock_read(path):
            if "cfs_quota_us" in path:
                return "200000"
            if "cfs_period_us" in path:
                return "100000"
            return None

        with mock.patch("vpsbench.benchmarks.cpu_detect._read_file", side_effect=mock_read):
            result = _parse_cgroup_v1_quota()
            assert result == 2.0

    def test_quota_negative_means_no_limit(self):
        def mock_read(path):
            if "cfs_quota_us" in path:
                return "-1"
            if "cfs_period_us" in path:
                return "100000"
            return None

        with mock.patch("vpsbench.benchmarks.cpu_detect._read_file", side_effect=mock_read):
            result = _parse_cgroup_v1_quota()
            assert result is None

    def test_missing_files(self):
        with mock.patch("vpsbench.benchmarks.cpu_detect._read_file", return_value=None):
            result = _parse_cgroup_v1_quota()
            assert result is None

    def test_period_zero(self):
        def mock_read(path):
            if "cfs_quota_us" in path:
                return "100000"
            if "cfs_period_us" in path:
                return "0"
            return None

        with mock.patch("vpsbench.benchmarks.cpu_detect._read_file", side_effect=mock_read):
            result = _parse_cgroup_v1_quota()
            assert result is None


# ── CPU Quota Detection ──────────────────────────────────────────


class TestCPUDQuotaDetection:
    def test_v2_takes_precedence(self):
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._parse_cgroup_v2_quota", return_value=2.0
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect._parse_cgroup_v1_quota", return_value=4.0
        ):
            result = detect_cpu_quota()
            assert result == 2.0

    def test_falls_back_to_v1(self):
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._parse_cgroup_v2_quota", return_value=None
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect._parse_cgroup_v1_quota", return_value=3.0
        ):
            result = detect_cpu_quota()
            assert result == 3.0

    def test_returns_none_when_no_quota(self):
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._parse_cgroup_v2_quota", return_value=None
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect._parse_cgroup_v1_quota", return_value=None
        ):
            result = detect_cpu_quota()
            assert result is None


# ── CPU Topology ─────────────────────────────────────────────────


class TestCPUTopology:
    def test_returns_required_keys(self):
        topology = detect_cpu_topology()
        assert "visible_cpus" in topology
        assert "affinity_cpus" in topology
        assert "quota_cpus" in topology
        assert "effective_cpus" in topology
        assert "cpu_model" in topology

    def test_effective_cpus_is_minimum(self):
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._detect_visible_cpus", return_value=8
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect._detect_affinity", return_value=4
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect.detect_cpu_quota", return_value=1.0
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect._detect_cpu_model", return_value="Test CPU"
        ):
            topology = detect_cpu_topology()
            assert topology["effective_cpus"] == 1.0

    def test_effective_cpus_without_quota(self):
        with mock.patch(
            "vpsbench.benchmarks.cpu_detect._detect_visible_cpus", return_value=4
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect._detect_affinity", return_value=None
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect.detect_cpu_quota", return_value=None
        ), mock.patch(
            "vpsbench.benchmarks.cpu_detect._detect_cpu_model", return_value="Test CPU"
        ):
            topology = detect_cpu_topology()
            assert topology["effective_cpus"] == 4.0

    def test_format_topology(self):
        topology = {
            "cpu_model": "AMD EPYC 7443P",
            "visible_cpus": 8,
            "affinity_cpus": 8,
            "quota_cpus": 1.0,
            "effective_cpus": 1.0,
        }
        formatted = format_cpu_topology(topology)
        assert "AMD EPYC 7443P" in formatted
        assert "Visible CPUs:        8" in formatted
        assert "CPU Affinity:        8" in formatted
        assert "CPU Quota:           1.0 CPU" in formatted
        assert "Effective CPUs:      1.0" in formatted

    def test_format_topology_unknown_quota(self):
        topology = {
            "cpu_model": "Intel Xeon",
            "visible_cpus": 2,
            "affinity_cpus": None,
            "quota_cpus": None,
            "effective_cpus": 2.0,
        }
        formatted = format_cpu_topology(topology)
        assert "CPU Quota:           unknown" in formatted


# ── Scoring ──────────────────────────────────────────────────────


class TestSingleCoreScoring:
    def test_poor_score(self):
        """Below poor_reference (80k) should score 0."""
        ref = ScoringReferences()
        assert ref.normalize(50_000) == 0

    def test_excellent_score(self):
        """Above excellent_reference (1.2M) should score 100."""
        ref = ScoringReferences()
        assert ref.normalize(2_000_000) >= 100

    def test_mid_range_score(self):
        """500k ops/sec should score around 36 (between poor=80k and excellent=1.2M)."""
        ref = ScoringReferences()
        score = ref.normalize(500_000)
        # (500000 - 80000) / (1200000 - 80000) * 100 = 420000/1120000 * 100 = 37
        assert 30 <= score <= 45

    def test_high_mid_score(self):
        """800k ops/sec should score around 64."""
        ref = ScoringReferences()
        score = ref.normalize(800_000)
        # (800000 - 80000) / (1200000 - 80000) * 100 = 720000/1120000 * 100 = 64
        assert 55 <= score <= 75

    def test_below_poor_returns_zero(self):
        ref = ScoringReferences()
        assert ref.normalize(10_000) == 0

    def test_above_excellent_returns_100(self):
        ref = ScoringReferences()
        assert ref.normalize(5_000_000) == 100

    def test_custom_references(self):
        ref = ScoringReferences(
            poor_reference=10_000,
            good_reference=100_000,
            excellent_reference=200_000,
        )
        assert ref.normalize(10_000) == 0
        assert ref.normalize(200_000) == 100
        mid = ref.normalize(105_000)
        assert 45 <= mid <= 55

    def test_poor_boundary(self):
        """Exactly at poor_reference should score 0."""
        ref = ScoringReferences()
        assert ref.normalize(80_000) == 0

    def test_excellent_boundary(self):
        """Exactly at excellent_reference should score 100."""
        ref = ScoringReferences()
        assert ref.normalize(1_200_000) == 100


class TestMultiCoreScoring:
    def test_poor_score(self):
        ref = MultiCoreScoringReferences()
        assert ref.normalize(80_000 * 4, 4) == 0

    def test_excellent_score(self):
        ref = MultiCoreScoringReferences()
        assert ref.normalize(1_200_000 * 4, 4) >= 100

    def test_scales_with_workers(self):
        ref = MultiCoreScoringReferences()
        # 1 worker at 1.2M ops/sec should be similar to 2 workers at 2.4M
        score_1 = ref.normalize(1_200_000, 1)
        score_2 = ref.normalize(2_400_000, 2)
        assert score_1 == score_2


# ── Duration Profiles ────────────────────────────────────────────


class TestDurationProfiles:
    def test_quick_profile(self):
        sc, mc, sus = DURATION_PROFILES["quick"]
        assert sc == 5
        assert mc == 5
        assert sus == 15

    def test_normal_profile(self):
        sc, mc, sus = DURATION_PROFILES["normal"]
        assert sc == 10
        assert mc == 10
        assert sus == 60

    def test_full_profile(self):
        sc, mc, sus = DURATION_PROFILES["full"]
        assert sc == 10
        assert mc == 10
        assert sus == 300


# ── Sustained Interval Computation ───────────────────────────────


class TestSustainedInterval:
    def test_quick_duration(self):
        """15s duration should give ~3s interval (6 measurements)."""
        interval = _compute_sustained_interval(15)
        assert 3 <= interval <= 5

    def test_normal_duration(self):
        """60s duration should give ~10s interval."""
        interval = _compute_sustained_interval(60)
        assert 8 <= interval <= 12

    def test_full_duration(self):
        """300s duration should give ~50s interval."""
        interval = _compute_sustained_interval(300)
        assert 40 <= interval <= 60

    def test_minimum_interval(self):
        """Even very short durations should have at least 3s interval."""
        interval = _compute_sustained_interval(5)
        assert interval >= 3


# ── Sustained Stats ──────────────────────────────────────────────


class TestSustainedStats:
    def test_no_degradation(self):
        benchmark = CPUBenchmark()
        measurements = [
            {"timestamp": 0, "operations_per_second": 1000},
            {"timestamp": 30, "operations_per_second": 1000},
            {"timestamp": 60, "operations_per_second": 1000},
        ]
        stats = benchmark._calculate_sustained_stats(measurements, 1000)
        assert stats["degradation_percent"] == 0
        assert stats["score"] == 100

    def test_50_percent_degradation(self):
        benchmark = CPUBenchmark()
        measurements = [
            {"timestamp": 0, "operations_per_second": 1000},
            {"timestamp": 30, "operations_per_second": 500},
        ]
        stats = benchmark._calculate_sustained_stats(measurements, 1000)
        assert stats["degradation_percent"] == 50.0
        assert stats["score"] == 0

    def test_empty_measurements(self):
        benchmark = CPUBenchmark()
        stats = benchmark._calculate_sustained_stats([], None)
        assert stats["degradation_percent"] == 0
        assert stats["baseline_operations_per_second"] == 0

    def test_baseline_uses_first_measurement(self):
        benchmark = CPUBenchmark()
        measurements = [
            {"timestamp": 0, "operations_per_second": 800},
            {"timestamp": 30, "operations_per_second": 750},
        ]
        stats = benchmark._calculate_sustained_stats(measurements, None)
        assert stats["baseline_operations_per_second"] == 800

    def test_average_calculation(self):
        benchmark = CPUBenchmark()
        measurements = [
            {"timestamp": 0, "operations_per_second": 100},
            {"timestamp": 30, "operations_per_second": 200},
            {"timestamp": 60, "operations_per_second": 300},
        ]
        stats = benchmark._calculate_sustained_stats(measurements, 100)
        assert stats["average_operations_per_second"] == 200

    def test_min_max_calculation(self):
        benchmark = CPUBenchmark()
        measurements = [
            {"timestamp": 0, "operations_per_second": 100},
            {"timestamp": 30, "operations_per_second": 300},
            {"timestamp": 60, "operations_per_second": 200},
        ]
        stats = benchmark._calculate_sustained_stats(measurements, 100)
        assert stats["minimum_operations_per_second"] == 100
        assert stats["maximum_operations_per_second"] == 300


# ── CPU Benchmark Initialization ─────────────────────────────────


class TestCPUBenchmarkInit:
    def test_default_config(self):
        benchmark = CPUBenchmark()
        assert benchmark.effective_cpus >= 1

    def test_with_duration_profile(self):
        benchmark = CPUBenchmark(duration_profile="quick")
        assert benchmark.config.single_core_duration == 5
        assert benchmark.config.multi_core_duration == 5
        assert benchmark.config.sustained_duration == 15

    def test_invalid_profile_keeps_defaults(self):
        benchmark = CPUBenchmark(duration_profile="invalid")
        assert benchmark.config.single_core_duration == 10
        assert benchmark.config.sustained_duration == 300

    def test_cleanup_children_initially_empty(self):
        benchmark = CPUBenchmark()
        assert benchmark._child_processes == []

    def test_sustained_interval_computed(self):
        """Sustained interval should be computed from duration."""
        benchmark = CPUBenchmark(duration_profile="quick")
        # 15s duration / 6 = ~2.5, min 3
        assert benchmark.config.sustained_interval >= 3

    def test_sustained_interval_full(self):
        benchmark = CPUBenchmark(duration_profile="full")
        # 300s / 6 = 50
        assert 40 <= benchmark.config.sustained_interval <= 60


# ── Ctrl+C Cleanup ───────────────────────────────────────────────


class TestCtrlCCleanup:
    def test_cleanup_terminates_alive_process(self):
        benchmark = CPUBenchmark()
        proc = multiprocessing.Process(target=time.sleep, args=(100,), daemon=True)
        proc.start()
        benchmark._child_processes.append(proc)

        assert proc.is_alive()
        benchmark._cleanup_children()
        assert not proc.is_alive()

    def test_cleanup_handles_dead_process(self):
        benchmark = CPUBenchmark()
        proc = multiprocessing.Process(target=time.sleep, args=(0.01,), daemon=True)
        proc.start()
        proc.join(timeout=5)
        benchmark._child_processes.append(proc)

        # Should not raise
        benchmark._cleanup_children()
        assert benchmark._child_processes == []

    def test_cleanup_clears_list(self):
        benchmark = CPUBenchmark()
        benchmark._child_processes = []
        benchmark._cleanup_children()
        assert benchmark._child_processes == []


# ── Score Calculation ────────────────────────────────────────────


class TestScoreCalculation:
    def test_perfect_score(self):
        benchmark = CPUBenchmark()
        results = {
            "single_core": {"score": 100},
            "multi_core": {"score": 100},
            "sustained": {"score": 100},
        }
        assert benchmark._calculate_score(results) == 100

    def test_zero_score(self):
        benchmark = CPUBenchmark()
        results = {
            "single_core": {"score": 0},
            "multi_core": {"score": 0},
            "sustained": {"score": 0},
        }
        assert benchmark._calculate_score(results) == 0

    def test_weighted_calculation(self):
        benchmark = CPUBenchmark()
        results = {
            "single_core": {"score": 100},
            "multi_core": {"score": 0},
            "sustained": {"score": 0},
        }
        # 50% of 100 = 50
        assert benchmark._calculate_score(results) == 50

    def test_missing_results(self):
        benchmark = CPUBenchmark()
        results = {}
        score = benchmark._calculate_score(results)
        assert score == 0
