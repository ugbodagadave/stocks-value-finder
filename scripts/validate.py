"""
External validation module.
Cross-checks EDGAR-derived metrics against two independent sources:
  - yfinance: computes Piotroski F-Score and Altman Z-Score from YF statements
  - stockanalysis.com (via Firecrawl): pre-computed ROIC, FCF yield,
    earnings yield, and ND/EBITDA

For each metric:
  - EDGAR = None, external has value  → fill the gap, flag 'ext_filled'
  - Both present, agree               → flag 'validated'
  - Both present, disagree            → keep EDGAR, flag 'disputed'
  - EDGAR DQ'd (fscore < 6) but YF >= 6 → flag 'disputed_dq'  [critical]
  - EDGAR passes (fscore >= 6) but YF < 6 → flag 'ext_warns'

Patched values are written back to results/{ticker}.json so rank.py
picks up the corrected/filled data automatically.
"""
import json
import os
import sys
from datetime import datetime
from typing import Optional

from scripts.config import RESULTS_DIR, VALIDATION_THRESHOLDS
from scripts import yf_client, stockanalysis_client

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

os.makedirs(RESULTS_DIR, exist_ok=True)

# Hard-DQ threshold for F-Score (mirrors rank.py / THRESHOLDS)
FSCORE_DQ_THRESHOLD = 6


# ---------------------------------------------------------------------------
# Comparison helpers
# ---------------------------------------------------------------------------

def _relative_diff(edgar: float, ext: float) -> float:
    """Relative difference |ext - edgar| / |edgar|. Returns inf if edgar == 0."""
    if edgar == 0:
        return float("inf") if ext != 0 else 0.0
    return abs(ext - edgar) / abs(edgar)


def _compare_metric(
    metric: str,
    edgar_val: Optional[float],
    ext_val: Optional[float],
    absolute: bool = False,
) -> dict:
    """
    Returns a comparison result dict:
      edgar, ext, flag, filled_value (the value to write back, or None if no change)
    """
    threshold = VALIDATION_THRESHOLDS.get(metric, 0.15)

    if edgar_val is None and ext_val is None:
        return {"edgar": None, "ext": None, "flag": "both_unavailable", "filled_value": None}

    if edgar_val is None and ext_val is not None:
        return {"edgar": None, "ext": ext_val, "flag": "ext_filled", "filled_value": ext_val}

    if edgar_val is not None and ext_val is None:
        return {"edgar": edgar_val, "ext": None, "flag": "ext_unavailable", "filled_value": None}

    # Both present — compare
    if absolute:
        diff   = abs(ext_val - edgar_val)
        agrees = diff <= threshold
    else:
        diff   = _relative_diff(edgar_val, ext_val)
        agrees = diff <= threshold

    flag = "validated" if agrees else "disputed"
    return {"edgar": edgar_val, "ext": ext_val, "flag": flag, "filled_value": None}


def _compare_fscore(edgar_val: Optional[int], yf_val: Optional[int]) -> dict:
    """F-Score comparison with DQ-dispute logic."""
    base = _compare_metric("fscore", edgar_val, yf_val, absolute=True)

    if edgar_val is not None and yf_val is not None:
        edgar_dq = edgar_val < FSCORE_DQ_THRESHOLD
        yf_dq    = yf_val   < FSCORE_DQ_THRESHOLD
        if edgar_dq and not yf_dq:
            base["flag"] = "disputed_dq"   # EDGAR excluded a ticker YF would pass
        elif not edgar_dq and yf_dq:
            base["flag"] = "ext_warns"     # YF would DQ a ticker EDGAR passed

    return base


# ---------------------------------------------------------------------------
# Per-ticker validation
# ---------------------------------------------------------------------------

