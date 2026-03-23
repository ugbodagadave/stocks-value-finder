"""
Moat scoring engine.
Method A: Financial proxy scoring from EDGAR data.
Method B: 10-K text analysis from SEC EDGAR submissions.
Combined: 45% financial proxy + 55% text evidence.
"""
import json
import os
import re
from typing import Optional

import requests

from scripts.config import RESULTS_DIR, CACHE_DIR
from scripts import edgar_client

os.makedirs(RESULTS_DIR, exist_ok=True)
os.makedirs(CACHE_DIR, exist_ok=True)

HEADERS = {"User-Agent": "ValueHunter research@valuehunter.com"}

# ---------------------------------------------------------------------------
# Moat type definitions
# ---------------------------------------------------------------------------

MOAT_TYPES = [
    "cost_advantage",
    "switching_costs",
    "network_effects",
    "intangible_assets",
    "efficient_scale",
]

MOAT_LABELS = {
    "cost_advantage":   "Cost Advantage",
    "switching_costs":  "Switching Costs",
    "network_effects":  "Network Effects",
    "intangible_assets": "Intangible Assets",
    "efficient_scale":  "Efficient Scale",
}

# ---------------------------------------------------------------------------
# Method A: Financial proxy scoring
# ---------------------------------------------------------------------------

