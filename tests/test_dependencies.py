"""Unit tests for dependency detection."""

import pytest
from vpsbench.utils.dependencies import DependencyChecker, DependencyStatus, KNOWN_DEPENDENCIES


class TestDependencyChecker:
    """Tests for dependency checker."""

    def test_checker_initializes(self):
        checker = DependencyChecker()
        assert len(checker.dependencies) > 0

    def test_has_known_dependencies(self):
        checker = DependencyChecker()
        for name in KNOWN_DEPENDENCIES:
            assert name in checker.dependencies

    def test_ping_is_available(self):
        """ping should be available on most Linux systems."""
        checker = DependencyChecker()
        assert checker.is_available("ping") is True

    def test_is_available_returns_false_for_missing(self):
        checker = DependencyChecker()
        assert checker.is_available("nonexistent_tool_xyz") is False

    def test_get_returns_dependency(self):
        checker = DependencyChecker()
        dep = checker.get("ping")
        assert dep is not None
        assert dep.name == "ping"

    def test_get_returns_none_for_missing(self):
        checker = DependencyChecker()
        dep = checker.get("nonexistent_tool_xyz")
        assert dep is None

    def test_missing_required(self):
        """Should identify missing required dependencies."""
        checker = DependencyChecker()
        missing = checker.get_missing_required()
        # On a clean system, fio and sysbench might be missing
        # Just verify the method works
        assert isinstance(missing, list)

    def test_missing_optional(self):
        """Should identify missing optional dependencies."""
        checker = DependencyChecker()
        missing = checker.get_missing_optional()
        assert isinstance(missing, list)

    def test_report_generation(self):
        checker = DependencyChecker()
        report = checker.report()
        assert "Dependency Status:" in report
        assert "ping" in report

    def test_dependency_status_enum(self):
        assert DependencyStatus.AVAILABLE.value == "available"
        assert DependencyStatus.MISSING.value == "missing"
        assert DependencyStatus.OPTIONAL_MISSING.value == "optional_missing"
