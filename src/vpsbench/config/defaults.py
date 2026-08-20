"""Default configuration values for VPSBench."""

from dataclasses import dataclass, field


@dataclass
class CPUConfig:
    """CPU benchmark configuration."""
    single_core_duration: int = 10  # seconds
    multi_core_duration: int = 10  # seconds
    sustained_duration: int = 300  # seconds (5 minutes for full, 60 for quick)
    sustained_interval: int = 30  # seconds between measurements (computed dynamically)
    operations_per_test: int = 1000000  # workload size


@dataclass
class MemoryConfig:
    """Memory benchmark configuration."""
    block_size: str = "1G"
    test_duration: int = 10  # seconds


@dataclass
class DiskConfig:
    """Disk benchmark configuration."""
    test_dir: str = "/tmp/vpsbench_disk_test"
    test_size: str = "256M"
    sequential_block_size: str = "1M"
    random_block_size: str = "4K"
    random_iodepth: int = 16
    random_numjobs: int = 2
    mixed_read_pct: int = 70
    fsync_count: int = 1000
    fsync_block_size: str = "4K"
    ioengine: str = "libaio"
    direct_io: bool = True
    skip_mixed: bool = False  # Skip mixed R/W test (saves time)


@dataclass
class NetworkConfig:
    """Network benchmark configuration.

    Anycast endpoints are always tested (general Internet latency).
    Regional endpoints are optional and empty by default — configure
    them with known fixed IPs for geographic game-server latency testing.
    """
    ping_count: int = 20
    ping_timeout: int = 5  # seconds
    # Anycast endpoints (always tested)
    regions: dict[str, str] = field(default_factory=lambda: {
        "Cloudflare": "1.1.1.1",
        "Google DNS": "8.8.8.8",
        "OpenDNS": "208.67.222.222",
        "Quad9": "9.9.9.9",
    })
    # Regional endpoints (empty by default)
    regional_endpoints: dict[str, str] = field(default_factory=dict)
    iperf3_servers: dict[str, str] = field(default_factory=lambda: {
        "default": "iperf.he.net",
    })
    iperf3_duration: int = 10  # seconds
    iperf3_parallel: int = 1


@dataclass
class DockerConfig:
    """Docker benchmark configuration."""
    container_image: str = "python:3.12-slim"
    container_name: str = "vpsbench_test_container"
    test_duration: int = 10  # seconds
    enabled: bool = True


@dataclass
class MinecraftConfig:
    """Minecraft benchmark configuration."""
    version: str = "1.21.1"
    container_image: str = "itzg/minecraft-server"
    container_name: str = "vpsbench_minecraft"
    ram: str = "2G"
    max_players: int = 30
    simulated_player_counts: list[int] = field(default_factory=lambda: [0, 5, 10, 20, 30])
    test_duration_per_level: int = 120  # seconds
    enabled: bool = True
    world_type: str = "flat"


@dataclass
class ContentionConfig:
    """Contention test configuration."""
    cpu_stress_workers: int = 0  # 0 = auto-detect
    disk_stress_workers: int = 2
    disk_stress_size: str = "128M"
    pre_test_duration: int = 30  # seconds
    stress_duration: int = 60  # seconds


@dataclass
class ScoringConfig:
    """Scoring system configuration."""
    # Weight categories (must sum to 1.0 for gaming profile)
    gaming_weights: dict[str, float] = field(default_factory=lambda: {
        "cpu": 0.25,
        "memory": 0.10,
        "disk": 0.25,
        "network": 0.20,
        "docker": 0.05,
        "minecraft": 0.15,
    })
    general_weights: dict[str, float] = field(default_factory=lambda: {
        "cpu": 0.25,
        "memory": 0.15,
        "disk": 0.30,
        "network": 0.20,
        "docker": 0.10,
        "minecraft": 0.00,
    })
    # Score thresholds for classification
    thresholds: dict[str, tuple[int, str]] = field(default_factory=lambda: {
        "excellent": (90, "EXCELLENT"),
        "very_good": (80, "VERY GOOD"),
        "good": (70, "GOOD"),
        "average": (60, "AVERAGE"),
        "poor": (0, "POOR"),
    })


@dataclass
class BenchConfig:
    """Main benchmark configuration."""
    profile: str = "gaming"
    mode: str = "full"  # quick, full, or specific category
    output_json: str | None = None
    verbose: bool = False
    timeout: int = 600  # global timeout in seconds
    cpu: CPUConfig = field(default_factory=CPUConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    disk: DiskConfig = field(default_factory=DiskConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    docker: DockerConfig = field(default_factory=DockerConfig)
    minecraft: MinecraftConfig = field(default_factory=MinecraftConfig)
    contention: ContentionConfig = field(default_factory=ContentionConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)

    def apply_quick_mode(self) -> None:
        """Apply quick mode overrides."""
        self.cpu.sustained_duration = 60
        self.cpu.single_core_duration = 5
        self.cpu.multi_core_duration = 5
        self.cpu.operations_per_test = 500_000
        self.memory.test_duration = 5
        self.disk.test_size = "32M"
        self.disk.random_numjobs = 1
        self.disk.random_iodepth = 4
        self.disk.skip_mixed = True
        self.network.ping_count = 10
        self.network.ping_timeout = 3
        self.docker.test_duration = 5
        self.minecraft.simulated_player_counts = [0, 10, 20]
        self.minecraft.test_duration_per_level = 60
        self.contention.pre_test_duration = 15
        self.contention.stress_duration = 30
