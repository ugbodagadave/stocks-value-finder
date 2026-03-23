"""
Value Hunter v3 — Master Orchestrator.
Single entry point for all pipeline operations.

Usage:
  python scripts/hunt.py                           # full pipeline
  python scripts/hunt.py --defense                 # defense priority
  python scripts/hunt.py --tickers CALM NUE CF     # specific tickers
  python scripts/hunt.py --skip-screen             # use existing shortlist
  python scripts/hunt.py --with-moat               # include moat scoring
  python scripts/hunt.py --with-macro              # include macro filter
  python scripts/hunt.py --top 5                   # final picks count
  python scripts/hunt.py --growth 7                # override DCF growth %
  python scripts/hunt.py --report                  # generate PDF after ranking
  python scripts/hunt.py --clear-cache             # delete .cache/ and restart
"""
import argparse
import json
import os
import shutil
import sys
import traceback

# Ensure UTF-8 output on Windows (for ✓/✗ symbols in scorecard)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from scripts.config import (
    validate_env,
    SHORTLIST_FILE,
    RESULTS_DIR,
    CACHE_DIR,
    MAX_SCREEN_PAGES,
    DEFAULT_TOP_N,
)

os.makedirs(RESULTS_DIR, exist_ok=True)
ERRORS_LOG = os.path.join(RESULTS_DIR, "errors.log")


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

def _log_error(ticker: str, phase: str, exc: Exception) -> None:
    msg = f"[{phase}] {ticker}: {type(exc).__name__}: {exc}\n"
    print(f"  ERROR: {msg.strip()}")
    with open(ERRORS_LOG, "a") as f:
        f.write(msg)


def _log_phase_error(phase: str, exc: Exception) -> None:
    tb = traceback.format_exc()
    print(f"\n{'='*60}")
    print(f"  PHASE FAILURE: {phase}")
    print(f"  Error: {type(exc).__name__}: {exc}")
    print(f"  Diagnosis: check the traceback below for root cause.")
    print(f"  Fix: review the error, correct the configuration or data,")
    print(f"       then re-run. Use --skip-screen to skip scraping.")
    print(f"{'='*60}")
    print(tb)
    with open(ERRORS_LOG, "a") as f:
        f.write(f"\n[PHASE FAILURE] {phase}\n{tb}\n")


# ---------------------------------------------------------------------------
# Credit estimate
# ---------------------------------------------------------------------------

def _estimate_credits(args, n_tickers: int) -> None:
    firecrawl = MAX_SCREEN_PAGES if not (args.skip_screen or args.tickers) else 0
    edgar = 2 * n_tickers
    yf = n_tickers
    fred = 8 if args.with_macro else 0
    sa   = n_tickers if getattr(args, "validate", False) else 0

    print(f"\n{'─'*50}")
    print(f"  API Credit Estimate")
    print(f"{'─'*50}")
    print(f"  Firecrawl:    {firecrawl} credits (screen phase)")
    print(f"  EDGAR:        {edgar} calls  ({n_tickers} tickers × 2)")
    print(f"  yfinance:     {yf} calls")
    print(f"  FRED:         {fred} calls" + (" (8 series)" if fred else " (skipped)"))
    if args.with_moat:
        print(f"  Moat (SEC):   {n_tickers} 10-K fetches")
    print(f"  Validate (SA):{sa} Firecrawl credits" + (" (1/ticker, cached 24h)" if sa else " (skipped)"))
    print(f"{'─'*50}")
    print(f"  Tickers to analyze: {n_tickers}")
    print(f"{'─'*50}\n")

    answer = input("  Proceed? [y/N] ").strip().lower()
    if answer != "y":
        print("  Aborted.")
        sys.exit(0)


# ---------------------------------------------------------------------------
# Pipeline phases
# ---------------------------------------------------------------------------

def phase0_screen(args) -> list:
    """Phase 0: Finviz screen → shortlist."""
    from scripts import screen as screen_mod
    print("\n[Phase 0] Screening universe via Finviz + Firecrawl...")
    tickers = screen_mod.main(
        defense=args.defense,
        top_n=getattr(args, "shortlist", 15),
    )
    return tickers


