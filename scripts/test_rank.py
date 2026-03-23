"""Tests for rank.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import json
import tempfile
import pytest
from scripts import rank


# ---------------------------------------------------------------------------
# Percentile ranking
# ---------------------------------------------------------------------------

def test_percentile_rank_higher_is_better():
    values = [10, 30, 20]
    ranks = rank.percentile_rank(values, lower_is_better=False)
    # 30 should rank highest
    assert ranks[1] > ranks[2] > ranks[0]


def test_percentile_rank_lower_is_better():
    values = [10, 30, 20]
    ranks = rank.percentile_rank(values, lower_is_better=True)
    # 10 should rank highest
    assert ranks[0] > ranks[2] > ranks[1]


def test_percentile_rank_none_gets_zero():
    values = [None, 30, 20]
    ranks = rank.percentile_rank(values, lower_is_better=False)
    assert ranks[0] == 0.0


def test_percentile_rank_all_none():
    values = [None, None, None]
    ranks = rank.percentile_rank(values)
    assert all(r == 0.0 for r in ranks)


def test_percentile_rank_single_value():
    ranks = rank.percentile_rank([42.0])
    assert ranks[0] == 100.0


# ---------------------------------------------------------------------------
# Disqualification logic
# ---------------------------------------------------------------------------

def test_disqualified_bear_mos_zero():
    r = {"bear_mos": 0.0, "fscore": 7}
    dq, reason = rank.is_disqualified(r)
    assert dq is True
    assert "Bear MOS" in reason


def test_disqualified_bear_mos_negative():
    r = {"bear_mos": -5.0, "fscore": 7}
    dq, reason = rank.is_disqualified(r)
    assert dq is True


def test_disqualified_low_fscore():
    r = {"bear_mos": 20.0, "fscore": 5}
    dq, reason = rank.is_disqualified(r)
    assert dq is True
    assert "F-Score" in reason


def test_not_disqualified_good_metrics():
    r = {"bear_mos": 15.0, "fscore": 7}
    dq, reason = rank.is_disqualified(r)
    assert dq is False
    assert reason == ""


def test_not_disqualified_none_values():
    r = {"bear_mos": None, "fscore": None}
    dq, reason = rank.is_disqualified(r)
    assert dq is False  # can't disqualify on missing data


# ---------------------------------------------------------------------------
# Conviction levels
# ---------------------------------------------------------------------------

def test_conviction_strong_buy():
    conv, pos = rank.conviction_level(80, 11)
    assert conv == "Strong Buy"
    assert "5" in pos


def test_conviction_buy():
    conv, pos = rank.conviction_level(60, 8)
    assert conv == "Buy"


def test_conviction_speculative():
    conv, pos = rank.conviction_level(45, 5)
    assert conv == "Speculative"


def test_conviction_disqualified():
    conv, pos = rank.conviction_level(20, 3)
    assert conv == "Disqualified"
    assert pos == "0%"


# ---------------------------------------------------------------------------
# Full ranking with temp directory
# ---------------------------------------------------------------------------

def make_ticker_result(ticker, bear_mos=15, fscore=7, roic=20, fcf_yield=8):
    return {
        "ticker": ticker,
        "name": f"{ticker} Corp",
        "sector": "Industrials",
        "price": 50.0,
        "market_cap": 2e9,
        "metrics": {
            "piotroski": {"value": fscore},
            "fcf_yield": {"value": fcf_yield},
            "magic_formula": {"roic": roic, "earnings_yield": 8.0},
            "altman_z": {"value": 3.5},
            "beneish_m": {"value": -2.5},
            "debt_safety": {"nd_ebitda": 1.2},
        },
        "bear_mos": bear_mos,
        "base_mos": 45.0,
        "fscore": fscore,
        "fcf_yield": fcf_yield,
        "roic": roic,
        "earnings_yield": 8.0,
        "zscore": 3.5,
        "mscore": -2.5,
        "nd_ebitda": 1.2,
    }


def test_rank_tickers_basic(tmp_path):
    for ticker, bear_mos, fscore in [("AAA", 20, 7), ("BBB", 5, 6), ("CCC", -5, 4)]:
        data = make_ticker_result(ticker, bear_mos=bear_mos, fscore=fscore)
        with open(tmp_path / f"{ticker}.json", "w") as f:
            json.dump(data, f)

    results = rank.rank_tickers(results_dir=str(tmp_path))
    assert len(results) == 3

    # CCC should be disqualified (bear_mos=-5, fscore=4)
    ccc = next(r for r in results if r["ticker"] == "CCC")
    assert ccc["disqualified"] is True
    assert ccc["composite_score"] == 0.0

    # AAA has higher bear_mos (20% vs 5%) — with correct percentile ranking AAA ranks higher
    aaa = next(r for r in results if r["ticker"] == "AAA")
    bbb = next(r for r in results if r["ticker"] == "BBB")
    assert aaa["composite_score"] >= bbb["composite_score"], (
        f"AAA (bear_mos=20) should outrank BBB (bear_mos=5), "
        f"got AAA={aaa['composite_score']:.1f} BBB={bbb['composite_score']:.1f}"
    )


def test_rank_saves_csv_and_json(tmp_path, monkeypatch):
    monkeypatch.setattr(rank, "REPORT_CSV", str(tmp_path / "final_ranking.csv"))
    monkeypatch.setattr(rank, "REPORT_JSON", str(tmp_path / "final_ranking.json"))

    data = make_ticker_result("TEST")
    with open(tmp_path / "TEST.json", "w") as f:
        json.dump(data, f)

    rank.rank_tickers(results_dir=str(tmp_path))
    assert (tmp_path / "final_ranking.csv").exists()
    assert (tmp_path / "final_ranking.json").exists()


def test_rank_no_results(tmp_path):
    # Should not crash on empty directory
    results = rank.rank_tickers(results_dir=str(tmp_path))
    assert results == []


# ---------------------------------------------------------------------------
# Integration: ranks CALM from real results
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_rank_with_real_results():
    if not os.path.exists("results/CALM.json"):
        pytest.skip("CALM.json not found — run analyze.py first")
    results = rank.rank_tickers()
    assert len(results) >= 1
    assert os.path.exists("results/final_ranking.csv")
    assert os.path.exists("results/final_ranking.json")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "not integration"])
