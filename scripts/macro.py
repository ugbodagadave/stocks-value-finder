"""
Macro environment filter.
Sources: FRED API, USASpending.gov (DoD contracts), Congress.gov (NDAA status).
"""
import json
import os
from datetime import datetime
from typing import Optional

import requests

from scripts.config import (
    FRED_API_KEY,
    CONGRESS_API_KEY,
    RESULTS_DIR,
)

os.makedirs(RESULTS_DIR, exist_ok=True)

FRED_BASE  = "https://api.stlouisfed.org/fred/series/observations"
CONGRESS_BASE = "https://api.congress.gov/v3"
USASPENDING_BASE = "https://api.usaspending.gov/api/v2"


# ---------------------------------------------------------------------------
# FRED
# ---------------------------------------------------------------------------

FRED_SERIES = {
    "FDEFX":              "Defense Expenditures",
    "FYONGDA188S":        "Defense % of GDP",
    "A191RL1Q225SBEA":    "Real GDP Growth Rate",
    "CPIAUCSL":           "CPI Inflation",
    "FEDFUNDS":           "Federal Funds Rate",
    "DGS10":              "10Y Treasury Yield",
    "BAA10Y":             "BBB Corp Spread",
    "UNRATE":             "Unemployment Rate",
}


def _fetch_fred_series(series_id: str, limit: int = 8) -> Optional[list]:
    """Fetch last N observations for a FRED series."""
    params = {
        "series_id": series_id,
        "api_key": FRED_API_KEY,
        "file_type": "json",
        "sort_order": "desc",
        "limit": limit,
    }
    try:
        resp = requests.get(FRED_BASE, params=params, timeout=15)
        resp.raise_for_status()
        obs = resp.json().get("observations", [])
        values = []
        for o in obs:
            try:
                values.append(float(o["value"]))
            except (ValueError, KeyError):
                pass
        return values if values else None
    except Exception as e:
        print(f"[MACRO] FRED error for {series_id}: {e}")
        return None


def _score_fred_series(series_id: str, values: list) -> float:
    """
    Score a FRED series 0-100 for value-investing environment.
    Higher score = more supportive environment.
    """
    if not values:
        return 50.0  # neutral

    latest = values[0]
    prior  = values[1] if len(values) > 1 else latest
    trend_up = latest > prior

    score = 50.0

    if series_id == "FDEFX":
        # Defense spending — higher and rising is better (for defense picks)
        score = min(100, 50 + (latest - prior) / max(abs(prior), 1) * 500)

    elif series_id == "FYONGDA188S":
        # Defense % of GDP — higher = better for defense
        score = min(100, latest * 20)  # 5% GDP → 100 score

    elif series_id == "A191RL1Q225SBEA":
        # GDP growth — moderate growth (1-4%) is best for value
        if latest > 4:  score = 60   # overheating
        elif latest > 1: score = 85  # goldilocks
        elif latest > 0: score = 60  # slow
        else:            score = 30  # contraction

    elif series_id == "CPIAUCSL":
        # Inflation — lower is better for value (PV of cash flows)
        if latest < 105:   score = 90
        elif latest < 110: score = 70
        elif latest < 115: score = 50
        else:              score = 30

    elif series_id == "FEDFUNDS":
        # Fed Funds rate — lower is better for equity valuations
        if latest < 2:    score = 85
        elif latest < 4:  score = 65
        elif latest < 6:  score = 45
        else:             score = 30

    elif series_id == "DGS10":
        # 10Y yield — lower is better (higher equity risk premium)
        if latest < 3:    score = 85
        elif latest < 4:  score = 70
        elif latest < 5:  score = 55
        else:             score = 35

    elif series_id == "BAA10Y":
        # Credit spread — lower is better (less distress)
        if latest < 1.5:  score = 85
        elif latest < 2.5: score = 65
        elif latest < 4:  score = 45
        else:             score = 25

    elif series_id == "UNRATE":
        # Unemployment — lower is better
        if latest < 4:    score = 80
        elif latest < 5:  score = 65
        elif latest < 7:  score = 50
        else:             score = 30

    return round(score, 1)