def _load_shortlist() -> list:
    if os.path.exists(SHORTLIST_FILE):
        with open(SHORTLIST_FILE) as f:
            data = json.load(f)
            return data.get("tickers", [])
    return []


def phase1_analyze(tickers: list, args) -> tuple:
    """Phase 1: Deep analysis per ticker. Returns (results, succeeded, failed)."""
    from scripts import analyze as analyze_mod

    growth_pct = getattr(args, "growth", None)
    is_defense = getattr(args, "defense", False)

    results = []
    succeeded = []
    failed = []

    print(f"\n[Phase 1] Analyzing {len(tickers)} tickers...")
    for ticker in tickers:
        try:
            result = analyze_mod.analyze_ticker(
                ticker,
                g_base_pct=growth_pct,
                is_defense=is_defense,
            )
            if "error" not in result:
                results.append(result)
                succeeded.append(ticker)
            else:
                failed.append((ticker, result["error"]))
                print(f"  [SKIP] {ticker}: {result['error']}")
        except Exception as exc:
            _log_error(ticker, "Phase1/Analyze", exc)
            failed.append((ticker, str(exc)))

    print(f"\n[Phase 1] Complete: {len(succeeded)} succeeded, {len(failed)} failed.")
    if failed:
        print("  Failed tickers:")
        for t, reason in failed:
            print(f"    {t}: {reason}")

    return results, succeeded, failed


def phase1b_moat(tickers: list) -> None:
    """Phase 1b: Moat scoring per ticker."""
    from scripts import moat as moat_mod

    print(f"\n[Phase 1b] Scoring moat for {len(tickers)} tickers...")
    for ticker in tickers:
        try:
            moat_mod.score_moat(ticker)
        except Exception as exc:
            _log_error(ticker, "Phase1b/Moat", exc)


def phase1d_validate(tickers: list) -> None:
    """Phase 1d: Cross-validate EDGAR metrics via FMP API."""
    from scripts import validate as validate_mod

    print(f"\n[Phase 1d] Validating {len(tickers)} tickers via FMP...")
    validate_mod.run_validation(tickers)


def phase1c_macro(tickers: list, results: list) -> dict:
    """Phase 1c: Macro data fetch."""
    from scripts import macro as macro_mod

    print("\n[Phase 1c] Fetching macro environment data...")
    # Build ticker→company name map from results
    name_map = {r["ticker"]: r.get("name", r["ticker"]) for r in results}
    try:
        macro_result = {}
        for ticker in tickers:
            company = name_map.get(ticker, ticker)
            macro_result = macro_mod.run_macro(ticker=ticker, company_name=company)
        return macro_result
    except Exception as exc:
        _log_phase_error("Phase1c/Macro", exc)
        raise


def phase2_rank() -> list:
    """Phase 2: Weighted composite ranking."""
    from scripts import rank as rank_mod

    print("\n[Phase 2] Ranking candidates...")
    try:
        return rank_mod.rank_tickers()
    except Exception as exc:
        _log_phase_error("Phase2/Rank", exc)
        raise


