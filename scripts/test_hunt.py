"""Tests for hunt.py — orchestrator logic."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import json
import tempfile
import pytest
from unittest.mock import patch, MagicMock
from scripts import hunt


# ---------------------------------------------------------------------------
# Unit tests — CLI argument parsing and helper functions
# ---------------------------------------------------------------------------

def _make_args(**kwargs):
    import argparse
    defaults = {
        "defense": False, "tickers": None, "skip_screen": False,
        "with_moat": False, "with_macro": False, "top": 5,
        "growth": None, "report": False, "clear_cache": False,
        "shortlist": 15, "yes": True,
    }
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def test_load_shortlist_returns_empty_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(hunt, "SHORTLIST_FILE", str(tmp_path / "shortlist.json"))
    result = hunt._load_shortlist()
    assert result == []


def test_load_shortlist_reads_tickers(tmp_path, monkeypatch):
    path = str(tmp_path / "shortlist.json")
    with open(path, "w") as f:
        json.dump({"tickers": ["CALM", "NUE"]}, f)
    monkeypatch.setattr(hunt, "SHORTLIST_FILE", path)
    result = hunt._load_shortlist()
    assert result == ["CALM", "NUE"]


def test_log_error_writes_to_file(tmp_path, monkeypatch):
    monkeypatch.setattr(hunt, "ERRORS_LOG", str(tmp_path / "errors.log"))
    hunt._log_error("CALM", "Phase1", ValueError("test error"))
    with open(str(tmp_path / "errors.log")) as f:
        content = f.read()
    assert "CALM" in content
    assert "Phase1" in content


def test_tickers_uppercased():
    """Ensure ticker normalization to uppercase."""
    args = _make_args(tickers=["calm", "nue", "cf"])
    tickers = [t.upper() for t in args.tickers]
    assert tickers == ["CALM", "NUE", "CF"]


# ---------------------------------------------------------------------------
# Phase function unit tests (mocked)
# ---------------------------------------------------------------------------

def test_phase1_analyze_skips_failed_tickers():
    """Failed ticker analysis should not stop the whole phase."""
    with patch("scripts.analyze.analyze_ticker") as mock_analyze:
        def side_effect(ticker, **kwargs):
            if ticker == "FAIL":
                raise RuntimeError("network error")
            return {"ticker": ticker, "metrics": {}, "name": ticker}

        mock_analyze.side_effect = side_effect
        args = _make_args(growth=None, defense=False)
        results, succeeded, failed = hunt.phase1_analyze(["CALM", "FAIL"], args)

    assert "CALM" in succeeded
    assert "FAIL" in [t for t, _ in failed]
    assert len(results) == 1


def test_phase1_analyze_skips_sector_excluded():
    """Tickers returning 'error' key should be skipped gracefully."""
    with patch("scripts.analyze.analyze_ticker") as mock_analyze:
        mock_analyze.return_value = {
            "ticker": "JPM",
            "error": "Excluded sector: Financial Services",
        }
        args = _make_args(growth=None, defense=False)
        results, succeeded, failed = hunt.phase1_analyze(["JPM"], args)

    assert len(results) == 0
    assert len(failed) == 1


# ---------------------------------------------------------------------------
# Integration: full pipeline with specific tickers, no prompts
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_hunt_specific_tickers_end_to_end(monkeypatch):
    """Run full pipeline on 2 tickers — no screen, no prompt."""
    # Patch input() to auto-confirm
    monkeypatch.setattr("builtins.input", lambda _: "y")

    test_args = [
        "hunt.py", "--tickers", "CALM", "NUE",
        "--with-moat", "--with-macro", "--top", "2", "--yes",
    ]
    with patch("sys.argv", test_args):
        with patch("sys.exit") as mock_exit:
            hunt.main()
            # Should not call sys.exit(1)
            calls = [c for c in mock_exit.call_args_list if c.args and c.args[0] != 0]
            assert not calls, f"Unexpected sys.exit calls: {calls}"

    assert os.path.exists("results/CALM.json")
    assert os.path.exists("results/NUE.json")
    assert os.path.exists("results/final_ranking.json")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "not integration"])
