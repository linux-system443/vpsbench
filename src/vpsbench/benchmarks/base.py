"""Base class for all benchmark modules."""

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class BenchmarkResult:
    """Result from a benchmark test."""
    name: str
    category: str
    metrics: dict[str, Any] = field(default_factory=dict)
    score: int = 0
    duration: float = 0.0
    status: str = "PASS"  # PASS, WARN, FAIL, SKIPPED
    error: str | None = None
    details: str = ""
    warnings: list[str] = field(default_factory=list)
    _benchmark: Any = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "category": self.category,
            "metrics": self.metrics,
            "score": self.score,
            "duration": self.duration,
            "status": self.status,
            "error": self.error,
            "details": self.details,
            "warnings": self.warnings,
        }

    def format_report(self) -> str:
        """Format result for terminal display."""
        if self._benchmark is not None and hasattr(self._benchmark, 'format_report'):
            return self._benchmark.format_report(self)
        return f"  {self.name}: score {self.score}/100"


class BaseBenchmark(ABC):
    """Base class for all benchmark implementations."""

    name: str = "base"
    category: str = "unknown"

    def __init__(self, config: Any = None, verbose: bool = False) -> None:
        self.config = config
        self.verbose = verbose
        self._start_time: float = 0
        self._results: list[BenchmarkResult] = []

    @abstractmethod
    def run(self) -> BenchmarkResult:
        """Run the benchmark and return results."""
        pass

    def is_available(self, dependencies: dict | None = None) -> bool:
        """Check if this benchmark can run (dependencies available)."""
        return True

    def _timer_start(self) -> None:
        """Start timing."""
        self._start_time = time.monotonic()

    def _timer_elapsed(self) -> float:
        """Get elapsed time since last timer start."""
        return time.monotonic() - self._start_time

    def _log(self, message: str) -> None:
        """Log a verbose message."""
        if self.verbose:
            print(f"  [{self.name}] {message}")

    def _format_report_line(self, key: str, value: str, indent: int = 2) -> str:
        """Format a report line with consistent alignment."""
        padding = " " * indent
        return f"{padding}{key:<24s} {value}"