def phase3_report(ranked: list, macro: dict, shortlist: list, top_n: int) -> str:
    """Phase 3: PDF report generation."""
    from scripts import report as report_mod

    print("\n[Phase 3] Generating PDF report...")
    try:
        return report_mod.generate_report(ranked, macro=macro, shortlist=shortlist, top_n=top_n)
    except Exception as exc:
        _log_phase_error("Phase3/Report", exc)
        raise


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Value Hunter v3 — Quantitative Stock Research Pipeline"
    )
    parser.add_argument("--defense",     action="store_true", help="Prioritize defense tickers")
    parser.add_argument("--tickers",     nargs="+",           help="Analyze specific tickers (skip screen)")
    parser.add_argument("--skip-screen", action="store_true", help="Use existing shortlist.json")
    parser.add_argument("--with-moat",   action="store_true", help="Run moat scoring (Method A+B)")
    parser.add_argument("--with-macro",  action="store_true", help="Run FRED + USASpending + Congress macro")
    parser.add_argument("--validate",    action="store_true", help="Cross-validate EDGAR metrics via FMP API (2 calls/ticker, cached 24h)")
    parser.add_argument("--top",         type=int, default=DEFAULT_TOP_N, help="Number of final picks")
    parser.add_argument("--growth",      type=float, default=None, help="Override DCF growth rate %%")
    parser.add_argument("--report",      action="store_true", help="Generate PDF report after ranking")
    parser.add_argument("--clear-cache", action="store_true", help="Delete .cache/ directory and restart")
    parser.add_argument("--shortlist",   type=int, default=15, help="Max tickers from screen")
    parser.add_argument("--yes",         action="store_true", help="Skip confirmation prompt")
    args = parser.parse_args()

    # Clear cache
    if args.clear_cache:
        if os.path.exists(CACHE_DIR):
            shutil.rmtree(CACHE_DIR)
            os.makedirs(CACHE_DIR)
            print(f"[HUNT] Cache cleared: {CACHE_DIR}")

    # Validate env
    try:
        validate_env()
    except EnvironmentError as e:
        print(f"\n  SETUP ERROR:\n  {e}")
        sys.exit(1)

    print("\n" + "="*60)
    print("  VALUE HUNTER v3 — Quantitative Research Pipeline")
    print("="*60)

    macro_result = None
    shortlist    = []

    # Determine tickers
    if args.tickers:
        tickers = [t.upper() for t in args.tickers]
        print(f"[HUNT] Specific tickers: {tickers}")
    elif args.skip_screen:
        tickers = _load_shortlist()
        if not tickers:
            print("[HUNT] ERROR: --skip-screen used but shortlist.json is empty or missing.")
            sys.exit(1)
        print(f"[HUNT] Loaded {len(tickers)} tickers from shortlist.json")
        shortlist = tickers
    else:
        tickers = []  # will be populated by phase0

    # Credit estimate
    n_estimate = len(tickers) if tickers else args.shortlist
    if not args.yes:
        _estimate_credits(args, n_estimate)

    # Phase 0: Screen
    if not args.tickers and not args.skip_screen:
        try:
            tickers = phase0_screen(args)
            shortlist = tickers
            if not tickers:
                print("[HUNT] Screen returned no tickers. Check Finviz URL or network.")
                sys.exit(1)
        except Exception as exc:
            _log_phase_error("Phase0/Screen", exc)
            sys.exit(1)

    # Phase 1: Analyze
    try:
        results, succeeded, failed = phase1_analyze(tickers, args)
    except Exception as exc:
        _log_phase_error("Phase1/Analyze", exc)
        sys.exit(1)

    if not results:
        print("[HUNT] No tickers successfully analyzed. Check EDGAR connectivity.")
        sys.exit(1)

    # Phase 1b: Moat
    if args.with_moat:
        try:
            phase1b_moat(succeeded)
        except Exception as exc:
            _log_phase_error("Phase1b/Moat", exc)
            sys.exit(1)

    # Phase 1d: Validate
    if args.validate:
        try:
            phase1d_validate(succeeded)
        except Exception as exc:
            _log_phase_error("Phase1d/Validate", exc)
            sys.exit(1)

    # Phase 1c: Macro
    if args.with_macro:
        try:
            macro_result = phase1c_macro(succeeded, results)
        except Exception as exc:
            _log_phase_error("Phase1c/Macro", exc)
            sys.exit(1)

    # Phase 2: Rank
    try:
        ranked = phase2_rank()
    except Exception as exc:
        _log_phase_error("Phase2/Rank", exc)
        sys.exit(1)

    # Phase 3: Report
    if args.report:
        try:
            pdf_path = phase3_report(ranked, macro_result, shortlist, args.top)
            print(f"\n[HUNT] Report saved → {pdf_path}")
        except Exception as exc:
            _log_phase_error("Phase3/Report", exc)
            sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  HUNT COMPLETE")
    print(f"  Results: {RESULTS_DIR}/")
    print(f"  Errors:  {ERRORS_LOG}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
