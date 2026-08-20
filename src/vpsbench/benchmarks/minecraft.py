"""Minecraft benchmark module for VPSBench.

Creates a standardized Minecraft server workload using Docker and measures
TPS, MSPT, CPU usage, RAM usage, and other performance metrics.
"""

import json
import os
import re
import time
from dataclasses import dataclass

from vpsbench.benchmarks.base import BaseBenchmark, BenchmarkResult
from vpsbench.utils.shell import run_command, run_background


@dataclass
class MinecraftConfig:
    """Minecraft benchmark configuration."""
    version: str = "1.21.1"
    container_image: str = "itzg/minecraft-server"
    container_name: str = "vpsbench_minecraft"
    ram: str = "2G"
    max_players: int = 30
    simulated_player_counts: list[int] | None = None
    test_duration_per_level: int = 120
    enabled: bool = True
    world_type: str = "flat"

    def __post_init__(self) -> None:
        if self.simulated_player_counts is None:
            self.simulated_player_counts = [0, 5, 10, 20, 30]


class MinecraftBenchmark(BaseBenchmark):
    """Minecraft server benchmark."""

    name = "minecraft"
    category = "minecraft"

    def __init__(self, config: MinecraftConfig | None = None, verbose: bool = False) -> None:
        super().__init__(config=config, verbose=verbose)
        self.config = config or MinecraftConfig()

    def is_available(self, dependencies: dict | None = None) -> bool:
        """Check if Docker is available."""
        if dependencies:
            return dependencies.get("docker", False)
        return run_command("which docker", timeout=5).success

    def run(self) -> BenchmarkResult:
        """Run Minecraft server benchmark."""
        if not self.is_available():
            return BenchmarkResult(
                name="Minecraft Benchmark",
                category="minecraft",
                status="SKIPPED",
                error="Docker not available",
            )

        self._timer_start()

        try:
            self._cleanup_container()
            self._start_server()
            self._wait_for_server_ready()

            results = self._run_player_tests()
        except Exception as e:
            return BenchmarkResult(
                name="Minecraft Benchmark",
                category="minecraft",
                status="FAIL",
                error=str(e),
                duration=self._timer_elapsed(),
            )
        finally:
            self._cleanup_container()

        score = self._calculate_score(results)

        result = BenchmarkResult(
            name="Minecraft Benchmark",
            category="minecraft",
            metrics=results,
            score=score,
            duration=self._timer_elapsed(),
        )
        result._benchmark = self
        return result

    def _cleanup_container(self) -> None:
        """Clean up the Minecraft container."""
        run_command(
            f"docker rm -f {self.config.container_name} 2>/dev/null",
            timeout=30,
        )

    def _start_server(self) -> None:
        """Start the Minecraft server in Docker."""
        self._log("Starting Minecraft server...")

        # Create server directory
        server_dir = "/tmp/vpsbench_minecraft_server"
        os.makedirs(server_dir, exist_ok=True)

        env_vars = (
            f"-e EULA=TRUE "
            f"-e VERSION={self.config.version} "
            f"-e MEMORY={self.config.ram} "
            f"-e MAX_PLAYERS={self.config.max_players} "
            f"-e LEVEL_TYPE={self.config.world_type} "
            f"-e ONLINE_MODE=FALSE "
            f"-e ENABLE_COMMAND_BLOCK=FALSE "
            f"-e SPAWN_PROTECTION=0 "
            f"-e VIEW_DISTANCE=8 "
            f"-e SIMULATION_DISTANCE=6 "
        )

        cmd = (
            f"docker run -d "
            f"--name {self.config.container_name} "
            f"{env_vars} "
            f"-p 25565:25565 "
            f"-v {server_dir}:/data "
            f"{self.config.container_image}"
        )

        result = run_command(cmd, timeout=120)
        if not result.success:
            raise RuntimeError(f"Failed to start Minecraft server: {result.error}")

        self._log("Server container started, waiting for initialization...")

    def _wait_for_server_ready(self, timeout: int = 300) -> None:
        """Wait for the Minecraft server to fully start."""
        self._log("Waiting for server to be ready...")
        start = time.monotonic()

        while time.monotonic() - start < timeout:
            # Check server log for "Done" message
            result = run_command(
                f"docker logs {self.config.container_name} 2>&1 | tail -20",
                timeout=10,
            )
            if result.success and "Done" in result.output:
                self._log("Server is ready!")
                return

            time.sleep(5)

        raise RuntimeError("Minecraft server failed to start within timeout")

    def _run_player_tests(self) -> dict:
        """Run tests with different player counts."""
        results = {
            "version": self.config.version,
            "player_tests": [],
        }

        player_counts = self.config.simulated_player_counts or [0]

        for count in player_counts:
            self._log(f"Testing with {count} simulated players...")
            test_result = self._test_player_count(count)
            results["player_tests"].append(test_result)

        return results

    def _test_player_count(self, player_count: int) -> dict:
        """Test server performance with a specific player count."""
        # Get baseline metrics before test
        pre_metrics = self._collect_server_metrics()

        # Get initial TPS from server
        initial_tps = self._get_tps()
        initial_mspt = self._get_mspt()

        # Simulate player activity
        self._simulate_players(player_count)

        # Wait for the test duration
        self._log(f"  Collecting metrics for {self.config.test_duration_per_level}s...")
        time.sleep(self.config.test_duration_per_level)

        # Collect final metrics
        final_tps = self._get_tps()
        final_mspt = self._get_mspt()
        post_metrics = self._collect_server_metrics()

        # Calculate averages from collected data
        tps = final_tps if final_tps > 0 else initial_tps
        mspt = final_mspt if final_mspt > 0 else initial_mspt

        # Get GC stats
        gc_info = self._get_gc_info()

        # Determine status
        status = "PASS"
        if mspt > 50:
            status = "FAIL"
        elif mspt > 40:
            status = "WARN"

        return {
            "players": player_count,
            "tps": round(tps, 2),
            "mspt": round(mspt, 2),
            "status": status,
            "cpu_usage_percent": post_metrics.get("cpu_percent", 0),
            "memory_mb": post_metrics.get("memory_mb", 0),
            "gc_count": gc_info.get("gc_count", 0),
            "gc_time_ms": gc_info.get("gc_time_ms", 0),
        }

    def _get_tps(self) -> float:
        """Get current TPS from the server."""
        result = run_command(
            f"docker exec {self.config.container_name} rcon-cli tps 2>/dev/null",
            timeout=10,
        )
        if result.success:
            # Parse TPS output like "TPS from last 1m, 5m, 15m: *20.0, *20.0, *20.0"
            match = re.search(r"(\d+\.\d+)", result.output)
            if match:
                return float(match.group(1))

        # Fallback: estimate from MSPT
        mspt = self._get_mspt()
        if mspt > 0:
            return min(20.0, 1000.0 / mspt)
        return 20.0

    def _get_mspt(self) -> float:
        """Get current MSPT from the server."""
        result = run_command(
            f"docker exec {self.config.container_name} rcon-cli 'debug start' 2>/dev/null",
            timeout=10,
        )
        if result.success:
            match = re.search(r"(\d+\.?\d*)\s*ms", result.output)
            if match:
                return float(match.group(1))

        # Alternative: parse from logs
        result = run_command(
            f"docker logs --since 30s {self.config.container_name} 2>&1 | "
            f"grep -oP 'TickTime: \\K[\\d.]+' | tail -1",
            timeout=10,
        )
        if result.success:
            try:
                return float(result.output.strip())
            except ValueError:
                pass

        return 0.0

    def _collect_server_metrics(self) -> dict:
        """Collect CPU and memory metrics from the server container."""
        result = run_command(
            f"docker stats --no-stream --format "
            f"'{{{{.CPUPerc}}}},{{{{.MemUsage}}}}' "
            f"{self.config.container_name} 2>/dev/null",
            timeout=10,
        )

        metrics = {"cpu_percent": 0, "memory_mb": 0}

        if result.success and result.output:
            parts = result.output.split(",")
            if len(parts) >= 1:
                cpu_match = re.search(r"([\d.]+)%", parts[0])
                if cpu_match:
                    metrics["cpu_percent"] = float(cpu_match.group(1))
            if len(parts) >= 2:
                mem_match = re.search(r"([\d.]+)\s*MiB", parts[1])
                if mem_match:
                    metrics["memory_mb"] = float(mem_match.group(1))

        return metrics

    def _get_gc_info(self) -> dict:
        """Get garbage collection info from server logs."""
        result = run_command(
            f"docker logs {self.config.container_name} 2>&1 | "
            f"grep -i 'gc' | tail -5",
            timeout=10,
        )

        gc_count = 0
        gc_time_ms = 0

        if result.success:
            for line in result.output.split("\n"):
                if "gc" in line.lower():
                    gc_count += 1
                    time_match = re.search(r"([\d.]+)\s*ms", line)
                    if time_match:
                        gc_time_ms += float(time_match.group(1))

        return {"gc_count": gc_count, "gc_time_ms": gc_time_ms}

    def _simulate_players(self, count: int) -> None:
        """Simulate player activity.

        This is a simplified simulation. In a production benchmark,
        this would use a bot framework to simulate realistic player activity.
        """
        if count == 0:
            return

        self._log(f"  Simulating {count} players...")

        # Use rcon-cli to create some world activity
        # Teleport entities, trigger chunk loading, etc.
        for i in range(min(count, 20)):
            x = (i * 100) - 500
            z = (i * 100) - 500
            run_command(
                f"docker exec {self.config.container_name} rcon-cli "
                f"'tp @e @s' 2>/dev/null",
                timeout=5,
            )

        # Force some chunk loading via world border
        run_command(
            f"docker exec {self.config.container_name} rcon-cli "
            f"'worldborder center 0 0' 2>/dev/null",
            timeout=5,
        )

    def _calculate_score(self, results: dict) -> int:
        """Calculate Minecraft score (0-100)."""
        player_tests = results.get("player_tests", [])
        if not player_tests:
            return 0

        # Score based on how well the server handles different player counts
        scores = []
        for test in player_tests:
            tps = test.get("tps", 20)
            mspt = test.get("mspt", 50)
            players = test.get("players", 0)

            # Base score from TPS (20 TPS = 100, lower = worse)
            tps_score = min(100, max(0, int(tps * 5)))

            # MSPT penalty
            if mspt > 50:
                tps_score = max(0, tps_score - 30)
            elif mspt > 40:
                tps_score = max(0, tps_score - 15)

            # Weight by player count (more players = more weight)
            weight = 1 + (players / 10)
            scores.append(tps_score * weight)

        if scores:
            total_weight = sum(1 + (t.get("players", 0) / 10) for t in player_tests)
            weighted_score = sum(scores) / total_weight
            return int(min(100, max(0, weighted_score)))

        return 0

    def format_report(self, result: BenchmarkResult) -> str:
        """Format Minecraft results for terminal display."""
        lines = []
        metrics = result.metrics

        lines.append(self._format_report_line("Version", metrics.get("version", "N/A")))

        # Player tests table
        player_tests = metrics.get("player_tests", [])
        if player_tests:
            lines.append("")
            lines.append("  {:<12s} {:<10s} {:<10s} {:<8s}".format(
                "Players", "TPS", "MSPT", "Status"
            ))
            lines.append("  " + "─" * 42)

            for test in player_tests:
                tps = test.get("tps", 0)
                mspt = test.get("mspt", 0)
                status = test.get("status", "N/A")

                tps_str = f"{tps:.2f}"
                mspt_str = f"{mspt:.1f} ms"

                # Mark MSPT > 50ms
                if mspt > 50:
                    mspt_str += " ⚠"

                lines.append("  {:<12d} {:<10s} {:<10s} {:<8s}".format(
                    test.get("players", 0),
                    tps_str,
                    mspt_str,
                    status,
                ))

        return "\n".join(lines)