def _safe_div(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def score_financial_proxies(d: dict) -> dict:
    """
    Score each moat type 0-100 from financial ratios.
    d is the flat financials dict from edgar_client / analyze.
    """
    scores = {t: 0 for t in MOAT_TYPES}

    rev    = d.get("revenue_ttm") or 0
    rev_py = d.get("revenue_py")  or 0
    gp     = d.get("gross_profit_ttm") or 0
    gp_py  = d.get("gross_profit_py")  or 0
    ebit   = d.get("ebit_ttm") or 0
    capex  = d.get("capex_ttm") or 0
    rd     = d.get("rd_ttm") or 0
    ta     = d.get("total_assets") or 1
    ta_py  = d.get("total_assets_py") or 1
    nwc    = d.get("nwc") or 1

    gm_now = gp / rev        if rev   else None
    gm_py  = gp_py / rev_py  if rev_py else None
    roic   = ebit / (nwc + (d.get("ppe_net") or 0)) if (nwc + (d.get("ppe_net") or 0)) != 0 else None
    at_now = rev / ta
    at_py  = rev_py / ta_py if ta_py else None
    capex_pct = capex / rev if rev else None
    rd_pct    = rd / rev    if rev else None

    rev_growth = (rev - rev_py) / rev_py if rev_py else None

    # --- Cost Advantage ---
    cost_score = 0
    if gm_now is not None:
        cost_score += min(40, int(gm_now * 100))   # up to 40 pts for high GM
    if gm_py is not None and gm_now is not None and gm_now >= gm_py:
        cost_score += 20                             # stable/improving GM
    if at_py is not None and at_now > at_py:
        cost_score += 20                             # improving asset turn
    if rev_growth is not None and rev_growth > 0.05 and gm_now and gm_now > 0.3:
        cost_score += 20                             # operating leverage signal
    scores["cost_advantage"] = min(100, cost_score)

    # --- Switching Costs ---
    sw_score = 0
    if roic is not None:
        if roic > 0.15:  sw_score += 40
        elif roic > 0.10: sw_score += 20
    if gm_now is not None and gm_now > 0.4:
        sw_score += 30                               # high gross margin = pricing power
    if rev_growth is not None and abs(rev_growth) < 0.15:
        sw_score += 30                               # low revenue volatility
    scores["switching_costs"] = min(100, sw_score)

    # --- Network Effects ---
    net_score = 0
    if rev_growth is not None and rev_growth > 0.15:
        net_score += 40                              # accelerating growth
    if rd_pct is not None and rd_pct > 0.05:
        net_score += 30                              # high R&D intensity
    if gm_now is not None and rev_growth is not None and gm_now > 0.5 and rev_growth > 0.1:
        net_score += 30                              # improving margins at scale
    scores["network_effects"] = min(100, net_score)

    # --- Intangible Assets ---
    int_score = 0
    if gm_now is not None and gm_now > 0.5:
        int_score += 40                              # high gross margin → brand/IP
    if rd_pct is not None and rd_pct > 0.05:
        int_score += 30
    elif rd_pct is not None and rd_pct > 0.02:
        int_score += 15
    if roic is not None and roic > 0.20:
        int_score += 30                              # high ROIC → intangible advantage
    scores["intangible_assets"] = min(100, int_score)

    # --- Efficient Scale ---
    eff_score = 0
    if capex_pct is not None and capex_pct > 0.05:
        eff_score += 40                              # high CapEx relative to revenue
    if rev_growth is not None and abs(rev_growth) < 0.08:
        eff_score += 30                              # very stable revenue
    if roic is not None and roic > 0.12:
        eff_score += 30                              # consistent ROIC
    scores["efficient_scale"] = min(100, eff_score)

    return scores


# ---------------------------------------------------------------------------
# Method B: 10-K text analysis
# ---------------------------------------------------------------------------

# Keyword rubrics per moat type — each entry is a question + keywords
KEYWORD_RUBRIC = {
    "cost_advantage": [
        ("low-cost producer", ["low-cost", "lowest cost", "cost advantage", "cost leader"]),
        ("scale economies",   ["economies of scale", "scale benefit", "cost per unit"]),
        ("efficiency gains",  ["efficiency", "lean manufacturing", "operating leverage"]),
        ("supplier power",    ["long-term supply", "exclusive supplier", "vertical integr"]),
    ],
    "switching_costs": [
        ("customer lock-in",  ["switching cost", "long-term contract", "multi-year contract"]),
        ("embedded systems",  ["embedded", "mission-critical", "integrated platform"]),
        ("recurring revenue", ["recurring revenue", "subscription", "renewal rate", "retention"]),
        ("training burden",   ["training", "certification", "implementation", "onboarding"]),
        # Defense additions
        ("sole-source",       ["sole-source", "classified", "congressionally mandated",
                               "platform of record", "prime contractor"]),
    ],
    "network_effects": [
        ("platform growth",   ["network effect", "platform", "ecosystem", "marketplace"]),
        ("user growth",       ["growing user base", "active users", "participants"]),
        ("data advantage",    ["data advantage", "proprietary data", "data moat"]),
        ("viral dynamics",    ["viral", "word of mouth", "referral"]),
    ],
    "intangible_assets": [
        ("brand power",       ["brand", "trademark", "reputation", "premium pricing"]),
        ("patents/IP",        ["patent", "intellectual property", "proprietary technology", "trade secret"]),
        ("regulatory moat",   ["regulatory approval", "FDA", "license", "certification", "accreditation"]),
        ("government contracts", ["government contract", "federal contract", "DoD", "defense contract",
                                  "sole-source", "classified"]),
    ],
    "efficient_scale": [
        ("natural monopoly",  ["market leader", "dominant", "only provider", "natural monopoly"]),
        ("high barriers",     ["high capital requirement", "barrier to entry", "capital intensive"]),
        ("niche market",      ["niche market", "specialized market", "limited addressable market"]),
        ("infrastructure",    ["infrastructure", "pipeline", "transmission", "network asset"]),
    ],
}


def _fetch_10k_text(cik: str) -> Optional[str]:
    """Fetch Item 1 Business section from most recent 10-K."""
    submissions = edgar_client.get_submissions(cik)
    if not submissions:
        return None

    filings = submissions.get("filings", {}).get("recent", {})
    forms = filings.get("form", [])
    accns = filings.get("accessionNumber", [])
    docs  = filings.get("primaryDocument", [])

    # Find most recent 10-K
    for i, form in enumerate(forms):
        if form == "10-K" and i < len(accns):
            accn_clean = accns[i].replace("-", "")
            doc = docs[i] if i < len(docs) else "index.htm"
            url = (
                f"https://www.sec.gov/Archives/edgar/data/"
                f"{int(cik)}/{accn_clean}/{doc}"
            )
            # Try fetching the primary document
            try:
                import time
                time.sleep(0.15)
                resp = requests.get(url, headers=HEADERS, timeout=30)
                if resp.status_code == 200:
                    return resp.text[:200_000]  # limit to first 200KB
            except Exception as e:
                print(f"[MOAT] Failed to fetch 10-K text: {e}")
                return None
    return None


def score_text_evidence(text: str, ticker: str = "") -> dict:
    """Score moat types 0-100 from keyword rubric against 10-K text."""
    if not text:
        return {t: 50 for t in MOAT_TYPES}  # neutral if no text

    text_lower = text.lower()
    scores = {}

    for moat_type, questions in KEYWORD_RUBRIC.items():
        hits = 0
        for _question, keywords in questions:
            if any(kw.lower() in text_lower for kw in keywords):
                hits += 1
        # hits / total questions → 0-100
        scores[moat_type] = int(hits / len(questions) * 100)

    return scores


# ---------------------------------------------------------------------------
# Combined scoring
# ---------------------------------------------------------------------------

def score_moat(ticker: str, financials: Optional[dict] = None) -> dict:
    """
    Run both methods and combine: 45% financial proxy + 55% text.
    Reads financials from results/{ticker}.json if not provided.
    """
    # Load financials
    if financials is None:
        path = os.path.join(RESULTS_DIR, f"{ticker}.json")
        if os.path.exists(path):
            with open(path) as f:
                loaded = json.load(f)
                financials = loaded.get("data", loaded)
        else:
            financials = {}

    d = financials if financials else {}

    print(f"[MOAT] Scoring moat for {ticker}...")

    # Method A
    proxy_scores = score_financial_proxies(d)
    print(f"[MOAT] Financial proxy scores: {proxy_scores}")

    # Method B — fetch 10-K text
    cik = d.get("cik") or edgar_client.get_cik(ticker)
    text_scores = {t: 50 for t in MOAT_TYPES}  # default neutral
    text_available = False
    if cik:
        text = _fetch_10k_text(cik)
        if text:
            text_scores = score_text_evidence(text, ticker)
            text_available = True
            print(f"[MOAT] Text evidence scores: {text_scores}")
        else:
            print(f"[MOAT] 10-K text unavailable — using neutral text scores")
    else:
        print(f"[MOAT] CIK not found — using neutral text scores")

    # Combine
    combined = {}
    for t in MOAT_TYPES:
        combined[t] = round(0.45 * proxy_scores[t] + 0.55 * text_scores[t], 1)

    overall = round(max(combined.values()), 1)
    best_type = max(combined, key=combined.get)

    if overall >= 75:
        verdict = "Strong Moat"
    elif overall >= 50:
        verdict = "Narrow Moat"
    elif overall >= 25:
        verdict = "Weak Moat"
    else:
        verdict = "No Moat"

    result = {
        "ticker": ticker,
        "proxy_scores": proxy_scores,
        "text_scores": text_scores,
        "text_available": text_available,
        "combined_scores": combined,
        "overall_score": overall,
        "best_moat_type": MOAT_LABELS.get(best_type, best_type),
        "verdict": verdict,
        "moat_score": overall,  # alias for rank.py
    }

    # Print summary
    print(f"\n  {'Moat Type':<22} {'Proxy':>8} {'Text':>8} {'Combined':>10}")
    print(f"  {'-'*52}")
    for t in MOAT_TYPES:
        print(f"  {MOAT_LABELS[t]:<22} {proxy_scores[t]:>8.0f} {text_scores[t]:>8.0f} {combined[t]:>10.1f}")
    print(f"\n  Overall: {overall:.1f} → {verdict}  (Best: {MOAT_LABELS[best_type]})")

    # Save
    out_path = os.path.join(RESULTS_DIR, f"{ticker}_moat.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=2)
    print(f"[MOAT] Saved → {out_path}")

    return result


if __name__ == "__main__":
    import sys
    ticker = sys.argv[1] if len(sys.argv) > 1 else "CALM"
    score_moat(ticker)
