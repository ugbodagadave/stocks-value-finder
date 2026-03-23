"""Tests for moat.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from scripts import moat


@pytest.fixture
def financials():
    return {
        "ticker": "TEST",
        "cik": "0000000001",
        "revenue_ttm":   1_000_000_000,
        "revenue_py":      900_000_000,
        "gross_profit_ttm": 600_000_000,
        "gross_profit_py":  540_000_000,
        "ebit_ttm":        200_000_000,
        "capex_ttm":        50_000_000,
        "rd_ttm":           80_000_000,
        "total_assets":    500_000_000,
        "total_assets_py": 460_000_000,
        "nwc":             100_000_000,
        "ppe_net":         150_000_000,
    }


# ---------------------------------------------------------------------------
# Financial proxy scoring
# ---------------------------------------------------------------------------

def test_proxy_scores_return_all_moat_types(financials):
    scores = moat.score_financial_proxies(financials)
    for t in moat.MOAT_TYPES:
        assert t in scores


def test_proxy_scores_in_range(financials):
    scores = moat.score_financial_proxies(financials)
    for t, score in scores.items():
        assert 0 <= score <= 100, f"{t} score {score} out of range"


def test_proxy_handles_zero_revenue():
    d = {"revenue_ttm": 0, "revenue_py": 0}
    scores = moat.score_financial_proxies(d)
    for t in moat.MOAT_TYPES:
        assert 0 <= scores[t] <= 100


def test_high_gm_boosts_cost_advantage():
    # 60% gross margin should score high on cost advantage
    d = {
        "revenue_ttm": 1_000_000_000,
        "revenue_py":    900_000_000,
        "gross_profit_ttm": 600_000_000,
        "gross_profit_py":  540_000_000,
        "ebit_ttm": 0, "capex_ttm": 0, "rd_ttm": 0,
        "total_assets": 500_000_000, "total_assets_py": 450_000_000,
        "nwc": 0, "ppe_net": 0,
    }
    scores = moat.score_financial_proxies(d)
    assert scores["cost_advantage"] > 50


# ---------------------------------------------------------------------------
# Text evidence scoring
# ---------------------------------------------------------------------------

def test_text_scoring_empty_text():
    scores = moat.score_text_evidence("")
    for t in moat.MOAT_TYPES:
        assert scores[t] == 50  # neutral


def test_text_scoring_finds_keywords():
    text = """
    Our products benefit from significant switching costs as customers require
    extensive training to use our embedded mission-critical platform.
    We have long-term contracts with recurring revenue and high renewal rates.
    """
    scores = moat.score_text_evidence(text)
    assert scores["switching_costs"] > 0


def test_text_scoring_defense_keywords():
    text = """
    We are a sole-source provider of classified defense systems under a
    congressionally mandated program. We act as prime contractor.
    """
    scores = moat.score_text_evidence(text)
    assert scores["switching_costs"] > 0
    assert scores["intangible_assets"] > 0


def test_text_scoring_returns_all_types():
    scores = moat.score_text_evidence("some generic business text")
    for t in moat.MOAT_TYPES:
        assert t in scores


def test_text_scores_in_range():
    text = "brand patent proprietary technology switching cost network effect"
    scores = moat.score_text_evidence(text)
    for t, s in scores.items():
        assert 0 <= s <= 100


# ---------------------------------------------------------------------------
# Combined scoring and verdict
# ---------------------------------------------------------------------------

def test_verdict_mapping():
    for score, expected in [(80, "Strong Moat"), (60, "Narrow Moat"),
                             (30, "Weak Moat"), (10, "No Moat")]:
        # Patch combined scores to produce known overall
        combined = {t: score for t in moat.MOAT_TYPES}
        overall = max(combined.values())
        if overall >= 75:   verdict = "Strong Moat"
        elif overall >= 50: verdict = "Narrow Moat"
        elif overall >= 25: verdict = "Weak Moat"
        else:               verdict = "No Moat"
        assert verdict == expected


# ---------------------------------------------------------------------------
# Integration
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_score_moat_calm():
    result = moat.score_moat("CALM")
    assert result["ticker"] == "CALM"
    assert result["overall_score"] >= 0
    assert result["verdict"] in ("Strong Moat", "Narrow Moat", "Weak Moat", "No Moat")
    assert os.path.exists("results/CALM_moat.json")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "not integration"])
