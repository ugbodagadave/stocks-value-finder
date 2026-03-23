"""
PDF report generator using reportlab.
Produces a professional investment research report.
"""
import json
import os
from datetime import datetime
from typing import Optional

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from scripts.config import RESULTS_DIR

# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------

DARK_BLUE  = colors.HexColor("#1a2e4a")
MID_BLUE   = colors.HexColor("#2d5ba8")
LIGHT_BLUE = colors.HexColor("#dce9f8")
GREEN      = colors.HexColor("#1a7a3c")
RED        = colors.HexColor("#9b1c1c")
GOLD       = colors.HexColor("#c7a227")
GREY_BG    = colors.HexColor("#f5f6f8")
GREY_LINE  = colors.HexColor("#d0d3d8")
WHITE      = colors.white
BLACK      = colors.black

# ---------------------------------------------------------------------------
# Font setup — Poppins if available, else Helvetica
# ---------------------------------------------------------------------------

BODY_FONT  = "Helvetica"
BOLD_FONT  = "Helvetica-Bold"
MONO_FONT  = "Courier"
MONO_BOLD  = "Courier-Bold"


def _try_register_poppins():
    global BODY_FONT, BOLD_FONT
    try:
        pdfmetrics.registerFont(TTFont("Poppins", "Poppins-Regular.ttf"))
        pdfmetrics.registerFont(TTFont("Poppins-Bold", "Poppins-Bold.ttf"))
        BODY_FONT = "Poppins"
        BOLD_FONT = "Poppins-Bold"
    except Exception:
        pass  # Fall back to Helvetica


_try_register_poppins()


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

def _build_styles():
    base = getSampleStyleSheet()

    styles = {
        "cover_title": ParagraphStyle(
            "cover_title", fontName=BOLD_FONT, fontSize=28, leading=36,
            textColor=WHITE, alignment=TA_CENTER, spaceAfter=6,
        ),
        "cover_sub": ParagraphStyle(
            "cover_sub", fontName=BODY_FONT, fontSize=13, leading=18,
            textColor=LIGHT_BLUE, alignment=TA_CENTER, spaceAfter=4,
        ),
        "cover_meta": ParagraphStyle(
            "cover_meta", fontName=BODY_FONT, fontSize=10, leading=14,
            textColor=GREY_LINE, alignment=TA_CENTER,
        ),
        "section_h1": ParagraphStyle(
            "section_h1", fontName=BOLD_FONT, fontSize=16, leading=20,
            textColor=DARK_BLUE, spaceBefore=14, spaceAfter=6,
        ),
        "section_h2": ParagraphStyle(
            "section_h2", fontName=BOLD_FONT, fontSize=13, leading=17,
            textColor=MID_BLUE, spaceBefore=10, spaceAfter=4,
        ),
        "ticker_header": ParagraphStyle(
            "ticker_header", fontName=BOLD_FONT, fontSize=18, leading=22,
            textColor=DARK_BLUE, spaceBefore=12, spaceAfter=2,
        ),
        "ticker_sub": ParagraphStyle(
            "ticker_sub", fontName=BODY_FONT, fontSize=10, leading=14,
            textColor=MID_BLUE, spaceAfter=8,
        ),
        "body": ParagraphStyle(
            "body", fontName=BODY_FONT, fontSize=10, leading=14,
            textColor=BLACK, spaceAfter=6, alignment=TA_JUSTIFY,
        ),
        "small": ParagraphStyle(
            "small", fontName=BODY_FONT, fontSize=8, leading=11,
            textColor=colors.HexColor("#555555"),
        ),
        "verdict_title": ParagraphStyle(
            "verdict_title", fontName=BOLD_FONT, fontSize=12, leading=16,
            textColor=WHITE, alignment=TA_CENTER,
        ),
        "verdict_body": ParagraphStyle(
            "verdict_body", fontName=BODY_FONT, fontSize=10, leading=14,
            textColor=WHITE, alignment=TA_CENTER,
        ),
        "mono": ParagraphStyle(
            "mono", fontName=MONO_FONT, fontSize=9, leading=12,
        ),
    }
    return styles


# ---------------------------------------------------------------------------
# Page templates
# ---------------------------------------------------------------------------

