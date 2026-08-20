"""Dependency detection and management for VPSBench benchmarks."""

import shutil
import subprocess
from dataclasses import dataclass, field
from enum import Enum


class DependencyStatus(Enum):
    """Status of a dependency."""
    AVAILABLE = "available"
    MISSING = "missing"
    OPTIONAL_MISSING = "optional_missing"


@dataclass
class Dependency:
    """Represents a system dependency."""
    name: str
    command: str
    status: DependencyStatus = DependencyStatus.MISSING
    path: str | None = None
    version: str | None = None
    required: bool = True
    install_hint: str = ""


# All known dependencies
KNOWN_DEPENDENCIES: dict[str, Dependency] = {
    "fio": Dependency(
        name="fio",
        command="fio",
        required=True,
        install_hint="sudo apt install fio",
    ),
    "sysbench": Dependency(
        name="sysbench",
        command="sysbench",
        required=True,
        install_hint="sudo apt install sysbench",
    ),
    "stress_ng": Dependency(
        name="stress-ng",
        command="stress-ng",
        required=False,
        install_hint="sudo apt install stress-ng",
    ),
    "docker": Dependency(
        name="docker",
        command="docker",
        required=False,
        install_hint="https://docs.docker.com/engine/install/",
    ),
    "ping": Dependency(
        name="ping",
        command="ping",
        required=True,
        install_hint="sudo apt install iputils-ping",
    ),
    "mtr": Dependency(
        name="mtr",
        command="mtr",
        required=False,
        install_hint="sudo apt install mtr-tiny",
    ),
    "iperf3": Dependency(
        name="iperf3",
        command="iperf3",
        required=False,
        install_hint="sudo apt install iperf3",
    ),
}


class DependencyChecker:
    """Checks for available system dependencies."""

    def __init__(self) -> None:
        self.dependencies: dict[str, Dependency] = {}
        self._scan()

    def _scan(self) -> None:
        """Scan for all known dependencies."""
        for name, dep in KNOWN_DEPENDENCIES.items():
            path = shutil.which(dep.command)
            dep.path = path

            if not path:
                if dep.required:
                    dep.status = DependencyStatus.MISSING
                else:
                    dep.status = DependencyStatus.OPTIONAL_MISSING
                self.dependencies[name] = Dependency(
                    name=dep.name,
                    command=dep.command,
                    status=dep.status,
                    path=None,
                    version=None,
                    required=dep.required,
                    install_hint=dep.install_hint,
                )
                continue

            # Command exists — verify it actually works
            works = self._verify_command(dep.command, name)
            if works:
                dep.status = DependencyStatus.AVAILABLE
                dep.version = self._get_version(dep.command)
            elif dep.required:
                dep.status = DependencyStatus.MISSING
            else:
                dep.status = DependencyStatus.OPTIONAL_MISSING

            self.dependencies[name] = Dependency(
                name=dep.name,
                command=dep.command,
                status=dep.status,
                path=dep.path,
                version=dep.version,
                required=dep.required,
                install_hint=dep.install_hint,
            )

    def _verify_command(self, command: str, name: str) -> bool:
        """Verify a command actually works (not just installed).

        Different commands need different verification methods.
        """
        try:
            if name == "ping":
                # Test with a safe localhost ping
                result = subprocess.run(
                    ["ping", "-c", "1", "-W", "2", "127.0.0.1"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return result.returncode == 0

            elif name == "fio":
                # Just check version — fio --version always works
                result = subprocess.run(
                    ["fio", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return result.returncode == 0

            elif name == "sysbench":
                # sysbench --version works
                result = subprocess.run(
                    ["sysbench", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return result.returncode == 0

            elif name == "docker":
                # docker --version works
                result = subprocess.run(
                    ["docker", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return result.returncode == 0

            elif name == "mtr":
                # mtr --version works
                result = subprocess.run(
                    ["mtr", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return result.returncode == 0

            elif name == "iperf3":
                # iperf3 --version works
                result = subprocess.run(
                    ["iperf3", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return result.returncode == 0

            elif name == "stress_ng":
                # stress-ng --version works
                result = subprocess.run(
                    ["stress-ng", "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return result.returncode == 0

            else:
                # Generic: just check if it exists
                return True

        except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
            return False

    def _get_version(self, command: str) -> str | None:
        """Try to get the version of a command.

        Only uses stdout for version detection. stderr is ignored
        because error messages from invalid flags are not versions.
        """
        for flag in ["--version", "-V", "version", "-v"]:
            try:
                result = subprocess.run(
                    [command, flag],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                # Only use stdout — stderr contains error messages, not versions
                output = result.stdout.strip()
                if output:
                    # Return first line only
                    first_line = output.split("\n")[0].strip()
                    if len(first_line) > 100:
                        first_line = first_line[:100] + "..."
                    return first_line
            except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
                continue
        return None

    def is_available(self, name: str) -> bool:
        """Check if a dependency is available."""
        dep = self.dependencies.get(name)
        return dep is not None and dep.status == DependencyStatus.AVAILABLE

    def get(self, name: str) -> Dependency | None:
        """Get a dependency by name."""
        return self.dependencies.get(name)

    def get_missing_required(self) -> list[Dependency]:
        """Get list of missing required dependencies."""
        return [
            dep for dep in self.dependencies.values()
            if dep.status == DependencyStatus.MISSING and dep.required
        ]

    def get_missing_optional(self) -> list[Dependency]:
        """Get list of missing optional dependencies."""
        return [
            dep for dep in self.dependencies.values()
            if dep.status == DependencyStatus.OPTIONAL_MISSING
        ]

    def get_available(self) -> dict[str, Dependency]:
        """Get dict of available dependencies."""
        return {
            name: dep for name, dep in self.dependencies.items()
            if dep.status == DependencyStatus.AVAILABLE
        }

    def report(self) -> str:
        """Generate a human-readable dependency report."""
        lines = ["Dependency Status:"]
        for dep in self.dependencies.values():
            status_icon = {
                DependencyStatus.AVAILABLE: "✓",
                DependencyStatus.MISSING: "✗",
                DependencyStatus.OPTIONAL_MISSING: "○",
            }[dep.status]
            version_str = f" ({dep.version})" if dep.version else ""
            req_str = "" if dep.required else " [optional]"
            lines.append(f"  {status_icon} {dep.name}{version_str}{req_str}")
        return "\n".join(lines)
