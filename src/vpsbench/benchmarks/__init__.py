"""Benchmark modules for VPSBench."""

from vpsbench.benchmarks.cpu import CPUBenchmark
from vpsbench.benchmarks.memory import MemoryBenchmark
from vpsbench.benchmarks.disk import DiskBenchmark
from vpsbench.benchmarks.network import NetworkBenchmark
from vpsbench.benchmarks.docker import DockerBenchmark
from vpsbench.benchmarks.minecraft import MinecraftBenchmark
from vpsbench.benchmarks.contention import ContentionBenchmark

__all__ = [
    "CPUBenchmark",
    "MemoryBenchmark",
    "DiskBenchmark",
    "NetworkBenchmark",
    "DockerBenchmark",
    "MinecraftBenchmark",
    "ContentionBenchmark",
]
