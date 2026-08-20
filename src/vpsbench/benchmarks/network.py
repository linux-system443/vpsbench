"""Network benchmark module for VPSBench.

Tests network latency, jitter, packet loss using ping,
and throughput using iperf3.

Endpoint categories:
    1. Internet / Anycast Latency:
       DNS resolver IPs that route to the nearest node via anycast.
       Useful for measuring general Internet connectivity and anycast
       latency to major services.

    2. Regional Game Server Latency:
       Fixed endpoints in known geographic locations.
       More relevant for game-server hosting latency assessment.
       Empty by default — users must configure known fixed endpoints.

Reference Ranges:
    Latency (ms):
        100 = <5ms     (local/DC)
        75  = ~25ms    (same region)
        50  = ~50ms    (nearby region)
        25  = ~100ms   (cross-continent)
        0   = >200ms   (very far)

    Jitter (ms):
        100 = <0.5ms   (excellent)
        50  = ~3ms     (acceptable)
        0   = >10ms    (bad for gaming)

    Packet Loss (%):
        100 = 0%       (perfect)
        50  = ~1%      (acceptable)
        0   = >5%      (unusable)
"""

import json
import re
import socket
from dataclasses import dataclass, field
from typing import Any

from vpsbench.benchmarks.base import BaseBenchmark, BenchmarkResult
from vpsbench.utils.shell import run_command


@dataclass
class NetworkConfig:
    """Network benchmark configuration.

    Anycast endpoints (always tested):
        DNS resolver IPs that use anycast routing. These test general
        Internet connectivity and latency to major anycast services.

    Regional endpoints (optional):
        Fixed endpoints in known geographic locations. More relevant for
        game-server hosting latency assessment. Empty by default because
        reliable fixed endpoints must be carefully chosen and documented.

        To configure regional endpoints, add entries like:
            regional_endpoints: {"Singapore": "1.2.3.4"}
        where the IP is a known fixed endpoint in that region.
    """
    ping_count: int = 20
    ping_timeout: int = 5
    # Anycast endpoints - always tested
    regions: dict[str, str] = field(default_factory=lambda: {
        "Cloudflare": "1.1.1.1",
        "Google DNS": "8.8.8.8",
        "OpenDNS": "208.67.222.222",
        "Quad9": "9.9.9.9",
    })
    # Regional endpoints - empty by default (must be configured with known fixed IPs)
    regional_endpoints: dict[str, str] = field(default_factory=dict)
    iperf3_servers: dict[str, str] = field(default_factory=lambda: {
        "default": "iperf.he.net",
    })
    iperf3_duration: int = 10
    iperf3_parallel: int = 1