def validate_ticker(ticker: str) -> dict:
    """
    Load results/{ticker}.json, fetch external data, compare metrics,
    patch JSON in-place, return summary dict.
    """
    result_path = os.path.join(RESULTS_DIR, f"{ticker}.json")
    if not os.path.exists(result_path):
        print(f"[VALIDATE] {ticker}: result file not found — skipping.")
        return {"ticker": ticker, "error": "result file not found"}

    with open(result_path, "r", encoding="utf-8") as f:
        result = json.load(f)

    print(f"[VALIDATE] Fetching external data for {ticker}...")
    yf_scores = yf_client.get_scores(ticker)
    sa_ratios  = stockanalysis_client.get_ratios(ticker)

    comparisons = {}
    patches     = {}   # fields to overwrite in the result JSON
    flags       = []   # human-readable flag list for report

    # --- F-Score (Piotroski) — from yfinance ---
    edgar_f = result.get("fscore")
    yf_f    = yf_scores.get("fscore") if yf_scores else None
    comp    = _compare_fscore(edgar_f, yf_f)
    comparisons["fscore"] = comp
    if comp["filled_value"] is not None:
        patches["fscore"] = comp["filled_value"]
    if comp["flag"] not in ("validated", "ext_unavailable", "both_unavailable"):
        flags.append(f"fscore:{comp['flag']}")

    # --- Altman Z-Score — from yfinance ---
    edgar_z = result.get("zscore")
    yf_z    = yf_scores.get("zscore") if yf_scores else None
    comp    = _compare_metric("zscore", edgar_z, yf_z)
    comparisons["zscore"] = comp
    if comp["filled_value"] is not None:
        patches["zscore"] = comp["filled_value"]
    if comp["flag"] not in ("validated", "ext_unavailable", "both_unavailable"):
        flags.append(f"zscore:{comp['flag']}")

    # --- ROIC — from stockanalysis.com ---
    edgar_roic = result.get("roic")
    sa_roic    = sa_ratios.get("roic") if sa_ratios else None
    comp       = _compare_metric("roic", edgar_roic, sa_roic)
    comparisons["roic"] = comp
    if comp["filled_value"] is not None:
        patches["roic"] = comp["filled_value"]
    if comp["flag"] not in ("validated", "ext_unavailable", "both_unavailable"):
        flags.append(f"roic:{comp['flag']}")

    # --- FCF Yield — from stockanalysis.com ---
    edgar_fcf = result.get("fcf_yield")
    sa_fcf    = sa_ratios.get("fcf_yield") if sa_ratios else None
    comp      = _compare_metric("fcf_yield", edgar_fcf, sa_fcf)
    comparisons["fcf_yield"] = comp
    if comp["filled_value"] is not None:
        patches["fcf_yield"] = comp["filled_value"]
    if comp["flag"] not in ("validated", "ext_unavailable", "both_unavailable"):
        flags.append(f"fcf_yield:{comp['flag']}")

    # --- Earnings Yield — from stockanalysis.com ---
    edgar_ey = result.get("earnings_yield")
    sa_ey    = sa_ratios.get("earnings_yield") if sa_ratios else None
    comp     = _compare_metric("earnings_yield", edgar_ey, sa_ey)
    comparisons["earnings_yield"] = comp
    if comp["filled_value"] is not None:
        patches["earnings_yield"] = comp["filled_value"]
    if comp["flag"] not in ("validated", "ext_unavailable", "both_unavailable"):
        flags.append(f"earnings_yield:{comp['flag']}")

    # --- ND/EBITDA — from stockanalysis.com ---
    edgar_nd = result.get("nd_ebitda")
    sa_nd    = sa_ratios.get("nd_ebitda") if sa_ratios else None
    comp     = _compare_metric("nd_ebitda", edgar_nd, sa_nd)
    comparisons["nd_ebitda"] = comp
    if comp["filled_value"] is not None:
        patches["nd_ebitda"] = comp["filled_value"]
    if comp["flag"] not in ("validated", "ext_unavailable", "both_unavailable"):
        flags.append(f"nd_ebitda:{comp['flag']}")

    # --- Apply patches and write validation metadata ---
    result.update(patches)
    result["validation"] = {
        "validated_at":    datetime.utcnow().strftime("%Y-%m-%d"),
        "sources":         {"fscore": "yfinance", "zscore": "yfinance",
                            "roic": "stockanalysis", "fcf_yield": "stockanalysis",
                            "earnings_yield": "stockanalysis", "nd_ebitda": "stockanalysis"},
        "comparisons":     comparisons,
        "patches_applied": list(patches.keys()),
        "flags":           flags,
    }

    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, default=str)

    n_filled   = len(patches)
    n_disputed = sum(1 for fl in flags if "disputed" in fl or "warns" in fl)
    print(f"[VALIDATE] {ticker}: {n_filled} gaps filled, {n_disputed} disputes, flags={flags or 'none'}")

    return {
        "ticker":      ticker,
        "patches":     list(patches.keys()),
        "flags":       flags,
        "comparisons": comparisons,
    }


# ---------------------------------------------------------------------------
# Batch validation + report
# ---------------------------------------------------------------------------

def run_validation(tickers: list) -> list:
    """
    Validate a list of tickers, print a summary table, save validation_report.md.
    Returns list of per-ticker summary dicts.
    """
    summaries = []
    for ticker in tickers:
        try:
            summary = validate_ticker(ticker)
        except Exception as e:
            print(f"[VALIDATE] {ticker}: error — {e}")
            summary = {"ticker": ticker, "error": str(e)}
        summaries.append(summary)

    _print_table(summaries)
    _save_report(summaries)
    return summaries


def _fmt(val, decimals=1):
    if val is None:
        return "N/A"
    try:
        return f"{val:.{decimals}f}"
    except (TypeError, ValueError):
        return str(val)


