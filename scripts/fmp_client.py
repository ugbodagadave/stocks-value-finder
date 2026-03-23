"""
Financial Modeling Prep (FMP) API client.
Validation data source — cross-checks EDGAR-derived metrics.
Free tier: 250 calls/day. All responses cached 24h to disk.
"""
import hashlib
import json
import os
import time
from typing import Optional

import requests

from scripts.config import FMP_API_KEY, CACHE_DIR, CACHE_TTL_HOURS

FMP_BASE = "https://financialmodelingprep.com/stable"
MAX_RETRIES = 3

os.makedirs(CACHE_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Internal HTTP + cache helpers (mirrors edgar_client pattern exactly)
# ---------------------------------------------------------------------------

def _cache_path(url: str) -> str:
    key = hashlib.md5(url.encode()).hexdigest()
    return os.path.join(CACHE_DIR, f"{key}.json")


def _cache_read(url: str, ttl_hours: float) -> Optional[object]:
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


def _cache_write(url: str, data: object) -> None:
    path = _cache_path(url)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def _fetch(url: str, ttl_hours: float = CACHE_TTL_HOURS) -> Optional[object]:
    """GET with retry, exponential backoff, and disk cache."""
    cached = _cache_read(url, ttl_hours)
    if cached is not None:
        return cached

    for attempt in range(MAX_RETRIES):
        try:
            resp = requests.get(url, timeout=15)
            if resp.status_code == 402:
                # Subscription limitation — retrying won't help
                print(f"[FMP] 402 Payment Required: ticker not available on free tier "
                      f"(only major indices supported). Upgrade at financialmodelingprep.com/pricing")
                return None
            resp.raise_for_status()
            data = resp.json()
            _cache_write(url, data)
            return data
        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                time.sleep(2 ** attempt)
            else:
                print(f"[FMP] Failed to fetch {url}: {e}")
                return None
    return None


# ---------------------------------------------------------------------------
# Public API functions
# ---------------------------------------------------------------------------

def get_financial_scores(ticker: str) -> Optional[dict]:
    """
    Fetch Piotroski F-Score and Altman Z-Score from FMP.
    Also returns basic financials (revenue, EBIT, assets, liabilities).
    Costs 1 API call. Cached 24h.
    """
    if not FMP_API_KEY:
        print("[FMP] FMP_API_KEY not set — skipping financial scores fetch.")
        return None

    url = f"{FMP_BASE}/financial-scores?symbol={ticker}&apikey={FMP_API_KEY}"
    data = _fetch(url)

    if not data or not isinstance(data, list) or len(data) == 0:
        return None

    raw = data[0]
    return {
        "piotroski_score":   raw.get("piotroskiScore"),
        "altman_z_score":    raw.get("altmanZScore"),
        "revenue":           raw.get("revenue"),
        "ebit":              raw.get("ebit"),
        "total_assets":      raw.get("totalAssets"),
        "total_liabilities": raw.get("totalLiabilities"),
        "working_capital":   raw.get("workingCapital"),
        "retained_earnings": raw.get("retainedEarnings"),
        "market_cap":        raw.get("marketCap"),
    }


def get_key_metrics(ticker: str) -> Optional[dict]:
    """
    Fetch ROIC, FCF yield, earnings yield, Graham Number, ND/EBITDA from FMP.
    FMP returns ratios as decimals (0.52); this function converts to percentages (52.0)
    to match the pipeline's convention.
    Costs 1 API call. Cached 24h.
    """
    if not FMP_API_KEY:
        print("[FMP] FMP_API_KEY not set — skipping key metrics fetch.")
        return None

    url = f"{FMP_BASE}/key-metrics?symbol={ticker}&limit=1&apikey={FMP_API_KEY}"
    data = _fetch(url)

    if not data or not isinstance(data, list) or len(data) == 0:
        return None

    raw = data[0]

    def pct(v: Optional[float]) -> Optional[float]:
        """Convert FMP decimal ratio to percentage, rounded to 2dp."""
        return round(v * 100, 2) if v is not None else None

    return {
        "roic":           pct(raw.get("returnOnInvestedCapital")),
        "fcf_yield":      pct(raw.get("freeCashFlowYield")),
        "earnings_yield": pct(raw.get("earningsYield")),
        "graham_number":  raw.get("grahamNumber"),
        "nd_ebitda":      raw.get("netDebtToEBITDA"),
        "ncav":           raw.get("netCurrentAssetValue"),
    }