class NetworkBenchmark(BaseBenchmark):
    """Network benchmark for latency, jitter, packet loss, and throughput."""

    name = "network"
    category = "network"

    def __init__(self, config: NetworkConfig | None = None, verbose: bool = False) -> None:
        super().__init__(config=config, verbose=verbose)
        self.config = config or NetworkConfig()

    def is_available(self, dependencies: dict | None = None) -> bool:
        """Check if ping is available."""
        if dependencies:
            return dependencies.get("ping", False)
        return run_command("which ping", timeout=5).success

    def run(self) -> BenchmarkResult:
        """Run network benchmarks."""
        if not self.is_available():
            return BenchmarkResult(
                name="Network Benchmark",
                category="network",
                status="SKIPPED",
                error="ping not available",
            )

        self._timer_start()

        results = {
            "anycast": self._run_anycast_tests(),
            "regional": self._run_regional_tests(),
            "throughput": self._run_throughput_tests(),
        }

        score = self._calculate_score(results)

        result = BenchmarkResult(
            name="Network Benchmark",
            category="network",
            metrics=results,
            score=score,
            duration=self._timer_elapsed(),
        )
        result._benchmark = self
        return result

    def _run_anycast_tests(self) -> dict:
        """Run ping tests against anycast/DNS endpoints."""
        regions = self.config.regions or {}
        results = {}

        for region_name, endpoint in regions.items():
            self._log(f"Testing anycast latency to {region_name} ({endpoint})...")
            result = self._ping_region(region_name, endpoint)
            results[region_name] = result

        return results

    def _run_regional_tests(self) -> dict:
        """Run ping tests against configured regional endpoints."""
        regional = self.config.regional_endpoints or {}
        results = {}

        for region_name, endpoint in regional.items():
            self._log(f"Testing regional latency to {region_name} ({endpoint})...")
            result = self._ping_region(region_name, endpoint)
            results[region_name] = result

        return results

    def _resolve_ip(self, endpoint: str) -> str:
        """Resolve an endpoint to its IP address."""
        try:
            return socket.gethostbyname(endpoint)
        except socket.gaierror:
            return endpoint

    def _ping_region(self, name: str, endpoint: str) -> dict:
        """Ping a specific endpoint and extract metrics."""
        resolved_ip = self._resolve_ip(endpoint)

        cmd = (
            f"ping -c {self.config.ping_count} "
            f"-W {self.config.ping_timeout} "
            f"{endpoint} 2>&1"
        )

        result = run_command(cmd, timeout=self.config.ping_count * self.config.ping_timeout + 10)

        if not result.success and not result.output:
            return {
                "hostname": endpoint,
                "ip": resolved_ip,
                "min_ms": 0,
                "avg_ms": 0,
                "median_ms": 0,
                "p95_ms": 0,
                "p99_ms": 0,
                "max_ms": 0,
                "jitter_ms": 0,
                "packet_loss_pct": 100,
                "packets_sent": self.config.ping_count,
                "packets_received": 0,
                "error": result.error,
            }

        output = result.output

        # Parse individual ping times
        times = re.findall(r"time=(\d+\.?\d*)\s*ms", output)

        # Parse packet counts
        packets_sent = self.config.ping_count
        packets_received = len(times)

        # Parse packet loss
        loss_match = re.search(r"(\d+)% packet loss", output)
        packet_loss = float(loss_match.group(1)) if loss_match else 100

        if not times:
            return {
                "hostname": endpoint,
                "ip": resolved_ip,
                "min_ms": 0,
                "avg_ms": 0,
                "median_ms": 0,
                "p95_ms": 0,
                "p99_ms": 0,
                "max_ms": 0,
                "jitter_ms": 0,
                "packet_loss_pct": packet_loss,
                "packets_sent": packets_sent,
                "packets_received": 0,
            }

        ping_times = sorted([float(t) for t in times])
        count = len(ping_times)

        # Parse summary line
        avg_ms = 0.0
        avg_match = re.search(r"min/avg/max(?:/mdev)?\s*=\s*[\d.]+/([\d.]+)/[\d.]+", output)
        if avg_match:
            avg_ms = float(avg_match.group(1))

        min_ms = min(ping_times)
        max_ms = max(ping_times)
        median_ms = ping_times[count // 2] if count > 0 else 0
        p95_idx = int(count * 0.95)
        p99_idx = int(count * 0.99)
        p95_ms = ping_times[min(p95_idx, count - 1)]
        p99_ms = ping_times[min(p99_idx, count - 1)]

        # Jitter: standard deviation
        if count > 1:
            mean = sum(ping_times) / count
            variance = sum((t - mean) ** 2 for t in ping_times) / (count - 1)
            jitter_ms = variance ** 0.5
        else:
            jitter_ms = 0

        return {
            "hostname": endpoint,
            "ip": resolved_ip,
            "min_ms": round(min_ms, 2),
            "avg_ms": round(avg_ms or (sum(ping_times) / count), 2),
            "median_ms": round(median_ms, 2),
            "p95_ms": round(p95_ms, 2),
            "p99_ms": round(p99_ms, 2),
            "max_ms": round(max_ms, 2),
            "jitter_ms": round(jitter_ms, 2),
            "packet_loss_pct": packet_loss,
            "packets_sent": packets_sent,
            "packets_received": packets_received,
            "samples": count,
        }

    def _run_throughput_tests(self) -> dict:
        """Run iperf3 throughput tests if available."""
        servers = self.config.iperf3_servers or {}

        if not run_command("which iperf3", timeout=5).success:
            return {"error": "iperf3 not available", "servers": {}}

        results = {"servers": {}}

        for name, server in servers.items():
            self._log(f"Testing throughput to {server}...")

            download = self._iperf3_test(server, reverse=False)
            upload = self._iperf3_test(server, reverse=True)

            results["servers"][name] = {
                "host": server,
                "download_mbps": download.get("bandwidth_mbps", 0),
                "upload_mbps": upload.get("bandwidth_mbps", 0),
            }

        return results

    def _iperf3_test(self, server: str, reverse: bool = False) -> dict:
        """Run a single iperf3 test."""
        direction = "upload" if reverse else "download"
        reverse_flag = "-R" if reverse else ""

        cmd = (
            f"iperf3 -c {server} "
            f"-t {self.config.iperf3_duration} "
            f"-P {self.config.iperf3_parallel} "
            f"{reverse_flag} "
            f"-J 2>/dev/null"
        )

        result = run_command(cmd, timeout=self.config.iperf3_duration + 15)

        if not result.success:
            self._log(f"  iperf3 {direction} failed: {result.error}")
            return {"bandwidth_mbps": 0, "error": result.error}

        try:
            data = json.loads(result.output)
            intervals = data.get("intervals", [])
            if intervals:
                last_interval = intervals[-1]
                streams = last_interval.get("streams", [])
                total_bytes = sum(s.get("bytes", 0) for s in streams)
                duration = last_interval.get("sum", {}).get("seconds", 1)
                bandwidth_bps = total_bytes * 8 / duration
                return {"bandwidth_mbps": round(bandwidth_bps / 1_000_000, 2)}
        except (json.JSONDecodeError, KeyError, ZeroDivisionError):
            pass

        return {"bandwidth_mbps": 0}

    def _score_latency_group(self, latency_results: dict) -> int | None:
        """Calculate score for a group of latency results. Returns None if no data."""
        avg_latencies = []
        jitter_values = []
        loss_values = []

        for region, data in latency_results.items():
            if isinstance(data, dict) and data.get("avg_ms", 0) > 0:
                avg_latencies.append(data["avg_ms"])
                jitter_values.append(data.get("jitter_ms", 0))
                loss_values.append(data.get("packet_loss_pct", 0))

        if not avg_latencies:
            return None

        best_avg = min(avg_latencies)
        avg_jitter = sum(jitter_values) / len(jitter_values) if jitter_values else 0
        avg_loss = sum(loss_values) / len(loss_values) if loss_values else 0

        # Latency: <5ms=100, 50ms=50, >200ms=0
        if best_avg <= 5:
            lat_score = 100
        elif best_avg >= 200:
            lat_score = 0
        else:
            lat_score = int(100 - (best_avg - 5) / 195 * 100)

        # Jitter: <0.5ms=100, 3ms=50, >10ms=0
        if avg_jitter <= 0.5:
            jitter_score = 100
        elif avg_jitter >= 10:
            jitter_score = 0
        else:
            jitter_score = int(100 - (avg_jitter - 0.5) / 9.5 * 100)

        # Loss: 0%=100, 1%=50, >5%=0
        if avg_loss <= 0:
            loss_score = 100
        elif avg_loss >= 5:
            loss_score = 0
        else:
            loss_score = int(100 - avg_loss * 20)

        return int(lat_score * 0.5 + jitter_score * 0.3 + loss_score * 0.2)

    def _calculate_score(self, results: dict) -> int:
        """Calculate network score (0-100).

        Uses regional endpoints if available, otherwise anycast endpoints.
        The score label in the report distinguishes between the two.
        """
        anycast_latency = results.get("anycast", {})
        regional_latency = results.get("regional", {})

        # Prefer regional if available
        regional_score = self._score_latency_group(regional_latency)
        if regional_score is not None:
            return regional_score

        # Fall back to anycast
        anycast_score = self._score_latency_group(anycast_latency)
        if anycast_score is not None:
            return anycast_score

        return 0

    def has_regional_endpoints(self) -> bool:
        """Check if regional endpoints are configured."""
        return bool(self.config.regional_endpoints)

    def format_report(self, result: BenchmarkResult) -> str:
        """Format network results for terminal display."""
        lines = []
        metrics = result.metrics

        # Internet / Anycast Latency section
        anycast = metrics.get("anycast", {})
        if anycast:
            lines.append("  Internet / Anycast Latency")
            lines.append("")
            for name, data in anycast.items():
                if isinstance(data, dict) and not data.get("error"):
                    lines.append(self._format_endpoint(name, data))
                elif isinstance(data, dict) and data.get("error"):
                    lines.append(self._format_endpoint_error(name, data))

        # Regional Latency section
        regional = metrics.get("regional", {})
        if regional:
            lines.append("  Regional Game Server Latency")
            lines.append("")
            for name, data in regional.items():
                if isinstance(data, dict) and not data.get("error"):
                    lines.append(self._format_endpoint(name, data))
                elif isinstance(data, dict) and data.get("error"):
                    lines.append(self._format_endpoint_error(name, data))
        elif self.has_regional_endpoints():
            lines.append("  Regional Game Server Latency")
            lines.append("    No regional endpoints responded.")
            lines.append("")
        else:
            lines.append("  Regional Game Server Latency")
            lines.append("    Not configured. Add regional_endpoints to config for geographic testing.")
            lines.append("")

        # Throughput
        throughput = metrics.get("throughput", {})
        if not throughput.get("error"):
            for name, data in throughput.get("servers", {}).items():
                if isinstance(data, dict):
                    lines.append(self._format_report_line(
                        f"Throughput ({name})",
                        f"↓ {data.get('download_mbps', 0):.1f} Mbps  "
                        f"↑ {data.get('upload_mbps', 0):.1f} Mbps"
                    ))

        return "\n".join(lines)

    def _format_endpoint(self, name: str, data: dict) -> str:
        """Format a single endpoint for display."""
        hostname = data.get("hostname", "?")
        ip = data.get("ip", "?")
        packets_sent = data.get("packets_sent", 0)
        packets_received = data.get("packets_received", 0)
        loss = data.get("packet_loss_pct", 0)
        min_ms = data.get("min_ms", 0)
        avg_ms = data.get("avg_ms", 0)
        max_ms = data.get("max_ms", 0)
        jitter = data.get("jitter_ms", 0)

        return (
            f"    {name}\n"
            f"      Hostname:    {hostname}\n"
            f"      IP:          {ip}\n"
            f"      Packets:     {packets_received}/{packets_sent}\n"
            f"      Loss:        {loss:.0f}%\n"
            f"      Min:         {min_ms:.1f} ms\n"
            f"      Average:     {avg_ms:.1f} ms\n"
            f"      Max:         {max_ms:.1f} ms\n"
            f"      Jitter:      {jitter:.1f} ms"
        )

    def _format_endpoint_error(self, name: str, data: dict) -> str:
        """Format a failed endpoint for display."""
        hostname = data.get("hostname", "?")
        ip = data.get("ip", "?")
        return (
            f"    {name}\n"
            f"      Hostname:    {hostname}\n"
            f"      IP:          {ip}\n"
            f"      Status:      FAILED ({data.get('error', 'unknown')})"
        )
