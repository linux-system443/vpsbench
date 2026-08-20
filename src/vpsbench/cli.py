"""VPSBench CLI - Main entry point for the VPS performance benchmarking tool."""

import argparse
import signal
import sys
import time
from typing import Sequence

from vpsbench import __version__
from vpsbench.config.defaults import BenchConfig
from vpsbench.config.loader import load_config
from vpsbench.scoring import calculate_overall_score
from vpsbench.utils.dependencies import DependencyChecker
from vpsbench.utils.formatting import (
    banner, section, success, warning, error, info,
    score_label, rating, separator, kv_line,
    Colors, colorize,
)
from vpsbench.utils.system import detect_system_info
from vpsbench.report import generate_terminal_report, generate_json_output, save_json_output

# Global flag for clean interruption
_interrupted = False
_cleanup_functions: list = []


def _signal_handler(signum, frame):
    """Handle SIGINT (Ctrl+C) cleanly.

    On first interrupt: set flag, run cleanup, exit.
    On second interrupt: force exit immediately.
    """
    global _interrupted
    if _interrupted:
        # Second Ctrl+C — force exit
        print("\nForced exit.", file=sys.stderr)
        sys.exit(130)

    _interrupted = True
    print("\nInterrupted! Cleaning up...", file=sys.stderr)

    # Run all registered cleanup functions
    for cleanup_fn in _cleanup_functions:
        try:
            cleanup_fn()
        except Exception:
            pass

    sys.exit(130)


def register_cleanup(fn):
    """Register a cleanup function to run on interrupt."""
    _cleanup_functions.append(fn)


def unregister_cleanup(fn):
    """Remove a cleanup function."""
    try:
        _cleanup_functions.remove(fn)
    except ValueError:
        pass


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="vpsbench",
        description="VPSBench - Gaming VPS Performance Benchmark",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  vpsbench                    Run full gaming benchmark
  vpsbench quick              Run quick benchmark (faster)
  vpsbench cpu                Run CPU benchmark only
  vpsbench cpu --duration quick   Run quick CPU benchmark (~25s)
  vpsbench cpu --duration normal  Run normal CPU benchmark (~80s)
  vpsbench cpu --duration full    Run full CPU benchmark (~320s)
  vpsbench memory             Run memory benchmark only
  vpsbench disk               Run disk benchmark only
  vpsbench network            Run network benchmark only
  vpsbench docker             Run Docker benchmark only
  vpsbench minecraft          Run Minecraft benchmark only
  vpsbench --profile gaming   Use gaming scoring profile
  vpsbench --profile general  Use general scoring profile
  vpsbench --json results.json  Save results to JSON file
  vpsbench --config my.yaml   Use custom config file
