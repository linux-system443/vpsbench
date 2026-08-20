"""Terminal formatting and output utilities for VPSBench."""

import sys
from typing import Any


# ANSI color codes
class Colors:
    """ANSI color codes for terminal output."""
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    UNDERLINE = "\033[4m"

    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"

    BRIGHT_RED = "\033[91m"
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_YELLOW = "\033[93m"
    BRIGHT_BLUE = "\033[94m"
    BRIGHT_MAGENTA = "\033[95m"
    BRIGHT_CYAN = "\033[96m"
    BRIGHT_WHITE = "\033[97m"


def colorize(text: str, color: str, bold: bool = False) -> str:
    """Apply color to text for terminal output."""
    if not sys.stdout.isatty():
        return text
    prefix = Colors.BOLD if bold else ""
    return f"{prefix}{color}{text}{Colors.RESET}"


def header(text: str) -> str:
    """Format a header string."""
    return colorize(text, Colors.BRIGHT_CYAN, bold=True)


def section(text: str) -> str:
    """Format a section header."""
    return colorize(text, Colors.CYAN, bold=True)


def success(text: str) -> str:
    """Format success text."""
    return colorize(text, Colors.GREEN)


def warning(text: str) -> str:
    """Format warning text."""
    return colorize(text, Colors.YELLOW)


def error(text: str) -> str:
    """Format error text."""
    return colorize(text, Colors.RED)


def info(text: str) -> str:
    """Format info text."""
    return colorize(text, Colors.DIM)


def score_label(score: int) -> str:
    """Get a colored label for a score."""
    if score >= 90:
        return colorize(f"{score}/100", Colors.GREEN, bold=True)
    elif score >= 80:
        return colorize(f"{score}/100", Colors.BRIGHT_GREEN)
    elif score >= 70:
        return colorize(f"{score}/100", Colors.YELLOW)
    elif score >= 60:
        return colorize(f"{score}/100", Colors.BRIGHT_YELLOW)
    else:
        return colorize(f"{score}/100", Colors.RED)


def rating(score: int) -> str:
    """Get a rating label for a score."""
    if score >= 90:
        return colorize("EXCELLENT", Colors.GREEN, bold=True)
    elif score >= 80:
        return colorize("VERY GOOD", Colors.BRIGHT_GREEN, bold=True)
    elif score >= 70:
        return colorize("GOOD", Colors.YELLOW, bold=True)
    elif score >= 60:
        return colorize("AVERAGE", Colors.BRIGHT_YELLOW, bold=True)
    else:
        return colorize("POOR", Colors.RED, bold=True)


def pass_fail(status: str) -> str:
    """Format PASS/WARN/FAIL indicators."""
    if status == "PASS":
        return colorize("PASS", Colors.GREEN, bold=True)
    elif status == "WARN":
        return colorize("WARN", Colors.YELLOW, bold=True)
    elif status == "FAIL":
        return colorize("FAIL", Colors.RED, bold=True)
    return status


def separator() -> str:
    """Print a separator line."""
    return "─" * 50


def banner() -> str:
    """Print the VPSBench banner."""
    lines = [
        "",
        colorize("VPSBench", Colors.BRIGHT_CYAN, bold=True),
        colorize("Gaming VPS Performance Benchmark", Colors.DIM),
        colorize("Made by Salib Technologies", Colors.DIM),
        separator(),
        "",
    ]
    return "\n".join(lines)


def kv_line(key: str, value: Any, indent: int = 0) -> str:
    """Print a key-value line with alignment."""
    padding = " " * indent
    return f"{padding}{colorize(key, Colors.WHITE):<30s} {value}"


def print_table_row(columns: list[str], widths: list[int], indent: int = 0) -> str:
    """Format a table row."""
    padding = " " * indent
    parts = []
    for col, width in zip(columns, widths):
        parts.append(col.ljust(width))
    return padding + "  ".join(parts)


def format_duration(seconds: float) -> str:
    """Format a duration in human-readable form."""
    if seconds < 1:
        return f"{seconds*1000:.0f}ms"
    elif seconds < 60:
        return f"{seconds:.1f}s"
    elif seconds < 3600:
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{minutes}m {secs}s"
    else:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        return f"{hours}h {minutes}m"


def format_bytes(bytes_val: float, suffix: str = "B") -> str:
    """Format bytes in human-readable form."""
    for unit in ["", "K", "M", "G", "T"]:
        if abs(bytes_val) < 1024:
            return f"{bytes_val:.1f} {unit}{suffix}"
        bytes_val /= 1024
    return f"{bytes_val:.1f} P{suffix}"
