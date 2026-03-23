"""
Unit + integration tests for scripts/validate.py.
Unit tests use synthetic JSON files — no network calls.
Integration tests hit live yfinance + stockanalysis.com and are @pytest.mark.integration.
"""
import json
import os
import pytest
from unittest.mock import patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_result(path: str, ticker: str, overrides: dict = None):
    base = {
        "ticker": ticker,
        "name": f"{ticker} Corp",
        "sector": "Industrials",
        "price": 50.0,
        "market_cap": 1_000_000_000,
        "bear_mos": 40.0,
        "base_mos": 50.0,
        "fscore": None,
        "fcf_yield": None,
        "roic": None,
        "earnings_yield": None,
        "zscore": None,
        "mscore": None,
        "nd_ebitda": None,
        "metrics": {},
        "data": {},
        "is_defense": False,
        "analyze_date": "2026-03-22",
    }
    if overrides:
        base.update(overrides)
    with open(path, "w") as f:
        json.dump(base, f)


# Shared mocks
_YF_NONE  = None
_SA_NONE  = None
_YF_F7_Z4 = {"fscore": 7, "zscore": 4.0, "criteria": {}}
_YF_F5_Z3 = {"fscore": 5, "zscore": 3.0, "criteria": {}}
_YF_F8    = {"fscore": 8, "zscore": None, "criteria": {}}
_SA_BASE  = {"roic": None, "fcf_yield": None, "earnings_yield": None, "nd_ebitda": None}
_SA_ROIC40 = {"roic": 40.0, "fcf_yield": None, "earnings_yield": None, "nd_ebitda": None}
_SA_ROIC34 = {"roic": 34.5, "fcf_yield": None, "earnings_yield": None, "nd_ebitda": None}


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------

def test_fill_na_fscore(tmp_path, monkeypatch):
    """EDGAR fscore=None, yfinance=7 → result fscore=7, flag=ext_filled."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "RESULTS_DIR", str(tmp_path))

    import scripts.validate as val
    import importlib
    importlib.reload(val)

    result_path = tmp_path / "TEST1.json"
    _write_result(str(result_path), "TEST1", {"fscore": None, "zscore": None, "roic": None})

    with patch("scripts.yf_client.get_scores", return_value=_YF_F7_Z4), \
         patch("scripts.stockanalysis_client.get_ratios", return_value=_SA_BASE):
        summary = val.validate_ticker("TEST1")

    with open(result_path) as f:
        updated = json.load(f)

    assert updated["fscore"] == 7
    assert "fscore" in updated.get("validation", {}).get("patches_applied", [])
    assert any("ext_filled" in flag for flag in summary["flags"])


def test_validated_fscore(tmp_path, monkeypatch):
    """EDGAR=7, yfinance=7 → flag=validated, no patch applied."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "RESULTS_DIR", str(tmp_path))

    import scripts.validate as val
    import importlib
    importlib.reload(val)

    result_path = tmp_path / "TEST2.json"
    _write_result(str(result_path), "TEST2", {"fscore": 7})

    with patch("scripts.yf_client.get_scores", return_value=_YF_F7_Z4), \
         patch("scripts.stockanalysis_client.get_ratios", return_value=_SA_BASE):
        summary = val.validate_ticker("TEST2")

    assert "fscore" not in summary.get("patches", [])
    comp = summary["comparisons"]["fscore"]
    assert comp["flag"] == "validated"


def test_disputed_dq_fscore(tmp_path, monkeypatch):
    """EDGAR F=5 (DQ'd), yfinance F=8 → flag=disputed_dq."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "RESULTS_DIR", str(tmp_path))

    import scripts.validate as val
    import importlib
    importlib.reload(val)

    result_path = tmp_path / "TEST3.json"
    _write_result(str(result_path), "TEST3", {"fscore": 5})

    with patch("scripts.yf_client.get_scores", return_value=_YF_F8), \
         patch("scripts.stockanalysis_client.get_ratios", return_value=_SA_BASE):
        summary = val.validate_ticker("TEST3")

    comp = summary["comparisons"]["fscore"]
    assert comp["flag"] == "disputed_dq"
    assert any("disputed_dq" in f for f in summary["flags"])


def test_disputed_roic(tmp_path, monkeypatch):
    """EDGAR ROIC=33.0, SA ROIC=40.0 (>15% diff) → flag=disputed, EDGAR value kept."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "RESULTS_DIR", str(tmp_path))

    import scripts.validate as val
    import importlib
    importlib.reload(val)

    result_path = tmp_path / "TEST4.json"
    _write_result(str(result_path), "TEST4", {"roic": 33.0})

    with patch("scripts.yf_client.get_scores", return_value={"fscore": None, "zscore": None, "criteria": {}}), \
         patch("scripts.stockanalysis_client.get_ratios", return_value=_SA_ROIC40):
        summary = val.validate_ticker("TEST4")

    with open(result_path) as f:
        updated = json.load(f)

    assert updated["roic"] == 33.0   # EDGAR value kept
    comp = summary["comparisons"]["roic"]
    assert comp["flag"] == "disputed"
    assert any("roic:disputed" in f for f in summary["flags"])


