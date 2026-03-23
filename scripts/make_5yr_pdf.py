"""
Generate 5YR_Investment_Case PDF from markdown.
Fonts: Poppins (body/headings) + Space Mono (tables/numbers).
"""
import re, sys, os
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm, cm
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak, KeepTogether
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# ---------------------------------------------------------------------------
# Fonts
# ---------------------------------------------------------------------------
FONT_DIR = os.path.expanduser("~/AppData/Local/Microsoft/Windows/Fonts")

def _reg(name, file):
    pdfmetrics.registerFont(TTFont(name, os.path.join(FONT_DIR, file)))

_reg("Poppins",           "Poppins-Regular.ttf")
_reg("Poppins-Bold",      "Poppins-Bold.ttf")
_reg("Poppins-SemiBold",  "Poppins-SemiBold.ttf")
_reg("Poppins-Italic",    "Poppins-Italic.ttf")
_reg("Poppins-Light",     "Poppins-Light.ttf")
_reg("SpaceMono",         "SpaceMono-Regular.ttf")
_reg("SpaceMono-Bold",    "SpaceMono-Bold.ttf")

# ---------------------------------------------------------------------------
# Colour palette
# ---------------------------------------------------------------------------
INK       = colors.HexColor("#1A1A2E")   # near-black for body
ACCENT    = colors.HexColor("#16213E")   # deep navy for H1
MID       = colors.HexColor("#0F3460")   # mid-navy for H2
GOLD      = colors.HexColor("#E94560")   # accent red/gold for rules
LIGHT_BG  = colors.HexColor("#F8F9FA")   # table header bg
ROW_ALT   = colors.HexColor("#EEF1F5")   # alternating row tint
WHITE     = colors.white
RULE_COL  = colors.HexColor("#CDD2DA")   # section HR colour

# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------
def _style(name, **kw):
    defaults = dict(fontName="Poppins", fontSize=10, leading=15,
                    textColor=INK, spaceBefore=0, spaceAfter=4, alignment=TA_JUSTIFY)
    defaults.update(kw)
    return ParagraphStyle(name, **defaults)

S_H1       = _style("h1", fontName="Poppins-Bold",     fontSize=22, leading=28,
                    textColor=ACCENT, spaceBefore=18, spaceAfter=6, alignment=TA_LEFT)
S_H2       = _style("h2", fontName="Poppins-Bold",     fontSize=15, leading=20,
                    textColor=MID,    spaceBefore=18, spaceAfter=4, alignment=TA_LEFT)
S_H3       = _style("h3", fontName="Poppins-SemiBold", fontSize=12, leading=16,
                    textColor=INK,    spaceBefore=14, spaceAfter=3, alignment=TA_LEFT)
S_H4       = _style("h4", fontName="Poppins-SemiBold", fontSize=10.5, leading=14,
                    textColor=MID,    spaceBefore=10, spaceAfter=2, alignment=TA_LEFT)
S_BODY     = _style("body",  spaceBefore=2, spaceAfter=6, leading=16)
S_BOLD     = _style("bold",  fontName="Poppins-Bold")
S_BULLET   = _style("bullet", leftIndent=14, bulletIndent=4, spaceBefore=2, spaceAfter=2,
                    leading=15)
S_NOTE     = _style("note", fontName="Poppins-Italic", fontSize=8.5, leading=12,
                    textColor=colors.HexColor("#555566"), spaceBefore=4, spaceAfter=4)
S_COVER_T  = _style("ct",  fontName="Poppins-Bold",  fontSize=30, leading=38,
                    textColor=WHITE, alignment=TA_LEFT)
S_COVER_S  = _style("cs",  fontName="Poppins-Light", fontSize=13, leading=18,
                    textColor=colors.HexColor("#CCDDEE"), alignment=TA_LEFT)
