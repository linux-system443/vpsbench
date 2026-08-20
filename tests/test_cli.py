"""Unit tests for CLI argument parsing."""

import pytest
from vpsbench.cli import parse_args


class TestParseArgs:
    """Tests for argument parsing."""

    def test_default_command(self):
        args = parse_args([])
        assert args.command == "full"

    def test_quick_command(self):
        args = parse_args(["quick"])
        assert args.command == "quick"

    def test_cpu_command(self):
        args = parse_args(["cpu"])
        assert args.command == "cpu"

    def test_memory_command(self):
        args = parse_args(["memory"])
        assert args.command == "memory"

    def test_disk_command(self):
        args = parse_args(["disk"])
        assert args.command == "disk"

    def test_network_command(self):
        args = parse_args(["network"])
        assert args.command == "network"

    def test_docker_command(self):
        args = parse_args(["docker"])
        assert args.command == "docker"

    def test_minecraft_command(self):
        args = parse_args(["minecraft"])
        assert args.command == "minecraft"

    def test_profile_flag(self):
        args = parse_args(["--profile", "minecraft"])
        assert args.profile == "minecraft"

    def test_default_profile(self):
        args = parse_args([])
        assert args.profile == "gaming"

    def test_json_flag(self):
        args = parse_args(["--json", "results.json"])
        assert args.json == "results.json"

    def test_config_flag(self):
        args = parse_args(["--config", "myconfig.yaml"])
        assert args.config == "myconfig.yaml"

    def test_verbose_flag(self):
        args = parse_args(["--verbose"])
        assert args.verbose is True

    def test_default_verbose(self):
        args = parse_args([])
        assert args.verbose is False

    def test_version_flag(self):
        with pytest.raises(SystemExit) as exc_info:
            parse_args(["--version"])
        assert exc_info.value.code == 0
