# Value Hunter v3

A quantitative value-investing research pipeline for US equities. Screens mid/small-cap stocks, fetches primary financial data directly from SEC EDGAR, runs 12 established valuation and quality metrics, scores moat durability and macro environment, validates against independent external sources, ranks survivors by weighted composite score, and produces a professional PDF research report.

> **Technical methodology:** See [howitworks.md](howitworks.md) for a full explanation of every algorithm, formula, data source, and design decision.

---

## What It Does

```
Finviz screen → SEC EDGAR → 12 metrics → Moat + Macro → Validate → Rank → PDF
```

1. **Screens** the US market via Finviz (Firecrawl scraping) for undervalued mid/small-cap candidates ($300M–$15B market cap)
2. **Fetches** authoritative financials from SEC EDGAR XBRL API — the same data companies file under legal obligation, free, with 6+ years of history
3. **Runs 12 metrics** per ticker: Graham Number, NCAV, DCF (bear/base/bull scenarios), Piotroski F-Score, Magic Formula, FCF Yield, Debt Safety, PEG, Altman Z-Score, Beneish M-Score, and 5-Year Trends
4. **Scores moat quality** using financial proxy ratios plus 10-K text keyword analysis
5. **Filters by macro environment** using FRED economic data, USASpending.gov DoD contracts, and Congress.gov NDAA legislative status
6. **Cross-validates** EDGAR metrics against yfinance and StockAnalysis.com — fills data gaps and flags disputes
7. **Ranks** all survivors by a weighted composite score, with hard disqualifiers that cannot be overridden
8. **Generates** a multi-section PDF research report with per-stock investment cases

---

## Two Non-Negotiable Rules

Before any weighting or scoring, two conditions immediately disqualify a stock:

| Condition | Threshold |
|-----------|-----------|
| Bear-case DCF Margin of Safety | ≤ 0% (stock is overpriced even under pessimistic assumptions) |
| Piotroski F-Score | < 6 (poor accounting quality) |

In the March 2026 live run, these two rules alone eliminated **17 of 25 tickers** before any subjective judgment was applied.

---

## Setup

### 1. Clone and install dependencies

```bash
git clone <repo-url>
cd stocks
pip install -r requirements.txt
```

### 2. Configure API keys

```bash
cp .env.example .env
```

Edit `.env` with your keys:

```
FIRECRAWL_API_KEY=your_firecrawl_key
FRED_API_KEY=your_fred_key
CONGRESS_API_KEY=your_congress_key
```