S_COVER_M  = _style("cm",  fontName="Poppins",       fontSize=10, leading=14,
                    textColor=colors.HexColor("#AABBCC"), alignment=TA_LEFT)
S_TBL_HDR  = _style("th",  fontName="SpaceMono-Bold",  fontSize=7.5, leading=10,
                    textColor=INK,   alignment=TA_CENTER)
S_TBL_CELL = _style("td",  fontName="SpaceMono",        fontSize=7.5, leading=11,
                    textColor=INK,   alignment=TA_LEFT)
S_TBL_NUM  = _style("tn",  fontName="SpaceMono",        fontSize=7.5, leading=11,
                    textColor=INK,   alignment=TA_CENTER)
S_DISCLAIMER = _style("disc", fontName="Poppins-Italic", fontSize=7.5, leading=11,
                    textColor=colors.HexColor("#777788"), spaceBefore=8, spaceAfter=4)

# ---------------------------------------------------------------------------
# Inline markdown → reportlab XML
# ---------------------------------------------------------------------------
_BOLD_RE   = re.compile(r'\*\*(.+?)\*\*')
_ITALIC_RE = re.compile(r'(?<!\*)\*([^*]+?)\*(?!\*)')
_CODE_RE   = re.compile(r'`([^`]+?)`')
_EMOJI_RE  = re.compile(r'[✅❌⚠️]')   # strip problematic emoji glyphs

_EMOJI_MAP = {"✅": "[PASS]", "❌": "[FAIL]", "⚠️": "[WARN]"}

def _clean(text: str) -> str:
    for ch, rep in _EMOJI_MAP.items():
        text = text.replace(ch, f'<font name="Poppins-Bold" color="#2D7D46">{rep}</font>' if rep=="[PASS]"
                            else f'<font name="Poppins-Bold" color="#C0392B">{rep}</font>' if rep=="[FAIL]"
                            else f'<font name="Poppins-Bold" color="#E67E22">{rep}</font>')
    # bold **...**
    text = _BOLD_RE.sub(r'<b>\1</b>', text)
    # italic *...*
    text = _ITALIC_RE.sub(r'<i>\1</i>', text)
    # inline code
    text = _CODE_RE.sub(r'<font name="SpaceMono">\1</font>', text)
    # escape bare & that aren't already XML entities
    text = re.sub(r'&(?!amp;|lt;|gt;|#)', '&amp;', text)
    return text

# ---------------------------------------------------------------------------
# Table parser
# ---------------------------------------------------------------------------
def _is_table_line(line: str) -> bool:
    return line.startswith("|") and "|" in line[1:]

def _parse_table_block(lines: list) -> Table | None:
    rows = []
    for line in lines:
        if re.match(r'^\|[-| :]+\|?$', line.strip()):
            continue  # separator row
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        rows.append(cells)
    if not rows:
        return None

    n_cols = max(len(r) for r in rows)
    # Pad short rows
    data = []
    for i, row in enumerate(rows):
        while len(row) < n_cols:
            row.append("")
        style = S_TBL_HDR if i == 0 else S_TBL_CELL
        data.append([Paragraph(_clean(cell), style) for cell in row])

    # Column widths: distribute across usable width
    PAGE_W = A4[0] - 2*2.0*cm
    col_w = PAGE_W / n_cols

    tbl = Table(data, colWidths=[col_w] * n_cols, repeatRows=1)

    # Build row styles
    ts = [
        ("BACKGROUND",  (0, 0), (-1, 0), LIGHT_BG),
        ("FONTNAME",    (0, 0), (-1, 0), "SpaceMono-Bold"),
        ("TEXTCOLOR",   (0, 0), (-1, 0), MID),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, ROW_ALT]),
        ("GRID",        (0, 0), (-1, -1), 0.25, RULE_COL),
        ("TOPPADDING",  (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING",(0,0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING",(0, 0), (-1, -1), 5),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
    ]
    tbl.setStyle(TableStyle(ts))
    return tbl

