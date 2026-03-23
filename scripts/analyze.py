"""
Deep analysis engine — 12 quantitative metrics per ticker.
Data from EDGAR (fundamentals) + yfinance (market data).
"""
import json
import math
import os
import sys
from datetime import datetime

# Ensure UTF-8 output on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from typing import Optional

from scripts.config import (
    THRESHOLDS,
    DCF_DISCOUNT_RATE,
    DCF_TERMINAL_GROWTH,
    DCF_BEAR_MULT,
    DCF_BULL_MULT,
    DCF_DEFAULT_GROWTH,
    DCF_MAX_GROWTH,
    DCF_MIN_GROWTH,
    EXCLUDED_SECTORS,
    RESULTS_DIR,
)
from scripts import edgar_client, market_client

os.makedirs(RESULTS_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def _cagr(start, end, years):
    if start is None or end is None or years <= 0 or start <= 0:
        return None
    try:
        return (end / start) ** (1 / years) - 1
    except (ZeroDivisionError, ValueError):
        return None


def _trend_arrow(series):
    """↗ if growing, ↘ if declining, → if flat. series = most-recent-first."""
    vals = [v for v in series if v is not None]
    if len(vals) < 2:
        return "→"
    delta = vals[0] - vals[-1]
    pct = delta / abs(vals[-1]) if vals[-1] != 0 else 0
    if pct > 0.05:
        return "↗"
    if pct < -0.05:
        return "↘"
    return "→"


# ---------------------------------------------------------------------------
# Metric 1: Graham Number
# ---------------------------------------------------------------------------

def calc_graham_number(d: dict) -> dict:
    eps  = d.get("eps")
    bvps = d.get("bvps")
    price = d.get("price")

    result = {"metric": "graham_number", "pass": None, "value": None,
              "threshold": THRESHOLDS["graham_mos_pct"], "notes": ""}

    if not eps or eps <= 0:
        result["notes"] = "EPS <= 0 — skipped"
        return result
    if not bvps or bvps <= 0:
        result["notes"] = "BVPS <= 0 — skipped"
        return result
    if not price or price <= 0:
        result["notes"] = "Price unavailable"
        return result

    gn = math.sqrt(22.5 * eps * bvps)
    mos = (gn - price) / gn * 100

    result["graham_number"] = round(gn, 2)
    result["value"] = round(mos, 1)
    result["pass"] = mos >= THRESHOLDS["graham_mos_pct"]
    result["notes"] = f"GN=${gn:.2f}, MOS={mos:.1f}%"
    return result


# ---------------------------------------------------------------------------
# Metric 2: NCAV
# ---------------------------------------------------------------------------

def calc_ncav(d: dict) -> dict:
    ncav   = d.get("ncav")
    shares = d.get("shares")
    price  = d.get("price")

    result = {"metric": "ncav", "pass": None, "value": None,
              "threshold": "Price ≤ 0.67× NCAV/share", "notes": ""}

    if ncav is None or shares is None or shares == 0:
        result["notes"] = "NCAV or shares unavailable"
        return result
    if price is None:
        result["notes"] = "Price unavailable"
        return result

    ncav_ps = ncav / shares
    result["ncav_per_share"] = round(ncav_ps, 2)

    if ncav_ps <= 0:
        result["notes"] = f"NCAV/share negative (${ncav_ps:.2f}) — net-net not applicable"
        result["pass"] = False
        return result

    ratio = price / ncav_ps
    result["value"] = round(ratio, 2)
    result["pass"] = price <= 0.67 * ncav_ps
    result["notes"] = f"NCAV/sh=${ncav_ps:.2f}, Price/NCAV={ratio:.2f}"
    return result


# ---------------------------------------------------------------------------
# Metric 3: DCF (bear / base / bull)
# ---------------------------------------------------------------------------

def calc_dcf(d: dict, g_base_pct: Optional[float] = None) -> dict:
    oe     = d.get("owner_earnings")
    shares = d.get("shares")
    price  = d.get("price")

    result = {"metric": "dcf", "pass": None, "value": None,
              "threshold": f"Base MOS ≥ {THRESHOLDS['base_dcf_mos_pct']}%, Bear MOS > 0",
              "notes": ""}

    if oe is None or shares is None or shares == 0 or price is None:
        result["notes"] = "Owner earnings, shares, or price unavailable"
        return result

    oe_ps = oe / shares
    if oe_ps <= 0:
        result["notes"] = f"Owner earnings per share ≤ 0 (${oe_ps:.4f}) — DCF not meaningful"
        result["pass"] = False
        return result

    # Growth rate
    if g_base_pct is not None:
        g_base = max(DCF_MIN_GROWTH, min(DCF_MAX_GROWTH, g_base_pct / 100))
    else:
        g_base = DCF_DEFAULT_GROWTH

    r = DCF_DISCOUNT_RATE
    g_t = DCF_TERMINAL_GROWTH

    scenarios = {}
    for name, mult in [("bear", DCF_BEAR_MULT), ("base", 1.0), ("bull", DCF_BULL_MULT)]:
        g = max(DCF_MIN_GROWTH, min(DCF_MAX_GROWTH, g_base * mult))
        # Stage 1: 5-year PV
        stage1 = sum(oe_ps * (1 + g) ** t / (1 + r) ** t for t in range(1, 6))
        # Terminal value
        oe5 = oe_ps * (1 + g) ** 5
        if r <= g_t:
            tv = 0.0
        else:
            tv = oe5 * (1 + g_t) / (r - g_t) / (1 + r) ** 5
        iv = stage1 + tv
        mos = (iv - price) / iv * 100 if iv > 0 else -999
        scenarios[name] = {"iv": round(iv, 2), "mos": round(mos, 1), "g": round(g * 100, 1)}

    bear_pass = scenarios["bear"]["mos"] > THRESHOLDS["min_bear_mos_pct"]
    base_pass = scenarios["base"]["mos"] >= THRESHOLDS["base_dcf_mos_pct"]

    result["scenarios"] = scenarios
    result["value"] = scenarios["base"]["mos"]
    result["bear_mos"] = scenarios["bear"]["mos"]
    result["pass"] = bear_pass and base_pass
    result["bear_pass"] = bear_pass
    result["base_pass"] = base_pass
    result["g_base_pct"] = round(g_base * 100, 1)
    result["notes"] = (
        f"Bear IV=${scenarios['bear']['iv']:.2f} MOS={scenarios['bear']['mos']:.1f}% | "
        f"Base IV=${scenarios['base']['iv']:.2f} MOS={scenarios['base']['mos']:.1f}% | "
        f"Bull IV=${scenarios['bull']['iv']:.2f} MOS={scenarios['bull']['mos']:.1f}%"
    )
    return result


# ---------------------------------------------------------------------------
# Metric 4: Piotroski F-Score
# ---------------------------------------------------------------------------

def calc_piotroski(d: dict) -> dict:
    result = {"metric": "piotroski", "pass": None, "value": None,
              "threshold": THRESHOLDS["min_fscore"], "notes": "", "checks": {}}

    checks = {}
    score = 0

    # F1: Positive ROA (net_income / total_assets)
    roa = _safe_div(d.get("net_income_ttm"), d.get("total_assets"))
    checks["F1_positive_roa"] = bool(roa is not None and roa > 0)
    if checks["F1_positive_roa"]: score += 1

    # F2: Positive OCF
    ocf = d.get("operating_cash_flow_ttm")
    checks["F2_positive_ocf"] = bool(ocf is not None and ocf > 0)
    if checks["F2_positive_ocf"]: score += 1

    # F3: ROA improving (vs prior year)
    roa_py = _safe_div(d.get("net_income_py"), d.get("total_assets_py"))
    checks["F3_roa_improving"] = bool(
        roa is not None and roa_py is not None and roa > roa_py
    )
    if checks["F3_roa_improving"]: score += 1

    # F4: Accruals (OCF/Assets > ROA)
    checks["F4_low_accruals"] = bool(
        ocf is not None and d.get("total_assets") and roa is not None
        and (ocf / d["total_assets"]) > roa
    )
    if checks["F4_low_accruals"]: score += 1

    # F5: Leverage decreasing
    lev_now = _safe_div(d.get("long_term_debt"), d.get("total_assets"))
    lev_py  = _safe_div(d.get("total_debt_py"), d.get("total_assets_py"))
    checks["F5_leverage_decreasing"] = bool(
        lev_now is not None and lev_py is not None and lev_now < lev_py
    )
    if checks["F5_leverage_decreasing"]: score += 1

    # F6: Current ratio improving
    cr_now = _safe_div(d.get("current_assets"), d.get("current_liabilities"))
    cr_py  = _safe_div(d.get("current_assets_py"), d.get("current_liabilities_py"))
    checks["F6_current_ratio_improving"] = bool(
        cr_now is not None and cr_py is not None and cr_now > cr_py
    )
    if checks["F6_current_ratio_improving"]: score += 1

    # F7: No dilution — flagged for manual verification (EDGAR shares unreliable)
    checks["F7_no_dilution_MANUAL"] = None  # must verify manually
    result["notes"] += "F7 (dilution) requires manual verification. "

    # F8: Gross margin improving
    gm_now = _safe_div(d.get("gross_profit_ttm"), d.get("revenue_ttm"))
    gm_py  = _safe_div(d.get("gross_profit_py"), d.get("revenue_py"))
    checks["F8_gross_margin_improving"] = bool(
        gm_now is not None and gm_py is not None and gm_now > gm_py
    )
    if checks["F8_gross_margin_improving"]: score += 1

    # F9: Asset turnover improving
    at_now = _safe_div(d.get("revenue_ttm"), d.get("total_assets"))
    at_py  = _safe_div(d.get("revenue_py"), d.get("total_assets_py"))
    checks["F9_asset_turnover_improving"] = bool(
        at_now is not None and at_py is not None and at_now > at_py
    )
    if checks["F9_asset_turnover_improving"]: score += 1

    result["checks"] = checks
    result["value"] = score
    result["pass"] = score >= THRESHOLDS["min_fscore"]
    result["notes"] += f"Score: {score}/8 (F7 excluded from auto-score)"
    return result


# ---------------------------------------------------------------------------
# Metric 5: Magic Formula (Greenblatt)
# ---------------------------------------------------------------------------

def calc_magic_formula(d: dict) -> dict:
    ebit       = d.get("ebit_ttm")
    ev         = d.get("ev")
    nwc        = d.get("nwc")
    ppe        = d.get("ppe_net")

    result = {"metric": "magic_formula", "pass": None, "value": None,
              "threshold": f"EY>{THRESHOLDS['min_earnings_yield']}%, ROIC>{THRESHOLDS['min_roic']}%",
              "notes": ""}

    ey = _safe_div(ebit, ev)
    ey_pct = ey * 100 if ey is not None else None

    invested_capital = (nwc or 0) + (ppe or 0) if (nwc is not None or ppe is not None) else None
    roic = _safe_div(ebit, invested_capital)
    roic_pct = roic * 100 if roic is not None else None

    result["earnings_yield"] = round(ey_pct, 1) if ey_pct is not None else None
    result["roic"] = round(roic_pct, 1) if roic_pct is not None else None
    result["value"] = roic_pct

    ey_pass   = ey_pct is not None and ey_pct > THRESHOLDS["min_earnings_yield"]
    roic_pass = roic_pct is not None and roic_pct > THRESHOLDS["min_roic"]
    result["pass"] = ey_pass and roic_pass
    note_parts = []
    if ey_pct   is not None: note_parts.append(f"EY={ey_pct:.1f}% ({'✓' if ey_pass else '✗'})")
    if roic_pct is not None: note_parts.append(f"ROIC={roic_pct:.1f}% ({'✓' if roic_pass else '✗'})")
    result["notes"] = " | ".join(note_parts) if note_parts else "EY or ROIC data unavailable"
    return result


# ---------------------------------------------------------------------------
# Metric 6: FCF Yield
# ---------------------------------------------------------------------------

def calc_fcf_yield(d: dict) -> dict:
    fcf        = d.get("fcf")
    market_cap = d.get("market_cap")
    net_income = d.get("net_income_ttm")

    result = {"metric": "fcf_yield", "pass": None, "value": None,
              "threshold": THRESHOLDS["min_fcf_yield"], "notes": ""}

    fcf_yield = _safe_div(fcf, market_cap)
    fcf_yield_pct = fcf_yield * 100 if fcf_yield is not None else None

    fcf_conversion = _safe_div(fcf, net_income)

    result["value"] = round(fcf_yield_pct, 1) if fcf_yield_pct is not None else None
    result["fcf_conversion"] = round(fcf_conversion, 2) if fcf_conversion is not None else None
    result["pass"] = fcf_yield_pct is not None and fcf_yield_pct > THRESHOLDS["min_fcf_yield"]

    warn = ""
    if fcf_conversion is not None and fcf_conversion < THRESHOLDS["min_fcf_conversion"]:
        warn = f" ⚠ Low FCF conversion ({fcf_conversion:.2f})"
    conv_str = f"{fcf_conversion:.2f}" if fcf_conversion is not None else "N/A"
    result["notes"] = (
        f"FCF yield={fcf_yield_pct:.1f}%, conversion={conv_str}{warn}"
        if fcf_yield_pct is not None
        else "FCF or market cap unavailable"
    )
    return result


# ---------------------------------------------------------------------------
# Metric 7: Debt Safety
# ---------------------------------------------------------------------------

def calc_debt_safety(d: dict, is_defense: bool = False) -> dict:
    total_debt    = d.get("total_debt")
    total_equity  = d.get("total_equity")
    net_debt      = d.get("net_debt")
    ebitda        = d.get("ebitda_ttm")
    ebit          = d.get("ebit_ttm")
    interest      = d.get("interest_expense_ttm")

    result = {"metric": "debt_safety", "pass": None, "value": None,
              "threshold": "", "notes": ""}

    nd_ebitda_max = (
        THRESHOLDS["max_nd_ebitda_defense"]
        if is_defense
        else THRESHOLDS["max_nd_ebitda"]
    )
    result["threshold"] = f"ND/EBITDA<{nd_ebitda_max}x, IntCov>{THRESHOLDS['min_interest_coverage']}x"

    de_ratio      = _safe_div(total_debt, total_equity)
    nd_ebitda     = _safe_div(net_debt, ebitda)
    int_coverage  = _safe_div(ebit, interest)

    result["de_ratio"]      = round(de_ratio, 2)    if de_ratio is not None    else None
    result["nd_ebitda"]     = round(nd_ebitda, 2)   if nd_ebitda is not None   else None
    result["int_coverage"]  = round(int_coverage, 1) if int_coverage is not None else None
    result["value"]         = nd_ebitda

    nd_pass  = nd_ebitda is None or nd_ebitda < nd_ebitda_max
    int_pass = int_coverage is None or int_coverage > THRESHOLDS["min_interest_coverage"]
    result["pass"] = nd_pass and int_pass
    parts = []
    if de_ratio    is not None: parts.append(f"D/E={de_ratio:.2f}x")
    if nd_ebitda   is not None: parts.append(f"ND/EBITDA={nd_ebitda:.2f}x")
    if int_coverage is not None: parts.append(f"IntCov={int_coverage:.1f}x")
    result["notes"] = " | ".join(parts) if parts else "Debt data unavailable"
    return result


# ---------------------------------------------------------------------------
# Metric 8: PEG Ratio
# ---------------------------------------------------------------------------

def calc_peg(d: dict) -> dict:
    eps_history = d.get("eps_history", [])
    eps         = d.get("eps")
    price       = d.get("price")

    result = {"metric": "peg", "pass": None, "value": None,
              "threshold": THRESHOLDS["max_peg"], "notes": ""}

    if not eps or eps <= 0 or not price:
        result["notes"] = "EPS <= 0 or price unavailable"
        return result

    pe = price / eps
    growth_pct = None

    if len(eps_history) >= 2:
        start = eps_history[-1]
        end   = eps_history[0]
        years = len(eps_history) - 1
        cagr  = _cagr(start, end, years)
        if cagr is not None:
            growth_pct = cagr * 100

    if growth_pct is None or growth_pct <= 0:
        result["notes"] = f"PE={pe:.1f}x — EPS CAGR unavailable or negative"
        return result

    peg = pe / growth_pct
    result["value"] = round(peg, 2)
    result["pe"] = round(pe, 1)
    result["growth_pct"] = round(growth_pct, 1)
    result["pass"] = peg < THRESHOLDS["max_peg"]
    result["notes"] = f"PE={pe:.1f}x, 5Y EPS CAGR={growth_pct:.1f}%, PEG={peg:.2f}"
    return result


# ---------------------------------------------------------------------------
# Metric 9: Altman Z-Score
# ---------------------------------------------------------------------------

def calc_altman_z(d: dict) -> dict:
    ca   = d.get("current_assets")
    cl   = d.get("current_liabilities")
    ta   = d.get("total_assets")
    re   = d.get("retained_earnings")
    ebit = d.get("ebit_ttm")
    mc   = d.get("market_cap")
    tl   = d.get("total_liabilities")
    rev  = d.get("revenue_ttm")

    result = {"metric": "altman_z", "pass": None, "value": None,
              "threshold": f"Safe>{THRESHOLDS['zscore_safe']}, Grey>{THRESHOLDS['zscore_grey']}",
              "notes": ""}

    if any(v is None for v in [ca, cl, ta, re, ebit, mc, tl, rev]) or ta == 0:
        result["notes"] = "Insufficient balance sheet data"
        return result

    x1 = (ca - cl) / ta
    x2 = re / ta
    x3 = ebit / ta
    x4 = mc / tl if tl != 0 else 0
    x5 = rev / ta

    z = 1.2 * x1 + 1.4 * x2 + 3.3 * x3 + 0.6 * x4 + 1.0 * x5

    if z > THRESHOLDS["zscore_safe"]:
        zone = "Safe"
    elif z > THRESHOLDS["zscore_grey"]:
        zone = "Grey"
    else:
        zone = "Distress"

    result["value"] = round(z, 2)
    result["zone"]  = zone
    result["pass"]  = zone in ("Safe", "Grey")
    result["notes"] = f"Z={z:.2f} → {zone} zone"
    return result


# ---------------------------------------------------------------------------
# Metric 10: Beneish M-Score
# ---------------------------------------------------------------------------

def calc_beneish_m(d: dict) -> dict:
    result = {"metric": "beneish_m", "pass": None, "value": None,
              "threshold": THRESHOLDS["mscore_threshold"], "notes": ""}

    rev      = d.get("revenue_ttm")
    rev_py   = d.get("revenue_py")
    gp       = d.get("gross_profit_ttm")
    gp_py    = d.get("gross_profit_py")
    ca       = d.get("current_assets")
    ppe      = d.get("ppe_net")
    ta       = d.get("total_assets")
    ca_py    = d.get("current_assets_py")
    ta_py    = d.get("total_assets_py")
    ni       = d.get("net_income_ttm")
    ocf      = d.get("operating_cash_flow_ttm")
    td       = d.get("total_debt")
    td_py    = d.get("total_debt_py")

    if any(v is None for v in [rev, rev_py, gp, gp_py, ta, ta_py]) or rev_py == 0:
        result["notes"] = "Requires 2 years of revenue + gross profit data"
        return result

    gm_now = gp / rev        if rev   != 0 else None
    gm_py  = gp_py / rev_py  if rev_py != 0 else None

    # DSRI = 1.0 (AR not reliably in EDGAR XBRL)
    DSRI = 1.0
    GMI  = (gm_py / gm_now) if gm_now and gm_now != 0 else 1.0
    AQI  = (
        (1 - (ca + ppe) / ta) / (1 - (ca_py + ppe) / ta_py)
        if ca is not None and ppe is not None and ta != 0 and ta_py != 0
        else 1.0
    )
    SGI  = rev / rev_py
    DEPI = 1.0   # neutral
    SGAI = 1.0   # neutral
    TATA = (ni - ocf) / ta if ni is not None and ocf is not None and ta != 0 else 0.0
    LVGI = (
        (td / ta) / (td_py / ta_py)
        if td is not None and td_py is not None and ta != 0 and ta_py != 0 and td_py != 0
        else 1.0
    )

    m = (
        -4.84
        + 0.920 * DSRI
        + 0.528 * GMI
        + 0.404 * AQI
        + 0.892 * SGI
        + 0.115 * DEPI
        - 0.172 * SGAI
        + 4.679 * TATA
        - 0.327 * LVGI
    )

    result["value"] = round(m, 3)
    result["components"] = {
        "GMI": round(GMI, 3), "AQI": round(AQI, 3),
        "SGI": round(SGI, 3), "TATA": round(TATA, 4), "LVGI": round(LVGI, 3),
    }
    result["pass"]  = m < THRESHOLDS["mscore_threshold"]
    result["notes"] = (
        f"M={m:.3f} ({'Low manipulation risk' if result['pass'] else 'Elevated manipulation risk'})"
    )
    return result


# ---------------------------------------------------------------------------
# Metric 11: FCF + Revenue Trends
# ---------------------------------------------------------------------------

def calc_trends(d: dict) -> dict:
    result = {"metric": "trends", "pass": None, "value": None,
              "threshold": f"≥{THRESHOLDS['min_profitable_years']} profitable years",
              "notes": ""}

    eps_hist = d.get("eps_history", [])
    rev_hist = d.get("revenue_history", [])
    profitable = d.get("profitable_years", 0)

    # Gross margin trend
    gm_now = _safe_div(d.get("gross_profit_ttm"), d.get("revenue_ttm"))
    gm_py  = _safe_div(d.get("gross_profit_py"), d.get("revenue_py"))

    # Revenue growth (YoY)
    rev_growth = None
    if d.get("revenue_ttm") and d.get("revenue_py") and d["revenue_py"] != 0:
        rev_growth = (d["revenue_ttm"] - d["revenue_py"]) / d["revenue_py"] * 100

    result["profitable_years"]  = profitable
    result["eps_trend"]         = _trend_arrow(eps_hist)
    result["revenue_trend"]     = _trend_arrow(rev_hist)
    result["gross_margin_now"]  = round(gm_now * 100, 1) if gm_now is not None else None
    result["gross_margin_py"]   = round(gm_py * 100, 1)  if gm_py  is not None else None
    result["gm_trend"]          = _trend_arrow([gm_now, gm_py])
    result["revenue_growth_yoy"] = round(rev_growth, 1)  if rev_growth is not None else None
    result["value"]             = profitable
    result["pass"]              = profitable >= THRESHOLDS["min_profitable_years"]
    result["notes"] = (
        f"{profitable}/5 profitable years | "
        f"Rev growth: {rev_growth:.1f}% YoY | "
        f"GM: {gm_now*100:.1f}% {_trend_arrow([gm_now, gm_py])}"
        if rev_growth is not None and gm_now is not None
        else f"{profitable}/5 profitable years"
    )
    return result


# ---------------------------------------------------------------------------
# Metric 12: Overall pass/fail summary
# ---------------------------------------------------------------------------

def _estimate_growth(d: dict) -> Optional[float]:
    """Auto-estimate g_base from 5Y EPS CAGR, haircut 25%, cap/floor."""
    eps_hist = d.get("eps_history", [])
    if len(eps_hist) >= 2:
        start = eps_hist[-1]
        end   = eps_hist[0]
        years = len(eps_hist) - 1
        cagr  = _cagr(start, end, years)
        if cagr is not None and cagr > 0:
            g = cagr * 0.75  # 25% haircut for conservatism
            return round(max(DCF_MIN_GROWTH, min(DCF_MAX_GROWTH, g)) * 100, 1)

    # Fall back to revenue CAGR
    rev_hist = d.get("revenue_history", [])
    if len(rev_hist) >= 2:
        start = rev_hist[-1]
        end   = rev_hist[0]
        years = len(rev_hist) - 1
        cagr  = _cagr(start, end, years)
        if cagr is not None and cagr > 0:
            g = cagr * 0.75
            return round(max(DCF_MIN_GROWTH, min(DCF_MAX_GROWTH, g)) * 100, 1)

    return None


# ---------------------------------------------------------------------------
# Master function
# ---------------------------------------------------------------------------

def analyze_ticker(
    ticker: str,
    g_base_pct: Optional[float] = None,
    is_defense: bool = False,
) -> dict:
    print(f"\n{'='*60}")
    print(f"  Analyzing: {ticker}")
    print(f"{'='*60}")

    # 1. Fetch EDGAR data
    d = edgar_client.extract_financials(ticker)
    if not d.get("cik"):
        print(f"[ANALYZE] Cannot analyze {ticker} — CIK not found")
        return {"ticker": ticker, "error": "CIK not found"}

    # 2. Merge market data
    mkt = market_client.get_market_data(ticker)
    d["price"]      = mkt.get("price")       or d.get("price")
    d["market_cap"] = mkt.get("market_cap")  or d.get("market_cap")
    d["shares"]     = mkt.get("shares")      or d.get("shares")
    d["eps"]        = mkt.get("eps")         or d.get("eps")
    d["bvps"]       = mkt.get("bvps")        or d.get("bvps")
    d["sector"]     = mkt.get("sector")      or d.get("sector")
    d["industry"]   = mkt.get("industry")    or d.get("industry")
    d["exchange"]   = mkt.get("exchange")    or d.get("exchange")
    if mkt.get("name") and mkt["name"] != ticker:
        d["name"]   = mkt["name"]

    # 3. Sector exclusion
    if d.get("sector") in EXCLUDED_SECTORS:
        print(f"[ANALYZE] {ticker} in excluded sector ({d['sector']}) — skipping")
        return {"ticker": ticker, "error": f"Excluded sector: {d['sector']}"}

    # 4. Compute EV
    if d.get("market_cap") and d.get("total_debt") is not None and d.get("cash") is not None:
        d["ev"] = d["market_cap"] + d["total_debt"] - d["cash"]

    # 5. Auto-estimate growth rate
    if g_base_pct is None:
        g_base_pct = _estimate_growth(d)
        if g_base_pct:
            print(f"[ANALYZE] Auto-estimated growth rate: {g_base_pct}%")

    # 6. Run all 12 metrics
    metrics = {
        "graham_number": calc_graham_number(d),
        "ncav":          calc_ncav(d),
        "dcf":           calc_dcf(d, g_base_pct),
        "piotroski":     calc_piotroski(d),
        "magic_formula": calc_magic_formula(d),
        "fcf_yield":     calc_fcf_yield(d),
        "debt_safety":   calc_debt_safety(d, is_defense),
        "peg":           calc_peg(d),
        "altman_z":      calc_altman_z(d),
        "beneish_m":     calc_beneish_m(d),
        "trends":        calc_trends(d),
    }

    # 7. Print scorecard
    _print_scorecard(ticker, d, metrics)

    # 8. Build result
    result = {
        "ticker": ticker,
        "name":   d.get("name", ticker),
        "sector": d.get("sector"),
        "industry": d.get("industry"),
        "price":  d.get("price"),
        "market_cap": d.get("market_cap"),
        "metrics": metrics,
        "data": d,
        "is_defense": is_defense,
        "analyze_date": datetime.utcnow().strftime("%Y-%m-%d"),
    }

    # Extract key values for ranking
    dcf = metrics.get("dcf", {})
    result["bear_mos"]      = dcf.get("bear_mos")
    result["base_mos"]      = dcf.get("value")
    result["fscore"]        = metrics.get("piotroski", {}).get("value")
    result["fcf_yield"]     = metrics.get("fcf_yield", {}).get("value")
    result["roic"]          = metrics.get("magic_formula", {}).get("roic")
    result["earnings_yield"] = metrics.get("magic_formula", {}).get("earnings_yield")
    result["zscore"]        = metrics.get("altman_z", {}).get("value")
    result["mscore"]        = metrics.get("beneish_m", {}).get("value")
    result["nd_ebitda"]     = metrics.get("debt_safety", {}).get("nd_ebitda")

    # 9. Save to results/{ticker}.json
    out_path = os.path.join(RESULTS_DIR, f"{ticker}.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=2, default=str)
    print(f"\n[ANALYZE] Saved → {out_path}")

    return result


def _print_scorecard(ticker: str, d: dict, metrics: dict) -> None:
    print(f"\n  {ticker} — {d.get('name', '')} | ${d.get('price', 'N/A')} | "
          f"{d.get('sector', 'N/A')}")
    print(f"  Market Cap: ${d.get('market_cap', 0)/1e9:.1f}B" if d.get("market_cap") else "")
    print()
    print(f"  {'Metric':<22} {'Value':<18} {'Pass/Fail':<10} {'Notes'}")
    print(f"  {'-'*80}")

    labels = {
        "graham_number": "Graham Number",
        "ncav":          "NCAV",
        "dcf":           "DCF",
        "piotroski":     "Piotroski F-Score",
        "magic_formula": "Magic Formula",
        "fcf_yield":     "FCF Yield",
        "debt_safety":   "Debt Safety",
        "peg":           "PEG Ratio",
        "altman_z":      "Altman Z-Score",
        "beneish_m":     "Beneish M-Score",
        "trends":        "Trends",
    }

    for key, label in labels.items():
        m = metrics.get(key, {})
        val  = m.get("value")
        passed = m.get("pass")
        notes = m.get("notes", "")[:60]
        val_str  = f"{val:.2f}" if isinstance(val, float) else (str(val) if val is not None else "N/A")
        pass_str = "✓" if passed is True else ("✗" if passed is False else "—")
        print(f"  {label:<22} {val_str:<18} {pass_str:<10} {notes}")


if __name__ == "__main__":
    ticker = sys.argv[1] if len(sys.argv) > 1 else "CALM"
    analyze_ticker(ticker)
