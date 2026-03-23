"""Tests for edgar_client.py — uses live EDGAR API (cached after first run)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from scripts import edgar_client as ec


# ---------------------------------------------------------------------------
# Unit tests — pure logic, no network
# ---------------------------------------------------------------------------

def make_facts(concept, values, form="10-K"):
    """Helper to build a minimal facts dict for a single concept."""
    entries = [
        {"val": v, "end": f"202{4-i}-12-31", "filed": f"202{5-i}-02-01",
         "accn": f"000{i}", "form": form}
        for i, v in enumerate(values)
    ]
    return {"facts": {"us-gaap": {concept: {"units": {"USD": entries}}}}}


def test_extract_concept_returns_sorted_desc():
    facts = make_facts("Revenues", [100, 90, 80])
    result = ec.extract_concept(facts, "Revenues")
    assert result[0]["val"] == 100
    assert result[-1]["val"] == 80


def test_extract_concept_wrong_form_returns_empty():
    facts = make_facts("Revenues", [100], form="10-Q")
    result = ec.extract_concept(facts, "Revenues", form="10-K")
    assert result == []


def test_get_annual_series_pads_none():
    facts = make_facts("Revenues", [100, 90])
    series = ec.get_annual_series(facts, "Revenues", n=5)
    assert len(series) == 5
    assert series[0] == 100
    assert series[2] is None


def test_get_ttm_falls_back_to_annual():
    # No 10-Q entries → falls back to annual
    facts = make_facts("Revenues", [500], form="10-K")
    ttm = ec.get_ttm_value(facts, "Revenues")
    assert ttm == 500


def test_cache_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(ec, "CACHE_DIR", str(tmp_path))
    url = "https://example.com/test"
    data = {"hello": "world"}
    ec._cache_write(url, data)
    result = ec._cache_read(url, ttl_hours=24)
    assert result == data


def test_cache_expired_returns_none(tmp_path, monkeypatch):
    import time
    monkeypatch.setattr(ec, "CACHE_DIR", str(tmp_path))
    url = "https://example.com/expired"
    data = {"x": 1}
    ec._cache_write(url, data)
    # Fake old mtime
    path = ec._cache_path(url)
    old_time = time.time() - 48 * 3600
    os.utime(path, (old_time, old_time))
    result = ec._cache_read(url, ttl_hours=24)
    assert result is None


# ---------------------------------------------------------------------------
# Integration tests — live EDGAR (cached)
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_get_cik_aapl():
    cik = ec.get_cik("AAPL")
    assert cik is not None
    assert len(cik) == 10
    assert cik == "0000320193"


@pytest.mark.integration
def test_extract_financials_aapl():
    d = ec.extract_financials("AAPL")
    assert d["ticker"] == "AAPL"
    assert d["cik"] is not None
    assert d["revenue_ttm"] is not None, "revenue_ttm should not be None"
    assert d["net_income_ttm"] is not None, "net_income_ttm should not be None"
    assert d["total_assets"] is not None, "total_assets should not be None"
    assert d["operating_cash_flow_ttm"] is not None, "operating_cash_flow_ttm should not be None"
    assert d["revenue_ttm"] > 0
    assert d["total_assets"] > 0


@pytest.mark.integration
def test_extract_financials_calm():
    d = ec.extract_financials("CALM")
    assert d["ticker"] == "CALM"
    assert d["revenue_ttm"] is not None
    assert d["net_income_ttm"] is not None
    assert d["total_assets"] is not None


@pytest.mark.integration
def test_extract_financials_nue():
    d = ec.extract_financials("NUE")
    assert d["ticker"] == "NUE"
    assert d["revenue_ttm"] is not None
    assert d["total_assets"] is not None


@pytest.mark.integration
def test_profitable_years_populated():
    d = ec.extract_financials("AAPL")
    assert isinstance(d["profitable_years"], int)
    assert 0 <= d["profitable_years"] <= 5


@pytest.mark.integration
def test_eps_history_is_list():
    d = ec.extract_financials("AAPL")
    assert isinstance(d["eps_history"], list)


if __name__ == "__main__":
    # Run unit tests fast, then integration
    pytest.main([__file__, "-v", "-m", "not integration"])
    print("\n--- Running integration tests (live EDGAR, may be slow) ---")
    pytest.main([__file__, "-v", "-m", "integration"])