def fetch_fred_data() -> dict:
    """Fetch all FRED series and compute scores."""
    results = {}
    for series_id, name in FRED_SERIES.items():
        values = _fetch_fred_series(series_id)
        score  = _score_fred_series(series_id, values or [])
        results[series_id] = {
            "name": name,
            "values": values,
            "latest": values[0] if values else None,
            "score": score,
        }
        print(f"[MACRO] FRED {series_id}: latest={results[series_id]['latest']} score={score}")
    return results


def _compute_macro_scores(fred: dict) -> tuple:
    """
    general_macro_score: weighted composite of all FRED indicators.
    defense_macro_score: emphasizes defense spending indicators.
    """
    general_weights = {
        "A191RL1Q225SBEA": 0.20,
        "CPIAUCSL":         0.15,
        "FEDFUNDS":         0.15,
        "DGS10":            0.15,
        "BAA10Y":           0.15,
        "UNRATE":           0.10,
        "FDEFX":            0.05,
        "FYONGDA188S":      0.05,
    }
    defense_weights = {
        "FDEFX":            0.35,
        "FYONGDA188S":      0.25,
        "A191RL1Q225SBEA":  0.15,
        "BAA10Y":           0.10,
        "FEDFUNDS":         0.10,
        "DGS10":            0.03,
        "CPIAUCSL":         0.01,
        "UNRATE":           0.01,
    }

    def weighted_avg(weights):
        total_w = 0
        total_s = 0
        for sid, w in weights.items():
            if sid in fred and fred[sid]["score"] is not None:
                total_s += fred[sid]["score"] * w
                total_w += w
        return round(total_s / total_w, 1) if total_w else 50.0

    return weighted_avg(general_weights), weighted_avg(defense_weights)


# ---------------------------------------------------------------------------
# USASpending.gov — DoD contracts
# ---------------------------------------------------------------------------

