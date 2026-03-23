"""
Universe screener — Firecrawl + Finviz.
Scrapes Finviz screener, applies market filters, ranks by quick composite.
"""
import json
import os
import re
from typing import Optional

from firecrawl import FirecrawlApp

from scripts.config import (
    FIRECRAWL_API_KEY,
    FINVIZ_URL,
    MAX_SCREEN_PAGES,
    TARGET_CAP_MIN,
    TARGET_CAP_MAX,
    MIN_AVG_VOLUME,
    EXCLUDED_SECTORS,
    DEFENSE_TICKERS,
    DEFAULT_SHORTLIST,
    SHORTLIST_FILE,
    RESULTS_DIR,
)
from scripts import market_client

os.makedirs(RESULTS_DIR, exist_ok=True)


def scrape_finviz_tickers() -> list:
    """
    Scrape Finviz screener via Firecrawl.
    Returns deduplicated list of uppercase ticker symbols.
    """
    app = FirecrawlApp(api_key=FIRECRAWL_API_KEY)
    tickers = []

    for page in range(MAX_SCREEN_PAGES):
        offset = page * 20 + 1
        url = f"{FINVIZ_URL}&r={offset}"
        print(f"[SCREEN] Scraping Finviz page {page+1} (offset {offset})...")
        try:
            result = app.scrape(url, formats=["html"])
            html = ""
            if hasattr(result, "raw_html") and result.raw_html:
                html = result.raw_html
            elif hasattr(result, "html") and result.html:
                html = result.html
            elif isinstance(result, dict):
                html = result.get("raw_html", "") or result.get("html", "")

            page_tickers = _parse_tickers_from_html(html)
            if not page_tickers:
                print(f"[SCREEN] No tickers found on page {page+1}, stopping.")
                break
            tickers.extend(page_tickers)
            print(f"[SCREEN] Page {page+1}: found {len(page_tickers)} tickers")
        except Exception as e:
            print(f"[SCREEN] Firecrawl error on page {page+1}: {e}")
            break

    unique = list(dict.fromkeys(t.upper() for t in tickers))
    print(f"[SCREEN] Total unique tickers scraped: {len(unique)}")
    return unique


def _parse_tickers_from_html(html: str) -> list:
    """
    Extract ticker symbols from Finviz screener HTML.
    Finviz renders tickers as links: /quote.ashx?t=TICKER
    """
    if not html:
        return []
    pattern = r'/quote\.ashx\?t=([A-Z]{1,5})'
    matches = re.findall(pattern, html)
    return list(dict.fromkeys(matches))  # preserve order, deduplicate


def apply_market_filters(tickers: list) -> list:
    """Filter tickers by market cap, volume, and sector."""
    passing = []
    for ticker in tickers:
        try:
            d = market_client.get_market_data(ticker)
            cap = d.get("market_cap")
            vol = d.get("avg_volume")
            sector = d.get("sector", "")

            if cap is None or vol is None:
                continue
            if not (TARGET_CAP_MIN <= cap <= TARGET_CAP_MAX):
                continue
            if vol < MIN_AVG_VOLUME:
                continue
            if sector in EXCLUDED_SECTORS:
                continue

            passing.append(ticker)
        except Exception as e:
            print(f"[SCREEN] Filter error for {ticker}: {e}")
    return passing


def score_and_rank(tickers: list) -> list:
    """
    Quick composite score from PE, PB, ROE percentile ranks.
    Lower PE/PB = better (35% each). Higher ROE = better (30%).
    """
    records = []
    for ticker in tickers:
        try:
            info = market_client.get_market_data(ticker)
            import yfinance as yf
            raw = yf.Ticker(ticker).info
            pe  = raw.get("trailingPE") or raw.get("forwardPE")
            pb  = raw.get("priceToBook")
            roe = raw.get("returnOnEquity")
            records.append({
                "ticker": ticker,
                "pe": pe,
                "pb": pb,
                "roe": roe,
                "name": info.get("name", ticker),
                "market_cap": info.get("market_cap"),
                "sector": info.get("sector"),
            })
        except Exception as e:
            print(f"[SCREEN] Score error for {ticker}: {e}")

    if not records:
        return []

    # Build percentile rank lists (handle None values gracefully)
    def pct_rank(values, lower_is_better=True):
        valid = [(v, i) for i, v in enumerate(values) if v is not None]
        n = len(valid)
        if n == 0:
            return [50.0] * len(values)
        valid_sorted = sorted(valid, key=lambda x: x[0], reverse=not lower_is_better)
        ranks = {}
        for rank, (_, idx) in enumerate(valid_sorted):
            ranks[idx] = (rank + 1) / n * 100
        return [ranks.get(i, 50.0) for i in range(len(values))]

    pe_vals  = [r["pe"]  for r in records]
    pb_vals  = [r["pb"]  for r in records]
    roe_vals = [r["roe"] for r in records]

    pe_ranks  = pct_rank(pe_vals,  lower_is_better=True)
    pb_ranks  = pct_rank(pb_vals,  lower_is_better=True)
    roe_ranks = pct_rank(roe_vals, lower_is_better=False)

    for i, r in enumerate(records):
        r["composite_score"] = (
            0.35 * pe_ranks[i]
            + 0.35 * pb_ranks[i]
            + 0.30 * roe_ranks[i]
        )

    records.sort(key=lambda x: x["composite_score"], reverse=True)
    return records


def main(defense: bool = False, top_n: int = DEFAULT_SHORTLIST) -> list:
    """
    Full screening pipeline.
    Returns list of shortlisted tickers.
    """
    tickers = scrape_finviz_tickers()

    if defense:
        # Prepend defense tickers (deduplicated)
        tickers = list(dict.fromkeys(DEFENSE_TICKERS + tickers))
        print(f"[SCREEN] Defense mode: prepended {len(DEFENSE_TICKERS)} defense tickers")

    print(f"[SCREEN] Applying market filters to {len(tickers)} tickers...")
    passing = apply_market_filters(tickers)
    print(f"[SCREEN] {len(passing)} tickers passed market filters")

    if not passing:
        print("[SCREEN] No tickers passed filters — check Finviz URL or filter settings")
        return []

    print("[SCREEN] Scoring and ranking...")
    ranked = score_and_rank(passing)
    shortlist = ranked[:top_n]

    # Save shortlist
    shortlist_tickers = [r["ticker"] for r in shortlist]
    with open(SHORTLIST_FILE, "w") as f:
        json.dump({"tickers": shortlist_tickers, "details": shortlist}, f, indent=2)
    print(f"[SCREEN] Saved shortlist ({len(shortlist_tickers)} tickers) → {SHORTLIST_FILE}")

    # Print table
    print(f"\n{'Rank':<5} {'Ticker':<8} {'Name':<30} {'Cap ($B)':<10} {'Score':<8}")
    print("-" * 65)
    for i, r in enumerate(shortlist, 1):
        cap = f"{r['market_cap']/1e9:.1f}" if r.get("market_cap") else "N/A"
        print(f"{i:<5} {r['ticker']:<8} {str(r.get('name',''))[:29]:<30} {cap:<10} {r['composite_score']:.1f}")

    return shortlist_tickers


if __name__ == "__main__":
    import sys
    defense_flag = "--defense" in sys.argv
    main(defense=defense_flag)
