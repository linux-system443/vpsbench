"""Configuration file loading for VPSBench."""

import os
from pathlib import Path

import yaml

from vpsbench.config.defaults import BenchConfig

DEFAULT_CONFIG_PATHS = [
    Path("/etc/vpsbench/config.yaml"),
    Path.home() / ".config" / "vpsbench" / "config.yaml",
    Path("./vpsbench.yaml"),
    Path("./vpsbench.yml"),
]

CONFIG_EXAMPLE = """\
# VPSBench Configuration
# Copy this file to /etc/vpsbench/config.yaml or ./vpsbench.yaml

# Profile: gaming, minecraft, general
profile: gaming

# Timeout in seconds for the entire benchmark
timeout: 600

# CPU benchmark settings
cpu:
  single_core_duration: 10
  multi_core_duration: 10
  sustained_duration: 300
  sustained_interval: 30
  operations_per_test: 1000000

# Memory benchmark settings
memory:
  block_size: "1G"
  test_duration: 10

# Disk benchmark settings
disk:
  test_dir: /tmp/vpsbench_disk_test
  test_size: "256M"
  sequential_block_size: "1M"
  random_block_size: "4K"
  random_iodepth: 32
  random_numjobs: 4
  mixed_read_pct: 70
  fsync_count: 1000
  fsync_block_size: "4K"
  ioengine: libaio
  direct_io: true

# Network benchmark settings
network:
  ping_count: 50
  ping_timeout: 10
  # Anycast endpoints (always tested)
  regions:
    Cloudflare: "1.1.1.1"
    Google DNS: "8.8.8.8"
    OpenDNS: "208.67.222.222"
  # Regional endpoints (empty by default)
  # Add known fixed IPs for geographic game-server latency testing:
  # regional_endpoints:
  #   Singapore: "1.2.3.4"
  #   US East: "5.6.7.8"
  iperf3_servers:
    default: "iperf.he.net"
  iperf3_duration: 10
  iperf3_parallel: 1

# Docker benchmark settings
docker:
  enabled: true
  container_image: "python:3.12-slim"
  test_duration: 10

# Minecraft benchmark settings
minecraft:
  enabled: true
  version: "1.21.1"
  ram: "2G"
  simulated_player_counts: [0, 5, 10, 20, 30]
  test_duration_per_level: 120
  world_type: flat

# Contention test settings
contention:
  cpu_stress_workers: 0  # 0 = auto
  disk_stress_workers: 2
  disk_stress_size: "128M"
  pre_test_duration: 30
  stress_duration: 60
"""


def load_config(config_path: str | Path | None = None) -> BenchConfig:
    """Load configuration from file, falling back to defaults.

    Args:
        config_path: Optional explicit path to config file.

    Returns:
        BenchConfig instance with loaded or default values.
    """
    config = BenchConfig()

    if config_path:
        path = Path(config_path)
        if path.exists():
            _apply_yaml(config, path)
        else:
            print(f"Warning: Config file not found: {path}, using defaults")
        return config

    # Search default paths
    for path in DEFAULT_CONFIG_PATHS:
        if path.exists():
            _apply_yaml(config, path)
            break

    return config


def _apply_yaml(config: BenchConfig, path: Path) -> None:
    """Apply YAML config values to a BenchConfig instance."""
    try:
        with open(path) as f:
            data = yaml.safe_load(f) or {}
    except (yaml.YAMLError, OSError) as e:
        print(f"Warning: Could not parse config {path}: {e}")
        return

    if "profile" in data:
        config.profile = data["profile"]
    if "timeout" in data:
        config.timeout = data["timeout"]
    if "verbose" in data:
        config.verbose = data["verbose"]

    # Apply section configs
    section_map = {
        "cpu": ("cpu", config.cpu),
        "memory": ("memory", config.memory),
        "disk": ("disk", config.disk),
        "network": ("network", config.network),
        "docker": ("docker", config.docker),
        "minecraft": ("minecraft", config.minecraft),
        "contention": ("contention", config.contention),
    }
    for section_key, (_, obj) in section_map.items():
        if section_key in data and isinstance(data[section_key], dict):
            for key, value in data[section_key].items():
                if hasattr(obj, key):
                    setattr(obj, key, value)


def generate_config_file(output_path: str | Path = "vpsbench.yaml") -> None:
    """Generate a default config file."""
    path = Path(output_path)
    path.write_text(CONFIG_EXAMPLE)
    print(f"Config file written to: {path}")
