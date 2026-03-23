"""Tests for screen.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from scripts import screen


# ---------------------------------------------------------------------------
# Unit tests — pure logic, no network
# ---------------------------------------------------------------------------

def test_parse_tickers_from_html_basic():
    html = """
    <a href="/quote.ashx?t=CALM">CALM</a>
    <a href="/quote.ashx?t=NUE">NUE</a>
    <a href="/quote.ashx?t=CF">CF</a>
    """
    result = screen._parse_tickers_from_html(html)
    assert "CALM" in result
    assert "NUE" in result
    assert "CF" in result


def test_parse_tickers_deduplicates():
    html = """
    <a href="/quote.ashx?t=CALM">CALM</a>
    <a href="/quote.ashx?t=CALM">CALM</a>
    <a href="/quote.ashx?t=NUE">NUE</a>
    """
    result = screen._parse_tickers_from_html(html)
    assert result.count("CALM") == 1


def test_parse_tickers_empty_html():
    result = screen._parse_tickers_from_html("")
    assert result == []


def test_parse_tickers_no_matches():
    result = screen._parse_tickers_from_html("<html><body>no tickers here</body></html>")
    assert result == []


def test_score_and_rank_empty():
    result = screen.score_and_rank([])
    assert result == []


def test_apply_market_filters_excludes_financial_services(monkeypatch):
    """Sector exclusion logic — mock market data."""
    def mock_market_data(ticker):
        return {
            "market_cap": 1_000_000_000,
            "avg_volume": 500_000,
            "sector": "Financial Services",
        }
    monkeypatch.setattr(screen.market_client, "get_market_data", mock_market_data)
    result = screen.apply_market_filters(["JPM"])
    assert "JPM" not in result


def test_apply_market_filters_excludes_low_cap(monkeypatch):
    def mock_market_data(ticker):
        return {
            "market_cap": 100_000_000,  # below $300M min
            "avg_volume": 500_000,
            "sector": "Industrials",
        }
    monkeypatch.setattr(screen.market_client, "get_market_data", mock_market_data)
    result = screen.apply_market_filters(["TINY"])
    assert "TINY" not in result


def test_apply_market_filters_passes_valid(monkeypatch):
    def mock_market_data(ticker):
        return {
            "market_cap": 2_000_000_000,
            "avg_volume": 500_000,
            "sector": "Industrials",
        }
    monkeypatch.setattr(screen.market_client, "get_market_data", mock_market_data)
    result = screen.apply_market_filters(["VALID"])
    assert "VALID" in result


# ---------------------------------------------------------------------------
# Integration test — live Firecrawl (costs 1 credit per page)
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_scrape_finviz_returns_tickers():
    """Scrapes 1 page only to minimize credit usage."""
    import scripts.config as cfg
    orig = cfg.MAX_SCREEN_PAGES
    cfg.MAX_SCREEN_PAGES = 1
    try:
        tickers = screen.scrape_finviz_tickers()
        assert len(tickers) > 0, "Expected at least one ticker from Finviz"
        assert all(t == t.upper() for t in tickers), "All tickers should be uppercase"
    finally:
        cfg.MAX_SCREEN_PAGES = orig


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "not integration"])
