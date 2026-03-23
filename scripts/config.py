from dotenv import load_dotenv
import os

load_dotenv()

# API Keys — loaded from .env, never hardcoded
FIRECRAWL_API_KEY  = os.getenv("FIRECRAWL_API_KEY")
FRED_API_KEY       = os.getenv("FRED_API_KEY")
CONGRESS_API_KEY   = os.getenv("CONGRESS_API_KEY")
FMP_API_KEY        = os.getenv("FMP_API_KEY")


def validate_env():
    missing = []
    if not FIRECRAWL_API_KEY:  missing.append("FIRECRAWL_API_KEY")
    if not FRED_API_KEY:       missing.append("FRED_API_KEY")
    if not CONGRESS_API_KEY:   missing.append("CONGRESS_API_KEY")
    if missing:
        raise EnvironmentError(
            f"Missing required environment variables: {', '.join(missing)}\n"
            f"Copy .env.example to .env and fill in your keys."
        )


# Paths
RESULTS_DIR     = "results"
CACHE_DIR       = ".cache"
SHORTLIST_FILE  = "shortlist.json"
REPORT_CSV      = "results/final_ranking.csv"
REPORT_JSON     = "results/final_ranking.json"

# Universe filters
TARGET_CAP_MIN  = 300_000_000     # $300M minimum market cap
TARGET_CAP_MAX  = 15_000_000_000  # $15B maximum market cap
MIN_AVG_VOLUME  = 100_000         # minimum daily average volume
DEFAULT_SHORTLIST = 15
DEFAULT_TOP_N     = 5
MAX_SCREEN_PAGES  = 5             # Finviz pages to crawl (20 tickers each)

# Excluded sectors — metrics not calibrated for these
EXCLUDED_SECTORS = [
    "Financial Services",
    "Real Estate",
    "Utilities",
    "Communication Services",
]

# Defense tickers — always prioritized when --defense flag used
DEFENSE_TICKERS = [
    "LMT", "RTX", "NOC", "GD", "LHX", "HII", "TDG", "LDOS",
    "CACI", "SAIC", "BAH", "MOOG", "KTOS", "CW", "HEI",
    "TXT", "AXON", "BWXT", "VSE",
]
DEFENSE_BONUS = 5.0

# Cache settings
CACHE_TTL_HOURS       = 24
TICKER_MAP_TTL_HOURS  = 168   # 7 days for ticker→CIK map

# DCF parameters
DCF_DISCOUNT_RATE    = 0.11
DCF_TERMINAL_GROWTH  = 0.025
DCF_BEAR_MULT        = 0.6
DCF_BULL_MULT        = 1.4
DCF_DEFAULT_GROWTH   = 0.05
DCF_MAX_GROWTH       = 0.20
DCF_MIN_GROWTH       = 0.01

# Metric thresholds
THRESHOLDS = {
    "min_fscore":              6,
    "min_bear_mos_pct":        0,
    "graham_mos_pct":         33,
    "base_dcf_mos_pct":       40,
    "min_earnings_yield":     10,
    "min_roic":               15,
    "min_fcf_yield":           7,
    "max_nd_ebitda":          2.5,
    "max_nd_ebitda_defense":  3.5,
    "min_interest_coverage":   5,
    "max_peg":                1.5,
    "zscore_safe":            2.99,
    "zscore_grey":            1.81,
    "mscore_threshold":      -1.78,
    "min_fcf_conversion":     0.7,
    "min_profitable_years":    4,
}

# Ranking weights — must sum to 1.0
RANK_WEIGHTS = {
    "bear_mos":        0.18,
    "fscore":          0.14,
    "base_mos":        0.10,
    "fcf_yield":       0.09,
    "roic":            0.08,
    "earnings_yield":  0.07,
    "zscore":          0.05,
    "mscore":          0.04,
    "nd_ebitda":       0.03,
    "moat":            0.12,
    "macro":           0.10,
}

# FMP validation thresholds
VALIDATION_THRESHOLDS = {
    "fscore":         1,     # absolute: flag if |FMP - EDGAR| > 1 point
    "zscore":         0.20,  # relative: flag if deviation > 20%
    "roic":           0.15,  # relative
    "fcf_yield":      0.15,  # relative
    "earnings_yield": 0.15,  # relative
    "nd_ebitda":      0.10,  # relative
}

# Finviz screener URL — mid/small cap, value filters, excludes bad sectors
FINVIZ_URL = (
    "https://finviz.com/screener.ashx?v=111"
    "&f=cap_smallover,cap_midunder,geo_usa,sh_price_o5,"
    "fa_pe_u30,fa_pb_u5,fa_roe_o5,fa_debteq_u3,sh_avgvol_o100,"
    "sec_industrials|sec_technology|sec_healthcare|"
    "sec_basicmaterials|sec_consumercyclical|sec_consumerdefensive|"
    "sec_energy"
    "&ft=4&o=pe"
)