def test_agrees_roic(tmp_path, monkeypatch):
    """EDGAR ROIC=33.0, SA ROIC=34.5 (<15% diff) → flag=validated."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "RESULTS_DIR", str(tmp_path))

    import scripts.validate as val
    import importlib
    importlib.reload(val)

    result_path = tmp_path / "TEST5.json"
    _write_result(str(result_path), "TEST5", {"roic": 33.0})

    with patch("scripts.yf_client.get_scores", return_value={"fscore": None, "zscore": None, "criteria": {}}), \
         patch("scripts.stockanalysis_client.get_ratios", return_value=_SA_ROIC34):
        summary = val.validate_ticker("TEST5")

    comp = summary["comparisons"]["roic"]
    assert comp["flag"] == "validated"


def test_ext_unavailable(tmp_path, monkeypatch):
    """EDGAR fscore=7, both external sources return None → flag=ext_unavailable, EDGAR value kept."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "RESULTS_DIR", str(tmp_path))

    import scripts.validate as val
    import importlib
    importlib.reload(val)

    result_path = tmp_path / "TEST6.json"
    _write_result(str(result_path), "TEST6", {"fscore": 7})

    with patch("scripts.yf_client.get_scores", return_value=None), \
         patch("scripts.stockanalysis_client.get_ratios", return_value=None):
        summary = val.validate_ticker("TEST6")

    with open(result_path) as f:
        updated = json.load(f)

    assert updated["fscore"] == 7   # unchanged
    comp = summary["comparisons"]["fscore"]
    assert comp["flag"] == "ext_unavailable"


def test_run_validation_saves_report(tmp_path, monkeypatch):
    """run_validation() saves validation_report.md."""
    import scripts.config as cfg
    monkeypatch.setattr(cfg, "RESULTS_DIR", str(tmp_path))

    import scripts.validate as val
    import importlib
    importlib.reload(val)

    result_path = tmp_path / "RPT.json"
    _write_result(str(result_path), "RPT", {"fscore": 7, "roic": 30.0})

    yf_mock = {"fscore": 7, "zscore": 4.0, "criteria": {}}
    sa_mock = {"roic": 31.0, "fcf_yield": 12.0, "earnings_yield": 15.0, "nd_ebitda": 0.9}

    with patch("scripts.yf_client.get_scores", return_value=yf_mock), \
         patch("scripts.stockanalysis_client.get_ratios", return_value=sa_mock):
        val.run_validation(["RPT"])

    report_path = tmp_path / "validation_report.md"
    assert report_path.exists()
    content = report_path.read_text()
    assert "RPT" in content
    assert "External Validation Report" in content


# ---------------------------------------------------------------------------
# Integration test — live data
# ---------------------------------------------------------------------------

@pytest.mark.integration
def test_validate_calm_live():
    """
    Runs validate_ticker('CALM') against live yfinance + stockanalysis.com.
    Verifies result JSON has 'validation' key with real external data.
    Requires results/CALM.json on disk — run the pipeline first.
    """
    result_path = os.path.join("results", "CALM.json")
    if not os.path.exists(result_path):
        pytest.skip("results/CALM.json not found — run the pipeline first.")

    from scripts import yf_client
    yf_data = yf_client.get_scores("CALM")
    if yf_data is None:
        pytest.skip("yf_client returned no data for CALM")

    from scripts.validate import validate_ticker
    summary = validate_ticker("CALM")

    with open(result_path) as f:
        updated = json.load(f)

    assert "validation" in updated, "validation key not written to CALM.json"
    assert "comparisons" in updated["validation"]
    assert "fscore" in updated["validation"]["comparisons"]
    assert summary["ticker"] == "CALM"

    # Verify external data was actually received (not all ext_unavailable)
    comps = updated["validation"]["comparisons"]
    ext_flags = [c.get("flag") for c in comps.values()]
    assert any(f != "ext_unavailable" for f in ext_flags), \
        "All metrics are ext_unavailable — external data was not received"