| Key | Source | Cost |
|-----|--------|------|
| `FIRECRAWL_API_KEY` | [firecrawl.dev](https://firecrawl.dev) | Paid per-credit |
| `FRED_API_KEY` | [fred.stlouisfed.org/docs/api/api_key.html](https://fred.stlouisfed.org/docs/api/api_key.html) | Free |
| `CONGRESS_API_KEY` | [api.congress.gov](https://api.congress.gov) | Free |

SEC EDGAR, yfinance, and USASpending.gov require no API key.

---

## Usage

### Quick start — analyze specific tickers

```bash
python -m scripts.hunt --tickers CALM NUE SBH --with-moat --report --yes
```

### Full pipeline — screen + analyze + rank + report

```bash
python -m scripts.hunt --with-moat --with-macro --report --top 5
```

### Full pipeline with external validation

```bash
python -m scripts.hunt \
  --tickers CALM M ANF PARR SBH \
  --with-moat \
  --with-macro \
  --validate \
  --report \
  --top 5 \
  --yes
```

### Defense sector focus

```bash
python -m scripts.hunt --defense --with-moat --with-macro --report
```

### Reuse a previous screen (skip Firecrawl)

```bash
python -m scripts.hunt --skip-screen --with-moat --report
```

---

## CLI Reference

| Flag | Description |
|------|-------------|
| `--tickers CALM NUE` | Analyze specific tickers; skip Finviz screening |
| `--defense` | Prepend defense-sector tickers to the universe and apply defense thresholds |
| `--skip-screen` | Use the existing `shortlist.json` without re-scraping Finviz |
| `--with-moat` | Enable moat scoring (financial proxy + 10-K text analysis) |
| `--with-macro` | Enable macro filter (FRED + USASpending.gov + Congress.gov) |
| `--validate` | Cross-validate EDGAR metrics via yfinance and StockAnalysis.com |
| `--top N` | Number of final picks in the PDF report (default: 5) |
| `--growth N` | Override DCF base growth rate in % (e.g., `--growth 7`) |
| `--report` | Generate PDF report after ranking |
| `--clear-cache` | Delete `.cache/` and force fresh network fetches |
| `--yes` | Skip the API credit confirmation prompt |

---

## Output Files

| File | Description |
|------|-------------|
| `results/{TICKER}.json` | Full analysis output per ticker (all 12 metrics + validation) |
| `results/{TICKER}_moat.json` | Moat scores and verdict per ticker |
| `results/macro.json` | General macro environment data |
| `results/macro_{TICKER}.json` | Ticker-specific DoD contract data |
| `results/final_ranking.json` | Full ranked list with composite scores and conviction levels |
| `results/final_ranking.csv` | Same in CSV format |
| `results/validation_report.md` | Per-ticker validation comparison table with flags |
| `results/errors.log` | Errors encountered during the run |
| `Value_Hunter_Report_YYYY-MM-DD.pdf` | Full multi-section PDF research report |

---

## Data Sources

| Source | What it provides | Key required |
|--------|-----------------|--------------|
| SEC EDGAR XBRL API | All financial statement data (income, balance sheet, cash flow, 6+ years) | No |
| yfinance | Market price, cap, EPS, book value; independent F-Score/Z-Score for validation | No |
| Firecrawl | Finviz screener scraping; StockAnalysis.com ratio scraping | Yes (paid) |
| FRED API | 8 macroeconomic series (GDP, CPI, Fed Funds, yields, spreads, unemployment) | Yes (free) |
| USASpending.gov | DoD contract award data per company (3-year history) | No |
| Congress.gov | NDAA legislative status and appropriations progress | Yes (free) |

---

## Valuation Frameworks Implemented

| Framework | Author | What it measures |
|-----------|--------|-----------------|
| Graham Number + NCAV | Benjamin Graham | Intrinsic value floor; net-net liquidation value |
| DCF — Owner Earnings | Warren Buffett | Bear/base/bull intrinsic value with margin of safety |
| Magic Formula | Joel Greenblatt | Earnings yield + ROIC combined rank |
| Piotroski F-Score | Joseph Piotroski | 9-point accounting quality (hard disqualifier at < 6) |
| Altman Z-Score | Edward Altman | Bankruptcy probability (5-factor model) |
| Beneish M-Score | Messod Beneish | Earnings manipulation probability (8-factor model) |

For the full mathematical specification of each formula, see [howitworks.md](howitworks.md).

---

## Investment Universe

- **Market cap:** $300M – $15B (mid and small cap)
- **Geography:** US-listed only
- **Excluded sectors:** Financial Services, Real Estate, Utilities, Communication Services (EDGAR metrics are not calibrated for these industries)
- **Minimum average volume:** 100,000 shares/day

---

## Running Tests

```bash
# Unit tests only — no network calls, fast
python -m pytest scripts/ -v -m "not integration"

# All tests including live API calls (slow; costs Firecrawl credits)
python -m pytest scripts/ -v
```

All 130 unit tests pass as of March 2026.

---

## Project Structure

```
stocks/
├── scripts/
│   ├── config.py                  # All constants, thresholds, API keys
│   ├── edgar_client.py            # SEC EDGAR XBRL data pipeline
│   ├── market_client.py           # yfinance market data wrapper
│   ├── screen.py                  # Finviz screener + market filters
│   ├── analyze.py                 # 12-metric analysis engine
│   ├── moat.py                    # Moat scoring (financial + text)
│   ├── macro.py                   # Macro environment scoring
│   ├── validate.py                # External validation + gap filling
│   ├── yf_client.py               # yfinance F-Score/Z-Score for validation
│   ├── stockanalysis_client.py    # StockAnalysis.com ratio scraper
│   ├── fmp_client.py              # FMP API client (future use)
│   ├── rank.py                    # Percentile ranking + composite score
│   ├── report.py                  # PDF report generator (ReportLab)
│   ├── hunt.py                    # Orchestrator / CLI entry point
│   └── test_*.py                  # Test files for each module
├── results/                       # Generated outputs (gitignored)
├── .cache/                        # Disk cache for API responses (gitignored)
├── requirements.txt
├── .env.example
├── howitworks.md                  # Full technical methodology
└── README.md
```

---

## Limitations and Disclaimers

**Not investment advice.** This is an automated quantitative research tool for informational and educational purposes only. All output should be independently verified before making any investment decision.

Key limitations:
- EDGAR XBRL data quality varies by company. Some companies use non-standard tags; affected metrics return `None`.
- The DCF discount rate (11%) is calibrated to a March 2026 interest rate environment. Recalibrate in `config.py` if rates change materially.
- The Beneish M-Score uses neutral values (1.0) for DSRI, DEPI, and SGAI when granular EDGAR line items are unavailable, which can understate manipulation risk.
- Moat text scoring uses keyword matching and cannot distinguish genuine competitive advantage description from boilerplate risk-factor language.
- FRED API may be unavailable on restricted networks; macro scores default to neutral (50/100).
- Past pipeline accuracy does not guarantee future returns.

See [howitworks.md — Known Limitations](howitworks.md#15-known-limitations) for the full list.
