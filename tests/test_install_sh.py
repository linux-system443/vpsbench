"""Tests for install.sh — validates structure, syntax, and safety."""

import os
import re
import stat
import subprocess

import pytest

INSTALL_SH = os.path.join(os.path.dirname(__file__), "..", "install.sh")


# ── Helpers ──────────────────────────────────────────────────────────────────

def _read_install_sh() -> str:
    """Read the install.sh file content."""
    with open(INSTALL_SH, "r") as f:
        return f.read()


# ── Basic file checks ──────────────────────────────────────────────────────

class TestInstallShFile:
    """Test that install.sh exists and has correct properties."""

    def test_file_exists(self):
        assert os.path.isfile(INSTALL_SH), f"{INSTALL_SH} does not exist"

    def test_is_executable(self):
        st = os.stat(INSTALL_SH)
        assert st.st_mode & stat.S_IXUSR, "install.sh is not executable"

    def test_has_shebang(self):
        content = _read_install_sh()
        assert content.startswith("#!/usr/bin/env bash"), \
            "install.sh must start with #!/usr/bin/env bash"

    def test_has_set_euo_pipefail(self):
        content = _read_install_sh()
        assert "set -euo pipefail" in content, \
            "install.sh must use 'set -euo pipefail'"


# ── Bash syntax check ──────────────────────────────────────────────────────

