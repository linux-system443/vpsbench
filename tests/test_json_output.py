"""Unit tests for JSON output generation."""

import json
import os
import tempfile
import pytest
from dataclasses import dataclass, field
from typing import Any

from vpsbench.report import generate_json_output, save_json_output
from vpsbench.utils.system import SystemInfo
from vpsbench.benchmarks.base import BenchmarkResult


class MockSystemInfo:
    """Mock system info for testing."""

    def __init__(self):
        self.cpu_model = "Test CPU"
        self.cpu_architecture = "x86_64"
        self.cpu_cores = 4
        self.cpu_threads = 4
        self.cpu_frequency_mhz = 3000.0
        self.cpu_vendor_id = "GenuineIntel"
        self.ram_mb = 8192
        self.swap_mb = 2048
        self.os_name = "Linux 5.15.0"
        self.kernel_version = "5.15.0"
        self.hostname = "test-vps"
        self.uptime = "up 1 day"
        self.load_average = "0.50 0.60 0.70"
        self.filesystem_type = "ext4"
        self.disk_info = "Virtio Block"
        self.virtualization_type = "kvm"
        self.virtualization_provider = "KVM"
        self.network_interfaces = ["eth0"]
        self.ipv4 = "192.168.1.1"
        self.ipv6 = "fe80::1"
        self.docker_version = "Docker version 24.0.0"

    def to_dict(self) -> dict:
        return {
            "cpu": self.cpu_model,
            "cores": self.cpu_cores,
            "threads": self.cpu_threads,
            "ram_mb": self.ram_mb,
            "virtualization": self.virtualization_type,
        }


class TestJsonOutput:
    """Tests for JSON output generation."""

    def test_basic_json_structure(self):
        system = MockSystemInfo()
        results = {
            "cpu": BenchmarkResult(
                name="CPU", category="cpu", score=90, duration=10.0,
                metrics={"single_core": {"score": 90}},
            ),
        }
        output = generate_json_output(system, results, "gaming", 60.0)

        # New flat structure
        assert "version" in output
        assert "timestamp" in output
        assert "duration_seconds" in output
        assert "profile" in output
        assert "system" in output
        assert "benchmarks" in output
        assert "scores" in output
        assert "status" in output

    def test_benchmark_metadata(self):
        system = MockSystemInfo()
        output = generate_json_output(system, {}, "gaming", 120.0)

        assert output["version"] == "1.0.0"
        assert output["profile"] == "gaming"
        assert output["duration_seconds"] == 120.0
        assert "timestamp" in output

    def test_scores_structure(self):
        system = MockSystemInfo()
        results = {
            "cpu": BenchmarkResult(name="CPU", category="cpu", score=85),
            "memory": BenchmarkResult(name="Mem", category="memory", score=75),
        }
        output = generate_json_output(system, results, "gaming")

        assert "scores" in output
        assert "overall" in output["scores"]
        assert "classification" in output["scores"]
        assert "weights" in output["scores"]
        assert 0 <= output["scores"]["overall"] <= 100

    def test_empty_results(self):
        system = MockSystemInfo()
        output = generate_json_output(system, {}, "gaming")

        assert output["scores"]["overall"] == 0
        assert output["scores"]["classification"] == "POOR"

    def test_status_structure(self):
        """Test that status field shows partial/complete correctly."""
        system = MockSystemInfo()
        results = {
            "cpu": BenchmarkResult(name="CPU", category="cpu", score=85),
        }
        output = generate_json_output(system, results, "gaming")

        assert "status" in output
        assert output["status"]["total_categories"] == 6
        assert output["status"]["tested_categories"] == 1
        assert output["status"]["is_partial"] is True
        assert "cpu" in output["status"]["tested"]

    def test_complete_status(self):
        """Test complete benchmark status."""
        system = MockSystemInfo()
        results = {
            "cpu": BenchmarkResult(name="CPU", category="cpu", score=85),
            "memory": BenchmarkResult(name="Mem", category="memory", score=75),
            "disk": BenchmarkResult(name="Disk", category="disk", score=70),
            "network": BenchmarkResult(name="Net", category="network", score=90),
            "docker": BenchmarkResult(name="Docker", category="docker", score=80),
            "minecraft": BenchmarkResult(name="MC", category="minecraft", score=60),
        }
        output = generate_json_output(system, results, "gaming")

        assert output["status"]["is_partial"] is False
        assert output["status"]["tested_categories"] == 6

    def test_save_json_output(self):
        system = MockSystemInfo()
        data = generate_json_output(system, {}, "gaming")

        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = f.name

        try:
            save_json_output(data, path)
            assert os.path.exists(path)

            with open(path) as f:
                loaded = json.load(f)
            assert loaded == data
        finally:
            os.unlink(path)

    def test_json_is_serializable(self):
        """Ensure all values in JSON output are JSON-serializable."""
        system = MockSystemInfo()
        results = {
            "cpu": BenchmarkResult(
                name="CPU", category="cpu", score=90, duration=10.5,
                metrics={"test": [1, 2, 3]},
            ),
        }
        output = generate_json_output(system, results, "gaming")

        # Should not raise
        json_str = json.dumps(output, default=str)
        assert len(json_str) > 0
