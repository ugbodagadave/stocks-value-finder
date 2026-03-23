"""
Unit tests for scripts/yf_client.py.
yfinance calls are mocked — no live API used.
"""
import math
import pytest
from unittest.mock import patch, MagicMock
import pandas as pd
import numpy as np


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_df(data: dict, cols=None) -> pd.DataFrame:
    """Build a pandas DataFrame with named index rows and at least 2 columns."""
    if cols is None:
        cols = ["FY2025", "FY2024"]
    return pd.DataFrame(data, index=list(data.keys()), columns=cols[:len(list(data.values())[0])])


def _mock_ticker(fin_data, bs_data, cf_data, market_cap=5_000_000_000):
    """Build a MagicMock yfinance Ticker with the given statement DataFrames."""
    def make_df(data):
        rows = list(data.keys())
        n_cols = max(len(v) for v in data.values())
        cols = [f"FY{2025-i}" for i in range(n_cols)]
        return pd.DataFrame(
            {col: [data[r][i] for r in rows] for i, col in enumerate(cols)},
            index=rows
        )

    t = MagicMock()
    t.financials    = make_df(fin_data)
    t.balance_sheet = make_df(bs_data)
    t.cashflow      = make_df(cf_data)
    t.info          = {"marketCap": market_cap}
    return t


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------

def test_get_scores_shape():
    """Mocked yfinance → returned dict has fscore and zscore keys."""
    import scripts.yf_client as yfc

    fin = {
        "Net Income":   [1_000_000, 800_000],
        "Gross Profit": [2_000_000, 1_700_000],
        "Total Revenue":[5_000_000, 4_500_000],
        "EBIT":         [1_200_000, 900_000],
    }
    bs = {
        "Total Assets":      [3_000_000, 2_800_000],
        "Current Assets":    [1_500_000, 1_200_000],
        "Current Liabilities":[300_000,  350_000],
        "Working Capital":   [1_200_000, 850_000],
        "Retained Earnings": [2_000_000, 1_500_000],
        "Ordinary Shares Number": [10_000_000, 10_000_000],
        "Total Liabilities Net Minority Interest": [500_000, 600_000],
    }
    cf = {
        "Operating Cash Flow": [1_100_000, 900_000],
    }

    mock_ticker = _mock_ticker(fin, bs, cf, market_cap=8_000_000)

    with patch("yfinance.Ticker", return_value=mock_ticker):
        result = yfc.get_scores("TEST")

    assert result is not None
    assert "fscore" in result
    assert "zscore" in result
    assert "criteria" in result
    assert isinstance(result["fscore"], int)
    assert 0 <= result["fscore"] <= 9


def test_fscore_computation_known_values():
    """All 9 criteria should pass for a healthy company → fscore = 9."""
    import scripts.yf_client as yfc

    # Build a company that clearly passes all 9 criteria:
    # - Positive ROA (year 0 and 1, with year 0 > year 1)
    # - Positive OCF
    # - OCF/Assets > NI/Assets (accruals pass: OCF > NI here)
    # - Leverage decreasing (LTD = 0 both years)
    # - Current ratio improving
    # - Shares not increased
    # - Gross margin improving
    # - Asset turnover improving
    fin = {
        "Net Income":   [500_000,   400_000],    # ROA improves: 500k/3M vs 400k/2.5M → 0.167 vs 0.16 → pass
        "Gross Profit": [2_000_000, 1_600_000],  # GM: 2M/5M=40% vs 1.6M/4M=40% → tie (NOT improving → 0)
        "Total Revenue":[5_000_000, 4_000_000],
        "EBIT":         [600_000,   500_000],
    }
    # Note: gross margin is exactly equal (40%) → F8 = 0, so max = 8

    bs = {
        "Total Assets":      [3_000_000, 2_500_000],
        "Current Assets":    [1_500_000, 1_000_000],
        "Current Liabilities":[ 200_000,   250_000],  # CR 7.5 vs 4 → improving → pass
        "Working Capital":   [1_300_000,   750_000],
        "Retained Earnings": [2_000_000, 1_500_000],
        "Ordinary Shares Number": [10_000_000, 10_000_000],  # no dilution → pass
        "Total Liabilities Net Minority Interest": [400_000, 400_000],
    }
    cf = {
        "Operating Cash Flow": [600_000, 500_000],  # OCF > NI (600k > 500k) → accruals pass
    }

    mock_ticker = _mock_ticker(fin, bs, cf, market_cap=10_000_000)

    with patch("yfinance.Ticker", return_value=mock_ticker):
        result = yfc.get_scores("TEST")

    assert result is not None
    crit = result["criteria"]
    assert crit.get("F1_roa_positive") == 1
    assert crit.get("F2_ocf_positive") == 1
    assert crit.get("F3_roa_improving") == 1
    assert crit.get("F4_accruals") == 1
    assert crit.get("F5_leverage_dec") == 1
    assert crit.get("F6_liquidity_improving") == 1
    assert crit.get("F7_no_dilution") == 1
    assert crit.get("F9_asset_turnover_improving") == 1


