"""Tests for config.py"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from scripts import config


def test_env_keys_loaded():
    assert config.FIRECRAWL_API_KEY, "FIRECRAWL_API_KEY not loaded"
    assert config.FRED_API_KEY, "FRED_API_KEY not loaded"
    assert config.CONGRESS_API_KEY, "CONGRESS_API_KEY not loaded"


def test_validate_env_passes_when_keys_present():
    # Should not raise
    config.validate_env()


def test_validate_env_raises_on_missing(monkeypatch):
    monkeypatch.setattr(config, "FIRECRAWL_API_KEY", None)
    monkeypatch.setattr(config, "FRED_API_KEY", None)
    with pytest.raises(EnvironmentError) as exc:
        config.validate_env()
    assert "FIRECRAWL_API_KEY" in str(exc.value)
    assert "FRED_API_KEY" in str(exc.value)


def test_rank_weights_sum_to_one():
    total = sum(config.RANK_WEIGHTS.values())
    assert abs(total - 1.0) < 1e-9, f"RANK_WEIGHTS sum to {total}, expected 1.0"


def test_thresholds_present():
    required = [
        "min_fscore", "min_bear_mos_pct", "graham_mos_pct",
        "base_dcf_mos_pct", "min_earnings_yield", "min_roic",
        "min_fcf_yield", "max_nd_ebitda", "min_interest_coverage",
        "max_peg", "zscore_safe", "zscore_grey", "mscore_threshold",
        "min_fcf_conversion", "min_profitable_years",
    ]
    for key in required:
        assert key in config.THRESHOLDS, f"Missing threshold: {key}"


def test_constants_present():
    assert config.TARGET_CAP_MIN == 300_000_000
    assert config.TARGET_CAP_MAX == 15_000_000_000
    assert config.MIN_AVG_VOLUME == 100_000
    assert config.DCF_DISCOUNT_RATE == 0.11
    assert config.DCF_TERMINAL_GROWTH == 0.025


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
