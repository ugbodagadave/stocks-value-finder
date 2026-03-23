"""
Stock Analysis (stockanalysis.com) scraper client.
Fetches pre-computed ROIC, FCF yield, earnings yield, and ND/EBITDA
from the ratios page via Firecrawl. Costs 1 credit per ticker. Cached 24h.
"""
import hashlib
import json
import os
import re
import time
from typing import Optional

from firecrawl import FirecrawlApp

from scripts.config import FIRECRAWL_API_KEY, CACHE_DIR, CACHE_TTL_HOURS

os.makedirs(CACHE_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Cache helpers (same pattern as fmp_client / edgar_client)
# ---------------------------------------------------------------------------

def _cache_path(ticker: str) -> str:
    key = hashlib.md5(f"stockanalysis_ratios_{ticker}".encode()).hexdigest()
    return os.path.join(CACHE_DIR, f"{key}.json")


def _cache_read(ticker: str) -> Optional[dict]:
    path = _cache_path(ticker)
    if not os.path.exists(path):
        return None
    age = time.time() - os.path.getmtime(path)
    if age > CACHE_TTL_HOURS * 3600:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _cache_write(ticker: str, data: dict) -> None:
    path = _cache_path(ticker)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Markdown table parser
# ---------------------------------------------------------------------------

def _parse_pct(raw: str) -> Optional[float]:
    """Parse '85.73%' → 85.73, '-0.85' → -0.85, '-' or '' → None."""
    raw = raw.strip()
    if raw in ("", "-", "N/A", "None", "—"):
        return None
    try:
        return float(raw.replace("%", "").replace(",", ""))
    except ValueError:
        return None


def _extract_row(md: str, label: str, col_idx: int = 2) -> Optional[float]:
    """
    Find the first row in a markdown table that contains `label` and return
    the value at col_idx (0 = metric name, 1 = 'Current', 2 = most recent FY).
    """
    for line in md.split("\n"):
        if label in line and "|" in line:
            cells = [c.strip() for c in line.split("|") if c.strip()]
            if len(cells) > col_idx:
                return _parse_pct(cells[col_idx])
    return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_ratios(ticker: str) -> Optional[dict]:
    """
    Scrape stockanalysis.com ratios page for a ticker.
    Returns dict with roic, fcf_yield, earnings_yield, nd_ebitda.
    Values are percentages (e.g. 85.73 for 85.73%) except nd_ebitda (raw ratio).
    Results are cached 24h to disk. Costs 1 Firecrawl credit on cache miss.
    """
    cached = _cache_read(ticker)
    if cached is not None:
        return cached

    url = f"https://stockanalysis.com/stocks/{ticker.lower()}/financials/ratios/"
    print(f"[SA] Scraping {url}...")

    try:
        app = FirecrawlApp(api_key=FIRECRAWL_API_KEY)
        result = app.scrape(url, formats=["markdown"], wait_for=3000)
        md = (
            getattr(result, "markdown", None)
            or (result.get("markdown", "") if isinstance(result, dict) else "")
            or ""
        )
    except Exception as e:
        print(f"[SA] Firecrawl error for {ticker}: {e}")
        return None

    if not md or "Return on Invested Capital" not in md:
        print(f"[SA] No ratio data returned for {ticker}")
        return None

    # col_idx=2 → most recent annual FY (after label and 'Current' columns)
    roic           = _extract_row(md, "Return on Invested Capital (ROIC)", col_idx=2)
    fcf_yield      = _extract_row(md, "FCF Yield",               col_idx=2)
    earnings_yield = _extract_row(md, "Earnings Yield",          col_idx=2)
    nd_ebitda      = _extract_row(md, "Net Debt / EBITDA Ratio", col_idx=2)

    data = {
        "roic":           roic,
        "fcf_yield":      fcf_yield,
        "earnings_yield": earnings_yield,
        "nd_ebitda":      nd_ebitda,
    }
    _cache_write(ticker, data)
    print(f"[SA] {ticker}: ROIC={roic}, FCF yield={fcf_yield}, EY={earnings_yield}, ND/EBITDA={nd_ebitda}")
    return data
