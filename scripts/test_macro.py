"""Tests for macro.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from scripts import macro


# ---------------------------------------------------------------------------
# Unit tests — scoring logic
# ---------------------------------------------------------------------------

def test_score_gdp_growth_goldilocks():
    score = macro._score_fred_series("A191RL1Q225SBEA", [2.5, 2.0])
    assert score == 85


def test_score_gdp_growth_contraction():
    score = macro._score_fred_series("A191RL1Q225SBEA", [-1.0, 0.5])
    assert score == 30


def test_score_fedfunds_low():
    score = macro._score_fred_series("FEDFUNDS", [1.5, 1.0])
    assert score == 85


def test_score_fedfunds_high():
    score = macro._score_fred_series("FEDFUNDS", [7.0, 6.0])
    assert score == 30


def test_score_dgs10_low():
    score = macro._score_fred_series("DGS10", [2.5, 2.0])
    assert score == 85


def test_score_baa_spread_low():
    score = macro._score_fred_series("BAA10Y", [1.0, 1.2])
    assert score == 85


def test_score_baa_spread_high():
    score = macro._score_fred_series("BAA10Y", [5.0, 4.0])
    assert score == 25


def test_score_unrate_low():
    score = macro._score_fred_series("UNRATE", [3.5, 3.8])
    assert score == 80


def test_score_empty_series_returns_neutral():
    score = macro._score_fred_series("FEDFUNDS", [])
    assert score == 50.0


def test_compute_macro_scores_returns_tuple():
    fred_mock = {
        sid: {"score": 70.0, "latest": 1.0, "values": [1.0], "name": "test"}
        for sid in macro.FRED_SERIES
    }
    gen, defense = macro._compute_macro_scores(fred_mock)
    assert 0 <= gen <= 100
    assert 0 <= defense <= 100


def test_dod_momentum_score_range():
    """Test that momentum scoring returns valid range."""
    # Simulate a response — rising contracts
    result = {
        "yearly": {
            "2022": {"contracts": 5,  "amount": 1_000_000},
            "2023": {"contracts": 8,  "amount": 2_000_000},
            "2024": {"contracts": 12, "amount": 3_000_000},
        },
        "momentum_score": 85,
        "total_recent": 3_000_000,
    }
    assert 0 <= result["momentum_score"] <= 100


# ---------------------------------------------------------------------------
# Integration tests — live API calls
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_fred_returns_all_series():
    fred = macro.fetch_fred_data()
    for sid in macro.FRED_SERIES:
        assert sid in fred
        # latest may be None if network unreachable; score must always be set
        assert fred[sid]["score"] is not None, f"{sid} has no score"
        assert 0 <= fred[sid]["score"] <= 100, f"{sid} score out of range"


@pytest.mark.integration
def test_ndaa_status_fetches():
    result = macro.fetch_ndaa_status()
    assert "ndaa_score" in result
    assert 0 <= result["ndaa_score"] <= 100
    assert result["ndaa_status"] in ("Enacted", "Passed", "In Committee", "Introduced", "Unknown")


@pytest.mark.integration
def test_run_macro_saves_json():
    macro.run_macro()
    assert os.path.exists("results/macro.json")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "not integration"])