# ---------------------------------------------------------------------------
# Cover page (navy background + white text, no external image needed)
# ---------------------------------------------------------------------------
def _cover_page() -> list:
    from reportlab.platypus import Table as RLTable, TableStyle as RLTS
    # Full-page navy rectangle via a 1-cell coloured table
    cover_bg = RLTable(
        [[Paragraph(
            '<font name="Poppins-Bold" color="#FFFFFF" size="30">'
            'Five Stocks for a Five-Year Hold</font><br/>'
            '<font name="Poppins" color="#88AACC" size="13">'
            'A Full Investment Case — March 22, 2026</font><br/><br/>'
            '<font name="Poppins-Light" color="#AABBCC" size="10">'
            'Value Hunter v3 Quantitative Research Pipeline</font><br/>'
            '<font name="Poppins-Light" color="#AABBCC" size="10">'
            'Sources: SEC EDGAR · yfinance · StockAnalysis.com · FRED</font>',
            ParagraphStyle("cov", fontName="Poppins", fontSize=10, leading=14,
                           textColor=WHITE, alignment=TA_LEFT)
          )]],
        colWidths=[A4[0] - 4*cm],
    )
    cover_bg.setStyle(RLTS([
        ("BACKGROUND",   (0,0), (-1,-1), ACCENT),
        ("TOPPADDING",   (0,0), (-1,-1), 60),
        ("BOTTOMPADDING",(0,0), (-1,-1), 60),
        ("LEFTPADDING",  (0,0), (-1,-1), 30),
        ("RIGHTPADDING", (0,0), (-1,-1), 30),
        ("BOX",          (0,0), (-1,-1), 3, GOLD),
    ]))
    return [cover_bg, PageBreak()]

