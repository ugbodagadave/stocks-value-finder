"""
SEC EDGAR XBRL API client.
Primary financial data source — free, no API key required.
"""
import json
import os
import time
import hashlib
from datetime import datetime, timedelta
from typing import Optional

import requests

from scripts.config import CACHE_DIR, CACHE_TTL_HOURS, TICKER_MAP_TTL_HOURS

HEADERS = {"User-Agent": "ValueHunter research@valuehunter.com"}
REQUEST_DELAY = 0.15  # seconds between requests (EDGAR courtesy limit)
MAX_RETRIES = 3

os.makedirs(CACHE_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Internal HTTP + cache helpers
# ---------------------------------------------------------------------------

def _cache_path(url: str) -> str:
    key = hashlib.md5(url.encode()).hexdigest()
    return os.path.join(CACHE_DIR, f"{key}.json")


def _cache_read(url: str, ttl_hours: float) -> Optional[dict]:
    path = _cache_path(url)
    if not os.path.exists(path):
        return None
    age = time.time() - os.path.getmtime(path)
    if age > ttl_hours * 3600:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _cache_write(url: str, data: dict) -> None:
    path = _cache_path(url)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def _fetch(url: str, ttl_hours: float = CACHE_TTL_HOURS) -> Optional[dict]:
    cached = _cache_read(url, ttl_hours)
    if cached is not None:
        return cached

    for attempt in range(MAX_RETRIES):
        try:
            time.sleep(REQUEST_DELAY)
            resp = requests.get(url, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            _cache_write(url, data)
            return data
        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                time.sleep(2 ** attempt)
            else:
                print(f"[EDGAR] Failed to fetch {url}: {e}")
                return None
    return None


# ---------------------------------------------------------------------------
# Ticker → CIK lookup
# ---------------------------------------------------------------------------

def get_ticker_map() -> dict:
    url = "https://www.sec.gov/files/company_tickers.json"
    raw = _fetch(url, ttl_hours=TICKER_MAP_TTL_HOURS)
    if not raw:
        return {}
    result = {}
    for entry in raw.values():
        ticker = str(entry.get("ticker", "")).upper()
        cik = str(entry.get("cik_str", "")).zfill(10)
        if ticker:
            result[ticker] = cik
    return result


def get_cik(ticker: str) -> Optional[str]:
    mapping = get_ticker_map()
    return mapping.get(ticker.upper())


# ---------------------------------------------------------------------------
# Company data fetchers
# ---------------------------------------------------------------------------

def get_company_facts(cik: str) -> Optional[dict]:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    return _fetch(url, ttl_hours=CACHE_TTL_HOURS)


def get_submissions(cik: str) -> Optional[dict]:
    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    return _fetch(url, ttl_hours=CACHE_TTL_HOURS)


# ---------------------------------------------------------------------------
# XBRL concept extraction
# ---------------------------------------------------------------------------

def extract_concept(
    facts: dict,
    concept: str,
    form: str = "10-K",
    unit: str = "USD",
) -> list:
    """Return list of {val, end, filed, accn} sorted by end date desc."""
    for namespace in ("us-gaap", "ifrs-full"):
        ns_data = facts.get("facts", {}).get(namespace, {})
        if concept not in ns_data:
            continue
        units_data = ns_data[concept].get("units", {})
        entries = units_data.get(unit, [])
        filtered = [
            {"val": e["val"], "end": e["end"], "filed": e.get("filed", ""), "accn": e.get("accn", "")}
            for e in entries
            if e.get("form") == form and "val" in e and "end" in e
        ]
        filtered.sort(key=lambda x: x["end"], reverse=True)
        if filtered:
            return filtered
    return []


def _deduplicate_annual(entries: list) -> list:
    """Keep one entry per fiscal year end (latest filed for that end date)."""
    seen = {}
    for e in entries:
        year = e["end"][:7]  # YYYY-MM
        if year not in seen:
            seen[year] = e
    return list(seen.values())


def get_annual_series(facts: dict, concept: str, n: int = 6) -> list:
    """Last n annual values, most-recent-first. Missing → None."""
    entries = extract_concept(facts, concept, form="10-K")
    entries = _deduplicate_annual(entries)
    values = [e["val"] for e in entries[:n]]
    while len(values) < n:
        values.append(None)
    return values


def get_ttm_value(facts: dict, concept: str) -> Optional[float]:
    """Sum 4 non-overlapping quarters. Fall back to latest annual."""
    quarters = extract_concept(facts, concept, form="10-Q")
    # Filter to non-overlapping quarters (~91 days apart)
    non_overlapping = []
    last_end = None
    for e in quarters:
        if last_end is None:
            non_overlapping.append(e)
            last_end = e["end"]
        else:
            try:
                delta = (
                    datetime.strptime(last_end, "%Y-%m-%d")
                    - datetime.strptime(e["end"], "%Y-%m-%d")
                ).days
                if 60 <= delta <= 120:
                    non_overlapping.append(e)
                    last_end = e["end"]
            except ValueError:
                pass
        if len(non_overlapping) == 4:
            break

    if len(non_overlapping) == 4:
        return sum(e["val"] for e in non_overlapping)

    # Fall back to most recent annual
    annual = extract_concept(facts, concept, form="10-K")
    if annual:
        return annual[0]["val"]
    return None


# ---------------------------------------------------------------------------
# Balance-sheet point-in-time (most recent filing)
# ---------------------------------------------------------------------------

def _get_latest(facts: dict, concepts: list, form: str = "10-K") -> Optional[float]:
    """Try concepts in order; return most recent value found."""
    for concept in concepts:
        # Try both 10-K and 10-Q for balance sheet items
        for f in (form, "10-Q"):
            entries = extract_concept(facts, concept, form=f)
            if entries:
                return entries[0]["val"]
    return None


def _get_prior_year(facts: dict, concepts: list) -> Optional[float]:
    """Second most recent annual value."""
    for concept in concepts:
        entries = extract_concept(facts, concept, form="10-K")
        entries = _deduplicate_annual(entries)
        if len(entries) >= 2:
            return entries[1]["val"]
    return None


# ---------------------------------------------------------------------------
# Master concept maps
# ---------------------------------------------------------------------------

_REVENUE = [
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
]
_GROSS_PROFIT = ["GrossProfit"]
_EBIT = ["OperatingIncomeLoss"]
_NET_INCOME = ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"]
_DA = ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization"]
_INTEREST = ["InterestExpense", "InterestAndDebtExpense"]
_RD = ["ResearchAndDevelopmentExpense"]
_ASSETS = ["Assets"]
_EQUITY = ["StockholdersEquity", "StockholdersEquityAttributableToParent"]
_LIABILITIES = ["Liabilities"]
_CASH = ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsAndShortTermInvestments"]
_LT_DEBT = ["LongTermDebt", "LongTermDebtNoncurrent"]
_ST_DEBT = ["ShortTermBorrowings", "LongTermDebtCurrent", "DebtCurrent"]
_CUR_ASSETS = ["AssetsCurrent"]
_CUR_LIAB = ["LiabilitiesCurrent"]
_PPE = ["PropertyPlantAndEquipmentNet"]
_RETAINED = ["RetainedEarningsAccumulatedDeficit"]
_GOODWILL = ["Goodwill"]
_OCF = ["NetCashProvidedByUsedInOperatingActivities"]
_CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsForCapitalImprovements"]
_WC_CHANGE = ["IncreaseDecreaseInOperatingCapital"]
_EPS = ["EarningsPerShareDiluted", "EarningsPerShareBasic"]
_SHARES = ["CommonStockSharesOutstanding", "WeightedAverageNumberOfDilutedSharesOutstanding"]


def _ttm_first(facts, concepts):
    for c in concepts:
        v = get_ttm_value(facts, c)
        if v is not None:
            return v
    return None


def _latest_bs(facts, concepts):
    return _get_latest(facts, concepts)


def _prior_bs(facts, concepts):
    return _get_prior_year(facts, concepts)


# ---------------------------------------------------------------------------
# extract_financials — master function
# ---------------------------------------------------------------------------

def extract_financials(ticker: str) -> dict:
    cik = get_cik(ticker)
    if not cik:
        print(f"[EDGAR] CIK not found for {ticker}")
        return {"ticker": ticker, "cik": None}

    facts = get_company_facts(cik)
    if not facts:
        print(f"[EDGAR] No company facts for {ticker} (CIK {cik})")
        return {"ticker": ticker, "cik": cik}

    entity = facts.get("entityName", ticker)

    # --- Income (TTM) ---
    revenue_ttm = _ttm_first(facts, _REVENUE)
    gross_profit_ttm = _ttm_first(facts, _GROSS_PROFIT)
    ebit_ttm = _ttm_first(facts, _EBIT)
    net_income_ttm = _ttm_first(facts, _NET_INCOME)
    da_ttm = _ttm_first(facts, _DA)
    interest_expense_ttm = _ttm_first(facts, _INTEREST)
    rd_ttm = _ttm_first(facts, _RD)
    ebitda_ttm = (
        (ebit_ttm or 0) + (da_ttm or 0)
        if ebit_ttm is not None or da_ttm is not None
        else None
    )

    # Annual revenue series (5+1 years)
    rev_series = [None] * 6
    for c in _REVENUE:
        s = get_annual_series(facts, c, n=6)
        if any(v is not None for v in s):
            rev_series = s
            break
    revenue_py  = rev_series[1]
    revenue_py2 = rev_series[2]

    # Annual net income series
    ni_series = [None] * 6
    for c in _NET_INCOME:
        s = get_annual_series(facts, c, n=6)
        if any(v is not None for v in s):
            ni_series = s
            break
    net_income_py = ni_series[1]

    # Gross profit prior year
    gp_series = [None] * 6
    for c in _GROSS_PROFIT:
        s = get_annual_series(facts, c, n=6)
        if any(v is not None for v in s):
            gp_series = s
            break
    gross_profit_py = gp_series[1]

    # --- Balance Sheet (most recent) ---
    total_assets     = _latest_bs(facts, _ASSETS)
    total_assets_py  = _prior_bs(facts, _ASSETS)
    total_equity     = _latest_bs(facts, _EQUITY)
    total_liabilities = _latest_bs(facts, _LIABILITIES)
    cash             = _latest_bs(facts, _CASH)
    long_term_debt   = _latest_bs(facts, _LT_DEBT)
    short_term_debt  = _latest_bs(facts, _ST_DEBT)
    total_debt       = (
        (long_term_debt or 0) + (short_term_debt or 0)
        if long_term_debt is not None or short_term_debt is not None
        else None
    )

    # Prior year debt
    lt_debt_py = _prior_bs(facts, _LT_DEBT)
    st_debt_py = _prior_bs(facts, _ST_DEBT)
    total_debt_py = (
        (lt_debt_py or 0) + (st_debt_py or 0)
        if lt_debt_py is not None or st_debt_py is not None
        else None
    )

    current_assets         = _latest_bs(facts, _CUR_ASSETS)
    current_assets_py      = _prior_bs(facts, _CUR_ASSETS)
    current_liabilities    = _latest_bs(facts, _CUR_LIAB)
    current_liabilities_py = _prior_bs(facts, _CUR_LIAB)
    ppe_net                = _latest_bs(facts, _PPE)
    retained_earnings      = _latest_bs(facts, _RETAINED)
    goodwill               = _latest_bs(facts, _GOODWILL)

    # --- Cash Flow (TTM) ---
    operating_cash_flow_ttm = _ttm_first(facts, _OCF)
    capex_raw = _ttm_first(facts, _CAPEX)
    capex_ttm = abs(capex_raw) if capex_raw is not None else None
    wc_change_ttm = _ttm_first(facts, _WC_CHANGE)

    # --- Derived ---
    fcf = (
        (operating_cash_flow_ttm or 0) - (capex_ttm or 0)
        if operating_cash_flow_ttm is not None
        else None
    )
    owner_earnings = (
        (net_income_ttm or 0)
        + (da_ttm or 0)
        - (capex_ttm or 0)
        - (wc_change_ttm or 0)
        if net_income_ttm is not None
        else None
    )
    ncav = (
        (current_assets or 0) - (total_liabilities or 0)
        if current_assets is not None and total_liabilities is not None
        else None
    )
    nwc = (
        (current_assets or 0) - (current_liabilities or 0)
        if current_assets is not None and current_liabilities is not None
        else None
    )
    net_debt = (
        (total_debt or 0) - (cash or 0)
        if total_debt is not None and cash is not None
        else None
    )

    # --- EPS history (5 years, shares for fallback EPS) ---
    eps_series = [None] * 5
    for c in _EPS:
        s = get_annual_series(facts, c, n=5)
        if any(v is not None for v in s):
            eps_series = s
            break

    profitable_years = sum(1 for v in eps_series if v is not None and v > 0)

    # Revenue history
    revenue_history = [v for v in rev_series[:5] if v is not None]

    # Shares outstanding (for BVPS computation in market merge)
    shares_raw = _latest_bs(facts, _SHARES + ["WeightedAverageNumberOfDilutedSharesOutstanding"])
    # EDGAR shares are often in actual count (not thousands)
    shares = shares_raw  # market_client will override with yfinance value

    return {
        "ticker": ticker,
        "cik": cik,
        "name": entity,
        # Income (TTM)
        "revenue_ttm": revenue_ttm,
        "revenue_py": revenue_py,
        "revenue_py2": revenue_py2,
        "gross_profit_ttm": gross_profit_ttm,
        "gross_profit_py": gross_profit_py,
        "ebit_ttm": ebit_ttm,
        "net_income_ttm": net_income_ttm,
        "net_income_py": net_income_py,
        "da_ttm": da_ttm,
        "interest_expense_ttm": interest_expense_ttm,
        "rd_ttm": rd_ttm,
        "ebitda_ttm": ebitda_ttm,
        # Balance Sheet
        "total_assets": total_assets,
        "total_assets_py": total_assets_py,
        "total_equity": total_equity,
        "total_liabilities": total_liabilities,
        "cash": cash,
        "short_term_debt": short_term_debt,
        "long_term_debt": long_term_debt,
        "total_debt": total_debt,
        "total_debt_py": total_debt_py,
        "current_assets": current_assets,
        "current_assets_py": current_assets_py,
        "current_liabilities": current_liabilities,
        "current_liabilities_py": current_liabilities_py,
        "ppe_net": ppe_net,
        "retained_earnings": retained_earnings,
        "goodwill": goodwill,
        # Cash Flow (TTM)
        "operating_cash_flow_ttm": operating_cash_flow_ttm,
        "capex_ttm": capex_ttm,
        "wc_change_ttm": wc_change_ttm,
        # Derived
        "fcf": fcf,
        "owner_earnings": owner_earnings,
        "ncav": ncav,
        "nwc": nwc,
        "net_debt": net_debt,
        "ev": None,          # filled after market_client merge
        # Per share (from market_client — filled in analyze.py)
        "price": None,
        "market_cap": None,
        "shares": shares,
        "eps": None,
        "bvps": None,
        # History
        "eps_history": [v for v in eps_series if v is not None],
        "revenue_history": revenue_history,
        "profitable_years": profitable_years,
        # Company info
        "sector": None,      # from market_client
        "industry": None,
        "exchange": None,
        "fetch_date": datetime.utcnow().strftime("%Y-%m-%d"),
    }