def fetch_dod_contracts(company_name: str, years: int = 3) -> dict:
    """Search DoD contract awards for a company name."""
    current_year = datetime.now().year
    url = f"{USASPENDING_BASE}/search/spending_by_award/"

    yearly = {}
    for yr in range(current_year - years, current_year):
        payload = {
            "filters": {
                "agencies": [{"type": "funding", "tier": "toptier", "name": "Department of Defense"}],
                "recipient_search_text": [company_name],
                "time_period": [{"start_date": f"{yr}-01-01", "end_date": f"{yr}-12-31"}],
                "award_type_codes": ["A", "B", "C", "D"],
            },
            "fields": ["Award Amount"],
            "page": 1,
            "limit": 1,
            "sort": "Award Amount",
            "order": "desc",
        }
        try:
            resp = requests.post(url, json=payload, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            total = data.get("page_metadata", {}).get("total", 0)
            amount = 0
            results = data.get("results", [])
            if results:
                amount = sum(r.get("Award Amount") or 0 for r in results)
            yearly[str(yr)] = {"contracts": total, "amount": amount}
        except Exception as e:
            print(f"[MACRO] USASpending error for {yr}: {e}")
            yearly[str(yr)] = {"contracts": 0, "amount": 0}

    # YoY momentum score
    amounts = [v["amount"] for v in yearly.values()]
    if len(amounts) >= 2 and amounts[-2] > 0:
        yoy_change = (amounts[-1] - amounts[-2]) / amounts[-2]
        if yoy_change > 0.15:   momentum_score = 85
        elif yoy_change > 0:    momentum_score = 65
        elif yoy_change > -0.1: momentum_score = 45
        else:                   momentum_score = 25
    else:
        momentum_score = 50

    return {
        "yearly": yearly,
        "momentum_score": momentum_score,
        "total_recent": amounts[-1] if amounts else 0,
    }


# ---------------------------------------------------------------------------
# Congress.gov — NDAA status
# ---------------------------------------------------------------------------

def fetch_ndaa_status() -> dict:
    """Fetch NDAA bill status from Congress.gov (header auth)."""
    congress = 119
    headers = {"X-API-Key": CONGRESS_API_KEY}

    ndaa_score = 50  # default neutral
    ndaa_status = "Unknown"
    bills_found = []

    # Search for defense appropriations
    url = f"{CONGRESS_BASE}/bill/{congress}"
    params = {"limit": 5, "query": "defense appropriations", "api_key": CONGRESS_API_KEY}

    try:
        resp = requests.get(url, headers=headers, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        bills = data.get("bills", [])

        for bill in bills:
            title   = bill.get("title", "").lower()
            if "defense" in title or "ndaa" in title or "armed services" in title:
                latest_action = bill.get("latestAction", {})
                action_text   = latest_action.get("text", "").lower()

                bills_found.append({
                    "number": bill.get("number"),
                    "title":  bill.get("title"),
                    "action": latest_action.get("text"),
                    "date":   latest_action.get("actionDate"),
                })

                # Score based on progress
                if "signed into law" in action_text or "enacted" in action_text:
                    ndaa_score  = 95
                    ndaa_status = "Enacted"
                elif "passed" in action_text and ndaa_score < 85:
                    ndaa_score  = 80
                    ndaa_status = "Passed"
                elif "committee" in action_text and ndaa_score < 70:
                    ndaa_score  = 60
                    ndaa_status = "In Committee"
                elif "introduced" in action_text and ndaa_score < 60:
                    ndaa_score  = 40
                    ndaa_status = "Introduced"

    except Exception as e:
        print(f"[MACRO] Congress.gov error: {e}")

    return {
        "congress": congress,
        "bills_found": bills_found,
        "ndaa_score": ndaa_score,
        "ndaa_status": ndaa_status,
    }


# ---------------------------------------------------------------------------
# Master function
# ---------------------------------------------------------------------------

def run_macro(ticker: Optional[str] = None, company_name: Optional[str] = None) -> dict:
    """
    Run full macro analysis.
    ticker/company_name used for USASpending ticker-specific lookup.
    """
    print("\n[MACRO] Fetching FRED data...")
    fred = fetch_fred_data()

    general_score, defense_score = _compute_macro_scores(fred)
    print(f"[MACRO] General macro score: {general_score}")
    print(f"[MACRO] Defense macro score: {defense_score}")

    print("\n[MACRO] Fetching NDAA status...")
    ndaa = fetch_ndaa_status()
    print(f"[MACRO] NDAA status: {ndaa['ndaa_status']} (score={ndaa['ndaa_score']})")

    macro_result = {
        "general_macro_score": general_score,
        "defense_macro_score": defense_score,
        "fred": fred,
        "ndaa": ndaa,
        "fetch_date": datetime.utcnow().strftime("%Y-%m-%d"),
    }

    # Save general macro
    out_path = os.path.join(RESULTS_DIR, "macro.json")
    with open(out_path, "w") as f:
        json.dump(macro_result, f, indent=2, default=str)
    print(f"[MACRO] Saved general macro → {out_path}")

    # Ticker-specific DoD contract lookup
    if ticker and company_name:
        print(f"\n[MACRO] Fetching DoD contracts for {company_name}...")
        dod = fetch_dod_contracts(company_name)
        ticker_macro = {
            "ticker": ticker,
            "dod_contracts": dod,
            "defense_macro_score": defense_score,
            "ndaa_score": ndaa["ndaa_score"],
            "macro_score": round(0.5 * defense_score + 0.5 * ndaa["ndaa_score"], 1),
        }
        t_path = os.path.join(RESULTS_DIR, f"macro_{ticker}.json")
        with open(t_path, "w") as f:
            json.dump(ticker_macro, f, indent=2, default=str)
        print(f"[MACRO] Saved ticker macro → {t_path}")
        macro_result["ticker_macro"] = ticker_macro

    return macro_result


if __name__ == "__main__":
    import sys
    ticker = sys.argv[1] if len(sys.argv) > 1 else None
    run_macro(ticker)
