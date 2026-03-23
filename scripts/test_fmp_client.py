"""
Unit tests for scripts/fmp_client.py.
Network calls are mocked — no live API used.
"""
import json
import os
import time
import pytest
from unittest.mock import patch, MagicMock


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def test_cache_hit(tmp_path, monkeypatch):
    """Cache file within TTL → no HTTP call made."""
    monkeypatch.setenv("FMP_API_KEY", "testkey")
    import importlib
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FMP_API_KEY", "testkey")

    import scripts.fmp_client as fmp
    importlib.reload(fmp)

    payload = [{"piotroskiScore": 7, "altmanZScore": 4.5,
                "revenue": 1000, "ebit": 200, "totalAssets": 500,
                "totalLiabilities": 200, "workingCapital": 100,
                "retainedEarnings": 300, "marketCap": 2000}]

    url = f"https://financialmodelingprep.com/stable/financial-scores?symbol=TEST&apikey=testkey"
    cache_path = fmp._cache_path(url)
    with open(cache_path, "w") as f:
        json.dump(payload, f)
    # Set mtime to now (within TTL)
    os.utime(cache_path, None)

    with patch("requests.get") as mock_get:
        result = fmp.get_financial_scores("TEST")
        mock_get.assert_not_called()

    assert result is not None
    assert result["piotroski_score"] == 7


def test_cache_miss_fetches(tmp_path, monkeypatch):
    """No cache file → HTTP call made, result written to cache."""
    monkeypatch.setenv("FMP_API_KEY", "testkey")
    import importlib
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FMP_API_KEY", "testkey")

    import scripts.fmp_client as fmp
    importlib.reload(fmp)

    payload = [{"piotroskiScore": 6, "altmanZScore": 3.1,
                "revenue": 500, "ebit": 100, "totalAssets": 300,
                "totalLiabilities": 150, "workingCapital": 50,
                "retainedEarnings": 200, "marketCap": 800}]

    mock_resp = MagicMock()
    mock_resp.json.return_value = payload
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp) as mock_get:
        result = fmp.get_financial_scores("MISS")
        mock_get.assert_called_once()

    assert result is not None
    assert result["piotroski_score"] == 6


# ---------------------------------------------------------------------------
# get_financial_scores
# ---------------------------------------------------------------------------

def test_get_financial_scores_shape(tmp_path, monkeypatch):
    """Mocked FMP response → expected keys present in returned dict."""
    monkeypatch.setenv("FMP_API_KEY", "testkey")
    import importlib
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FMP_API_KEY", "testkey")

    import scripts.fmp_client as fmp
    importlib.reload(fmp)

    payload = [{"piotroskiScore": 8, "altmanZScore": 9.5,
                "revenue": 2000, "ebit": 400, "totalAssets": 1000,
                "totalLiabilities": 400, "workingCapital": 200,
                "retainedEarnings": 600, "marketCap": 5000}]

    mock_resp = MagicMock()
    mock_resp.json.return_value = payload
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        result = fmp.get_financial_scores("AAPL")

    assert result is not None
    assert "piotroski_score" in result
    assert "altman_z_score" in result
    assert result["piotroski_score"] == 8
    assert result["altman_z_score"] == 9.5
    assert result["revenue"] == 2000


def test_get_financial_scores_empty_response(tmp_path, monkeypatch):
    """Empty list response → returns None."""
    monkeypatch.setenv("FMP_API_KEY", "testkey")
    import importlib
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FMP_API_KEY", "testkey")

    import scripts.fmp_client as fmp
    importlib.reload(fmp)

    mock_resp = MagicMock()
    mock_resp.json.return_value = []
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        result = fmp.get_financial_scores("UNKNOWN")

    assert result is None


# ---------------------------------------------------------------------------
# get_key_metrics — percentage conversion
# ---------------------------------------------------------------------------

def test_get_key_metrics_pct_conversion(tmp_path, monkeypatch):
    """FMP returns 0.52 for ROIC → client returns 52.0."""
    monkeypatch.setenv("FMP_API_KEY", "testkey")
    import importlib
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FMP_API_KEY", "testkey")

    import scripts.fmp_client as fmp
    importlib.reload(fmp)

    payload = [{
        "returnOnInvestedCapital": 0.52,
        "freeCashFlowYield": 0.125,
        "earningsYield": 0.193,
        "grahamNumber": 85.06,
        "netDebtToEBITDA": -0.35,
        "netCurrentAssetValue": -5000000000,
    }]

    mock_resp = MagicMock()
    mock_resp.json.return_value = payload
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        result = fmp.get_key_metrics("ANF")

    assert result is not None
    assert result["roic"] == 52.0
    assert result["fcf_yield"] == 12.5
    assert result["earnings_yield"] == 19.3
    assert result["graham_number"] == 85.06
    assert result["nd_ebitda"] == -0.35


def test_get_key_metrics_none_values(tmp_path, monkeypatch):
    """FMP returns None for some fields → client returns None (no crash)."""
    monkeypatch.setenv("FMP_API_KEY", "testkey")
    import importlib
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "FMP_API_KEY", "testkey")

    import scripts.fmp_client as fmp
    importlib.reload(fmp)

    payload = [{"returnOnInvestedCapital": None, "freeCashFlowYield": 0.10,
                "earningsYield": None, "grahamNumber": None,
                "netDebtToEBITDA": 1.5, "netCurrentAssetValue": None}]

    mock_resp = MagicMock()
    mock_resp.json.return_value = payload
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        result = fmp.get_key_metrics("TEST")

    assert result is not None
    assert result["roic"] is None
    assert result["fcf_yield"] == 10.0
    assert result["earnings_yield"] is None
