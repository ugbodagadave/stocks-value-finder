"""
yfinance wrapper — market data only.
EDGAR provides fundamentals. yfinance provides price, cap, shares, EPS, book.
"""
from typing import Optional
import yfinance as yf


def get_market_data(ticker: str) -> dict:
    """
    Fetch market data from yfinance.
    Returns clean dict; missing fields default to None.
    """
    try:
        info = yf.Ticker(ticker).info
    except Exception as e:
        print(f"[MARKET] yfinance error for {ticker}: {e}")
        return _empty(ticker)

    def _get(key, cast=None):
        val = info.get(key)
        if val is None:
            return None
        try:
            return cast(val) if cast else val
        except (TypeError, ValueError):
            return None

    price = (
        _get("currentPrice", float)
        or _get("regularMarketPrice", float)
        or _get("previousClose", float)
    )
    market_cap   = _get("marketCap", float)
    shares       = _get("sharesOutstanding", float)
    eps          = _get("trailingEps", float)
    bvps         = _get("bookValue", float)
    avg_volume   = _get("averageVolume", float)
    sector       = _get("sector")
    industry     = _get("industry")
    short_name   = _get("shortName") or _get("longName") or ticker
    exchange     = _get("exchange") or _get("exchangeShortName")

    # Compute BVPS from book value if not available as bookValue
    # yfinance bookValue is already per-share for most tickers

    return {
        "ticker": ticker,
        "price": price,
        "market_cap": market_cap,
        "shares": shares,
        "eps": eps,
        "bvps": bvps,
        "avg_volume": avg_volume,
        "sector": sector,
        "industry": industry,
        "name": short_name,
        "exchange": exchange,
    }


def get_price_history(ticker: str, period: str = "5y") -> Optional[list]:
    """Annual closing prices for trend analysis (most recent first)."""
    try:
        hist = yf.Ticker(ticker).history(period=period, interval="3mo")
        if hist.empty:
            return None
        # Resample to annual, take year-end close
        annual = hist["Close"].resample("YE").last().dropna()
        prices = list(reversed(annual.tolist()))
        return prices if prices else None
    except Exception as e:
        print(f"[MARKET] price history error for {ticker}: {e}")
        return None


def _empty(ticker: str) -> dict:
    return {
        "ticker": ticker,
        "price": None,
        "market_cap": None,
        "shares": None,
        "eps": None,
        "bvps": None,
        "avg_volume": None,
        "sector": None,
        "industry": None,
        "name": ticker,
        "exchange": None,
    }
