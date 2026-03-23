# How Value Hunter v3 Works

A technical reference covering the full pipeline — data sources, algorithms, scoring formulas, ranking logic, and validation methodology.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [Data Sources](#2-data-sources)
3. [Phase 0 — Screening (`screen.py`)](#3-phase-0--screening-screenpy)
4. [Phase 1 — Financial Data (`edgar_client.py` + `market_client.py`)](#4-phase-1--financial-data)
5. [Phase 2 — The 12 Metrics (`analyze.py`)](#5-phase-2--the-12-metrics-analyzepy)
6. [Phase 3 — Moat Scoring (`moat.py`)](#6-phase-3--moat-scoring-moatpy)
7. [Phase 4 — Macro Environment (`macro.py`)](#7-phase-4--macro-environment-macropy)
8. [Phase 5 — Ranking (`rank.py`)](#8-phase-5--ranking-rankpy)
9. [Phase 6 — External Validation (`validate.py`)](#9-phase-6--external-validation-validatepy)
10. [Phase 7 — PDF Report (`report.py`)](#10-phase-7--pdf-report-reportpy)
11. [The Orchestrator (`hunt.py`)](#11-the-orchestrator-huntpy)
12. [Caching Strategy](#12-caching-strategy)
13. [Hard Disqualifiers](#13-hard-disqualifiers)
14. [Ranking Weights](#14-ranking-weights)
15. [Known Limitations](#15-known-limitations)

---

## 1. Architecture Overview

Value Hunter is a sequential pipeline of independent modules. Each module writes results to disk (JSON/CSV) and the next module reads them. This design means any module can be re-run in isolation without re-fetching data from the network.

```
hunt.py (orchestrator)
│
├── Phase 0   screen.py          → shortlist.json
│
├── Phase 1   edgar_client.py    → EDGAR XBRL data (cached)
│             market_client.py   → yfinance market data (cached)
│             analyze.py         → results/{TICKER}.json
│
├── Phase 1b  moat.py            → results/{TICKER}_moat.json
│
├── Phase 1c  macro.py           → results/macro.json
│                                   results/macro_{TICKER}.json
│
├── Phase 1d  validate.py        → patches results/{TICKER}.json in-place
│                                   results/validation_report.md
│
├── Phase 2   rank.py            → results/final_ranking.json
│                                   results/final_ranking.csv
│
└── Phase 3   report.py          → Value_Hunter_Report_YYYY-MM-DD.pdf
```

All intermediate results persist in `results/`. A `--clear-cache` flag wipes `.cache/` to force fresh data fetches on the next run. `results/` is never cleared automatically.

---

## 2. Data Sources

| Source | What it provides | API key | Cost |
|--------|-----------------|---------|------|
| **SEC EDGAR XBRL API** | Full financial statements (income, balance sheet, cash flow) going back 6+ years. Authoritative — companies file this data under legal obligation. | None | Free |
| **yfinance** | Real-time price, market cap, shares outstanding, EPS, book value per share, sector, industry, exchange. Also used for independent F-Score/Z-Score computation during validation. | None | Free |
| **Firecrawl** | Scrapes Finviz screener HTML pages to extract the initial ticker universe. Also used to scrape stockanalysis.com for pre-computed ratios during validation. | Required (paid) | ~1 credit/page |
| **FRED API** (Federal Reserve) | 8 macroeconomic time series: defense spending, federal deficit, GDP growth, CPI, Fed Funds rate, 10Y Treasury yield, BAA corporate spread, unemployment rate. | Required (free) | Free |
| **USASpending.gov** | DoD contract award data per company (3-year history). Used for defense-sector composite scoring. | None | Free |
| **Congress.gov** | Current NDAA (National Defense Authorization Act) legislative status and appropriations progress. | Required (free) | Free |
| **StockAnalysis.com** | Pre-computed ROIC, FCF yield, earnings yield, ND/EBITDA ratios. Used exclusively for validation cross-checking against EDGAR values. | None (Firecrawl) | ~1 credit/ticker |

### Why SEC EDGAR as primary source?

EDGAR XBRL (eXtensible Business Reporting Language) data is machine-readable financial data that companies are legally required to file with the SEC. It is:

- **Authoritative**: Filed under penalty of law; not vendor-processed or adjusted
- **Longitudinal**: Covers multiple years of quarterly and annual data in a single API call
- **Free**: No rate limits that matter for individual research workloads
- **Standardised**: XBRL tags allow consistent concept lookup across all US filers

The tradeoff is that XBRL data requires careful parsing — companies sometimes use non-standard tags, report fiscal years at non-calendar boundaries, and file amendments that supersede earlier filings. `edgar_client.py` handles these edge cases.

---

## 3. Phase 0 — Screening (`screen.py`)

### Purpose

Reduce the 5,000+ US-listed stocks to a manageable candidate universe (15–100 tickers) using pre-filter criteria.

### Finviz Filters Applied

The screener URL encodes the following filters:

| Filter | Value | Rationale |
|--------|-------|-----------|
| Market cap | Small + Mid ($300M–$15B) | Large caps are well-covered; small-cap below $300M lacks liquidity |
| Geography | USA | US EDGAR filings only |
| Price | > $5 | Avoid penny stocks |
| P/E | < 30 | Broad value filter |
| P/B | < 5 | Avoid highly speculative book multiples |
| ROE | > 5% | Minimum capital returns |
| Debt/Equity | < 3 | Avoid overleveraged companies |
| Average volume | > 100K shares/day | Minimum liquidity for entry/exit |
| Sectors included | Industrials, Technology, Healthcare, Basic Materials, Consumer Cyclical, Consumer Defensive, Energy | Sectors where EDGAR metrics are calibrated |

Firecrawl scrapes up to `MAX_SCREEN_PAGES` (default: 5) pages of 20 tickers each, for up to 100 candidates per run.

### Market Filters (Post-Scrape)

After extracting tickers from Finviz HTML, `apply_market_filters()` fetches yfinance data for each ticker and re-checks:

1. Market cap within [$300M, $15B]
2. Average volume ≥ 100,000
3. Sector not in the excluded list (Financial Services, Real Estate, Utilities, Communication Services)

### Preliminary Scoring and Ranking

Before sending to the expensive EDGAR pipeline, tickers are pre-ranked by a simple composite to prioritise the most promising candidates:

```
screen_score = percentile(PE_rank) × 0.4
             + percentile(PB_rank) × 0.35
             + percentile(ROE_rank) × 0.25
```

The top `DEFAULT_SHORTLIST` (15) tickers from this pre-rank are saved to `shortlist.json`.

---

## 4. Phase 1 — Financial Data

### `edgar_client.py` — EDGAR XBRL Pipeline

#### CIK Resolution

Every SEC filing is keyed to a Central Index Key (CIK), not a ticker symbol. `get_ticker_map()` fetches the SEC's company_tickers.json (cached 7 days), which maps ticker → CIK. CIKs are zero-padded to 10 digits for all API calls.

#### Company Facts Fetch

`get_company_facts(cik)` fetches the full XBRL company facts JSON from:
```
https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json
```

This single request returns every XBRL-tagged financial concept ever filed by the company — revenue, net income, assets, liabilities, cash flows, share counts, and hundreds of other concepts — across all annual (10-K) and quarterly (10-Q) filings.

#### Concept Extraction

`extract_concept(facts, concept, form, unit)` navigates the XBRL JSON structure:
```
facts → us-gaap → {concept} → units → {unit} → [list of fact entries]
```

Each fact entry contains:
- `val`: the reported value
- `end`: the period end date
- `form`: the filing type (10-K, 10-Q, etc.)
- `accn`: the accession number (unique filing ID)

Entries are filtered by form type and sorted by end date, most-recent first.

#### Annual Series

`get_annual_series(facts, concept, n=6)` returns the last N annual values for a concept. Where multiple 10-K entries share the same fiscal year end date (e.g., an amendment filing), the entry with the highest accession number (most recent filing) is used.

#### TTM Calculation

`get_ttm_value(facts, concept)` computes the Trailing Twelve Months value by summing the four most recent non-overlapping quarterly filings. Non-overlapping is enforced by tracking used period-end dates. If fewer than 4 quarters are available, it falls back to the most recent annual value.

#### `extract_financials(ticker)` — Master Function

Returns a flat dictionary of all financial statement data required by `analyze.py`:

| Key | Source | Description |
|-----|--------|-------------|
| `revenue` | TTM | Total revenues |
| `revenue_series` | 5Y annual | For trend analysis |
| `net_income` | TTM | Net income attributable to common |
| `net_income_series` | 5Y annual | For trend analysis |
| `ocf` | TTM | Operating cash flow |
| `capex` | TTM | Capital expenditures (absolute value) |
| `total_assets` | Latest 10-K | Total assets |
| `total_assets_prev` | Prior 10-K | For Piotroski / Beneish |
| `total_equity` | Latest 10-K | Stockholders' equity |
| `total_liabilities` | Latest 10-K | Total liabilities |
| `current_assets` | Latest 10-K | Current assets |
| `current_liabilities` | Latest 10-K | Current liabilities |
| `long_term_debt` | Latest 10-K | Long-term debt |
| `short_term_debt` | Latest 10-K | Short-term borrowings |
| `retained_earnings` | Latest 10-K | Retained earnings / accumulated deficit |
| `shares_outstanding` | Latest 10-K | Diluted shares outstanding |
| `eps_series` | 5Y annual | Diluted EPS for PEG and CAGR |
| `gross_profit_series` | 5Y annual | For Beneish DEPI / GMI |
| `revenue_prev` | Prior 10-K | For Piotroski asset turnover |

### `market_client.py` — yfinance Market Data

`get_market_data(ticker)` wraps `yf.Ticker(ticker).info` and extracts:

| Key | yfinance field |
|-----|---------------|
| `price` | `currentPrice` or `regularMarketPrice` |
| `market_cap` | `marketCap` |
| `shares_outstanding` | `sharesOutstanding` |
| `eps_ttm` | `trailingEps` |
| `book_value_per_share` | `bookValue` |
| `sector` | `sector` |
| `industry` | `industry` |
| `exchange` | `exchange` |
| `avg_volume` | `averageVolume` |

All fields are guarded with try/except and return `None` rather than raising on missing data. Missing values propagate gracefully through the metric calculations (most metrics simply return `None` when inputs are unavailable).

---

## 5. Phase 2 — The 12 Metrics (`analyze.py`)

`analyze_ticker()` merges EDGAR and yfinance data, then runs all 12 metric calculators. Results are printed to stdout as a scorecard and saved to `results/{TICKER}.json`.

---

### Metric 1 — Graham Number

**Origin:** Benjamin Graham, *The Intelligent Investor* (1949)

**Formula:**
```
Graham Number = sqrt(22.5 × EPS_TTM × Book_Value_Per_Share)
```

The constant 22.5 is derived from Graham's rule that a P/E of 15× and P/B of 1.5× represent the upper boundary of reasonable value (15 × 1.5 = 22.5).

**Margin of Safety:**
```
Graham MOS = (Graham Number − Price) / Graham Number × 100
```

**Interpretation:** A stock trading at or below its Graham Number has a P/E × P/B product ≤ 22.5, the threshold Graham considered "not overpaying."

**Data required:** EPS (TTM from yfinance), Book Value Per Share (yfinance).

---

### Metric 2 — NCAV (Net Current Asset Value)

**Origin:** Benjamin Graham's "net-net" strategy

**Formula:**
```
NCAV = (Current Assets − Total Liabilities) / Shares Outstanding
NCAV MOS = (NCAV − Price) / NCAV × 100
```

**Interpretation:** If a stock trades below NCAV, you are paying less than the company would be worth in a liquidation that sells current assets at book and gives away all fixed assets for free. Graham considered this the ultimate margin of safety.

**Data required:** Current assets, total liabilities (EDGAR), shares outstanding (EDGAR or yfinance).

---

### Metric 3 — DCF (Discounted Cash Flow)

**Origin:** Intrinsic value theory; popularised by Warren Buffett as "Owner Earnings"

**Growth Rate Estimation:**

If the user does not provide `--growth`, the pipeline auto-estimates growth from the 5-year EPS CAGR:
```
EPS CAGR = (EPS_year0 / EPS_year4)^(1/4) − 1
```

Clipped to `[DCF_MIN_GROWTH, DCF_MAX_GROWTH]` = [1%, 20%].

Three scenarios are run:
- **Bear:** `g_base × DCF_BEAR_MULT` (0.6×) — pessimistic
- **Base:** `g_base` — as estimated
- **Bull:** `g_base × DCF_BULL_MULT` (1.4×) — optimistic

**DCF Formula (10-year explicit period + terminal value):**

Owner Earnings (OE) is used as the free cash flow proxy:
```
OE = Net Income + D&A − CapEx
   ≈ OCF − CapEx   (when D&A not available)
```

Present value of the 10-year forecast:
```
PV_explicit = Σ(t=1 to 10) [ OE × (1 + g)^t / (1 + r)^t ]
```

Terminal value (Gordon Growth Model):
```
TV = OE × (1 + g)^10 × (1 + terminal_g) / (r − terminal_g)
PV_terminal = TV / (1 + r)^10
```

Where:
- `r = DCF_DISCOUNT_RATE = 0.11` (11% WACC — calibrated to current market environment)
- `terminal_g = DCF_TERMINAL_GROWTH = 0.025` (2.5% long-term nominal GDP growth)

Intrinsic value per share:
```
IV = (PV_explicit + PV_terminal) / Shares Outstanding
```

Margin of Safety:
```
DCF MOS = (IV − Price) / IV × 100
```

The **bear MOS** is the most conservative scenario and functions as the primary hard disqualifier gate. A negative bear MOS means the stock is overvalued even under pessimistic assumptions.

---

### Metric 4 — Piotroski F-Score

**Origin:** Joseph Piotroski, "Value Investing: The Use of Historical Financial Statement Information to Separate Winners from Losers" (2000)

The F-Score awards 1 point for each of 9 binary criteria, grouped into three pillars:

**Profitability (F1–F4):**

| Criterion | Condition | Data |
|-----------|-----------|------|
| F1: ROA positive | Net Income / Total Assets > 0 | EDGAR |
| F2: OCF positive | Operating Cash Flow > 0 | EDGAR |
| F3: ROA improving | ROA(year0) > ROA(year1) | EDGAR (2Y) |
| F4: Accruals favourable | OCF/Assets > Net Income/Assets | EDGAR |

**Leverage / Liquidity (F5–F7):**

| Criterion | Condition | Data |
|-----------|-----------|------|
| F5: Leverage decreasing | LTD/Assets(year0) ≤ LTD/Assets(year1) | EDGAR (2Y) |
| F6: Current ratio improving | Current Ratio(year0) > Current Ratio(year1) | EDGAR (2Y) |
| F7: No dilution | Shares(year0) ≤ Shares(year1) | EDGAR (2Y) |

**Operating Efficiency (F8–F9):**

| Criterion | Condition | Data |
|-----------|-----------|------|
| F8: Gross margin improving | GP/Revenue(year0) > GP/Revenue(year1) | EDGAR (2Y) |
| F9: Asset turnover improving | Revenue/Assets(year0) > Revenue/Assets(year1) | EDGAR (2Y) |

**Score interpretation:**

| Score | Interpretation |
|-------|----------------|
| 8–9 | Excellent financial health |
| 6–7 | Good — passes disqualifier threshold |
| 4–5 | Weak — **disqualified** |
| 0–3 | Very poor financial quality |

**Hard disqualifier: F-Score < 6 → immediate elimination.**

**Note on F7 (share dilution):** EDGAR share count data is unreliable across periods due to split adjustments and restatements. F7 is flagged in the output as requiring manual verification from the company's most recent proxy statement.

---

### Metric 5 — Magic Formula

**Origin:** Joel Greenblatt, *The Little Book That Beats the Market* (2005)

The Magic Formula ranks stocks by two metrics simultaneously:

**Earnings Yield:**
```
Earnings Yield = EBIT / Enterprise Value
Enterprise Value = Market Cap + Net Debt
Net Debt = Long-Term Debt + Short-Term Debt − Cash
```

**ROIC (Return on Invested Capital):**
```
ROIC = EBIT / (Net Working Capital + Net Fixed Assets)
Net Working Capital = Current Assets − Current Liabilities − Excess Cash
Net Fixed Assets = Total Assets − Current Assets − Intangibles (approximated)
```

Note: Invested capital is approximated from EDGAR balance sheet data. Companies with negative invested capital (excess cash > fixed assets) are flagged; ROIC is not computed.

**Thresholds:**
- Earnings Yield ≥ 10% → attractive
- ROIC ≥ 15% → acceptable capital efficiency

---

### Metric 6 — FCF Yield

**Formula:**
```
Free Cash Flow = OCF − CapEx
FCF Yield = FCF / Market Cap × 100
FCF Conversion = FCF / Net Income
```

**Thresholds:**
- FCF Yield ≥ 7% → attractive
- FCF Conversion ≥ 0.70 → earnings are largely backed by real cash

High FCF yield means the company generates substantial cash relative to its market price — a core characteristic of value investments. Low FCF conversion (FCF << Net Income) may indicate aggressive accrual accounting.

---

### Metric 7 — Debt Safety

Three sub-metrics form the debt safety assessment:

**Debt-to-Equity:**
```
D/E = Total Liabilities / Total Equity
```

**Net Debt / EBITDA:**
```
EBITDA = Operating Cash Flow + Interest Expense + Tax Paid (approximated from OCF)
Net Debt = Long-Term Debt + Short-Term Debt − Cash
ND/EBITDA = Net Debt / EBITDA
```

Negative ND/EBITDA indicates a net-cash position (more cash than debt) — strongly positive signal.

**Interest Coverage:**
```
Interest Coverage = EBIT / Interest Expense
```

Thresholds differ for defense-sector tickers (which carry higher government-backed revenue):

| Metric | General | Defense |
|--------|---------|---------|
| Max ND/EBITDA | 2.5× | 3.5× |
| Min interest coverage | 5× | 4× |

---

### Metric 8 — PEG Ratio

**Formula:**
```
EPS CAGR (5Y) = (EPS_year0 / EPS_year4)^(1/4) − 1   [annualised]
PEG = (Price / EPS_TTM) / (EPS_CAGR × 100)
```

**Interpretation:**
- PEG < 1.0 → growth is being acquired cheaply relative to price
- PEG < 1.5 → threshold for "acceptable"
- PEG > 2.0 → growth priced in fully or over-priced

Requires at least 4 years of positive EPS history to compute. Negative EPS series → PEG not computed.

---

### Metric 9 — Altman Z-Score

**Origin:** Edward Altman, "Financial Ratios, Discriminant Analysis and the Prediction of Corporate Bankruptcy" (1968)

**5-factor formula (manufacturing firms):**
```
Z = 1.2×X1 + 1.4×X2 + 3.3×X3 + 0.6×X4 + 1.0×X5
```

Where:
```
X1 = Working Capital / Total Assets
X2 = Retained Earnings / Total Assets
X3 = EBIT / Total Assets
X4 = Market Cap / Total Liabilities
X5 = Revenue / Total Assets
```

**Zone interpretation:**

| Z-Score | Zone |
|---------|------|
| > 2.99 | Safe — low bankruptcy risk |
| 1.81 – 2.99 | Grey zone — elevated risk, monitor |
| < 1.81 | Distress zone — high bankruptcy probability |

Note: The original model was calibrated on manufacturing firms. Service and retail companies with high intangibles or operating lease obligations may produce misleadingly low Z-scores.

---

### Metric 10 — Beneish M-Score

**Origin:** Messod Beneish, "The Detection of Earnings Manipulation" (1999)

An 8-factor model detecting financial statement manipulation. Requires **two years** of EDGAR data.

**8 factors:**

| Index | Name | Formula | Manipulation signal |
|-------|------|---------|---------------------|
| DSRI | Days Sales Receivable Index | (Receivables/Revenue)t / (Receivables/Revenue)t-1 | > 1: receivables growing faster than revenue |
| GMI | Gross Margin Index | GM%(t-1) / GM%(t) | > 1: margins deteriorating |
| AQI | Asset Quality Index | (1 − (CA+PPE)/TA)t / (1 − (CA+PPE)/TA)t-1 | > 1: non-productive assets increasing |
| SGI | Sales Growth Index | Revenue(t) / Revenue(t-1) | > 1: high growth (correlated with manipulation incentives) |
| DEPI | Depreciation Index | Dep%(t-1) / Dep%(t) | > 1: depreciation rate decreasing (understated) |
| SGAI | SGA Index | (SGA/Revenue)t / (SGA/Revenue)t-1 | > 1: SGA rising disproportionately |
| LVGI | Leverage Index | Leverage(t) / Leverage(t-1) | > 1: leverage increasing |
| TATA | Total Accruals to Total Assets | (Net Income − OCF) / Total Assets | > 0: accrual-based income (poor quality) |

**M-Score formula:**
```
M = −4.84 + 0.920×DSRI + 0.528×GMI + 0.404×AQI + 0.892×SGI
        + 0.115×DEPI − 0.172×SGAI + 4.679×TATA − 0.327×LVGI
```

**Interpretation:**
- M > −1.78 → elevated manipulation probability
- M < −1.78 → low manipulation probability

**EDGAR limitations:** DSRI, DEPI, and SGAI require separate receivables, depreciation, and SGA line items that are often not consistently tagged in XBRL. When unavailable, these factors default to 1.0 (neutral), which understates the true M-Score.

---

### Metric 11 — 5-Year Trend Analysis

For each of revenue, net income, EBIT, and EPS, the pipeline computes:

1. **Annual series** (up to 5 years) — actual values from EDGAR annual filings
2. **Trend direction** — determined by linear regression slope over the series:
   - Slope > 0 → `↑` (improving)
   - Slope < 0 → `↓` (declining)
   - Flat → `→`
3. **Profitable years count** — number of years with positive net income out of the series length

The trends are used narratively in the report and as a qualitative signal during ranking.

---

### Metric 12 — Altman-Piotroski Synthesis

The final analysis step in `analyze_ticker()` flags any ticker that:
- Has an Altman Z-Score in the distress zone (< 1.81) **and** Piotroski F-Score < 6 — a compound failure that signals existential risk
- Has Beneish M-Score > −1.78 — note elevated in final output for analyst review
- Has bear DCF MOS ≤ 0 — hard disqualifier triggered

All results are written to `results/{TICKER}.json` with the full data dictionary, all metric outputs, and all flags.

---

## 6. Phase 3 — Moat Scoring (`moat.py`)

The moat module produces a 0–100 score across five competitive advantage dimensions, using two independent methods combined in a weighted blend.

### Method A — Financial Proxy Scoring (45% weight)

Financial ratios are used as proxies for moat strength. For each of five moat types, a set of quantitative signals is scored:

| Moat Type | Key Signals |
|-----------|-------------|
| **Cost Advantage** | Gross margin vs sector median, ROIC trend, asset turnover |
| **Switching Costs** | Gross margin stability (low variance = pricing power), revenue retention proxy |
| **Network Effects** | Revenue growth rate, market cap growth, user proxy metrics |
| **Intangible Assets** | Gross margin level (high margin = brand/IP premium), R&D intensity |
| **Efficient Scale** | Market cap to revenue ratio, capital intensity, revenue per asset |

Each signal is scored 0–100 and the five moat type scores are averaged.

### Method B — 10-K Text Analysis (55% weight)

The pipeline fetches the **Item 1 (Business)** section of the company's most recent 10-K from the SEC submissions JSON:
```
https://data.sec.gov/submissions/CIK{cik}.json
→ find most recent 10-K accession number
→ fetch filing index
→ extract Item 1 text
```

The text is scored against a rubric of 50+ keywords grouped by moat type:

| Moat Type | Example keywords |
|-----------|-----------------|
| Cost Advantage | "lowest cost", "cost leader", "economies of scale", "commodity", "vertical integration" |
| Switching Costs | "switching costs", "multi-year contract", "long-term agreement", "proprietary system", "embedded" |
| Network Effects | "network effect", "platform", "ecosystem", "user base", "marketplace" |
| Intangible Assets | "patent", "trademark", "brand", "regulatory approval", "FDA", "exclusive license" |
| Efficient Scale | "sole supplier", "regional monopoly", "limited competition", "capacity constrained" |

**Defense-specific keywords** are also scored (sole-source contracts, classified programs, ITAR compliance), which apply a bonus multiplier when `--defense` is active.

### Combined Score

```
Moat Score = 0.45 × Financial_Proxy_Score + 0.55 × Text_Score
```

**Verdict mapping:**

| Score | Verdict |
|-------|---------|
| ≥ 70 | Strong Moat |
| 50–69 | Narrow Moat |
| 35–49 | Weak Moat |
| < 35 | No Moat |

The moat score feeds directly into the ranking composite (12% weight).

---

## 7. Phase 4 — Macro Environment (`macro.py`)

### FRED Series and Scoring

Eight macroeconomic series are fetched from FRED (Federal Reserve Economic Data):

| FRED Series | Metric | Favourable direction |
|-------------|--------|---------------------|
| `FDEFX` | Federal defense expenditures | Higher = better for defense stocks |
| `FYONGDA188S` | Federal surplus/deficit as % GDP | Less negative = healthier fiscal |
| `A191RL1Q225SBEA` | Real GDP growth (quarterly) | Positive growth = stable demand |
| `CPIAUCSL` | CPI (inflation) | Lower = better for equity valuations |
| `FEDFUNDS` | Federal Funds Rate | Declining rate = better for equities |
| `DGS10` | 10-Year Treasury yield | Lower = better for growth equities |
| `BAA10Y` | BAA corporate spread | Tighter spread = lower credit risk |
| `UNRATE` | Unemployment rate | Lower = stronger consumer |

Each series is scored 0–100 based on the current value relative to its historical range and direction of change. The scoring uses a sigmoid-style transformation calibrated to the typical range of each series.

### Composite Macro Scores

```
General Macro Score = weighted average of all 8 FRED scores
Defense Macro Score = General score + (NDAA score × 0.3) + (DoD contract momentum × 0.2)
```

General macro score weights:
- GDP growth: 20%
- Fed Funds rate direction: 18%
- CPI (inverse): 15%
- 10Y yield (inverse): 15%
- BAA spread (inverse): 12%
- Unemployment (inverse): 10%
- Federal deficit: 5%
- Defense spending: 5%

### USASpending.gov DoD Contract Scoring

For each ticker, the pipeline queries USASpending.gov's FPDS (Federal Procurement Data System) API for contract awards over the past 3 fiscal years. The year-over-year momentum in total DoD contract value is scored 0–100:

```
DoD Momentum Score = sigmoid((year3_total / year1_total − 1) × 100)
```

### Congress.gov NDAA Status

The current fiscal year NDAA legislative progress is fetched from Congress.gov and scored based on how far the bill has advanced through committee, floor votes, and conference:

| Stage | Score |
|-------|-------|
| Enacted into law | 100 |
| Passed both chambers, in conference | 80 |
| Passed one chamber | 60 |
| In committee markup | 40 |
| Introduced | 20 |

If FRED is unavailable (network restriction), all FRED scores default to neutral (50/100) and the pipeline continues.

---

## 8. Phase 5 — Ranking (`rank.py`)

### Data Loading

`rank.py` loads all `results/{TICKER}.json` files, plus `results/{TICKER}_moat.json` and `results/macro.json` for each ticker. Missing moat or macro files produce neutral scores (50.0) without failing.

### Hard Disqualification

Before percentile ranking, the following conditions trigger immediate disqualification:

```python
bear_mos <= 0          # overvalued even in worst case
fscore < 6             # poor accounting quality
```

Disqualified tickers are not ranked — they appear in the output table with a "DQ" marker.

### Percentile Ranking

For quantitative metrics, each ticker's raw value is converted to a percentile rank (0–100) across the surviving universe:

```
Percentile = (rank − 1) / (N − 1) × 100   [where rank 1 = best]
```

**Direction matters:** Some metrics are better when higher (ROIC, bear_mos, FCF yield, F-Score), some are better when lower (ND/EBITDA, M-Score — closer to −∞ is safer).

**Tie handling:** Tied values receive the **average** of the ranks they would occupy, preventing artificial separation of equivalent companies.

**Moat and macro scores** are used directly (already 0–100) without additional percentile transformation.

### Composite Score

```
Composite = Σ(metric_i × weight_i)
```

Weights (must sum to 1.0):

| Metric | Weight | Rationale |
|--------|--------|-----------|
| Bear DCF MOS | 18% | Primary value signal — how cheap vs worst-case IV |
| Piotroski F-Score | 14% | Financial quality — critical for long-term hold |
| Base DCF MOS | 10% | Central-case intrinsic value |
| FCF Yield | 9% | Real cash generation relative to price |
| ROIC | 8% | Capital efficiency — moat proxy |
| Earnings Yield | 7% | Earnings per dollar of enterprise value |
| Moat Score | 12% | Competitive durability — qualitative |
| Macro Score | 10% | Environmental tailwinds/headwinds |
| Altman Z-Score | 5% | Solvency buffer |
| Beneish M-Score | 4% | Earnings quality |
| ND/EBITDA | 3% | Leverage headroom |

### Conviction Assignment

| Composite Score | Conviction |
|-----------------|------------|
| ≥ 80 | Strong Buy |
| 65–79 | Buy |
| 50–64 | Speculative Buy |
| < 50 | Watch |

### Position Sizing

Position size recommendations are derived from conviction, adjusted downward for:
- ANF-style `ext_warns` validation flags
- Grey-zone Altman Z-Score
- Missing validation data (PARR-style)

---

## 9. Phase 6 — External Validation (`validate.py`)

### Purpose

The validation module cross-checks EDGAR-derived metrics against two independent sources to:
1. Fill gaps (metrics that EDGAR could not compute)
2. Flag discrepancies that warrant manual review
3. Identify disputed disqualifications — where EDGAR DQ'd a ticker but external data disagrees

### Data Sources

| Metric | Validation source |
|--------|-----------------|
| Piotroski F-Score | yfinance (recomputed from Yahoo Finance / LSEG financial statements) |
| Altman Z-Score | yfinance (same statements) |
| ROIC | StockAnalysis.com (pre-computed, via Firecrawl scrape) |
| FCF Yield | StockAnalysis.com |
| Earnings Yield | StockAnalysis.com |
| ND/EBITDA | StockAnalysis.com |

### Comparison Logic

For each metric, one of five flags is assigned:

| EDGAR value | External value | Flag | Action |
|-------------|---------------|------|--------|
| None | Has value | `ext_filled` | Write external value to result JSON |
| Has value | None | `ext_unavailable` | Keep EDGAR value, note gap |
| Both present, agree within threshold | — | `validated` | Keep EDGAR value |
| Both present, disagree beyond threshold | — | `disputed` | Keep EDGAR value, flag for review |
| EDGAR F < 6 (DQ), External F ≥ 6 | — | `disputed_dq` | **Critical** — DQ may be wrong |
| EDGAR F ≥ 6 (pass), External F < 6 | — | `ext_warns` | Ticker passed but external disagrees |

### Agreement Thresholds

| Metric | Threshold type | Threshold |
|--------|---------------|-----------|
| F-Score | Absolute | ±1 point |
| Z-Score | Relative | ±20% |
| ROIC | Relative | ±15% |
| FCF Yield | Relative | ±15% |
| Earnings Yield | Relative | ±15% |
| ND/EBITDA | Relative | ±10% |

### Why Discrepancies Are Common

- **F-Score discrepancies:** EDGAR uses a company's actual fiscal year (e.g., CALM's May year-end); yfinance uses calendar-year statements from its own LSEG/Refinitiv database. Different period boundaries produce different year-over-year comparisons.
- **ROIC discrepancies:** There is no single standard definition of "invested capital." EDGAR computation uses `Net Debt + Book Equity`; StockAnalysis.com includes operating lease obligations under IFRS 16 accounting, which inflates the capital base and compresses ROIC.
- **ND/EBITDA sign reversals:** Operating lease capitalization can flip net-debt sign — a company with no financial debt but $1B in lease liabilities appears net-cash on one definition, net-debt on another.

The pipeline does **not** automatically override EDGAR values when disputed. EDGAR (the legal filing) takes precedence; external values are advisory.

---

## 10. Phase 7 — PDF Report (`report.py`)

The report is generated using **ReportLab Platypus** (pure-Python PDF generation, no external dependencies).

### Typography

| Element | Font | Size |
|---------|------|------|
| H1 / Cover title | Poppins Bold | 20–24pt |
| H2 section headers | Poppins Bold | 14pt |
| H3 subsection | Poppins SemiBold | 11pt |
| Body text / paragraphs | Poppins Regular | 10pt |
| Table headers | Courier (monospace) | 8pt |
| Table data / numbers | Courier (monospace) | 8pt |
| Disclaimer / footnotes | Poppins Italic | 8pt |

Poppins is loaded from the system font directory if available; Helvetica is used as fallback. Courier (built-in to ReportLab) is always used for tables regardless of availability.

### Report Sections

| Section | Content |
|---------|---------|
| Cover page | Title, subtitle, date, data sources, disclaimer |
| Section 1: Macro | FRED table, macro score, defense commentary, NDAA status |
| Section 2: Screen | Universe statistics, disqualification table, shortlist |
| Section 3: Top N picks | Per-ticker: scorecard, IV table, 5Y trend, moat table, 200-word investment case, risks, verdict |
| Section 4: Portfolio | Allocation table, diversification commentary, factor exposure grid |
| Section 5: Verification | Manual checklist for flagged items (F7, ext_warns, disputed_dq) |
| Section 6: Methodology | Brief notes on data sources and model assumptions |

---

## 11. The Orchestrator (`hunt.py`)

`hunt.py` is the single entry point for all pipeline operations. It:

1. **Parses CLI arguments** — all flags
2. **Estimates API credit cost** before running and asks for confirmation (unless `--yes`)
3. **Executes phases sequentially**, logging errors to `results/errors.log`
4. **Skips failed tickers** (logs error, continues with remaining universe)
5. **Stops on phase-level failure** (not individual ticker failures) with a diagnosis message

### Credit Estimate Logic

```
Firecrawl credits =   (screen pages × 1)       [if screening]
                    + (tickers × 0)             [EDGAR is free]
                    + (tickers × 1)             [moat 10-K fetch, if --with-moat]
                    + (tickers × 1)             [stockanalysis.com, if --validate]
```

FRED, USASpending.gov, Congress.gov, and SEC EDGAR are all free.

---

## 12. Caching Strategy

All network fetches are cached to `.cache/` using the URL's MD5 hash as the filename. Cache entries are validated by file modification time (mtime):

| Data type | TTL |
|-----------|-----|
| SEC EDGAR company facts (XBRL) | 24 hours |
| SEC ticker→CIK map | 7 days (168 hours) |
| yfinance data | Session only (not cached to disk — yfinance uses its own memory cache) |
| FRED API series | 24 hours |
| Firecrawl scrapes | 24 hours |
| StockAnalysis.com ratios | 24 hours |

Cache entries that are within TTL are served from disk — no network request is made. This means:
- Re-running the pipeline on the same day costs zero additional API calls
- `--clear-cache` wipes `.cache/` and forces fresh fetches

---

## 13. Hard Disqualifiers

These are non-negotiable. No weighting, no exceptions.

| Condition | Threshold | Rationale |
|-----------|-----------|-----------|
| Bear DCF MOS | ≤ 0% | Stock is overvalued even under pessimistic assumptions |
| Piotroski F-Score | < 6 | Minimum accounting quality for a long-term hold |

These two rules alone eliminated 17 of 25 tickers in the March 2026 live run. They are calibrated to fail loudly on companies that look cheap but are financially deteriorating or simply expensive on any reasonable intrinsic value estimate.

---

## 14. Ranking Weights

The weights in `RANK_WEIGHTS` reflect the following design philosophy:

1. **Value comes first** — bear MOS (18%) and base MOS (10%) together are the largest component. A stock must be cheap on DCF to rank well regardless of quality.
2. **Quality is non-negotiable** — the F-Score hard disqualifier (< 6 = eliminated) operates before ranking. For survivors, F-Score (14%) is the second-largest weight.
3. **Cash is king** — FCF yield (9%) and earnings yield (7%) reward businesses that convert revenue to cash, not just accounting earnings.
4. **Durability matters** — moat (12%) is deliberately weighted above single-year financial metrics. A company that survives and grows for 5 years is worth more than one that is cheap for 12 months.
5. **Context is required** — macro (10%) ensures the portfolio is calibrated to the economic environment rather than screened in isolation.
6. **Risk is penalised, not just rewarded** — Z-Score (5%), M-Score (4%), and ND/EBITDA (3%) all penalise financially stressed or potentially manipulated companies.

---

## 15. Known Limitations

### EDGAR Data Limitations

- **Non-standard XBRL tags:** Some companies use custom taxonomy extensions instead of standard us-gaap tags. The pipeline falls back to alternative tag names for the most common concepts but will return `None` for unusual filings.
- **Fiscal year boundaries:** TTM computation uses non-overlapping quarterly filings. When a company's fiscal year doesn't align with calendar quarters, quarter selection may slightly over- or under-count periods.
- **Amendment filings:** EDGAR occasionally has multiple filings for the same period (original + amendment). The pipeline uses the highest accession number (most recently filed), which should be the amendment, but edge cases exist.
- **Share count history:** EDGAR's CommonStockSharesOutstanding concept is unreliable for split-adjusted historical comparison (F7). Manual verification against proxy statements is recommended.

### Metric Limitations

- **Beneish M-Score:** DSRI, DEPI, and SGAI require granular line items (receivables, depreciation, SGA separately) that are often missing from XBRL. Defaults to 1.0 (neutral) for missing factors, which understates M-Score for companies with poor receivables management.
- **DCF sensitivity:** The 11% discount rate is calibrated to a March 2026 rate environment. If the risk-free rate changes materially, the DCF discount rate should be recalibrated in `config.py`.
- **Graham Number:** Requires positive EPS and positive book value. Meaningless for companies with negative equity (e.g., share buyback companies).
- **Altman Z-Score:** Calibrated for manufacturing firms. Service companies, asset-light businesses, and retailers with large operating lease obligations may receive artificially low Z-Scores.
- **Moat text scoring:** Keyword matching cannot distinguish between a company genuinely describing its competitive advantage and one using the same language in a risk factor disclaimer. Human review of 10-K text is recommended for top picks.

### Validation Limitations

- **yfinance F-Score discrepancies** are expected when a company's fiscal year doesn't end on December 31. The calendar-year statements yfinance uses will capture different year-over-year periods than EDGAR's fiscal-year filings.
- **StockAnalysis.com** scraping depends on Firecrawl successfully rendering the page. If page structure changes, the parser may return `None` for all metrics. The 24-hour cache means this failure is masked on repeat runs within the same day.
- **FMP (Financial Modeling Prep)** free tier blocks small/mid-cap tickers with a 402 error. `fmp_client.py` is retained in the codebase for future use if a paid FMP plan is activated. It is not used in the default pipeline.

---

*This document describes Value Hunter v3 as of March 2026. All formulas and thresholds are defined in `scripts/config.py` and the respective module files.*
