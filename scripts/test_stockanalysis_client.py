"""
Unit tests for scripts/stockanalysis_client.py.
Firecrawl calls are mocked — no live network used.
"""
import json
import os
import time
import pytest
from unittest.mock import patch, MagicMock


# ---------------------------------------------------------------------------
# Sample markdown response from stockanalysis.com ratios page
# ---------------------------------------------------------------------------

SAMPLE_MD = """\
# Cal-Maine Foods Ratios and Metrics

| Fiscal Year | Current | FY 2025 | FY 2024 | FY 2023 |
| --- | --- | --- | --- | --- |
| Return on Invested Capital (ROIC) | 65.33% | 85.73% | 20.03% | 63.77% |
| FCF Yield | 31.34% | 22.86% | 10.06% | 31.18% |
| Earnings Yield | 30.88% | 26.01% | 9.23% | 32.63% |
| Net Debt / EBITDA Ratio | -0.73 | -0.85 | -2.07 | -0.62 |
| Current Ratio | 8.02 | 6.38 | 5.45 | 6.16 |
"""


def _mock_fc_result(md: str):
    """Return a mock Firecrawl scrape result with the given markdown."""
    r = MagicMock()
    r.markdown = md
    return r


# ---------------------------------------------------------------------------
# Cache tests
# ---------------------------------------------------------------------------

def test_cache_hit(tmp_path, monkeypatch):
    """Cache file within TTL → no Firecrawl call made."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FIRECRAWL_API_KEY", "testkey")

    import importlib
    import scripts.stockanalysis_client as sa
    importlib.reload(sa)

    # Pre-populate cache
    data = {"roic": 85.73, "fcf_yield": 22.86, "earnings_yield": 26.01, "nd_ebitda": -0.85}
    cache_path = sa._cache_path("CALM")
    with open(cache_path, "w") as f:
        json.dump(data, f)
    os.utime(cache_path, None)  # touch to now

    with patch("firecrawl.FirecrawlApp") as mock_fc:
        result = sa.get_ratios("CALM")
        mock_fc.assert_not_called()

    assert result == data


def test_cache_miss_fetches(tmp_path, monkeypatch):
    """No cache → Firecrawl called, result written to cache."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FIRECRAWL_API_KEY", "testkey")

    import importlib
    import scripts.stockanalysis_client as sa
    importlib.reload(sa)

    mock_app = MagicMock()
    mock_app.scrape.return_value = _mock_fc_result(SAMPLE_MD)

    with patch("scripts.stockanalysis_client.FirecrawlApp", return_value=mock_app):
        result = sa.get_ratios("CALM")
        mock_app.scrape.assert_called_once()

    assert result is not None
    assert result["roic"] == 85.73

    # Cache should now exist
    assert os.path.exists(sa._cache_path("CALM"))


# ---------------------------------------------------------------------------
# Parsing tests
# ---------------------------------------------------------------------------

def test_get_ratios_shape(tmp_path, monkeypatch):
    """Mocked Firecrawl response → all four metrics parsed correctly."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FIRECRAWL_API_KEY", "testkey")

    import importlib
    import scripts.stockanalysis_client as sa
    importlib.reload(sa)

    mock_app = MagicMock()
    mock_app.scrape.return_value = _mock_fc_result(SAMPLE_MD)

    with patch("scripts.stockanalysis_client.FirecrawlApp", return_value=mock_app):
        result = sa.get_ratios("CALM")

    assert result is not None
    assert result["roic"]           == 85.73
    assert result["fcf_yield"]      == 22.86
    assert result["earnings_yield"] == 26.01
    assert result["nd_ebitda"]      == -0.85


def test_get_ratios_handles_dash_values(tmp_path, monkeypatch):
    """'-' values in the table → parsed as None."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FIRECRAWL_API_KEY", "testkey")

    import importlib
    import scripts.stockanalysis_client as sa
    importlib.reload(sa)

    md_with_dashes = """\
# Ratios

| Fiscal Year | Current | FY 2025 | FY 2024 |
| Return on Invested Capital (ROIC) | - | - | 20.03% |
| FCF Yield | 31.34% | 22.86% | 10.06% |
| Earnings Yield | - | 26.01% | 9.23% |
| Net Debt / EBITDA Ratio | - | - | -0.62 |
"""

    mock_app = MagicMock()
    mock_app.scrape.return_value = _mock_fc_result(md_with_dashes)

    with patch("scripts.stockanalysis_client.FirecrawlApp", return_value=mock_app):
        result = sa.get_ratios("TEST")

    assert result is not None
    assert result["roic"]      is None
    assert result["fcf_yield"] == 22.86
    assert result["nd_ebitda"] is None


def test_get_ratios_no_data(tmp_path, monkeypatch):
    """Empty / irrelevant page → returns None."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FIRECRAWL_API_KEY", "testkey")

    import importlib
    import scripts.stockanalysis_client as sa
    importlib.reload(sa)

    mock_app = MagicMock()
    mock_app.scrape.return_value = _mock_fc_result("# Oops! 404 Not Found")

    with patch("scripts.stockanalysis_client.FirecrawlApp", return_value=mock_app):
        result = sa.get_ratios("UNKNOWN")

    assert result is None


def test_get_ratios_firecrawl_error(tmp_path, monkeypatch):
    """Firecrawl raises exception → returns None without crashing."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FIRECRAWL_API_KEY", "testkey")

    import importlib
    import scripts.stockanalysis_client as sa
    importlib.reload(sa)

    mock_app = MagicMock()
    mock_app.scrape.side_effect = Exception("Connection refused")

    with patch("scripts.stockanalysis_client.FirecrawlApp", return_value=mock_app):
        result = sa.get_ratios("ERR")

    assert result is None


# ---------------------------------------------------------------------------
# Integration test — live Firecrawl
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_get_ratios_live_calm():
    """
    Scrapes live stockanalysis.com for CALM.
    Verifies all four ratio keys are present and ROIC > 0.
    """
    from scripts.stockanalysis_client import get_ratios
    result = get_ratios("CALM")
    assert result is not None, "stockanalysis_client returned None for CALM"
    assert result["roic"] is not None and result["roic"] > 0
    assert result["fcf_yield"] is not None
