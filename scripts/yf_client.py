"""
yfinance validation client.
Computes Piotroski F-Score and Altman Z-Score from Yahoo Finance
financial statements — independently from the EDGAR pipeline.
"""
import math
from typing import Optional

import yfinance as yf

if False:
    import sys
    import os


def _safe(series, idx: int = 0) -> Optional[float]:
    """Safely extract a float from a pandas Series; return None if NaN/missing."""
    try:
        v = series.iloc[idx]
        f = float(v)
        return None if math.isnan(f) else f
    except Exception:
        return None


def _get(df, key: str, idx: int = 0) -> Optional[float]:
    """Return df.loc[key].iloc[idx] safely, or None."""
    if df is None or key not in df.index:
        return None
    return _safe(df.loc[key], idx)


def get_scores(ticker: str) -> Optional[dict]:
    """
    Compute Piotroski F-Score (0–9) and Altman Z-Score from yfinance.
    Returns dict with fscore, zscore, criteria. Returns None on failure.
    """
    try:
        t = yf.Ticker(ticker)
        fin = t.financials    # income statement — columns sorted most-recent first
        bs  = t.balance_sheet
        cf  = t.cashflow

        if fin is None or bs is None or cf is None:
            print(f"[YF] No financial statements for {ticker}")
            return None

        # ---------------------------------------------------------------
        # Raw inputs (year 0 = most recent, year 1 = prior year)
        # ---------------------------------------------------------------
        net_income_0   = _get(fin, "Net Income",    0)
        net_income_1   = _get(fin, "Net Income",    1)
        total_assets_0 = _get(bs,  "Total Assets",  0)
        total_assets_1 = _get(bs,  "Total Assets",  1)
        ocf_0          = _get(cf,  "Operating Cash Flow", 0)
        gross_profit_0 = _get(fin, "Gross Profit",  0)
        gross_profit_1 = _get(fin, "Gross Profit",  1)
        revenue_0      = _get(fin, "Total Revenue", 0)
        revenue_1      = _get(fin, "Total Revenue", 1)
        curr_assets_0  = _get(bs,  "Current Assets",      0)
        curr_assets_1  = _get(bs,  "Current Assets",      1)
        curr_liab_0    = _get(bs,  "Current Liabilities", 0)
        curr_liab_1    = _get(bs,  "Current Liabilities", 1)
        shares_0       = _get(bs,  "Ordinary Shares Number", 0)
        shares_1       = _get(bs,  "Ordinary Shares Number", 1)

        # Long-term debt — debt-free companies return None; treat as 0
        ltd_key = next(
            (k for k in ["Long Term Debt And Capital Lease Obligation",
                         "Long Term Debt", "Long-Term Debt"]
             if k in (bs.index if bs is not None else [])),
            None,
        )
        ltd_0 = _get(bs, ltd_key, 0) or 0.0 if ltd_key else 0.0
        ltd_1 = _get(bs, ltd_key, 1) or 0.0 if ltd_key else 0.0

        # ---------------------------------------------------------------
        # Piotroski F-Score (9 criteria)
        # ---------------------------------------------------------------
        score    = 0
        criteria = {}

        def _add(name, val):
            nonlocal score
            if val is not None:
                score += val
                criteria[name] = val

        # F1: ROA > 0
        roa_0 = (net_income_0 / total_assets_0) if (net_income_0 is not None and total_assets_0) else None
        _add("F1_roa_positive", 1 if (roa_0 is not None and roa_0 > 0) else (0 if roa_0 is not None else None))

        # F2: Operating cash flow > 0
        _add("F2_ocf_positive", 1 if (ocf_0 is not None and ocf_0 > 0) else (0 if ocf_0 is not None else None))

        # F3: ΔROA improving y/y
        roa_1 = (net_income_1 / total_assets_1) if (net_income_1 is not None and total_assets_1) else None
        if roa_0 is not None and roa_1 is not None:
            _add("F3_roa_improving", 1 if roa_0 > roa_1 else 0)

        # F4: Accruals (cash ROA > net ROA)
        if ocf_0 is not None and net_income_0 is not None and total_assets_0:
            _add("F4_accruals", 1 if (ocf_0 / total_assets_0) > (net_income_0 / total_assets_0) else 0)

        # F5: Leverage decreasing (LTD/Assets)
        if total_assets_0 and total_assets_1:
            lev_0 = ltd_0 / total_assets_0
            lev_1 = ltd_1 / total_assets_1
            _add("F5_leverage_dec", 1 if lev_0 <= lev_1 else 0)

        # F6: Current ratio improving
        cr_0 = (curr_assets_0 / curr_liab_0) if (curr_assets_0 and curr_liab_0) else None
        cr_1 = (curr_assets_1 / curr_liab_1) if (curr_assets_1 and curr_liab_1) else None
        if cr_0 is not None and cr_1 is not None:
            _add("F6_liquidity_improving", 1 if cr_0 > cr_1 else 0)

        # F7: No dilution (shares not increased)
        if shares_0 is not None and shares_1 is not None:
            _add("F7_no_dilution", 1 if shares_0 <= shares_1 else 0)

        # F8: Gross margin improving
        gm_0 = (gross_profit_0 / revenue_0) if (gross_profit_0 is not None and revenue_0) else None
        gm_1 = (gross_profit_1 / revenue_1) if (gross_profit_1 is not None and revenue_1) else None
        if gm_0 is not None and gm_1 is not None:
            _add("F8_gross_margin_improving", 1 if gm_0 > gm_1 else 0)

        # F9: Asset turnover improving
        at_0 = (revenue_0 / total_assets_0) if (revenue_0 and total_assets_0) else None
        at_1 = (revenue_1 / total_assets_1) if (revenue_1 and total_assets_1) else None
        if at_0 is not None and at_1 is not None:
            _add("F9_asset_turnover_improving", 1 if at_0 > at_1 else 0)

        # ---------------------------------------------------------------
        # Altman Z-Score
        # ---------------------------------------------------------------
        retained_earnings  = _get(bs,  "Retained Earnings", 0)
        ebit               = _get(fin, "EBIT",              0)
        working_capital    = _get(bs,  "Working Capital",   0)
        total_liabilities  = _get(bs,  "Total Liabilities Net Minority Interest", 0)
        market_cap         = t.info.get("marketCap")

        zscore = None
        if all(v is not None for v in [working_capital, retained_earnings, ebit,
                                        market_cap, total_assets_0, total_liabilities,
                                        revenue_0]) and total_assets_0 > 0:
            x1 = working_capital    / total_assets_0
            x2 = retained_earnings  / total_assets_0
            x3 = ebit               / total_assets_0
            x4 = market_cap / total_liabilities if total_liabilities and total_liabilities > 0 else 0.0
            x5 = revenue_0          / total_assets_0
            zscore = round(1.2*x1 + 1.4*x2 + 3.3*x3 + 0.6*x4 + 1.0*x5, 2)

        if not criteria:
            print(f"[YF] No F-Score criteria computed for {ticker} — insufficient data")
            return None

        return {
            "fscore":   score,
            "zscore":   zscore,
            "criteria": criteria,
        }

    except Exception as e:
        print(f"[YF] Error computing scores for {ticker}: {e}")
        return None