""",
    )

    parser.add_argument(
        "command",
        nargs="?",
        default="full",
        choices=["full", "quick", "cpu", "memory", "disk", "network", "docker", "minecraft"],
        help="Benchmark command to run (default: full)",
    )

    parser.add_argument(
        "--profile",
        choices=["gaming", "minecraft", "general"],
        default="gaming",
        help="Scoring profile (default: gaming)",
    )

    parser.add_argument(
        "--json",
        metavar="FILE",
        help="Save results to JSON file",
    )

    parser.add_argument(
        "--config",
        metavar="FILE",
        help="Path to configuration file",
    )

    parser.add_argument(
        "--duration",
        choices=["quick", "normal", "full"],
        default=None,
        help="Benchmark duration profile: quick (~25s), normal (~80s), full (~320s). Default: normal",
    )

    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose output",
    )

    parser.add_argument(
        "--version", "-V",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    return parser.parse_args(argv)


def run_benchmark(args: argparse.Namespace) -> int:
    """Run the benchmark suite."""
    global _interrupted

    # Install signal handler
    old_handler = signal.signal(signal.SIGINT, _signal_handler)

    try:
        # Load configuration
        config = load_config(args.config)
        config.profile = args.profile
        config.verbose = args.verbose

        if args.command == "quick":
            config.apply_quick_mode()

        # Apply duration profile if specified
        if getattr(args, 'duration', None):
            from vpsbench.benchmarks.cpu import DURATION_PROFILES
            if args.duration in DURATION_PROFILES:
                sc, mc, sus = DURATION_PROFILES[args.duration]
                config.cpu.single_core_duration = sc
                config.cpu.multi_core_duration = mc
                config.cpu.sustained_duration = sus

        # Print banner
        print(banner())

        # Detect dependencies
        print(section("Checking Dependencies"))
        checker = DependencyChecker()
        print(checker.report())
        print()

        if _interrupted:
            return 130

        # Check for missing required dependencies
        missing_required = checker.get_missing_required()
        if missing_required:
            print(error("Missing required dependencies:"))
            for dep in missing_required:
                print(f"  ✗ {dep.name}: {dep.install_hint}")
            print()
            print(info("Install missing dependencies and try again."))
            print(info("Example: sudo apt install " + " ".join(d.name for d in missing_required)))
            return 1

        # Show missing optional dependencies
        missing_optional = checker.get_missing_optional()
        if missing_optional:
            print(warning("Missing optional dependencies (some tests will be skipped):"))
            for dep in missing_optional:
                print(f"  ○ {dep.name}: {dep.install_hint}")
            print()

        # Detect system information
        print(section("System Detection"))
        system_info = detect_system_info()
        print(f"  CPU: {system_info.cpu_model}")
        print(f"  Cores: {system_info.cpu_cores} / Threads: {system_info.cpu_threads}")
        print(f"  RAM: {system_info.ram_mb / 1024:.1f} GB")
        print(f"  Virtualization: {system_info.virtualization_provider}")
        print(f"  OS: {system_info.os_name}")
        print()

        if _interrupted:
            return 130

        # Determine which benchmarks to run
        benchmarks_to_run = _get_benchmarks(args.command)
        print(section(f"Running Benchmarks ({args.command})"))
        print(info(f"Profile: {args.profile}"))
        print()

        # Import benchmark modules
        from vpsbench.benchmarks.cpu import CPUBenchmark, CPUConfig
        from vpsbench.benchmarks.memory import MemoryBenchmark
        from vpsbench.benchmarks.disk import DiskBenchmark, DiskConfig
        from vpsbench.benchmarks.network import NetworkBenchmark, NetworkConfig
        from vpsbench.benchmarks.docker import DockerBenchmark, DockerConfig
        from vpsbench.benchmarks.minecraft import MinecraftBenchmark, MinecraftConfig
        from vpsbench.benchmarks.contention import ContentionBenchmark, ContentionConfig

        # Build dependency map
        deps = {name: dep.status.value == "available" for name, dep in checker.dependencies.items()}

        # Create benchmark instances with config
        duration_profile = getattr(args, 'duration', None)
        benchmark_map = {
            "cpu": lambda: CPUBenchmark(
                config=CPUConfig(
                    single_core_duration=config.cpu.single_core_duration,
                    multi_core_duration=config.cpu.multi_core_duration,
                    sustained_duration=config.cpu.sustained_duration,
                    sustained_interval=config.cpu.sustained_interval,
                    operations_per_test=config.cpu.operations_per_test,
                ),
                verbose=config.verbose,
                duration_profile=duration_profile,
            ),
            "memory": lambda: MemoryBenchmark(verbose=config.verbose),
            "disk": lambda: DiskBenchmark(
                config=DiskConfig(
                    test_dir=config.disk.test_dir,
                    test_size=config.disk.test_size,
                    sequential_block_size=config.disk.sequential_block_size,
                    random_block_size=config.disk.random_block_size,
                    random_iodepth=config.disk.random_iodepth,
                    random_numjobs=config.disk.random_numjobs,
                    mixed_read_pct=config.disk.mixed_read_pct,
                    fsync_count=config.disk.fsync_count,
                    ioengine=config.disk.ioengine,
                    direct_io=config.disk.direct_io,
                    skip_mixed=config.disk.skip_mixed,
                ),
                verbose=config.verbose,
            ),
            "network": lambda: NetworkBenchmark(
                config=NetworkConfig(
                    ping_count=config.network.ping_count,
                    ping_timeout=config.network.ping_timeout,
                    regions=config.network.regions,
                    regional_endpoints=config.network.regional_endpoints,
                    iperf3_servers=config.network.iperf3_servers,
                    iperf3_duration=config.network.iperf3_duration,
                ),
                verbose=config.verbose,
            ),
            "docker": lambda: DockerBenchmark(
                config=DockerConfig(
                    container_image=config.docker.container_image,
                    container_name=config.docker.container_name,
                    test_duration=config.docker.test_duration,
                ),
                verbose=config.verbose,
            ),
            "minecraft": lambda: MinecraftBenchmark(
                config=MinecraftConfig(
                    version=config.minecraft.version,
                    container_image=config.minecraft.container_image,
                    container_name=config.minecraft.container_name,
                    ram=config.minecraft.ram,
                    simulated_player_counts=config.minecraft.simulated_player_counts,
                    test_duration_per_level=config.minecraft.test_duration_per_level,
                    world_type=config.minecraft.world_type,
                ),
                verbose=config.verbose,
            ),
            "contention": lambda: ContentionBenchmark(
                config=ContentionConfig(
                    cpu_stress_workers=config.contention.cpu_stress_workers,
                    disk_stress_workers=config.contention.disk_stress_workers,
                    disk_stress_size=config.contention.disk_stress_size,
                    pre_test_duration=config.contention.pre_test_duration,
                    stress_duration=config.contention.stress_duration,
                ),
                verbose=config.verbose,
            ),
        }

        # Run benchmarks
        benchmark_results = {}
        start_time = time.monotonic()

        for bench_name in benchmarks_to_run:
            if _interrupted:
                break

            if bench_name not in benchmark_map:
                print(warning(f"Unknown benchmark: {bench_name}, skipping"))
                continue

            print(section(f"Running {bench_name.upper()} Benchmark..."))

            try:
                benchmark = benchmark_map[bench_name]()

                # Check availability
                if not benchmark.is_available(deps):
                    print(warning(f"  {bench_name} benchmark skipped (dependencies not available)"))
                    from vpsbench.benchmarks.base import BenchmarkResult
                    benchmark_results[bench_name] = BenchmarkResult(
                        name=bench_name,
                        category=bench_name,
                        status="SKIPPED",
                        error="Dependencies not available",
                    )
                    continue

                # Run
                result = benchmark.run()
                benchmark_results[bench_name] = result

                # Print progress
                if result.status == "SKIPPED":
                    print(warning(f"  Skipped: {result.error}"))
                elif result.status == "FAIL":
                    print(error(f"  Failed: {result.error}"))
                else:
                    print(success(f"  Completed in {result.duration:.1f}s (score: {result.score}/100)"))

            except KeyboardInterrupt:
                # Already handled by signal handler, but just in case
                break
            except Exception as e:
                print(error(f"  Error: {e}"))
                from vpsbench.benchmarks.base import BenchmarkResult
                benchmark_results[bench_name] = BenchmarkResult(
                    name=bench_name,
                    category=bench_name,
                    status="FAIL",
                    error=str(e),
                )

        total_duration = time.monotonic() - start_time

        print()
        print(separator())
        print()

        # Generate terminal report
        report = generate_terminal_report(
            system_info=system_info,
            benchmark_results=benchmark_results,
            profile=args.profile,
            total_duration=total_duration,
        )
        print(report)

        # Save JSON if requested
        if args.json:
            json_data = generate_json_output(
                system_info=system_info,
                benchmark_results=benchmark_results,
                profile=args.profile,
                total_duration=total_duration,
            )
            save_json_output(json_data, args.json)
            print(success(f"Results saved to {args.json}"))
            print()

        return 0

    finally:
        # Restore original signal handler
        signal.signal(signal.SIGINT, old_handler)


def _get_benchmarks(command: str) -> list[str]:
    """Get list of benchmarks to run based on command."""
    all_benchmarks = ["cpu", "memory", "disk", "network", "docker", "minecraft", "contention"]

    if command == "full":
        return all_benchmarks
    elif command == "quick":
        return ["cpu", "memory", "disk", "network"]
    elif command in all_benchmarks:
        return [command]
    else:
        return all_benchmarks


def main(argv: Sequence[str] | None = None) -> int:
    """Main entry point."""
    try:
        args = parse_args(argv)
        return run_benchmark(args)
    except KeyboardInterrupt:
        print("")  # newline after ^C
        return 130
    except SystemExit as e:
        return e.code
    except Exception as e:
        print(error(f"Fatal error: {e}"))
        return 1


if __name__ == "__main__":
    sys.exit(main())
