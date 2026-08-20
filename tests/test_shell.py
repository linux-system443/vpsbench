"""Unit tests for shell command utilities."""

import pytest
from vpsbench.utils.shell import run_command, CommandResult


class TestRunCommand:
    """Tests for command execution."""

    def test_successful_command(self):
        result = run_command("echo hello", timeout=5)
        assert result.success is True
        assert result.output == "hello"
        assert result.returncode == 0
        assert result.duration >= 0

    def test_failed_command(self):
        result = run_command("false", timeout=5)
        assert result.success is False
        assert result.returncode != 0

    def test_command_not_found(self):
        result = run_command("nonexistent_command_xyz_12345", timeout=5)
        assert result.success is False
        # Return code can be -2 (FileNotFoundError) or 127 (shell "not found")
        assert result.returncode in (-2, 127)

    def test_timeout(self):
        result = run_command("sleep 10", timeout=1)
        assert result.success is False
        assert "timed out" in result.error.lower()

    def test_output_stripped(self):
        result = run_command("echo '  hello  '", timeout=5)
        assert result.output == "hello"

    def test_stderr_captured(self):
        result = run_command("bash -c 'echo error >&2'", timeout=5)
        assert "error" in result.error

    def test_duration_recorded(self):
        result = run_command("sleep 0.1", timeout=5)
        assert result.duration >= 0.05


class TestCommandResult:
    """Tests for CommandResult dataclass."""

    def test_success_property(self):
        result = CommandResult("test", 0, "out", "err", 0.1)
        assert result.success is True

    def test_failure_property(self):
        result = CommandResult("test", 1, "out", "err", 0.1)
        assert result.success is False

    def test_output_property(self):
        result = CommandResult("test", 0, "  hello  \n", "", 0.1)
        assert result.output == "hello"

    def test_error_property(self):
        result = CommandResult("test", 1, "", "  error  \n", 0.1)
        assert result.error == "error"