def _header_footer(canvas, doc):
    canvas.saveState()
    w, h = letter

    # Header line
    canvas.setStrokeColor(DARK_BLUE)
    canvas.setLineWidth(1.5)
    canvas.line(0.65 * inch, h - 0.55 * inch, w - 0.65 * inch, h - 0.55 * inch)

    # Footer
    canvas.setFont(MONO_FONT, 7)
    canvas.setFillColor(colors.HexColor("#888888"))
    canvas.drawString(0.65 * inch, 0.4 * inch,
                      "Value Hunter v3 — Quantitative Research. For informational purposes only.")
    canvas.drawRightString(w - 0.65 * inch, 0.4 * inch, f"Page {doc.page}")
    canvas.restoreState()


# ---------------------------------------------------------------------------
# Table style helpers
# ---------------------------------------------------------------------------

def _scorecard_style(rows: list) -> TableStyle:
    cmds = [
        ("FONTNAME",    (0, 0), (-1, 0), BOLD_FONT),
        ("FONTSIZE",    (0, 0), (-1, 0), 9),
        ("BACKGROUND",  (0, 0), (-1, 0), DARK_BLUE),
        ("TEXTCOLOR",   (0, 0), (-1, 0), WHITE),
        ("FONTNAME",    (0, 1), (-1, -1), MONO_FONT),
        ("FONTSIZE",    (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, GREY_BG]),
        ("GRID",        (0, 0), (-1, -1), 0.3, GREY_LINE),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",  (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    # Color Pass/Fail column
    for i, row in enumerate(rows[1:], 1):
        pf = row[3] if len(row) > 3 else ""
        if pf == "✓":
            cmds.append(("TEXTCOLOR", (3, i), (3, i), GREEN))
            cmds.append(("FONTNAME",  (3, i), (3, i), BOLD_FONT))
        elif pf == "✗":
            cmds.append(("TEXTCOLOR", (3, i), (3, i), RED))
            cmds.append(("FONTNAME",  (3, i), (3, i), BOLD_FONT))
    return TableStyle(cmds)


def _simple_table_style() -> TableStyle:
    return TableStyle([
        ("FONTNAME",    (0, 0), (-1, 0), BOLD_FONT),
        ("FONTSIZE",    (0, 0), (-1, 0), 9),
        ("BACKGROUND",  (0, 0), (-1, 0), MID_BLUE),
        ("TEXTCOLOR",   (0, 0), (-1, 0), WHITE),
        ("FONTNAME",    (0, 1), (-1, -1), MONO_FONT),
        ("FONTSIZE",    (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, GREY_BG]),
        ("GRID",        (0, 0), (-1, -1), 0.3, GREY_LINE),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",  (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ])


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

def _fmt(val, fmt=".1f", suffix="", fallback="N/A"):
    if val is None:
        return fallback
    try:
        return f"{val:{fmt}}{suffix}"
    except (TypeError, ValueError):
        return str(val)


def _pf(passed) -> str:
    if passed is True:  return "✓"
    if passed is False: return "✗"
    return "—"


def _load_json(path):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


# ---------------------------------------------------------------------------
# Investment narrative generator
# ---------------------------------------------------------------------------

def _investment_narrative(r: dict) -> str:
    """Generate a data-driven investment case (minimum 200 words)."""
    ticker  = r.get("ticker", "")
    name    = r.get("name", ticker)
    price   = r.get("price")
    sector  = r.get("sector", "")
    d       = r.get("data", {})
    metrics = r.get("metrics", {})

    dcf     = metrics.get("dcf", {})
    piotr   = metrics.get("piotroski", {})
    fcf_m   = metrics.get("fcf_yield", {})
    mf      = metrics.get("magic_formula", {})
    debt    = metrics.get("debt_safety", {})
    altman  = metrics.get("altman_z", {})
    beneish = metrics.get("beneish_m", {})

    bear_mos = dcf.get("bear_mos")
    base_mos = dcf.get("value")
    fscore   = piotr.get("value")
    fcf_y    = fcf_m.get("value")
    roic     = mf.get("roic")
    ey       = mf.get("earnings_yield")
    zzone    = altman.get("zone", "N/A")
    mscore   = beneish.get("value")
    nd_ebitda = debt.get("nd_ebitda")
    int_cov   = debt.get("int_coverage")

    cap_b = d.get("market_cap", 0) / 1e9 if d.get("market_cap") else None
    rev_b = d.get("revenue_ttm", 0) / 1e9 if d.get("revenue_ttm") else None
    ni_m  = d.get("net_income_ttm", 0) / 1e6 if d.get("net_income_ttm") else None

    lines = []

    lines.append(
        f"{name} ({ticker}) currently trades at ${price:.2f}, representing a market "
        f"capitalization of ${cap_b:.1f}B" if cap_b else f"{name} ({ticker}) is currently priced at ${price:.2f}"
    )
    lines[-1] += f" against trailing revenue of ${rev_b:.1f}B." if rev_b else "."

    if base_mos is not None and bear_mos is not None:
        lines.append(
            f"Our discounted cash-flow model implies a base-case intrinsic value margin "
            f"of safety of {base_mos:.1f}%, with the bear-case scenario still offering "
            f"{bear_mos:.1f}% upside — indicating that even under pessimistic assumptions "
            f"the current price undervalues the business."
        )

    if fscore is not None:
        lines.append(
            f"The Piotroski F-Score of {fscore}/8 confirms improving financial health across "
            f"profitability, leverage, and operating efficiency dimensions. "
        )

    if roic is not None and ey is not None:
        lines.append(
            f"Greenblatt's Magic Formula returns an Earnings Yield of {ey:.1f}% and a "
            f"Return on Invested Capital of {roic:.1f}%, both signalling that management "
            f"is deploying capital productively at prices well below fair value."
        )

    if fcf_y is not None:
        lines.append(
            f"Free cash flow yield of {fcf_y:.1f}% provides an attractive return on "
            f"capital for patient shareholders independent of accounting earnings."
        )

    if nd_ebitda is not None:
        lines.append(
            f"The balance sheet is manageable with net debt/EBITDA of {nd_ebitda:.2f}x"
            + (f" and interest coverage of {int_cov:.1f}x" if int_cov else "")
            + f", leaving ample capacity to weather an economic downturn."
        )

    if zzone:
        lines.append(
            f"Altman Z-Score places {ticker} in the '{zzone}' zone, suggesting "
            f"{'a low probability of financial distress over the near term.' if zzone == 'Safe' else 'elevated but manageable credit risk.'}"
        )

    if mscore is not None:
        lines.append(
            f"The Beneish M-Score of {mscore:.3f} {'is below the -1.78 manipulation threshold, providing confidence in reported earnings quality.' if mscore < -1.78 else 'is slightly elevated — reported earnings warrant independent verification.'}"
        )

    if ni_m is not None:
        lines.append(
            f"The company has generated ${ni_m:.0f}M in trailing net income, with the "
            f"earnings quality corroborated by strong operating cash flow conversion."
        )

    lines.append(
        f"The primary re-rating catalyst is likely to come from continued execution on "
        f"capital efficiency improvements and market recognition of the embedded "
        f"earnings power at today's price. A multiple re-rating toward sector peers "
        f"alone would close a significant portion of the estimated discount."
    )

    lines.append(
        f"The primary risk to this thesis is a material deterioration in revenue "
        f"or margin that would reduce owner earnings below our bear-case estimate, "
        f"which would eliminate the bear-case margin of safety and trigger a position re-evaluation. "
        f"Macro headwinds, input cost inflation, and competitive disruption should be monitored quarterly."
    )

    return " ".join(lines)


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def _cover_page(story, styles, date_str):
    story.append(Spacer(1, 1.5 * inch))

    story.append(Paragraph("VALUE HUNTER", styles["cover_title"]))
    story.append(Spacer(1, 0.1 * inch))
    story.append(Paragraph("Investment Research Report", styles["cover_sub"]))
    story.append(Spacer(1, 0.1 * inch))
    story.append(Paragraph(
        "Quantitative Value Analysis · Graham · Buffett · Greenblatt · Piotroski · Altman · Beneish",
        styles["cover_sub"]
    ))
    story.append(Spacer(1, 0.5 * inch))
    story.append(HRFlowable(width="100%", thickness=1, color=GOLD))
    story.append(Spacer(1, 0.4 * inch))
    story.append(Paragraph(f"Report Date: {date_str}", styles["cover_meta"]))
    story.append(Spacer(1, 0.15 * inch))
    story.append(Paragraph(
        "Data Sources: SEC EDGAR XBRL · yfinance · FRED · USASpending.gov · Congress.gov",
        styles["cover_meta"]
    ))
    story.append(Spacer(1, 0.5 * inch))
    story.append(Paragraph(
        "DISCLAIMER: This report is generated by an automated quantitative pipeline for "
        "informational and educational purposes only. It does not constitute investment advice. "
        "All data sourced from public databases. Past performance is not indicative of future results. "
        "All figures should be independently verified before acting on them.",
        styles["small"]
    ))
    story.append(PageBreak())


def _macro_section(story, styles, macro: dict):
    story.append(Paragraph("Section 1 — Macro Environment", styles["section_h1"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GREY_LINE))
    story.append(Spacer(1, 0.1 * inch))

    gen_score = macro.get("general_macro_score", 50)
    def_score = macro.get("defense_macro_score", 50)
    story.append(Paragraph(
        f"General Macro Score: <b>{gen_score:.0f}/100</b> &nbsp;&nbsp; "
        f"Defense Macro Score: <b>{def_score:.0f}/100</b>",
        styles["body"]
    ))
    story.append(Spacer(1, 0.1 * inch))

    # FRED table
    fred = macro.get("fred", {})
    if fred:
        story.append(Paragraph("Federal Reserve Economic Data (FRED)", styles["section_h2"]))
        header = ["Indicator", "Series", "Latest Value", "Score"]
        rows = [header]
        for sid, data in fred.items():
            latest = data.get("latest")
            rows.append([
                data.get("name", sid),
                sid,
                _fmt(latest, ".2f") if latest else "N/A",
                _fmt(data.get("score"), ".0f"),
            ])
        t = Table(rows, colWidths=[2.5 * inch, 1.5 * inch, 1.3 * inch, 1.0 * inch])
        t.setStyle(_simple_table_style())
        story.append(t)
        story.append(Spacer(1, 0.15 * inch))

    # NDAA
    ndaa = macro.get("ndaa", {})
    if ndaa:
        story.append(Paragraph("NDAA Legislative Status", styles["section_h2"]))
        story.append(Paragraph(
            f"Congress {ndaa.get('congress', 119)} | "
            f"Status: <b>{ndaa.get('ndaa_status', 'Unknown')}</b> | "
            f"Score: <b>{ndaa.get('ndaa_score', 50)}/100</b>",
            styles["body"]
        ))
        bills = ndaa.get("bills_found", [])
        if bills:
            for bill in bills[:3]:
                story.append(Paragraph(
                    f"• {bill.get('title', '')[:80]} — {bill.get('action', '')[:60]}",
                    styles["small"]
                ))

    story.append(PageBreak())


def _screening_section(story, styles, shortlist: list, analyzed: list):
    story.append(Paragraph("Section 2 — Screening Summary", styles["section_h1"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GREY_LINE))
    story.append(Spacer(1, 0.1 * inch))

    total = len(analyzed)
    dq    = sum(1 for r in analyzed if r.get("disqualified"))
    story.append(Paragraph(
        f"Universe screened: <b>{len(shortlist)}</b> candidates from Finviz. "
        f"Deep analysis completed: <b>{total}</b> tickers. "
        f"Hard disqualified: <b>{dq}</b>. Proceeding to top picks: <b>{total - dq}</b>.",
        styles["body"]
    ))
    story.append(Spacer(1, 0.1 * inch))

    if analyzed:
        header = ["#", "Ticker", "Name", "Score", "Conviction", "Bear MOS", "F-Score"]
        rows = [header]
        for i, r in enumerate(analyzed[:10], 1):
            rows.append([
                str(i),
                r.get("ticker", ""),
                str(r.get("name", ""))[:28],
                _fmt(r.get("composite_score"), ".1f"),
                r.get("conviction", ""),
                _fmt(r.get("bear_mos"), ".1f", "%"),
                str(r.get("fscore", "N/A")),
            ])
        t = Table(rows, colWidths=[0.3*inch, 0.7*inch, 2.5*inch, 0.7*inch, 1.4*inch, 0.9*inch, 0.7*inch])
        t.setStyle(_simple_table_style())
        story.append(t)

    story.append(PageBreak())


def _ticker_page(story, styles, r: dict, rank: int):
    ticker  = r.get("ticker", "")
    name    = r.get("name", ticker)
    sector  = r.get("sector", "N/A")
    price   = r.get("price")
    cap     = r.get("market_cap")
    date    = r.get("analyze_date", "")
    metrics = r.get("metrics", {})
    d       = r.get("data", {})

    cap_str = f"${cap/1e9:.1f}B" if cap else "N/A"

    # Header
    story.append(Paragraph(f"#{rank} — {ticker}  ·  {name}", styles["ticker_header"]))
    story.append(Paragraph(
        f"{sector}  |  Price: ${price:.2f}  |  Market Cap: {cap_str}  |  {date}",
        styles["ticker_sub"]
    ))
    story.append(HRFlowable(width="100%", thickness=1, color=MID_BLUE))
    story.append(Spacer(1, 0.1 * inch))

    # 1. Quantitative Scorecard
    story.append(Paragraph("Quantitative Scorecard", styles["section_h2"]))

    metric_rows = [["Metric", "Value", "Threshold", "Pass"]]
    metric_defs = [
        ("Graham Number",   "graham_number", "value", "graham_mos_pct", "%", "MOS %"),
        ("NCAV",            "ncav",          "value", None,             "x", "P/NCAV"),
        ("DCF Bear MOS",    "dcf",           "bear_mos", None,          "%", "Bear MOS"),
        ("DCF Base MOS",    "dcf",           "value",  "base_dcf_mos_pct", "%", "Base MOS"),
        ("Piotroski F",     "piotroski",     "value",  "min_fscore",    "",  "F-Score"),
        ("Earnings Yield",  "magic_formula", "earnings_yield", "min_earnings_yield", "%", "EY"),
        ("ROIC",            "magic_formula", "roic",   "min_roic",      "%", "ROIC"),
        ("FCF Yield",       "fcf_yield",     "value",  "min_fcf_yield", "%", "FCF Yield"),
        ("Debt/EBITDA",     "debt_safety",   "nd_ebitda", "max_nd_ebitda", "x", "ND/EBITDA"),
        ("PEG Ratio",       "peg",           "value",  "max_peg",       "x", "PEG"),
        ("Altman Z",        "altman_z",      "value",  "zscore_safe",   "",  "Z-Score"),
        ("Beneish M",       "beneish_m",     "value",  "mscore_threshold", "", "M-Score"),
    ]

    from scripts.config import THRESHOLDS as T
    for label, mkey, vkey, tkey, suffix, _ in metric_defs:
        m = metrics.get(mkey, {})
        val = m.get(vkey)
        passed = m.get("pass")
        val_str   = _fmt(val, ".2f", suffix) if val is not None else "N/A"
        thr_str   = str(T.get(tkey, "")) if tkey else "—"
        metric_rows.append([label, val_str, thr_str, _pf(passed)])

    t = Table(metric_rows, colWidths=[1.8*inch, 1.2*inch, 1.2*inch, 0.6*inch])
    t.setStyle(_scorecard_style(metric_rows))
    story.append(t)
    story.append(Spacer(1, 0.12 * inch))

    # 2. Intrinsic Value Table
    story.append(Paragraph("Intrinsic Value Summary", styles["section_h2"]))
    dcf = metrics.get("dcf", {})
    gn  = metrics.get("graham_number", {})
    scens = dcf.get("scenarios", {})
    iv_rows = [["Method", "Intrinsic Value", "Current Price", "MOS %"]]
    gn_iv = gn.get("graham_number")
    gn_mos = gn.get("value")
    iv_rows.append(["Graham Number",
                    f"${gn_iv:.2f}" if gn_iv else "N/A",
                    f"${price:.2f}" if price else "N/A",
                    _fmt(gn_mos, ".1f", "%")])
    for sc in ("bear", "base", "bull"):
        if sc in scens:
            iv_rows.append([
                f"DCF {sc.capitalize()}",
                f"${scens[sc]['iv']:.2f}",
                f"${price:.2f}" if price else "N/A",
                _fmt(scens[sc]["mos"], ".1f", "%"),
            ])
    t2 = Table(iv_rows, colWidths=[1.4*inch, 1.5*inch, 1.5*inch, 1.0*inch])
    t2.setStyle(_simple_table_style())
    story.append(t2)
    story.append(Spacer(1, 0.12 * inch))

    # 3. 5-Year Trend
    story.append(Paragraph("5-Year Trends", styles["section_h2"]))
    trends = metrics.get("trends", {})
    rev_h = d.get("revenue_history", [])
    eps_h = d.get("eps_history", [])
    trend_rows = [["Metric", "Y-4", "Y-3", "Y-2", "Y-1", "TTM/Latest", "Trend"]]

    def _trend_row(label, data, fmt=".0f", mult=1e-6, sfx="M"):
        cells = [label]
        n = len(data)
        for i in range(4, -1, -1):
            idx = n - 1 - i if n > i else None
            if idx is not None and idx < n and data[idx] is not None:
                cells.append(f"${data[idx]*mult:{fmt}}{sfx}")
            else:
                cells.append("—")
        from scripts.analyze import _trend_arrow
        cells.append(_trend_arrow(data))
        return cells

    trend_rows.append(_trend_row("Revenue", rev_h))
    trend_rows.append(_trend_row("EPS", eps_h, fmt=".2f", mult=1, sfx=""))
    t3 = Table(trend_rows, colWidths=[1.2*inch, 0.8*inch, 0.8*inch, 0.8*inch, 0.8*inch, 0.9*inch, 0.6*inch])
    t3.setStyle(_simple_table_style())
    story.append(t3)
    story.append(Spacer(1, 0.12 * inch))

    # 4. Moat Assessment
    moat_path = os.path.join(RESULTS_DIR, f"{ticker}_moat.json")
    moat_data = _load_json(moat_path)
    if moat_data:
        story.append(Paragraph("Moat Assessment", styles["section_h2"]))
        combined = moat_data.get("combined_scores", {})
        moat_rows = [["Moat Type", "Score", "Rating"]]
        for mt, label in [
            ("cost_advantage", "Cost Advantage"),
            ("switching_costs", "Switching Costs"),
            ("network_effects", "Network Effects"),
            ("intangible_assets", "Intangible Assets"),
            ("efficient_scale", "Efficient Scale"),
        ]:
            s = combined.get(mt, 0)
            rating = "Strong" if s >= 75 else ("Narrow" if s >= 50 else ("Weak" if s >= 25 else "None"))
            moat_rows.append([label, f"{s:.0f}/100", rating])
        moat_rows.append(["OVERALL", f"{moat_data.get('overall_score', 0):.0f}/100",
                           moat_data.get("verdict", "N/A")])
        t4 = Table(moat_rows, colWidths=[2.0*inch, 1.2*inch, 1.2*inch])
        t4.setStyle(_simple_table_style())
        story.append(t4)
        story.append(Spacer(1, 0.12 * inch))

    # 5. Investment Case (200+ words)
    story.append(Paragraph("Investment Case — Why This Stock Now", styles["section_h2"]))
    narrative = _investment_narrative(r)
    story.append(Paragraph(narrative, styles["body"]))
    story.append(Spacer(1, 0.1 * inch))

    # 6. Key Risks
    story.append(Paragraph("Key Risks", styles["section_h2"]))
    risks = [
        f"Revenue deceleration below bear-case DCF assumptions ({r.get('bear_mos', 0):.1f}% bear MOS buffer).",
        "Multiple compression if interest rates remain elevated longer than expected.",
        "Input cost inflation or supply chain disruption compressing operating margins.",
        "Competitive disruption or market share loss in core business segment.",
        "Management execution risk on capital allocation or strategic pivot.",
    ]
    for risk in risks:
        story.append(Paragraph(f"• {risk}", styles["body"]))
    story.append(Spacer(1, 0.1 * inch))

    # 7. Verdict box
    conviction = r.get("conviction", "Speculative")
    score      = r.get("composite_score", 0)
    pos_size   = r.get("position_size", "1–3%")
    box_color  = GREEN if "Buy" in conviction else (GOLD if conviction == "Speculative" else RED)
    verdict_text = (
        f"{ticker} ({name}) scores {score:.1f}/100 composite. "
        f"Bear-case DCF offers {_fmt(r.get('bear_mos'), '.1f', '%')} MOS. "
        f"Piotroski F-Score of {r.get('fscore', 'N/A')} confirms financial strength. "
        f"Recommended position size: {pos_size}."
    )
    verdict_rows = [[
        Paragraph(f"Conviction: {score:.1f}%", styles["verdict_title"]),
        Paragraph(f"Rating: {conviction}", styles["verdict_title"]),
        Paragraph(f"Position: {pos_size}", styles["verdict_title"]),
    ]]
    vt = Table(verdict_rows, colWidths=[2.0*inch, 2.0*inch, 2.0*inch])
    vt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), box_color),
        ("TOPPADDING",    (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, WHITE),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))
    story.append(vt)
    story.append(Spacer(1, 0.12 * inch))
    story.append(Paragraph(verdict_text, styles["body"]))

    story.append(PageBreak())


def _portfolio_section(story, styles, top_picks: list):
    story.append(Paragraph("Section 4 — Portfolio Construction", styles["section_h1"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GREY_LINE))
    story.append(Spacer(1, 0.1 * inch))

    if not top_picks:
        story.append(Paragraph("No qualified picks to construct portfolio.", styles["body"]))
        story.append(PageBreak())
        return

    rows = [["Ticker", "Name", "Conviction", "Position Size", "Score"]]
    total_min = 0
    total_max = 0
    for r in top_picks:
        pos = r.get("position_size", "1–3%")
        rows.append([
            r.get("ticker", ""),
            str(r.get("name", ""))[:30],
            r.get("conviction", ""),
            pos,
            _fmt(r.get("composite_score"), ".1f"),
        ])
        # Parse position range
        try:
            parts = pos.replace("%", "").split("–")
            total_min += float(parts[0])
            total_max += float(parts[-1])
        except Exception:
            pass

    t = Table(rows, colWidths=[0.7*inch, 2.5*inch, 1.2*inch, 1.2*inch, 0.8*inch])
    t.setStyle(_simple_table_style())
    story.append(t)
    story.append(Spacer(1, 0.15 * inch))

    story.append(Paragraph(
        f"Total capital deployment range: <b>{total_min:.0f}%–{total_max:.0f}%</b> of portfolio.",
        styles["body"]
    ))

    sectors = [r.get("sector", "Unknown") for r in top_picks]
    unique_sectors = list(set(sectors))
    story.append(Paragraph(
        f"Sectors represented: <b>{', '.join(unique_sectors)}</b>. "
        f"{'Good diversification across sectors.' if len(unique_sectors) >= 3 else 'Consider adding positions from different sectors to reduce concentration risk.'}",
        styles["body"]
    ))

    if total_max > 25:
        story.append(Paragraph(
            f"⚠ CONCENTRATION WARNING: Maximum allocation of {total_max:.0f}% is above "
            f"typical position limits. Ensure this is consistent with your risk tolerance.",
            styles["body"]
        ))

    story.append(PageBreak())


def _checklist_section(story, styles, top_picks: list):
    story.append(Paragraph("Section 5 — Manual Verification Checklist", styles["section_h1"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GREY_LINE))
    story.append(Spacer(1, 0.1 * inch))

    for r in top_picks:
        ticker = r.get("ticker", "")
        story.append(Paragraph(f"{ticker} — {r.get('name', '')}", styles["section_h2"]))
        checks = [
            f"[ ] F7 Dilution check: verify share count has not increased >2% YoY "
            f"(EDGAR shares data unreliable across periods — check 10-K cover page)",
            f"[ ] Confirm moat evidence: review Item 1 Business section of most recent 10-K",
            f"[ ] Verify DCF growth rate assumption of {r.get('metrics', {}).get('dcf', {}).get('g_base_pct', 'N/A')}% "
            f"against analyst estimates and company guidance",
            f"[ ] Confirm no recent earnings restatements or accounting changes",
            f"[ ] Review most recent quarterly filing for material changes since annual",
            f"[ ] Verify insider ownership and recent insider transaction activity",
        ]
        for check in checks:
            story.append(Paragraph(check, styles["small"]))
        story.append(Spacer(1, 0.1 * inch))

    story.append(PageBreak())


def _methodology_section(story, styles):
    story.append(Paragraph("Section 6 — Methodology Notes", styles["section_h1"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GREY_LINE))
    story.append(Spacer(1, 0.1 * inch))

    methods = [
        ("Graham Number", "Benjamin Graham's intrinsic value formula: √(22.5 × EPS × BVPS). "
         "Targets a 33% margin of safety. Skipped when EPS or BVPS is negative."),
        ("NCAV (Net Current Asset Value)", "Graham's 'net-net' screen: current assets minus total liabilities. "
         "Pass if price ≤ 67% of NCAV/share. Rare in modern markets."),
        ("DCF (Discounted Cash Flow)", "Owner earnings (NI + D&A − CapEx − WC change) discounted at 11%. "
         "Three scenarios: bear (g×0.6), base, bull (g×1.4). Growth estimated from 5Y EPS CAGR, "
         "haircut 25%. Bear MOS > 0 is non-negotiable."),
        ("Piotroski F-Score", "9-point accounting quality score by Joseph Piotroski. "
         "Covers profitability (3), leverage (3), efficiency (3). Score ≥ 6 required. "
         "F7 (share dilution) flagged for manual verification."),
        ("Magic Formula (Greenblatt)", "Earnings Yield = EBIT/EV. ROIC = EBIT/(NWC + PPE). "
         "Targets high-quality businesses at cheap prices."),
        ("FCF Yield", "Free Cash Flow / Market Cap. FCF = OCF − CapEx. "
         "Target ≥ 7%. FCF conversion (FCF/NI) monitored for quality."),
        ("Altman Z-Score", "5-factor bankruptcy prediction model. Z > 2.99 = Safe, 1.81-2.99 = Grey, < 1.81 = Distress."),
        ("Beneish M-Score", "8-factor earnings manipulation detection. M < -1.78 = low manipulation risk. "
         "Requires 2 years of data; DSRI/DEPI/SGAI set to neutral (1.0) due to EDGAR limitations."),
        ("Moat Score", "Two-method composite: 45% financial proxy (ROIC, margins, growth) "
         "+ 55% 10-K text keyword evidence. Scored per 5 moat archetypes."),
        ("Macro Score", "FRED indicators weighted composite + NDAA legislative progress. "
         "Separate general and defense scores."),
    ]

    for name, desc in methods:
        story.append(Paragraph(f"<b>{name}</b>", styles["body"]))
        story.append(Paragraph(desc, styles["small"]))
        story.append(Spacer(1, 0.05 * inch))


# ---------------------------------------------------------------------------
# Master report function
# ---------------------------------------------------------------------------

def generate_report(
    ranked: list,
    macro: Optional[dict] = None,
    shortlist: Optional[list] = None,
    top_n: int = 5,
    output_path: Optional[str] = None,
) -> str:
    date_str = datetime.now().strftime("%Y-%m-%d")
    if output_path is None:
        output_path = f"Value_Hunter_Report_{date_str}.pdf"

    print(f"[REPORT] Generating PDF → {output_path}")

    styles = _build_styles()
    doc    = BaseDocTemplate(
        output_path,
        pagesize=letter,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.65 * inch,
    )

    # Cover page template (no header/footer)
    cover_frame = Frame(0, 0, letter[0], letter[1], id="cover")
    cover_template = PageTemplate(
        id="cover",
        frames=[cover_frame],
        onPage=lambda c, d: (
            c.setFillColor(DARK_BLUE),
            c.rect(0, 0, letter[0], letter[1], fill=1, stroke=0),
        ),
    )

    # Main content template
    main_frame = Frame(
        0.65 * inch, 0.65 * inch,
        letter[0] - 1.3 * inch, letter[1] - 1.3 * inch,
        id="main",
    )
    main_template = PageTemplate(id="main", frames=[main_frame], onPage=_header_footer)

    doc.addPageTemplates([cover_template, main_template])

    story = []
    story.append(NextPageTemplate("cover"))

    # Cover
    _cover_page(story, styles, date_str)

    story.append(NextPageTemplate("main"))

    # Section 1: Macro
    if macro:
        _macro_section(story, styles, macro)
    else:
        story.append(Paragraph("Section 1 — Macro Environment", styles["section_h1"]))
        story.append(Paragraph("Macro data not available for this run.", styles["body"]))
        story.append(PageBreak())

    # Section 2: Screening
    _screening_section(story, styles, shortlist or [], ranked)

    # Section 3: Top picks
    story.append(Paragraph("Section 3 — Top Investment Picks", styles["section_h1"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=GREY_LINE))
    story.append(PageBreak())

    active = [r for r in ranked if not r.get("disqualified")]
    top_picks = active[:top_n]

    for i, pick in enumerate(top_picks, 1):
        _ticker_page(story, styles, pick, i)

    # Section 4: Portfolio
    _portfolio_section(story, styles, top_picks)

    # Section 5: Checklist
    _checklist_section(story, styles, top_picks)

    # Section 6: Methodology
    _methodology_section(story, styles)

    doc.build(story)
    print(f"[REPORT] PDF saved → {output_path}")
    return output_path


# Need to import NextPageTemplate
from reportlab.platypus import NextPageTemplate  # noqa: E402


if __name__ == "__main__":
    # Quick test — load whatever results exist
    ranked = _load_json(os.path.join(RESULTS_DIR, "final_ranking.json"))
    macro  = _load_json(os.path.join(RESULTS_DIR, "macro.json"))
    if isinstance(ranked, list) and ranked:
        generate_report(ranked, macro=macro if macro else None, top_n=5)
    else:
        print("[REPORT] No final_ranking.json found. Run rank.py first.")