def _print_table(summaries: list) -> None:
    print(f"\n{'='*90}")
    print(f"  VALIDATION SUMMARY")
    print(f"{'='*90}")
    header = f"  {'Ticker':<6}  {'F EDGAR':>7}  {'F YF':>4}  {'Z EDGAR':>7}  {'Z YF':>5}  {'ROIC E':>6}  {'ROIC SA':>7}  Flags"
    print(header)
    print(f"  {'-'*86}")
    for s in summaries:
        if "error" in s:
            print(f"  {s['ticker']:<6}  ERROR: {s['error']}")
            continue
        c = s.get("comparisons", {})
        f_e  = _fmt(c.get("fscore",  {}).get("edgar"), 0)
        f_yf = _fmt(c.get("fscore",  {}).get("ext"),   0)
        z_e  = _fmt(c.get("zscore",  {}).get("edgar"))
        z_yf = _fmt(c.get("zscore",  {}).get("ext"))
        r_e  = _fmt(c.get("roic",    {}).get("edgar"))
        r_sa = _fmt(c.get("roic",    {}).get("ext"))
        flags_str = ", ".join(s.get("flags", [])) or "ok"
        print(f"  {s['ticker']:<6}  {f_e:>7}  {f_yf:>4}  {z_e:>7}  {z_yf:>5}  {r_e:>6}  {r_sa:>7}  {flags_str}")
    print(f"{'='*90}\n")


def _save_report(summaries: list) -> None:
    report_path = os.path.join(RESULTS_DIR, "validation_report.md")
    lines = [
        "# External Validation Report",
        f"**Generated:** {datetime.utcnow().strftime('%Y-%m-%d')}  ",
        f"**Tickers validated:** {len(summaries)}",
        "**Sources:** F-Score & Z-Score via yfinance | ROIC, FCF yield, Earnings yield, ND/EBITDA via stockanalysis.com",
        "",
        "## Legend",
        "- `ext_filled` — EDGAR returned N/A; external value used to fill gap",
        "- `validated` — both sources agree within threshold",
        "- `disputed` — both sources disagree beyond threshold; EDGAR value kept",
        "- `disputed_dq` — **EDGAR disqualified this ticker (F-Score < 6) but yfinance disagrees — manual review recommended**",
        "- `ext_warns` — EDGAR passed this ticker but yfinance would DQ it",
        "- `ext_unavailable` — external source had no data; EDGAR value kept",
        "",
        "## Results",
        "",
        "| Ticker | F Edgar | F YF | Z Edgar | Z YF | ROIC Edgar | ROIC SA | FCF E | FCF SA | EY E | EY SA | ND/EBITDA E | ND/EBITDA SA | Flags |",
        "|--------|---------|------|---------|------|------------|---------|-------|--------|------|-------|-------------|--------------|-------|",
    ]

    for s in summaries:
        if "error" in s:
            lines.append(f"| {s['ticker']} | ERROR | — | — | — | — | — | — | — | — | — | — | — | {s['error']} |")
            continue
        c = s.get("comparisons", {})

        def cell(metric, decimals=1):
            comp = c.get(metric, {})
            e  = _fmt(comp.get("edgar"), decimals)
            ex = _fmt(comp.get("ext"),   decimals)
            flag = comp.get("flag", "")
            marker = " *" if flag in ("disputed", "disputed_dq", "ext_warns", "ext_filled") else ""
            return e, ex + marker

        f_e,  f_yf  = cell("fscore",         0)
        z_e,  z_yf  = cell("zscore")
        r_e,  r_sa  = cell("roic")
        fc_e, fc_sa = cell("fcf_yield")
        ey_e, ey_sa = cell("earnings_yield")
        nd_e, nd_sa = cell("nd_ebitda")
        flags_str = ", ".join(f"`{fl}`" for fl in s.get("flags", [])) or "ok"
        lines.append(
            f"| {s['ticker']} | {f_e} | {f_yf} | {z_e} | {z_yf} | {r_e} | {r_sa} | "
            f"{fc_e} | {fc_sa} | {ey_e} | {ey_sa} | {nd_e} | {nd_sa} | {flags_str} |"
        )

    # Disputes section
    disputes = [s for s in summaries if any("disputed" in fl or "warns" in fl for fl in s.get("flags", []))]
    if disputes:
        lines += ["", "## Disputes Requiring Manual Review", ""]
        for s in disputes:
            critical = [fl for fl in s.get("flags", []) if "disputed_dq" in fl]
            if critical:
                lines.append(f"### {s['ticker']} — CRITICAL: disputed disqualification")
                fs = s.get("comparisons", {}).get("fscore", {})
                lines.append(
                    f"EDGAR F-Score = {fs.get('edgar')} (DQ'd), yfinance F-Score = {fs.get('ext')} "
                    f"(would pass). Review SEC filings directly to resolve."
                )
            other = [fl for fl in s.get("flags", [])
                     if "disputed_dq" not in fl and ("disputed" in fl or "warns" in fl)]
            for fl in other:
                metric = fl.split(":")[0]
                comp   = s.get("comparisons", {}).get(metric, {})
                lines.append(
                    f"- **{s['ticker']} / {metric}**: EDGAR={_fmt(comp.get('edgar'))}, "
                    f"External={_fmt(comp.get('ext'))} ({fl.split(':')[1]})"
                )

    # Filled gaps section
    filled = [s for s in summaries if s.get("patches")]
    if filled:
        lines += ["", "## Gaps Filled from External Sources", ""]
        for s in filled:
            lines.append(f"- **{s['ticker']}**: {', '.join(s['patches'])}")

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[VALIDATE] Saved report → {report_path}")


if __name__ == "__main__":
    import sys
    tickers = sys.argv[1:] if len(sys.argv) > 1 else ["CALM"]
    run_validation(tickers)
