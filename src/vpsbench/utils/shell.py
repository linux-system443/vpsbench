"""Shell command execution utilities for VPSBench."""

import subprocess
import time
from dataclasses import dataclass


@dataclass
class CommandResult:
    """Result of a shell command execution."""
    command: str
    returncode: int
    stdout: str
    stderr: str
    duration: float  # seconds

    @property
    def success(self) -> bool:
        return self.returncode == 0

    @property
    def output(self) -> str:
        return self.stdout.strip()

    @property
    def error(self) -> str:
        return self.stderr.strip()


def run_command(
    command: str | list[str],
    timeout: int = 60,
    shell: bool = True,
    capture: bool = True,
) -> CommandResult:
    """Run a shell command and return the result.

    Args:
        command: Command string or list of arguments.
        timeout: Maximum execution time in seconds.
        shell: Whether to use shell execution.
        capture: Whether to capture stdout/stderr.

    Returns:
        CommandResult with output and metadata.
    """
    start = time.monotonic()
    try:
        result = subprocess.run(
            command,
            shell=shell,
            capture_output=capture,
            text=True,
            timeout=timeout,
        )
        duration = time.monotonic() - start
        return CommandResult(
            command=command if isinstance(command, str) else " ".join(command),
            returncode=result.returncode,
            stdout=result.stdout or "",
            stderr=result.stderr or "",
            duration=duration,
        )
    except subprocess.TimeoutExpired:
        duration = time.monotonic() - start
        return CommandResult(
            command=command if isinstance(command, str) else " ".join(command),
            returncode=-1,
            stdout="",
            stderr=f"Command timed out after {timeout}s",
            duration=duration,
        )
    except FileNotFoundError:
        duration = time.monotonic() - start
        cmd_str = command if isinstance(command, str) else command[0]
        return CommandResult(
            command=cmd_str,
            returncode=-2,
            stdout="",
            stderr=f"Command not found: {cmd_str}",
            duration=duration,
        )
    except OSError as e:
        duration = time.monotonic() - start
        return CommandResult(
            command=command if isinstance(command, str) else " ".join(command),
            returncode=-3,
            stdout="",
            stderr=str(e),
            duration=duration,
        )


def run_background(command: str) -> subprocess.Popen:
    """Run a command in the background.

    Returns:
        Popen object for the background process.
    """
    return subprocess.Popen(
        command,
        shell=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