# ---------------------------------------------------------------------------
# Main parser
# ---------------------------------------------------------------------------
def _parse_md(md_text: str) -> list:
    flowables = []
    lines = md_text.splitlines()
    i = 0

    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()

        # --- blank line ---
        if not line.strip():
            i += 1
            continue

        # --- horizontal rule ---
        if re.match(r'^-{3,}$', line.strip()):
            flowables.append(Spacer(1, 4))
            flowables.append(HRFlowable(width="100%", thickness=0.5,
                                        color=RULE_COL, spaceAfter=6))
            i += 1
            continue

        # --- headings ---
        if line.startswith("#### "):
            flowables.append(Paragraph(_clean(line[5:]), S_H4))
            i += 1; continue
        if line.startswith("### "):
            flowables.append(Spacer(1, 6))
            flowables.append(Paragraph(_clean(line[4:]), S_H3))
            flowables.append(HRFlowable(width="40%", thickness=1,
                                        color=GOLD, spaceAfter=2))
            i += 1; continue
        if line.startswith("## "):
            flowables.append(Spacer(1, 8))
            flowables.append(Paragraph(_clean(line[3:]), S_H2))
            flowables.append(HRFlowable(width="100%", thickness=1.5,
                                        color=MID, spaceAfter=4))
            i += 1; continue
        if line.startswith("# "):
            flowables.append(PageBreak())
            flowables.append(Spacer(1, 8))
            flowables.append(Paragraph(_clean(line[2:]), S_H1))
            flowables.append(HRFlowable(width="100%", thickness=2,
                                        color=ACCENT, spaceAfter=6))
            i += 1; continue

        # --- table block ---
        if _is_table_line(line):
            block = []
            while i < len(lines) and _is_table_line(lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            tbl = _parse_table_block(block)
            if tbl:
                flowables.append(Spacer(1, 4))
                flowables.append(tbl)
                flowables.append(Spacer(1, 6))
            continue

        # --- bullet list ---
        if re.match(r'^[-*] ', line):
            bullet_lines = []
            while i < len(lines) and re.match(r'^[-*] ', lines[i].rstrip()):
                bullet_lines.append(lines[i].rstrip()[2:])
                i += 1
            for b in bullet_lines:
                flowables.append(Paragraph(f"• {_clean(b)}", S_BULLET))
            continue

        # --- numbered list ---
        if re.match(r'^\d+\. ', line):
            num_lines = []
            while i < len(lines) and re.match(r'^\d+\. ', lines[i].rstrip()):
                num_lines.append(lines[i].rstrip())
                i += 1
            for nl in num_lines:
                m = re.match(r'^(\d+)\. (.+)$', nl)
                if m:
                    flowables.append(Paragraph(f"<b>{m.group(1)}.</b> {_clean(m.group(2))}", S_BULLET))
            continue

        # --- italic/disclaimer lines starting with * (not bold) ---
        if line.startswith("*") and not line.startswith("**"):
            # check if it's a standalone italic paragraph (disclaimer)
            text = line.strip("*").strip()
            flowables.append(Paragraph(_clean(line), S_NOTE))
            i += 1; continue

        # --- bold-only metadata lines (e.g. **Date:** ...) ---
        if line.startswith("**"):
            flowables.append(Paragraph(_clean(line), S_BODY))
            i += 1; continue

        # --- regular paragraph (accumulate until blank) ---
        para_lines = []
        while i < len(lines) and lines[i].strip() and \
              not _is_table_line(lines[i]) and \
              not lines[i].startswith("#") and \
              not re.match(r'^-{3,}$', lines[i].strip()) and \
              not re.match(r'^[-*] ', lines[i]) and \
              not re.match(r'^\d+\. ', lines[i]):
            para_lines.append(lines[i].rstrip())
            i += 1
        if para_lines:
            text = " ".join(para_lines)
            flowables.append(Paragraph(_clean(text), S_BODY))
            flowables.append(Spacer(1, 2))

    return flowables


# ---------------------------------------------------------------------------
# Page template (header/footer)
# ---------------------------------------------------------------------------
def _on_page(canvas, doc):
    canvas.saveState()
    w, h = A4
    # Footer line
    canvas.setStrokeColor(RULE_COL)
    canvas.setLineWidth(0.5)
    canvas.line(2*cm, 1.5*cm, w - 2*cm, 1.5*cm)
    # Footer text
    canvas.setFont("Poppins", 7)
    canvas.setFillColor(colors.HexColor("#888899"))
    canvas.drawString(2*cm, 1.1*cm, "Value Hunter v3 — Quantitative Research Pipeline")
    canvas.drawRightString(w - 2*cm, 1.1*cm,
                           f"Page {doc.page}  |  March 22, 2026")
    # Top rule
    canvas.setStrokeColor(MID)
    canvas.setLineWidth(1)
    canvas.line(2*cm, h - 1.6*cm, w - 2*cm, h - 1.6*cm)
    canvas.setFont("Poppins-Bold", 7.5)
    canvas.setFillColor(MID)
    canvas.drawString(2*cm, h - 1.3*cm, "FIVE STOCKS FOR A FIVE-YEAR HOLD")
    canvas.restoreState()


# ---------------------------------------------------------------------------
# Build PDF
# ---------------------------------------------------------------------------
def build(md_path: str, out_path: str):
    with open(md_path, "r", encoding="utf-8") as f:
        md = f.read()

    doc = SimpleDocTemplate(
        out_path,
        pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2.2*cm, bottomMargin=2.2*cm,
        title="Five Stocks for a Five-Year Hold",
        author="Value Hunter v3",
    )

    story = _cover_page() + _parse_md(md)

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    print(f"[PDF] Saved -> {out_path}")


if __name__ == "__main__":
    src = r"C:\Users\HP\stocks\results\5YR_Investment_Case_2026-03-22.md"
    dst = r"C:\Users\HP\stocks\results\5YR_Investment_Case_2026-03-22.pdf"
    build(src, dst)