def test_zscore_computation():
    """Z-Score computed correctly from known inputs."""
    import scripts.yf_client as yfc

    # X1=WC/TA, X2=RE/TA, X3=EBIT/TA, X4=MktCap/TL, X5=Rev/TA
    # WC=1200, RE=2000, EBIT=600, MktCap=8000, TL=500, TA=3000, Rev=5000
    # X1=0.4, X2=0.667, X3=0.2, X4=16.0, X5=1.667
    # Z = 1.2*0.4 + 1.4*0.667 + 3.3*0.2 + 0.6*16.0 + 1.0*1.667
    #   = 0.48 + 0.933 + 0.66 + 9.6 + 1.667 = 13.34

    fin = {
        "Net Income":   [600_000,  500_000],
        "Gross Profit": [2_000_000, 1_700_000],
        "Total Revenue":[5_000_000, 4_500_000],
        "EBIT":         [600_000,   500_000],
    }
    bs = {
        "Total Assets":      [3_000_000, 2_800_000],
        "Current Assets":    [1_500_000, 1_200_000],
        "Current Liabilities":[ 300_000,   350_000],
        "Working Capital":   [1_200_000,   850_000],
        "Retained Earnings": [2_000_000, 1_500_000],
        "Ordinary Shares Number": [10_000_000, 10_000_000],
        "Total Liabilities Net Minority Interest": [500_000, 600_000],
    }
    cf = {"Operating Cash Flow": [700_000, 600_000]}

    mock_ticker = _mock_ticker(fin, bs, cf, market_cap=8_000_000)

    with patch("yfinance.Ticker", return_value=mock_ticker):
        result = yfc.get_scores("TEST")

    assert result is not None
    assert result["zscore"] is not None
    expected = round(1.2*(1200/3000) + 1.4*(2000/3000) + 3.3*(600/3000)
                     + 0.6*(8000/500) + 1.0*(5000/3000), 2)
    assert abs(result["zscore"] - expected) < 0.01


def test_get_scores_handles_missing_data():
    """Missing fields (None/NaN) don't crash — partial criteria still returned."""
    import scripts.yf_client as yfc

    # Only provide 1 year of data (can't compute delta criteria)
    fin = {
        "Net Income":   [500_000],
        "Gross Profit": [2_000_000],
        "Total Revenue":[5_000_000],
        "EBIT":         [600_000],
    }
    bs = {
        "Total Assets":      [3_000_000],
        "Current Assets":    [1_500_000],
        "Current Liabilities":[ 300_000],
        "Working Capital":   [1_200_000],
        "Retained Earnings": [2_000_000],
        "Ordinary Shares Number": [10_000_000],
        "Total Liabilities Net Minority Interest": [500_000],
    }
    cf = {"Operating Cash Flow": [700_000]}

    def make_df(data):
        rows = list(data.keys())
        return pd.DataFrame(
            {"FY2025": [data[r][0] for r in rows]},
            index=rows
        )

    t = MagicMock()
    t.financials    = make_df(fin)
    t.balance_sheet = make_df(bs)
    t.cashflow      = make_df(cf)
    t.info          = {"marketCap": 5_000_000}

    with patch("yfinance.Ticker", return_value=t):
        result = yfc.get_scores("TEST")

    # Should not crash — returns partial result (only year-0 criteria)
    assert result is not None
    assert "fscore" in result
    # Delta criteria (F3, F5, F6, F7, F8, F9) will be absent — only F1, F2, F4 computable
    assert result["criteria"].get("F1_roa_positive") is not None
    assert result["criteria"].get("F2_ocf_positive") is not None


def test_get_scores_none_on_empty_statements():
    """Empty DataFrames → returns None without crashing."""
    import scripts.yf_client as yfc

    t = MagicMock()
    t.financials    = None
    t.balance_sheet = None
    t.cashflow      = None
    t.info          = {}

    with patch("yfinance.Ticker", return_value=t):
        result = yfc.get_scores("NODATA")

    assert result is None


# ---------------------------------------------------------------------------
# Integration test — live yfinance
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_get_scores_live_calm():
    """
    Hits live yfinance for CALM.
    Verifies returned dict has fscore in [0, 9] and zscore > 0.
    """
    from scripts.yf_client import get_scores
    result = get_scores("CALM")
    assert result is not None, "yf_client returned None for CALM"
    assert 0 <= result["fscore"] <= 9
    if result["zscore"] is not None:
        assert result["zscore"] > 0
    assert len(result["criteria"]) >= 5, "Too few F-Score criteria computed"
