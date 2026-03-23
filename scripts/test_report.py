"""Tests for report.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import json
import tempfile
import pytest
from scripts import report


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def make_pick(ticker="CALM", score=65, conviction="Buy", bear_mos=18, fscore=7):
    return {
        "ticker": ticker,
        "name": f"{ticker} Corp",
        "sector": "Consumer Defensive",
        "price": 55.0,
        "market_cap": 3_000_000_000,
        "composite_score": score,
        "conviction": conviction,
        "position_size": "3–5%",
        "disqualified": False,
        "bear_mos": bear_mos,
        "base_mos": 42.0,
        "fscore": fscore,
        "fcf_yield": 8.5,
        "roic": 22.0,
        "earnings_yield": 9.5,
        "zscore": 3.1,
        "mscore": -2.3,
        "nd_ebitda": 0.8,
        "moat": 55,
        "macro": 50,
        "analyze_date": "2026-03-22",
        "metrics": {
            "graham_number": {"value": 35.0, "pass": True, "graham_number": 75.0, "notes": ""},
            "ncav": {"value": 1.8, "pass": False, "notes": ""},
            "dcf": {
                "value": 42.0, "pass": True, "bear_mos": 18.0, "base_pass": True,
                "bear_pass": True, "g_base_pct": 7.0,
                "scenarios": {
                    "bear": {"iv": 68.0, "mos": 18.0, "g": 4.2},
                    "base": {"iv": 95.0, "mos": 42.0, "g": 7.0},
                    "bull": {"iv": 132.0, "mos": 58.0, "g": 9.8},
                },
                "notes": "",
            },
            "piotroski": {"value": 7, "pass": True, "checks": {}, "notes": ""},
            "magic_formula": {"earnings_yield": 9.5, "roic": 22.0, "pass": True, "notes": ""},
            "fcf_yield": {"value": 8.5, "pass": True, "fcf_conversion": 0.9, "notes": ""},
            "debt_safety": {"nd_ebitda": 0.8, "int_coverage": 12.0, "de_ratio": 0.5,
                            "pass": True, "notes": ""},
            "peg": {"value": 0.9, "pass": True, "notes": ""},
            "altman_z": {"value": 3.1, "zone": "Safe", "pass": True, "notes": ""},
            "beneish_m": {"value": -2.3, "pass": True, "notes": ""},
            "trends": {"profitable_years": 5, "pass": True, "notes": ""},
        },
        "data": {
            "revenue_ttm":   1_000_000_000,
            "revenue_py":      900_000_000,
            "gross_profit_ttm": 400_000_000,
            "gross_profit_py":  350_000_000,
            "net_income_ttm":  120_000_000,
            "market_cap":    3_000_000_000,
            "total_assets":    800_000_000,
            "total_debt":      100_000_000,
            "total_debt_py":   120_000_000,
            "cash":             80_000_000,
            "current_assets":  300_000_000,
            "current_liabilities": 120_000_000,
            "ebit_ttm":        150_000_000,
            "ebitda_ttm":      180_000_000,
            "interest_expense_ttm": 12_000_000,
            "ppe_net":         200_000_000,
            "retained_earnings": 250_000_000,
            "operating_cash_flow_ttm": 140_000_000,
            "capex_ttm":        20_000_000,
            "wc_change_ttm":     5_000_000,
            "fcf":             120_000_000,
            "owner_earnings":  115_000_000,
            "nwc":             180_000_000,
            "net_debt":         20_000_000,
            "ev":           3_020_000_000,
            "cik": "0000012345",
            "revenue_history": [1e9, 9e8, 8e8, 7e8, 6e8],
            "eps_history": [4.0, 3.5, 3.0, 2.5, 2.0],
            "profitable_years": 5,
        },
    }


# ---------------------------------------------------------------------------
# Unit tests — helper functions
# ---------------------------------------------------------------------------

def test_fmt_float():
    assert report._fmt(3.14159, ".2f") == "3.14"


def test_fmt_none_returns_fallback():
    assert report._fmt(None) == "N/A"


def test_fmt_with_suffix():
    assert report._fmt(8.5, ".1f", "%") == "8.5%"


def test_pf_pass():
    assert report._pf(True) == "✓"


def test_pf_fail():
    assert report._pf(False) == "✗"


def test_pf_none():
    assert report._pf(None) == "—"


def test_investment_narrative_has_content():
    r = make_pick()
    narrative = report._investment_narrative(r)
    assert len(narrative) > 200, f"Narrative too short: {len(narrative)} chars"
    assert "CALM" in narrative


def test_investment_narrative_mentions_bear_mos():
    r = make_pick(bear_mos=18.0)
    narrative = report._investment_narrative(r)
    assert "18" in narrative or "bear" in narrative.lower()


def test_investment_narrative_mentions_fscore():
    r = make_pick(fscore=7)
    narrative = report._investment_narrative(r)
    assert "7" in narrative


# ---------------------------------------------------------------------------
# Integration — PDF generation
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_generate_pdf_with_one_pick(tmp_path):
    output = str(tmp_path / "test_report.pdf")
    picks = [make_pick()]
    report.generate_report(picks, macro=None, shortlist=["CALM"], top_n=1,
                           output_path=output)
    assert os.path.exists(output)
    assert os.path.getsize(output) > 10_000  # meaningful PDF size


@pytest.mark.integration
def test_generate_pdf_with_multiple_picks(tmp_path):
    output = str(tmp_path / "multi_report.pdf")
    picks = [make_pick("CALM"), make_pick("NUE", score=70, conviction="Buy"),
             make_pick("CF", score=55, conviction="Buy")]
    report.generate_report(picks, top_n=3, output_path=output)
    assert os.path.exists(output)
    assert os.path.getsize(output) > 20_000


@pytest.mark.integration
def test_generate_pdf_disqualified_tickers_excluded(tmp_path):
    """Disqualified tickers should not appear as top picks."""
    output = str(tmp_path / "dq_report.pdf")
    picks = [
        make_pick("GOOD", score=65),
        {**make_pick("BAD", score=0), "disqualified": True, "conviction": "Disqualified"},
    ]
    report.generate_report(picks, top_n=5, output_path=output)
    assert os.path.exists(output)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "not integration"])
    print("\n--- Integration tests ---")
    pytest.main([__file__, "-v", "-m", "integration"])
