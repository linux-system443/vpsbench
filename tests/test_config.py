"""Unit tests for configuration system."""

import os
import tempfile
import pytest
import yaml

from vpsbench.config.defaults import (
    BenchConfig, CPUConfig, MemoryConfig, DiskConfig,
    NetworkConfig, DockerConfig, MinecraftConfig, ContentionConfig,
)
from vpsbench.config.loader import load_config, generate_config_file


class TestBenchConfig:
    """Tests for default BenchConfig values."""

    def test_default_profile(self):
        config = BenchConfig()
        assert config.profile == "gaming"

    def test_default_mode(self):
        config = BenchConfig()
        assert config.mode == "full"

    def test_quick_mode_overrides(self):
        config = BenchConfig()
        config.apply_quick_mode()
        assert config.cpu.sustained_duration == 60
        assert config.cpu.single_core_duration == 5
        assert config.disk.test_size == "32M"
        assert config.network.ping_count == 10

    def test_quick_mode_preserves_profile(self):
        config = BenchConfig()
        config.profile = "minecraft"
        config.apply_quick_mode()
        assert config.profile == "minecraft"


class TestCPUConfig:
    """Tests for CPU configuration."""

    def test_defaults(self):
        config = CPUConfig()
        assert config.single_core_duration == 10
        assert config.multi_core_duration == 10
        assert config.sustained_duration == 300
        assert config.sustained_interval == 30
        assert config.operations_per_test == 1000000


class TestDiskConfig:
    """Tests for disk configuration."""

    def test_defaults(self):
        config = DiskConfig()
        assert config.test_dir == "/tmp/vpsbench_disk_test"
        assert config.test_size == "256M"
        assert config.random_block_size == "4K"
        assert config.random_iodepth == 16
        assert config.direct_io is True


class TestNetworkConfig:
    """Tests for network configuration."""

    def test_default_regions(self):
        config = NetworkConfig()
        assert "Cloudflare" in config.regions
        assert "Google DNS" in config.regions
        assert "OpenDNS" in config.regions
        assert "Quad9" in config.regions

    def test_default_regional_endpoints_empty(self):
        config = NetworkConfig()
        assert config.regional_endpoints == {}

    def test_default_iperf3(self):
        config = NetworkConfig()
        assert "default" in config.iperf3_servers


class TestLoadConfig:
    """Tests for config file loading."""

    def test_load_nonexistent_returns_defaults(self):
        config = load_config("/nonexistent/path.yaml")
        assert config.profile == "gaming"

    def test_load_yaml_config(self):
        config_data = {
            "profile": "minecraft",
            "timeout": 300,
            "cpu": {
                "single_core_duration": 5,
            },
        }
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump(config_data, f)
            f.flush()
            config = load_config(f.name)
            os.unlink(f.name)

        assert config.profile == "minecraft"
        assert config.timeout == 300
        assert config.cpu.single_core_duration == 5

    def test_load_partial_config(self):
        """Config with only some fields should preserve defaults for others."""
        config_data = {"profile": "general"}
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump(config_data, f)
            f.flush()
            config = load_config(f.name)
            os.unlink(f.name)

        assert config.profile == "general"
        assert config.cpu.sustained_duration == 300  # Default preserved


class TestGenerateConfig:
    """Tests for config file generation."""

    def test_generate_creates_file(self):
        with tempfile.NamedTemporaryFile(suffix=".yaml", delete=False) as f:
            path = f.name
        os.unlink(path)

        generate_config_file(path)
        assert os.path.exists(path)

        with open(path) as f:
            content = f.read()
        assert "profile: gaming" in content
        assert "cpu:" in content

        os.unlink(path)