class TestBashSyntax:
    """Test that install.sh has valid bash syntax."""

    def test_bash_syntax_check(self):
        result = subprocess.run(
            ["bash", "-n", INSTALL_SH],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, \
            f"bash -n install.sh failed:\n{result.stderr}"


# ── Security checks ─────────────────────────────────────────────────────────

class TestSecurity:
    """Test that install.sh is safe and doesn't contain hardcoded VPS-specific paths."""

    def test_no_hardcoded_usernames(self):
        """No VPS-specific usernames should be hardcoded."""
        content = _read_install_sh()
        # Exclude known safe patterns
        usernames_to_check = ["salib", "admin", "ubuntu", "root"]
        for username in usernames_to_check:
            # Check if username appears in a path context
            pattern = rf"/home/{username}"
            matches = re.findall(pattern, content)
            assert len(matches) == 0, \
                f"Found hardcoded path /home/{username} in install.sh"

    def test_no_hardcoded_ips(self):
        """No VPS-specific IPs should be hardcoded (except example ranges)."""
        content = _read_install_sh()
        # Match private IPs that look VPS-specific (not in comments/docs)
        lines = content.split("\n")
        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            # Look for hardcoded IPs (not in URL context)
            ip_pattern = r'\b(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\b'
            for match in re.finditer(ip_pattern, stripped):
                ip = match.group(1)
                # Allow localhost and common IPs
                if ip in ("127.0.0.1", "0.0.0.0", "255.255.255.255"):
                    continue
                # Allow IPs in URL context
                if "http" in stripped or "github.com" in stripped:
                    continue
                pytest.fail(
                    f"Line {lines.index(line)+1}: Found potentially hardcoded IP: {ip}"
                )

    def test_no_hardcoded_vps_paths(self):
        """No VPS-specific paths should be hardcoded."""
        content = _read_install_sh()
        vps_patterns = [
            r"/home/[a-zA-Z]+/.*(?:\.ssh|\.bashrc|\.profile)",
            r"/var/www/",
            r"/srv/",
        ]
        for pattern in vps_patterns:
            matches = re.findall(pattern, content)
            assert len(matches) == 0, \
                f"Found potentially hardcoded VPS path matching {pattern}: {matches}"

    def test_no_eval_usage(self):
        """No eval command should be used."""
        content = _read_install_sh()
        # Check for eval usage (not in comments)
        lines = content.split("\n")
        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert "eval " not in stripped, \
                f"Line {line_no}: eval found in install.sh (security risk)"

    def test_no_curl_pipe_bash_in_script(self):
        """The script should not curl and pipe arbitrary URLs to bash."""
        content = _read_install_sh()
        lines = content.split("\n")
        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert "curl.*|.*bash" not in stripped, \
                f"Line {line_no}: curl pipe to bash found (security risk)"

    def test_no_wget_pipe_bash(self):
        """The script should not wget and pipe to bash."""
        content = _read_install_sh()
        lines = content.split("\n")
        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            assert "wget.*|.*bash" not in stripped, \
                f"Line {line_no}: wget pipe to bash found (security risk)"


# ── Content requirements ────────────────────────────────────────────────────

class TestContentRequirements:
    """Test that install.sh contains all required functionality."""

    def test_detects_linux(self):
        content = _read_install_sh()
        assert "Linux" in content, "install.sh must check for Linux platform"

    def test_detects_package_managers(self):
        """Must detect apt, dnf, yum, and pacman."""
        content = _read_install_sh()
        assert "apt-get" in content or "apt " in content, \
            "install.sh must support apt package manager"
        assert "dnf" in content, \
            "install.sh must support dnf package manager"
        assert "yum" in content, \
            "install.sh must support yum package manager"
        assert "pacman" in content, \
            "install.sh must support pacman package manager"

    def test_installs_required_deps(self):
        """Must install fio, sysbench, iputils/ping, python3, git."""
        content = _read_install_sh()
        for dep in ["fio", "sysbench", "ping", "python3", "git"]:
            assert dep in content, \
                f"install.sh must install dependency: {dep}"

    def test_creates_venv(self):
        """Must create a virtual environment."""
        content = _read_install_sh()
        assert "venv" in content, "install.sh must create a virtual environment"
        assert "-m venv" in content, \
            "install.sh must use 'python -m venv' to create virtual environment"

    def test_creates_global_command(self):
        """Must create a global vpsbench command."""
        content = _read_install_sh()
        assert "/usr/local/bin/vpsbench" in content, \
            "install.sh must create /usr/local/bin/vpsbench symlink"
        assert "ln -sf" in content, \
            "install.sh must use ln -sf for global command"

    def test_checks_existing_installation(self):
        """Must handle re-running safely."""
        content = _read_install_sh()
        # Should check if already installed
        assert "pull" in content or "existing" in content.lower(), \
            "install.sh must handle re-running (check for existing installation)"

    def test_shows_version_after_install(self):
        """Must verify installation with --version."""
        content = _read_install_sh()
        assert "--version" in content, \
            "install.sh must verify installation with --version"

    def test_has_sudo_handling(self):
        """Must handle sudo/root correctly."""
        content = _read_install_sh()
        assert "sudo" in content, \
            "install.sh must handle sudo"
        assert "EUID" in content or "root" in content.lower(), \
            "install.sh must detect root/sudo"

    def test_uses_github_repo(self):
        """Must clone from GitHub."""
        content = _read_install_sh()
        assert "github.com" in content, \
            "install.sh must reference GitHub repository"
        assert "linux-system443/vpsbench" in content or "git clone" in content, \
            "install.sh must clone the VPSBench repository"

    def test_does_not_force_optional_deps(self):
        """Must NOT force install optional deps like Docker, stress-ng, mtr, iperf3."""
        content = _read_install_sh()
        # Find lines that install packages (excluding comments)
        lines = content.split("\n")
        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            # Check if optional deps are being force-installed
            for optional_dep in ["docker", "stress-ng", "mtr", "iperf3"]:
                if f'install.*{optional_dep}' in stripped or f'pkg install.*{optional_dep}' in stripped:
                    pytest.fail(
                        f"Line {line_no}: Optional dependency {optional_dep} "
                        f"should not be force-installed"
                    )

    def test_has_clear_output_messages(self):
        """Must provide clear terminal output."""
        content = _read_install_sh()
        # Check for installation status messages
        assert "[INFO]" in content or "info " in content, \
            "install.sh must have info messages"
        assert "[OK]" in content or "success " in content or "[SUCCESS]" in content, \
            "install.sh must have success messages"

    def test_install_dir_not_vps_specific(self):
        """Installation directory should not be VPS-specific."""
        content = _read_install_sh()
        # Should use /opt/vpsbench or similar system path
        assert "/opt/vpsbench" in content or "/usr/local/vpsbench" in content, \
            "install.sh should use a system-wide install directory"

    def test_no_auto_benchmark(self):
        """Must NOT run a benchmark during installation."""
        import re
        content = _read_install_sh()
        # Benchmark subcommands that vpsbench accepts
        bench_cmds = {
            "quick", "full", "cpu", "memory", "disk",
            "network", "docker", "minecraft", "contention",
        }
        lines = content.split("\n")
        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            # Look for actual command invocations: lines starting with
            # 'vpsbench' or containing 'vpsbench' after a pipe/semicolon
            # that have a benchmark subcommand as an argument.
            # Exclude: variable assignments, function defs, URLs, echo/printf.
            if "vpsbench" not in stripped:
                continue
            # Skip variable assignments (VARIABLE=vpsbench...)
            if re.match(r'^[A-Z_]+=".*vpsbench', stripped):
                continue
            # Skip function definitions
            if stripped.startswith("function ") or stripped.endswith("() {"):
                continue
            # Skip echo/printf lines
            if stripped.startswith("echo") or stripped.startswith("printf"):
                continue
            # Skip lines that are just part of a larger string (in quotes)
            if stripped.startswith('"') and stripped.endswith('"'):
                continue
            # Check for command invocation: vpsbench followed by a benchmark subcommand
            match = re.search(r'\bvpsbench\b\s+(\S+)', stripped)
            if match:
                first_arg = match.group(1)
                if first_arg in bench_cmds:
                    pytest.fail(
                        f"Line {line_no}: vpsbench is invoked with benchmark "
                        f"command '{first_arg}' during installation: {stripped}"
                    )


# ── Variable quoting ────────────────────────────────────────────────────────

class TestVariableQuoting:
    """Test that variables are properly quoted."""

    def test_variables_are_quoted(self):
        """Variables in critical paths should be quoted."""
        content = _read_install_sh()
        # Check that key variables use quotes
        assert '"${INSTALL_DIR}"' in content or '"${INSTALL_DIR}/' in content, \
            "INSTALL_DIR variable should be quoted"
        assert '"${VENV_DIR}"' in content or '"${VENV_DIR}/' in content, \
            "VENV_DIR variable should be quoted"


# ── Function structure ──────────────────────────────────────────────────────

class TestFunctionStructure:
    """Test that install.sh has proper function structure."""

    def test_has_main_function(self):
        content = _read_install_sh()
        assert "main()" in content, "install.sh must have a main() function"

    def test_main_is_called(self):
        content = _read_install_sh()
        assert 'main "$@"' in content, \
            "install.sh must call main with arguments"

    def test_has_platform_check(self):
        content = _read_install_sh()
        assert "uname" in content or "Linux" in content, \
            "install.sh must check platform"

    def test_has_python_check(self):
        content = _read_install_sh()
        assert "python" in content.lower(), \
            "install.sh must check for Python"

    def test_does_not_modify_benchmark(self):
        """install.sh should not modify benchmark code."""
        content = _read_install_sh()
        # Should only clone and install, not edit benchmark files
        # Use word-boundary check: 'sed' as a standalone command, not substring of 'passed'
        lines = content.split("\n")
        for line_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            # Check for 'sed' used as a command (word boundary)
            import re
            if re.search(r'\bsed\b', stripped):
                pytest.fail(
                    f"Line {line_no}: 'sed' found in install.sh "
                    f"(should not modify benchmark files): {stripped}"
                )
        assert "python -c" not in content or "generate_config" in content, \
            "install.sh should not run arbitrary Python code"
