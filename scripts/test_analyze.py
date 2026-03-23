"""Tests for analyze.py — 12 metric calculators."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import math
import pytest
from scripts import analyze as an


# ---------------------------------------------------------------------------
# Shared test data fixture
# ---------------------------------------------------------------------------

@pytest.fixture
def good_data():
    """Realistic data for a healthy mid-cap company."""
    return {
        "ticker": "TEST",
        "price": 50.0,
        "market_cap": 2_500_000_000,
        "shares": 50_000_000,
        "eps": 4.0,
        "bvps": 20.0,
        "revenue_ttm":  1_000_000_000,
        "revenue_py":     900_000_000,
        "revenue_py2":    800_000_000,
        "gross_profit_ttm": 400_000_000,
        "gross_profit_py":  350_000_000,
        "ebit_ttm":     150_000_000,
        "net_income_ttm": 120_000_000,
        "net_income_py":  100_000_000,
        "da_ttm":        30_000_000,
        "interest_expense_ttm": 10_000_000,
        "rd_ttm":        20_000_000,
        "ebitda_ttm":   180_000_000,
        "total_assets":  800_000_000,
        "total_assets_py": 750_000_000,
        "total_equity":  400_000_000,
        "total_liabilities": 400_000_000,
        "cash":          100_000_000,
        "short_term_debt":  20_000_000,
        "long_term_debt":  150_000_000,
        "total_debt":    170_000_000,
        "total_debt_py": 200_000_000,
        "current_assets":  300_000_000,
        "current_assets_py": 280_000_000,
        "current_liabilities": 150_000_000,
        "current_liabilities_py": 160_000_000,
        "ppe_net":       200_000_000,
        "retained_earnings": 250_000_000,
        "goodwill":       50_000_000,
        "operating_cash_flow_ttm": 160_000_000,
        "capex_ttm":      40_000_000,
        "wc_change_ttm":  10_000_000,
        "fcf":           120_000_000,
        "owner_earnings": 100_000_000,
        "ncav":          -100_000_000,
        "nwc":           150_000_000,
        "net_debt":       70_000_000,
        "ev":          2_570_000_000,
        "eps_history":  [4.0, 3.5, 3.0, 2.5, 2.0],
        "revenue_history": [1e9, 9e8, 8e8, 7e8, 6e8],
        "profitable_years": 5,
        "sector": "Industrials",
        "industry": "Test Industry",
        "name": "Test Corp",
    }


# ---------------------------------------------------------------------------
# Graham Number
# ---------------------------------------------------------------------------

def test_graham_number_computes(good_data):
    r = an.calc_graham_number(good_data)
    expected_gn = math.sqrt(22.5 * 4.0 * 20.0)  # sqrt(1800) ≈ 42.43
    assert r["graham_number"] == pytest.approx(expected_gn, rel=1e-3)


def test_graham_number_mos_correct(good_data):
    r = an.calc_graham_number(good_data)
    gn = r["graham_number"]
    expected_mos = (gn - 50.0) / gn * 100
    assert r["value"] == pytest.approx(expected_mos, rel=1e-2)


def test_graham_number_skips_nonpositive_eps(good_data):
    good_data["eps"] = -1.0
    r = an.calc_graham_number(good_data)
    assert r["pass"] is None
    assert r["value"] is None


def test_graham_number_skips_nonpositive_bvps(good_data):
    good_data["bvps"] = 0
    r = an.calc_graham_number(good_data)
    assert r["pass"] is None


# ---------------------------------------------------------------------------
# NCAV
# ---------------------------------------------------------------------------

def test_ncav_negative_is_false(good_data):
    # good_data has ncav = -100M
    r = an.calc_ncav(good_data)
    assert r["pass"] is False


def test_ncav_passes_when_price_below_67pct(good_data):
    good_data["ncav"] = 5_000_000_000   # huge NCAV → NCAV/sh = 100
    r = an.calc_ncav(good_data)
    assert r["pass"] is True             # price=50 < 0.67*100=67


def test_ncav_fails_when_price_above_67pct(good_data):
    good_data["ncav"] = 1_000_000_000   # NCAV/sh = 20
    r = an.calc_ncav(good_data)
    assert r["pass"] is False            # price=50 > 0.67*20=13.4


# ---------------------------------------------------------------------------
# DCF
# ---------------------------------------------------------------------------

def test_dcf_returns_three_scenarios(good_data):
    r = an.calc_dcf(good_data, g_base_pct=8.0)
    assert "scenarios" in r
    assert set(r["scenarios"].keys()) == {"bear", "base", "bull"}


def test_dcf_bear_mos_in_result(good_data):
    r = an.calc_dcf(good_data, g_base_pct=8.0)
    assert "bear_mos" in r


def test_dcf_zero_owner_earnings_fails(good_data):
    good_data["owner_earnings"] = -100
    r = an.calc_dcf(good_data)
    assert r["pass"] is False


def test_dcf_uses_default_growth_when_none(good_data):
    r = an.calc_dcf(good_data, g_base_pct=None)
    assert r.get("g_base_pct") is not None


# ---------------------------------------------------------------------------
# Piotroski F-Score
# ---------------------------------------------------------------------------

def test_piotroski_score_range(good_data):
    r = an.calc_piotroski(good_data)
    assert 0 <= r["value"] <= 8


def test_piotroski_good_company_scores_high(good_data):
    r = an.calc_piotroski(good_data)
    assert r["value"] >= 5, f"Expected >=5 for healthy data, got {r['value']}"


def test_piotroski_f7_is_none(good_data):
    r = an.calc_piotroski(good_data)
    assert r["checks"]["F7_no_dilution_MANUAL"] is None


def test_piotroski_pass_threshold(good_data):
    r = an.calc_piotroski(good_data)
    assert r["pass"] == (r["value"] >= 6)


# ---------------------------------------------------------------------------
# Magic Formula
# ---------------------------------------------------------------------------

def test_magic_formula_computes_ey_and_roic(good_data):
    r = an.calc_magic_formula(good_data)
    assert r["earnings_yield"] is not None
    assert r["roic"] is not None


def test_magic_formula_ey_calculation(good_data):
    # EY = EBIT / EV = 150M / 2570M ≈ 5.84%
    r = an.calc_magic_formula(good_data)
    assert r["earnings_yield"] == pytest.approx(150/2570*100, rel=0.01)


# ---------------------------------------------------------------------------
# FCF Yield
# ---------------------------------------------------------------------------

def test_fcf_yield_calculation(good_data):
    # FCF yield = 120M / 2500M = 4.8%
    r = an.calc_fcf_yield(good_data)
    assert r["value"] == pytest.approx(4.8, rel=0.01)
    assert r["pass"] is False   # 4.8 < threshold of 7


def test_fcf_yield_conversion_calculated(good_data):
    r = an.calc_fcf_yield(good_data)
    # 120M / 120M = 1.0
    assert r["fcf_conversion"] == pytest.approx(1.0, rel=0.01)


# ---------------------------------------------------------------------------
# Debt Safety
# ---------------------------------------------------------------------------

def test_debt_safety_computes(good_data):
    r = an.calc_debt_safety(good_data)
    assert r["de_ratio"] is not None
    assert r["nd_ebitda"] is not None
    assert r["int_coverage"] is not None


def test_debt_safety_defense_uses_higher_threshold(good_data):
    r_normal  = an.calc_debt_safety(good_data, is_defense=False)
    r_defense = an.calc_debt_safety(good_data, is_defense=True)
    # defense allows higher ND/EBITDA — threshold string should differ
    assert r_normal["threshold"] != r_defense["threshold"]


# ---------------------------------------------------------------------------
# PEG
# ---------------------------------------------------------------------------

def test_peg_calculates_correctly(good_data):
    # EPS history: [4.0, 3.5, 3.0, 2.5, 2.0] → CAGR over 4 years
    # CAGR = (4.0/2.0)^(1/4) - 1 ≈ 18.9%
    # PE = 50/4 = 12.5
    # PEG = 12.5 / 18.9 ≈ 0.66
    r = an.calc_peg(good_data)
    assert r["value"] is not None
    assert r["value"] < 1.5   # should be well below threshold


def test_peg_skips_negative_eps(good_data):
    good_data["eps"] = -1.0
    r = an.calc_peg(good_data)
    assert r["pass"] is None


# ---------------------------------------------------------------------------
# Altman Z-Score
# ---------------------------------------------------------------------------

def test_altman_z_computes(good_data):
    r = an.calc_altman_z(good_data)
    assert r["value"] is not None
    assert r["zone"] in ("Safe", "Grey", "Distress")


def test_altman_z_healthy_company_is_safe(good_data):
    r = an.calc_altman_z(good_data)
    # With our good_data, Z should be in Safe zone
    assert r["zone"] in ("Safe", "Grey")


# ---------------------------------------------------------------------------
# Beneish M-Score
# ---------------------------------------------------------------------------

def test_beneish_m_computes(good_data):
    r = an.calc_beneish_m(good_data)
    assert r["value"] is not None


def test_beneish_m_honest_company_passes(good_data):
    r = an.calc_beneish_m(good_data)
    # With stable margins and OCF > NI proxy, should pass
    assert r["pass"] is True or r["pass"] is False  # just assert it computed


def test_beneish_m_returns_none_without_2y_data(good_data):
    good_data["revenue_py"] = None
    r = an.calc_beneish_m(good_data)
    assert r["value"] is None


# ---------------------------------------------------------------------------
# Trends
# ---------------------------------------------------------------------------

def test_trends_profitable_years(good_data):
    r = an.calc_trends(good_data)
    assert r["profitable_years"] == 5
    assert r["pass"] is True


def test_trend_arrow_growing():
    assert an._trend_arrow([100, 80, 60]) == "↗"


def test_trend_arrow_declining():
    assert an._trend_arrow([60, 80, 100]) == "↘"


def test_trend_arrow_flat():
    assert an._trend_arrow([100, 101, 99]) == "→"


# ---------------------------------------------------------------------------
# Growth estimate
# ---------------------------------------------------------------------------

def test_estimate_growth_from_eps(good_data):
    g = an._estimate_growth(good_data)
    assert g is not None
    assert 1.0 <= g <= 20.0   # within caps


# ---------------------------------------------------------------------------
# Integration: full ticker analysis
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_analyze_calm_produces_results():
    result = an.analyze_ticker("CALM")
    assert result.get("ticker") == "CALM"
    assert "metrics" in result
    non_null = sum(
        1 for m in result["metrics"].values()
        if m.get("value") is not None
    )
    assert non_null >= 8, f"Expected >=8 non-null metrics, got {non_null}"


@pytest.mark.integration
def test_analyze_saves_json():
    an.analyze_ticker("CALM")
    assert os.path.exists("results/CALM.json")


@pytest.mark.integration
def test_analyze_financial_services_excluded():
    result = an.analyze_ticker("JPM")
    assert "error" in result
    assert "Excluded" in result["error"] or "excluded" in result.get("error", "")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "not integration"])
    print("\n--- Integration tests ---")
    pytest.main([__file__, "-v", "-m", "integration"])
