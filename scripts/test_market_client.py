"""Tests for market_client.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from scripts import market_client as mc


@pytest.mark.integration
def test_get_market_data_aapl():
    d = mc.get_market_data("AAPL")
    assert d["ticker"] == "AAPL"
    assert d["price"] is not None and d["price"] > 0
    assert d["market_cap"] is not None and d["market_cap"] > 0


@pytest.mark.integration
def test_get_market_data_returns_sector():
    d = mc.get_market_data("AAPL")
    assert d["sector"] is not None


@pytest.mark.integration
def test_get_market_data_invalid_ticker_returns_none_price():
    d = mc.get_market_data("ZZZZINVALID9999")
    assert d["ticker"] == "ZZZZINVALID9999"
    assert d["price"] is None


@pytest.mark.integration
def test_get_price_history_aapl():
    hist = mc.get_price_history("AAPL")
    assert hist is not None
    assert len(hist) >= 1
    assert all(isinstance(p, float) for p in hist)


@pytest.mark.integration
def test_get_market_data_calm():
    d = mc.get_market_data("CALM")
    assert d["price"] is not None
    assert d["market_cap"] is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "integration"])
