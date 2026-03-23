"""
Weighted composite ranking engine.
Loads all results/*.json, applies percentile ranking, outputs final table.
"""
import json
import os
from typing import Optional

import pandas as pd

from scripts.config import (
    RANK_WEIGHTS,
    THRESHOLDS,
    RESULTS_DIR,
    REPORT_CSV,
    REPORT_JSON,
)

os.makedirs(RESULTS_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Load all ticker results
# ---------------------------------------------------------------------------

def load_results(results_dir: str = RESULTS_DIR) -> list:
    """Load all {ticker}.json result files (skip macro, moat, final_ranking)."""
    records = []
    for fname in os.listdir(results_dir):
        if not fname.endswith(".json"):
            continue
        if "_moat" in fname or fname.startswith("macro") or fname.startswith("final_ranking"):
            continue
        path = os.path.join(results_dir, fname)
        try:
            with open(path) as f:
                data = json.load(f)
            if data.get("ticker") and "metrics" in data:
                records.append(data)
        except Exception as e:
            print(f"[RANK] Failed to load {fname}: {e}")
    return records


def load_moat(ticker: str, results_dir: str = RESULTS_DIR) -> Optional[dict]:
    path = os.path.join(results_dir, f"{ticker}_moat.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


def load_macro(results_dir: str = RESULTS_DIR) -> Optional[dict]:
    path = os.path.join(results_dir, "macro.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


def load_ticker_macro(ticker: str, results_dir: str = RESULTS_DIR) -> Optional[dict]:
    path = os.path.join(results_dir, f"macro_{ticker}.json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


# ---------------------------------------------------------------------------
# Percentile ranking
# ---------------------------------------------------------------------------

def percentile_rank(values: list, lower_is_better: bool = False) -> list:
    """
    Assign 0-100 percentile rank to each value.
    None values get rank 0 (unknown = lowest).
    """
    n = len(values)
    valid = [(v, i) for i, v in enumerate(values) if v is not None]
    if not valid:
        return [0.0] * n

    sorted_valid = sorted(valid, key=lambda x: x[0], reverse=lower_is_better)
    m = len(sorted_valid)

    # Assign average rank for tied values
    rank_map = {}
    i = 0
    while i < m:
        j = i
        while j < m - 1 and sorted_valid[j][0] == sorted_valid[j + 1][0]:
            j += 1
        avg_rank = ((i + 1) + (j + 1)) / 2 / m * 100
        for k in range(i, j + 1):
            rank_map[sorted_valid[k][1]] = avg_rank
        i = j + 1

    return [rank_map.get(i, 0.0) for i in range(n)]


# ---------------------------------------------------------------------------
# Hard disqualification
# ---------------------------------------------------------------------------

def is_disqualified(record: dict) -> tuple:
    """Returns (bool, reason)."""
    bear_mos = record.get("bear_mos")
    fscore   = record.get("fscore")

    if bear_mos is not None and bear_mos <= THRESHOLDS["min_bear_mos_pct"]:
        return True, f"Bear MOS={bear_mos:.1f}% ≤ 0 (non-negotiable)"
    if fscore is not None and fscore < THRESHOLDS["min_fscore"]:
        return True, f"F-Score={fscore} < {THRESHOLDS['min_fscore']} (non-negotiable)"
    return False, ""


# ---------------------------------------------------------------------------
# Conviction levels
# ---------------------------------------------------------------------------

def conviction_level(score: float, metric_count: int) -> tuple:
    """Returns (conviction, position_size_str)."""
    if score >= 75 and metric_count >= 10:
        return "Strong Buy", "5–8% position"
    if score >= 55 and metric_count >= 7:
        return "Buy", "3–5% position"
    if score >= 40:
        return "Speculative", "1–3% position"
    return "Disqualified", "0%"


# ---------------------------------------------------------------------------
# Master ranking function
# ---------------------------------------------------------------------------

def rank_tickers(results_dir: str = RESULTS_DIR) -> list:
    records = load_results(results_dir)
    if not records:
        print("[RANK] No result files found in results/")
        return []

    macro = load_macro(results_dir)
    general_macro_score = macro.get("general_macro_score", 50) if macro else 50

    print(f"[RANK] Loaded {len(records)} ticker results")

    # Enrich with moat and macro scores
    for r in records:
        ticker = r["ticker"]

        moat_data = load_moat(ticker, results_dir)
        r["moat"] = moat_data.get("moat_score", 50) if moat_data else 50

        ticker_macro = load_ticker_macro(ticker, results_dir)
        if ticker_macro:
            r["macro"] = ticker_macro.get("macro_score", general_macro_score)
        else:
            r["macro"] = general_macro_score

    # Disqualify
    active = []
    disqualified = []
    for r in records:
        dq, reason = is_disqualified(r)
        r["disqualified"] = dq
        r["dq_reason"] = reason
        if dq:
            disqualified.append(r)
        else:
            active.append(r)

    print(f"[RANK] {len(active)} active, {len(disqualified)} disqualified")

    # Percentile-rank quantitative metrics
    quant_metrics = {
        "bear_mos":        False,  # higher is better
        "base_mos":        False,
        "fscore":          False,
        "fcf_yield":       False,
        "roic":            False,
        "earnings_yield":  False,
        "zscore":          False,
        "mscore":          True,   # lower M-score is better (less manipulation)
        "nd_ebitda":       True,   # lower is better
    }

    all_records = active + disqualified

    for metric, lower_better in quant_metrics.items():
        values = [r.get(metric) for r in all_records]
        ranks  = percentile_rank(values, lower_is_better=lower_better)
        for r, rank in zip(all_records, ranks):
            r[f"{metric}_pct"] = rank if not r["disqualified"] else 0.0

    # Compute weighted composite
    for r in all_records:
        if r["disqualified"]:
            r["composite_score"] = 0.0
            continue

        score = 0.0
        for metric, weight in RANK_WEIGHTS.items():
            if metric in ("moat", "macro"):
                # Direct 0-100 scores
                val = r.get(metric, 50)
                score += (val / 100) * weight * 100
            else:
                pct_key = f"{metric}_pct"
                score += r.get(pct_key, 0) * weight

        r["composite_score"] = round(score, 2)

    # Count non-null metrics for conviction
    for r in all_records:
        r["metric_count"] = sum(
            1 for k in quant_metrics
            if r.get(k) is not None
        ) + (1 if r.get("moat") else 0) + (1 if r.get("macro") else 0)

    # Sort
    all_records.sort(key=lambda x: x["composite_score"], reverse=True)

    # Assign conviction
    for r in all_records:
        conviction, pos_size = conviction_level(r["composite_score"], r.get("metric_count", 0))
        if r["disqualified"]:
            conviction, pos_size = "Disqualified", "0%"
        r["conviction"] = conviction
        r["position_size"] = pos_size

    # Print table
    _print_ranking(all_records)

    # Save
    _save_results(all_records)

    return all_records


def _print_ranking(records: list) -> None:
    print(f"\n{'='*90}")
    print(f"  VALUE HUNTER — FINAL RANKING")
    print(f"{'='*90}")
    print(
        f"  {'#':<4} {'Ticker':<8} {'Name':<28} {'Score':>7} {'BearMOS':>8} "
        f"{'F-Score':>8} {'ROIC':>7} {'Conviction':<15}"
    )
    print(f"  {'-'*86}")

    for i, r in enumerate(records, 1):
        dq   = " [DQ]" if r["disqualified"] else ""
        name = str(r.get("name", r["ticker"]))[:27]
        bear = f"{r.get('bear_mos'):.1f}%" if r.get("bear_mos") is not None else "N/A"
        fsc  = str(r.get("fscore", "N/A"))
        roic = f"{r.get('roic'):.1f}%" if r.get("roic") is not None else "N/A"
        print(
            f"  {i:<4} {r['ticker']:<8} {name:<28} "
            f"{r['composite_score']:>7.1f} {bear:>8} {fsc:>8} {roic:>7} "
            f"{r['conviction']}{dq}"
        )
    print()


def _save_results(records: list) -> None:
    # JSON
    with open(REPORT_JSON, "w") as f:
        json.dump(records, f, indent=2, default=str)
    print(f"[RANK] Saved → {REPORT_JSON}")

    # CSV
    rows = []
    for r in records:
        rows.append({
            "ticker":          r["ticker"],
            "name":            r.get("name", ""),
            "sector":          r.get("sector", ""),
            "price":           r.get("price"),
            "market_cap":      r.get("market_cap"),
            "composite_score": r["composite_score"],
            "conviction":      r["conviction"],
            "position_size":   r["position_size"],
            "bear_mos":        r.get("bear_mos"),
            "base_mos":        r.get("base_mos"),
            "fscore":          r.get("fscore"),
            "fcf_yield":       r.get("fcf_yield"),
            "roic":            r.get("roic"),
            "earnings_yield":  r.get("earnings_yield"),
            "zscore":          r.get("zscore"),
            "mscore":          r.get("mscore"),
            "nd_ebitda":       r.get("nd_ebitda"),
            "moat_score":      r.get("moat"),
            "macro_score":     r.get("macro"),
            "disqualified":    r["disqualified"],
            "dq_reason":       r.get("dq_reason", ""),
        })
    df = pd.DataFrame(rows)
    df.to_csv(REPORT_CSV, index=False)
    print(f"[RANK] Saved → {REPORT_CSV}")


if __name__ == "__main__":
    rank_tickers()
