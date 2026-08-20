"""Unit tests for the scoring system."""

import pytest
from vpsbench.scoring import (
    ScoreWeights,
    classify_score,
    calculate_overall_score,
    format_score_breakdown,
    PROFILES,
    CLASSIFICATIONS,
)


class TestClassifyScore:
    """Tests for score classification."""

    def test_excellent(self):
        assert classify_score(95) == "EXCELLENT"
        assert classify_score(90) == "EXCELLENT"
        assert classify_score(100) == "EXCELLENT"

    def test_very_good(self):
        assert classify_score(85) == "VERY GOOD"
        assert classify_score(80) == "VERY GOOD"

    def test_good(self):
        assert classify_score(75) == "GOOD"
        assert classify_score(70) == "GOOD"

    def test_average(self):
        assert classify_score(65) == "AVERAGE"
        assert classify_score(60) == "AVERAGE"

    def test_poor(self):
        assert classify_score(50) == "POOR"
        assert classify_score(0) == "POOR"

    def test_boundary_values(self):
        """Test exact boundary values."""
        assert classify_score(89) == "VERY GOOD"
        assert classify_score(79) == "GOOD"
        assert classify_score(59) == "POOR"


class TestScoreWeights:
    """Tests for score weights."""

    def test_normalized_weights_sum_to_one(self):
        weights = ScoreWeights()
        normalized = weights.normalized()
        total = sum(normalized.values())
        assert abs(total - 1.0) < 0.001

    def test_zero_weights(self):
        weights = ScoreWeights(cpu=0, memory=0, disk=0, network=0,
                               docker=0, minecraft=0)
        normalized = weights.normalized()
        assert all(v == 0 for v in normalized.values())

    def test_custom_weights(self):
        # Only cpu and memory set, others default to 0
        weights = ScoreWeights(cpu=0.5, memory=0.5, disk=0, network=0, docker=0, minecraft=0)
        normalized = weights.normalized()
        assert abs(normalized["cpu"] - 0.5) < 0.001
        assert abs(normalized["memory"] - 0.5) < 0.001


class TestCalculateOverallScore:
    """Tests for overall score calculation."""

    def test_perfect_scores(self):
        scores = {
            "cpu": 100, "memory": 100, "disk": 100,
            "network": 100, "docker": 100, "minecraft": 100,
        }
        overall, classification, _ = calculate_overall_score(scores, "gaming")
        assert overall == 100
        assert classification == "EXCELLENT"

    def test_zero_scores(self):
        scores = {
            "cpu": 0, "memory": 0, "disk": 0,
            "network": 0, "docker": 0, "minecraft": 0,
        }
        overall, classification, _ = calculate_overall_score(scores, "gaming")
        assert overall == 0
        assert classification == "POOR"

    def test_mixed_scores(self):
        scores = {
            "cpu": 90, "memory": 80, "disk": 70,
            "network": 95, "docker": 96, "minecraft": 90,
        }
        overall, classification, _ = calculate_overall_score(scores, "gaming")
        assert 80 <= overall <= 95
        assert classification in ("VERY GOOD", "EXCELLENT")

    def test_missing_categories(self):
        scores = {"cpu": 90, "memory": 80}
        overall, _, _ = calculate_overall_score(scores, "gaming")
        assert 0 <= overall <= 100

    def test_unknown_profile_uses_gaming(self):
        scores = {"cpu": 100}
        overall, _, _ = calculate_overall_score(scores, "nonexistent")
        assert 0 <= overall <= 100


class TestProfiles:
    """Tests for predefined profiles."""

    def test_gaming_profile_exists(self):
        assert "gaming" in PROFILES

    def test_minecraft_profile_exists(self):
        assert "minecraft" in PROFILES

    def test_general_profile_exists(self):
        assert "general" in PROFILES

    def test_gaming_weights_sum_to_one(self):
        normalized = PROFILES["gaming"].normalized()
        assert abs(sum(normalized.values()) - 1.0) < 0.001

    def test_minecraft_emphasizes_minecraft(self):
        """Minecraft profile should weight minecraft higher than gaming."""
        gaming = PROFILES["gaming"].normalized()
        minecraft = PROFILES["minecraft"].normalized()
        assert minecraft["minecraft"] > gaming["minecraft"]


class TestFormatScoreBreakdown:
    """Tests for score breakdown formatting."""

    def test_output_contains_all_categories(self):
        scores = {
            "cpu": 90, "memory": 80, "disk": 70,
            "network": 95, "docker": 96, "minecraft": 90,
        }
        output = format_score_breakdown(scores, "gaming")
        assert "CPU" in output
        assert "Memory" in output
        assert "Disk" in output
        assert "Network" in output
        assert "Overall" in output

    def test_output_contains_classification(self):
        scores = {"cpu": 90, "memory": 90, "disk": 90,
                  "network": 90, "docker": 90, "minecraft": 90}
        output = format_score_breakdown(scores, "gaming")
        assert "EXCELLENT" in output or "VERY GOOD" in output

    def test_partial_score_indicator(self):
        scores = {"cpu": 80}
        output = format_score_breakdown(scores, "gaming", total_benchmarks=6, completed_benchmarks=1)
        assert "Partial" in output
        assert "1/6" in output

    def test_complete_score_indicator(self):
        scores = {"cpu": 80, "memory": 70, "disk": 90, "network": 85, "docker": 75, "minecraft": 60}
        output = format_score_breakdown(scores, "gaming", total_benchmarks=6, completed_benchmarks=6)
        assert "Complete" in output
        assert "6/6" in output
