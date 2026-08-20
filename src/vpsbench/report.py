"""Report generation for VPSBench.

Produces both human-readable terminal reports and machine-readable JSON output.
"""

import json
import os
from datetime import datetime, timezone
from typing import Any

from vpsbench.scoring import (
    calculate_overall_score, format_score_breakdown, classify_score,
    get_tested_categories,
)
from vpsbench.utils.formatting import (
    banner, section, success, warning, error, info,
    score_label, rating, separator, kv_line,
    Colors, colorize,
)


def generate_terminal_report(
    system_info: Any,
    benchmark_results: dict[str, Any],
    profile: str = "gaming",
    total_duration: float = 0,
) -> str:
    """Generate a human-readable terminal report."""
    lines = []

    # Banner
    lines.append(banner())

    # System Information
    lines.append(section("System Information"))
    lines.append(kv_line("CPU", system_info.cpu_model))
    lines.append(kv_line("Architecture", system_info.cpu_architecture))
    lines.append(kv_line("Cores / Threads", f"{system_info.cpu_cores} / {system_info.cpu_threads}"))
    lines.append(kv_line("Frequency", f"{system_info.cpu_frequency_mhz:.0f} MHz" if system_info.cpu_frequency_mhz else "N/A"))
    lines.append(kv_line("RAM", f"{system_info.ram_mb / 1024:.1f} GB" if system_info.ram_mb else "N/A"))
    lines.append(kv_line("Swap", f"{system_info.swap_mb / 1024:.1f} GB" if system_info.swap_mb else "0 GB"))
    lines.append(kv_line("OS", system_info.os_name))
    lines.append(kv_line("Kernel", system_info.kernel_version))
    lines.append(kv_line("Virtualization", f"{system_info.virtualization_provider} ({system_info.virtualization_type})"))
    if system_info.docker_version != "Not installed":
        lines.append(kv_line("Docker", system_info.docker_version))
    lines.append(kv_line("IPv4", system_info.ipv4))
    lines.append("")

    # Benchmark Results
    benchmark_order = ["cpu", "memory", "disk", "network", "docker", "minecraft", "contention"]
    benchmark_labels = {
        "cpu": "CPU Benchmark",
        "memory": "Memory Benchmark",
        "disk": "Disk Benchmark",
        "network": "Network Benchmark",
        "docker": "Docker Benchmark",
        "minecraft": "Minecraft Benchmark",
        "contention": "Contention Benchmark",
    }

    for bench_name in benchmark_order:
        result = benchmark_results.get(bench_name)
        if result:
            lines.append(section(benchmark_labels.get(bench_name, bench_name)))
            if hasattr(result, 'status') and result.status == "SKIPPED":
                lines.append(f"  Status: SKIPPED ({result.error})")
            elif hasattr(result, 'status') and result.status == "FAIL":
                lines.append(f"  Status: FAILED ({result.error})")
            else:
                lines.append(result.format_report())
            lines.append("")

    # Scoring
    category_scores = {}
    for name, result in benchmark_results.items():
        if hasattr(result, "score") and result.score > 0:
            category_scores[name] = result.score

    tested = get_tested_categories(benchmark_results)
    total_benchmarks = 6  # cpu, memory, disk, network, docker, minecraft
    is_partial = len(tested) < total_benchmarks and total_benchmarks > 0

    lines.append(separator())
    lines.append(section("Scoring"))
    lines.append("")
    lines.append(format_score_breakdown(
        category_scores, profile, total_benchmarks, len(tested)
    ))
    lines.append("")

    # Overall score
    overall, classification, _ = calculate_overall_score(category_scores, profile)
    lines.append(separator())
    lines.append("")
    if is_partial:
        lines.append(f"  {colorize('Partial Gaming VPS Score:', Colors.WHITE, bold=True)} {score_label(overall)}")
        lines.append(f"  Coverage: {len(tested)}/{total_benchmarks} categories tested")
    else:
        lines.append(f"  {colorize('Gaming VPS Score:', Colors.WHITE, bold=True)} {score_label(overall)}")
    lines.append(f"  {rating(overall)}")
    lines.append("")

    # Gaming suitability interpretation (only when enough data)
    if len(tested) >= 3:
        lines.append(section("Gaming Suitability"))
        lines.append("")
        lines.append(_generate_gaming_interpretation(
            system_info, benchmark_results, tested, profile
        ))
        lines.append("")

    if total_duration > 0:
        minutes = int(total_duration // 60)
        seconds = int(total_duration % 60)
        lines.append(info(f"Benchmark completed in {minutes}m {seconds}s"))
    lines.append("")

    return "\n".join(lines)


def _generate_gaming_interpretation(
    system_info: Any,
    benchmark_results: dict[str, Any],
    tested: list[str],
    profile: str,
) -> str:
    """Generate a practical gaming suitability interpretation."""
    lines = []

    # CPU suitability
    if "cpu" in benchmark_results:
        cpu = benchmark_results["cpu"]
        if hasattr(cpu, 'metrics'):
            single = cpu.metrics.get("single_core", {})
            sustained = cpu.metrics.get("sustained", {})
            sc_score = single.get("score", 0)
            degradation = sustained.get("degradation_percent", 0)

            if sc_score >= 70:
                cpu_rating = "Strong"
            elif sc_score >= 40:
                cpu_rating = "Adequate"
            else:
                cpu_rating = "Weak"

            lines.append(f"  Single-core CPU:     {cpu_rating} (score: {sc_score}/100)")

            if degradation > 20:
                lines.append(f"  CPU throttling:      Detected ({degradation:.1f}% degradation)")
            elif degradation > 5:
                lines.append(f"  CPU throttling:      Minor ({degradation:.1f}% degradation)")
            else:
                lines.append(f"  CPU throttling:      None detected ({degradation:.1f}%)")

    # Disk suitability
    if "disk" in benchmark_results:
        disk = benchmark_results["disk"]
        if hasattr(disk, 'metrics'):
            rand_read = disk.metrics.get("random_read", {})
            iops = rand_read.get("iops", 0)
            latency = rand_read.get("latency_avg_us", 0) / 1000  # Convert to ms

            if iops >= 50000:
                disk_rating = "Excellent"
            elif iops >= 10000:
                disk_rating = "Good"
            elif iops >= 3000:
                disk_rating = "Adequate"
            else:
                disk_rating = "Poor"

            lines.append(f"  Disk IOPS:           {disk_rating} ({iops/1000:.0f}k random 4K read)")

            if latency > 0:
                if latency < 0.5:
                    lat_rating = "Excellent"
                elif latency < 2:
                    lat_rating = "Good"
                elif latency < 5:
                    lat_rating = "Adequate"
                else:
                    lat_rating = "Poor"
                lines.append(f"  Disk latency:        {lat_rating} ({latency:.2f} ms)")

    # Network suitability
    if "network" in benchmark_results:
        net = benchmark_results["network"]
        if hasattr(net, 'metrics'):
            anycast_data = net.metrics.get("anycast", {})
            regional_data = net.metrics.get("regional", {})

            # Check if we have regional endpoints
            has_regional = False
            if hasattr(net, '_benchmark') and hasattr(net._benchmark, 'has_regional_endpoints'):
                has_regional = net._benchmark.has_regional_endpoints()

            # Use regional data if available, otherwise anycast
            latency_data = regional_data if regional_data else anycast_data
            latency_label = "Regional game server latency" if regional_data else "Internet latency (anycast)"

            avg_latencies = []
            jitter_values = []
            for region, data in latency_data.items():
                if isinstance(data, dict) and data.get("avg_ms", 0) > 0:
                    avg_latencies.append(data["avg_ms"])
                    jitter_values.append(data.get("jitter_ms", 0))

            if avg_latencies:
                best_avg = min(avg_latencies)
                avg_jitter = sum(jitter_values) / len(jitter_values) if jitter_values else 0

                if best_avg < 20:
                    net_rating = "Excellent"
                elif best_avg < 50:
                    net_rating = "Good"
                elif best_avg < 100:
                    net_rating = "Adequate"
                else:
                    net_rating = "Poor"

                lines.append(f"  {latency_label}:  {net_rating} ({best_avg:.0f} ms best)")
                lines.append(f"  Network jitter:      {avg_jitter:.1f} ms average")
                if not regional_data:
                    lines.append(f"  Note:                 Based on anycast DNS latency, not regional game-server endpoints.")

    # Minecraft suitability (if tested)
    if "minecraft" in benchmark_results:
        mc = benchmark_results["minecraft"]
        if hasattr(mc, 'metrics') and mc.metrics.get("player_tests"):
            tests = mc.metrics["player_tests"]
            # Find the worst TPS
            worst_tps = 20.0
            worst_mspt = 0
            for test in tests:
                tps = test.get("tps", 20)
                mspt = test.get("mspt", 0)
                if tps < worst_tps:
                    worst_tps = tps
                if mspt > worst_mspt:
                    worst_mspt = mspt

            if worst_tps >= 19.5:
                mc_rating = "Good"
            elif worst_tps >= 18:
                mc_rating = "Adequate"
            else:
                mc_rating = "Poor"

            lines.append(f"  Minecraft TPS:       {mc_rating} (worst: {worst_tps:.1f} TPS)")
            if worst_mspt > 50:
                lines.append(f"  Minecraft MSPT:      WARNING ({worst_mspt:.1f} ms > 50ms threshold)")

    # Overall recommendation
    lines.append("")
    if len(tested) >= 3:
        category_scores = {}
        for name, result in benchmark_results.items():
            if hasattr(result, "score") and result.score > 0:
                category_scores[name] = result.score
        overall, classification, _ = calculate_overall_score(category_scores, profile)

        if overall >= 80:
            lines.append(f"  {colorize('Recommendation:', Colors.WHITE, bold=True)} This VPS is suitable for game server hosting.")
        elif overall >= 60:
            lines.append(f"  {colorize('Recommendation:', Colors.WHITE, bold=True)} This VPS may work for small game servers. Monitor performance under load.")
        else:
            lines.append(f"  {colorize('Recommendation:', Colors.WHITE, bold=True)} This VPS may struggle with game server hosting. Consider a higher-tier plan.")

    if not lines:
        lines.append("  Not enough data for interpretation. Run more benchmarks.")

    return "\n".join(lines)


def generate_json_output(
    system_info: Any,
    benchmark_results: dict[str, Any],
    profile: str = "gaming",
    total_duration: float = 0,
) -> dict:
    """Generate machine-readable JSON output."""
    # Calculate scores
    category_scores = {}
    for name, result in benchmark_results.items():
        if hasattr(result, "score") and result.score > 0:
            category_scores[name] = result.score

    overall, classification, weights = calculate_overall_score(category_scores, profile)

    # Build results dict
    results_dict = {}
    for name, result in benchmark_results.items():
        if hasattr(result, "to_dict"):
            results_dict[name] = result.to_dict()

    # Determine tested categories
    tested = get_tested_categories(benchmark_results)
    total_categories = 6  # cpu, memory, disk, network, docker, minecraft

    return {
        "version": "1.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "duration_seconds": round(total_duration, 1),
        "profile": profile,
        "system": system_info.to_dict(),
        "benchmarks": results_dict,
        "scores": {
            **category_scores,
            "overall": overall,
            "classification": classification,
            "weights": {k: round(v, 3) for k, v in weights.items()},
        },
        "status": {
            "total_categories": total_categories,
            "tested_categories": len(tested),
            "tested": tested,
            "is_partial": len(tested) < total_categories,
        },
    }


def save_json_output(data: dict, output_path: str) -> None:
    """Save JSON output to file."""
    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else ".", exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(data, f, indent=2, default=str)
