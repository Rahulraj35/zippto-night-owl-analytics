"""Build publication-grade PDF reports (1-page CFO Memo + 10-page analytical report) in Warm Cream palette."""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    Image,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "reports"
FIG_DIR = OUT_DIR / "figures"
OUT_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(ROOT / "src"))
from theme import PALETTE

# Register bundled DejaVu fonts (full glyph coverage: ₹, −, –, ×, ≥, →, χ, ²)
MPL_TTF = Path(matplotlib.__file__).resolve().parent / "mpl-data" / "fonts" / "ttf"
pdfmetrics.registerFont(TTFont("DVSerif", str(MPL_TTF / "DejaVuSerif.ttf")))
pdfmetrics.registerFont(TTFont("DVSerif-B", str(MPL_TTF / "DejaVuSerif-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DVSans", str(MPL_TTF / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DVSans-B", str(MPL_TTF / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DVMono", str(MPL_TTF / "DejaVuSansMono.ttf")))

C_BG = colors.HexColor(PALETTE["bg"])
C_CARD = colors.HexColor(PALETTE["card_bg"])
C_SIDE = colors.HexColor(PALETTE["bg_sidebar"])
C_BORDER = colors.HexColor(PALETTE["border"])
C_SUBTLE = colors.HexColor(PALETTE["border_subtle"])
C_TEXT = colors.HexColor(PALETTE["text"])
C_CARD_TXT = colors.HexColor(PALETTE["text_card"])
C_MUTED = colors.HexColor(PALETTE["text_muted"])
C_ACCENT = colors.HexColor(PALETTE["accent"])
C_SAGE = colors.HexColor(PALETTE["sage"])
C_SAGE_SOFT = colors.HexColor(PALETTE["sage_soft"])
C_CRIMSON = colors.HexColor(PALETTE["crimson"])
C_OCHRE = colors.HexColor(PALETTE["ochre"])
C_OCHRE_SOFT = colors.HexColor(PALETTE["ochre_soft"])

PAGE_W, PAGE_H = A4
MARGIN = 14 * mm
CONTENT_W = PAGE_W - 2 * MARGIN


def make_styles() -> dict[str, ParagraphStyle]:
    return {
        "kicker": ParagraphStyle("kicker", fontName="DVSans-B", fontSize=6.8, leading=8.8, textColor=C_ACCENT, spaceAfter=1.5),
        "title": ParagraphStyle("title", fontName="DVSerif-B", fontSize=18.5, leading=22, textColor=C_TEXT, spaceAfter=4),
        "memo_title": ParagraphStyle("memo_title", fontName="DVSerif-B", fontSize=14.2, leading=17.0, textColor=C_TEXT, spaceAfter=2),
        "subtitle": ParagraphStyle("subtitle", fontName="DVSans", fontSize=8.0, leading=11.0, textColor=C_MUTED, spaceAfter=5),
        "h1": ParagraphStyle("h1", fontName="DVSerif-B", fontSize=12.4, leading=15.0, textColor=C_TEXT, spaceBefore=5, spaceAfter=3),
        "h2": ParagraphStyle("h2", fontName="DVSerif-B", fontSize=9.2, leading=11.5, textColor=C_TEXT, spaceBefore=4.5, spaceAfter=2),
        "body": ParagraphStyle("body", fontName="DVSans", fontSize=7.7, leading=10.8, textColor=C_CARD_TXT, spaceAfter=3),
        "body_sm": ParagraphStyle("body_sm", fontName="DVSans", fontSize=6.9, leading=9.4, textColor=C_CARD_TXT, spaceAfter=2),
        "bullet": ParagraphStyle("bullet", fontName="DVSans", fontSize=7.25, leading=9.8, textColor=C_CARD_TXT, leftIndent=9, firstLineIndent=-6.5, spaceAfter=2.2),
        "th": ParagraphStyle("th", fontName="DVSans-B", fontSize=6.6, leading=8.2, textColor=C_TEXT),
        "td": ParagraphStyle("td", fontName="DVSans", fontSize=6.5, leading=8.3, textColor=C_CARD_TXT),
        "td_r": ParagraphStyle("td_r", fontName="DVSans", fontSize=6.5, leading=8.3, textColor=C_CARD_TXT, alignment=TA_RIGHT),
        "code": ParagraphStyle("code", fontName="DVMono", fontSize=4.6, leading=5.7, textColor=C_TEXT),
        "caption": ParagraphStyle("caption", fontName="DVSans", fontSize=6.3, leading=8.2, textColor=C_MUTED, spaceBefore=1.5, spaceAfter=3),
        "kpi_lbl": ParagraphStyle("kpi_lbl", fontName="DVSans-B", fontSize=5.8, leading=7.2, textColor=C_MUTED),
        "kpi_val": ParagraphStyle("kpi_val", fontName="DVSerif-B", fontSize=11.5, leading=13.5, textColor=C_TEXT),
        "kpi_sub": ParagraphStyle("kpi_sub", fontName="DVSans", fontSize=6.0, leading=7.5, textColor=C_CARD_TXT),
    }


def draw_page_chrome(canvas, doc, label: str, single_page: bool = False):
    canvas.saveState()
    canvas.setFillColor(C_BG)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    canvas.setFillColor(C_TEXT)
    canvas.rect(MARGIN, PAGE_H - 8.5 * mm, CONTENT_W, 1.4, stroke=0, fill=1)
    canvas.setStrokeColor(C_BORDER)
    canvas.setLineWidth(0.6)
    canvas.line(MARGIN, 10.5 * mm, PAGE_W - MARGIN, 10.5 * mm)
    canvas.setFont("DVSans", 6.4)
    canvas.setFillColor(C_MUTED)
    canvas.drawString(MARGIN, 7.2 * mm, label)
    canvas.drawRightString(PAGE_W - MARGIN, 7.2 * mm, "1-Page Executive Brief" if single_page else f"Page {doc.page}")
    canvas.restoreState()


def kpi_strip(items: list[tuple[str, str, str, object]], S: dict, pad_v: float = 4.5) -> Table:
    cells = []
    for lbl, val, sub, val_col in items:
        vs = ParagraphStyle("kv", parent=S["kpi_val"], textColor=val_col)
        inner = Table(
            [[Paragraph(escape(lbl.upper()), S["kpi_lbl"])],
             [Paragraph(escape(val), vs)],
             [Paragraph(escape(sub), S["kpi_sub"])]],
            colWidths=[(CONTENT_W - 8) / len(items) - 10],
        )
        inner.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6),
        ]))
        cells.append(inner)
    t = Table([cells], colWidths=[CONTENT_W / len(items)] * len(items))
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_CARD),
        ("BOX", (0, 0), (-1, -1), 0.7, C_BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.55, C_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 6.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6.5),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return t


def callout_box(title: str, body_html: str, bg, stripe, S: dict, font_size: float = 7.3, pad_v: float = 5.0) -> Table:
    p = Paragraph(
        f"<font name='DVSans-B' color='{PALETTE['text']}'>{title}</font><br/>{body_html}",
        ParagraphStyle("cb", parent=S["body"], fontSize=font_size, leading=font_size + 2.8, spaceAfter=0),
    )
    t = Table([[p]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("BOX", (0, 0), (-1, -1), 0.5, C_BORDER),
        ("LINEBEFORE", (0, 0), (0, -1), 3.0, stripe),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
    ]))
    return t


def styled_table(headers: list[str], rows: list[list[str]], col_widths: list[float], S: dict,
                 right_cols: set[int] | None = None, font_size: float = 6.5, pad_v: float = 2.8) -> Table:
    right_cols = right_cols or set()
    th_s = ParagraphStyle("ths", parent=S["th"], fontSize=font_size, leading=font_size + 1.8)
    td_l = ParagraphStyle("tdl", parent=S["td"], fontSize=font_size, leading=font_size + 1.9)
    td_r = ParagraphStyle("tdr", parent=S["td_r"], fontSize=font_size, leading=font_size + 1.9)
    data = [[Paragraph(escape(str(h)), th_s) for h in headers]]
    for row in rows:
        data.append([Paragraph(escape(str(cell)), td_r if ci in right_cols else td_l) for ci, cell in enumerate(row)])
    t = Table(data, colWidths=col_widths, repeatRows=1)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), C_SIDE),
        ("LINEABOVE", (0, 0), (-1, 0), 0.9, C_TEXT),
        ("LINEBELOW", (0, 0), (-1, 0), 0.7, C_BORDER),
        ("LINEBELOW", (0, -1), (-1, -1), 0.85, C_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 4.0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4.0),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    for ri in range(1, len(data)):
        cmds.append(("BACKGROUND", (0, ri), (-1, ri), C_CARD if ri % 2 == 1 else C_BG))
        if ri < len(data) - 1:
            cmds.append(("LINEBELOW", (0, ri), (-1, ri), 0.35, C_SUBTLE))
    t.setStyle(TableStyle(cmds))
    return t


def fig_img(name: str, max_w: float = CONTENT_W, max_h: float = 90 * mm) -> Image:
    p = FIG_DIR / name
    img = Image(str(p))
    ratio = img.imageWidth / float(img.imageHeight)
    w = max_w
    h = w / ratio
    if h > max_h:
        h = max_h
        w = h * ratio
    img.drawWidth = w
    img.drawHeight = h
    img.hAlign = "CENTER"
    return img


def build_cfo_memo_elements(S: dict, sc: dict) -> list:
    """Carefully tuned to fit 100% cleanly on ONE single A4 page."""
    elems = []
    elems.append(Paragraph("CONFIDENTIAL · EXECUTIVE DECISION MEMO · ZIPPTO NIGHT OWL (W9–W16)", S["kicker"]))
    elems.append(Paragraph("Fix Night Owl — Don't Kill It, Don't Subsidize It", S["memo_title"]))
    elems.append(Paragraph(
        "<b>To:</b> CFO &amp; VP Growth &nbsp;|&nbsp; "
        "<b>From:</b> Rahul Raj, Data Analyst &nbsp;|&nbsp; "
        "<b>Date:</b> 26 Dec 2026 &nbsp;|&nbsp; "
        "<b>Data:</b> 316,981 clean delivered orders (16 wks, IST)",
        ParagraphStyle("meta", parent=S["subtitle"], fontSize=7.0, spaceAfter=3.5),
    ))
    elems.append(HRFlowable(width="100%", thickness=0.65, color=C_BORDER, spaceAfter=4.5))

    elems.append(callout_box(
        "THE DECISION (EFFECTIVE WEEK 17)",
        "<b>Keep Night Owl running in all 4 cities, immediately end the ₹25 free-delivery waiver, and consolidate Gurugram &amp; "
        "Hyderabad from 4 to 2 night-enabled dark stores each.</b> Neither shutting down Night Owl (CFO's worry) nor extending "
        "free delivery (Growth's ask) is justified. On the same 8-week base, these two moves swing Night Owl from "
        "<b>−₹6.32 L loss (−₹41.0 L/yr)</b> to <b>+₹1.39 L profit (+₹9.0 L/yr)</b> — a <b>+₹50.1 L annualized turnaround</b>.",
        C_SAGE_SOFT, C_SAGE, S, font_size=7.1, pad_v=4.2,
    ))
    elems.append(Spacer(1, 4))

    elems.append(kpi_strip([
        ("Night CM / Order (Today)", "−₹21.52", "8-wk: −₹6.32 L · Day: +₹97.17", C_CRIMSON),
        ("Variable CM (₹25 Fee)", "+₹61.99", "Before ₹2,300/store-night cost", C_SAGE),
        ("Free-Deliv Lift (W16)", "−0.03%", "From +36.6% W9 · p = 0.994", C_CRIMSON),
        ("8-Wk Turnaround Target", "+₹1.39 L", "+₹79.5k w/ −10% consol drop", C_SAGE),
    ], S, pad_v=3.8))
    elems.append(Spacer(1, 4))

    elems.append(Paragraph("Three Pieces of Evidence", S["h2"]))
    elems.append(Paragraph(
        "<b>1. Losses come from half-full dark stores, not broken unit economics.</b> "
        "Before fixed night store overhead (₹2,300/store-night × 896 store-nights = ₹20.61 L), Night Owl earns "
        "<b>+₹48.71/order blended (+₹61.99 at ₹25 fee)</b>. Bengaluru (45.0 ord/store-night) sits at −₹1.77/ord and SBEN01 already breaks even (+₹0.25/ord). "
        "Gurugram (23.4, −₹50.65/ord) and Hyderabad (22.6, −₹52.14/ord) drive <b>₹5.29 L of the ₹6.32 L loss (84%)</b>. "
        "Consolidating 4→2 stores halves overhead/order and drops breakeven to <b>37.1 orders/store-night</b> at the ₹25 fee.",
        S["bullet"],
    ))
    elems.append(Paragraph(
        "<b>2. Free delivery buys a fleeting launch spike — zero durable lift.</b> "
        "SRM passes (21,098 vs 20,902; χ² = 0.91, p = 0.34); pre-launch orders/GMV/CM are balanced (p &gt; 0.48). "
        "Pooled lift (+14.86%, 0.7467 vs 0.6501 ord/user, p = 1.7×10⁻¹⁰) hides steep decay: "
        "<b>+36.6% (W9) → +27.2% (W10) → +12.1% (W11) → +7.5% (W15, p = 0.062) → −0.03% (W16, p = 0.994)</b>. "
        "Clustered OLS confirms treat × week = −0.0034 ord/user/wk (p = 5.4×10⁻¹⁴, crossing zero at W16.1). "
        "Waiving ₹3.94 L bought 2,038 incremental orders — <b>₹193 subsidy per ₹62-margin order</b> (−₹2.63 L destroyed). New-user conversion was flat (21.5% vs 21.2%, p = 0.38).",
        S["bullet"],
    ))
    elems.append(Paragraph(
        "<b>3. Growth's daytime habit halo is absent.</b> "
        "Night adopters (n = 8,968) vs non-night users (n = 33,032) show flat post-launch day orders (+0.002, p = 0.96). "
        "Controlled Difference-in-Differences (city, tenure, arm) yields <b>−0.053 day orders/user (p = 0.087)</b>, "
        "and the randomized free-delivery arm shows no significant daytime spillover (+0.039, p = 0.125). Night Owl must stand on its own P&amp;L.",
        S["bullet"],
    ))

    elems.append(Paragraph("8-Week City Scenarios &amp; Next 4-Week Outlook (W17–W20 Forecast: 14,157 Orders)", S["h2"]))
    sc_rows = []
    for r in sc["by_city_8w"]:
        sc_rows.append([
            r["city"],
            f"{r['actual_orders']:,}",
            f"{r['actual_orders_per_sn']:.1f} → {r['rec_orders_per_sn']:.1f}",
            f"₹{r['cm_status_quo']:+,.0f}",
            f"₹{r['cm_all_ctrl_4st']:+,.0f}",
            f"₹{r['cm_recommended']:+,.0f}",
            f"₹{r['cm_recommended_per_ord']:+.2f}",
        ])
    t_all = sc["totals_8w"]
    sc_rows.append([
        "TOTAL (8 wks)", "29,343", "16 → 12 stores",
        f"₹{t_all['cm_status_quo']:+,.0f}", f"₹{t_all['cm_all_ctrl_4st']:+,.0f}",
        f"₹{t_all['cm_recommended']:+,.0f}", "+₹5.07*",
    ])
    elems.append(styled_table(
        ["City", "Orders", "Ord / Store-Night", "Status Quo", "₹25 Fee Only", "₹25 + 2-St G/H", "New CM/Ord"],
        sc_rows,
        [CONTENT_W * f for f in [0.16, 0.10, 0.18, 0.14, 0.14, 0.15, 0.13]],
        S, right_cols={1, 2, 3, 4, 5, 6}, font_size=6.3, pad_v=2.2,
    ))
    elems.append(Paragraph(
        "*Conservative control × 2 volume (27,436 orders; zero subsidy lift, matching W16). "
        "Next 4-wk Holt-Winters forecast (23 Nov–20 Dec, holdout MAPE 3.12%): status quo −₹3.31 L vs recommended +₹1.11 L (+₹4.42 L swing).",
        ParagraphStyle("cap_m", parent=S["caption"], fontSize=5.9, leading=7.5, spaceAfter=2),
    ))

    elems.append(Paragraph("Risks, Guardrails &amp; 30-Day Execution Plan", S["h2"]))
    risk_rows = [
        ["Longer radius (GUR/HYD 4→2 stores)", "15-min SLA (80.3% today) may slip, risking 85.7% repeat base.",
         "Keep 2 highest-density central stores/city. Even at −10% demand drop, 8-wk CM stays +₹79.5k. Rollback trigger: SLA < 72%."],
        ["Mumbai near breakeven (−₹1.41/ord)", "At zero-lift control × 2 volume, Mumbai loses −₹11.4k / 8 wks.",
         "Needs +0.6 ord/store-night to flip positive; test ₹29 fee or ₹350 min-order threshold before any night promos."],
        ["Higher night refund rate (2.72% vs 1.81%)", "50% higher refunds cut margin (−₹2.84/ord at 22% GM loss).",
         "Audit night picking & stockouts. Target < 2.0% refunds; net of 22% GM loss, plan still nets +₹61.4k / 8 wks."],
        ["Seasonality & SUTVA limits", "Oct–Nov excludes monsoon/exams; shared riders may bias A/B.",
         "Compare W17–W20 actuals to 14,157 forecast band (95% PI: 12,681–15,633); keep 5% holdout for new fee tests."],
    ]
    elems.append(styled_table(
        ["Risk", "Why it matters", "Mitigation / Guardrail"],
        risk_rows,
        [CONTENT_W * 0.27, CONTENT_W * 0.30, CONTENT_W * 0.43],
        S, font_size=6.1, pad_v=2.1,
    ))
    elems.append(Spacer(1, 3.5))
    elems.append(fig_img("03_city_cm_breakeven.png", max_w=CONTENT_W * 0.96, max_h=48 * mm))
    elems.append(Spacer(1, 2))
    elems.append(Paragraph(
        "<b>30-Day Owner Actions:</b> (Wk 1) Growth sunsets free-delivery waiver &amp; retires broad NIGHT15 subsidy; Ops maps catchment overlap in Gurugram/Hyderabad. "
        "(Wk 2) Ops pauses 2 lowest-density stores each in Gurugram &amp; Hyderabad (keep all 4 in Bengaluru &amp; Mumbai). "
        "(Wk 3–4) Finance monitors weekly CM/order, refund rate (&lt;2%), and 15-min SLA (&gt;75%) against the W17–W20 forecast.",
        ParagraphStyle("foot_act", parent=S["body_sm"], fontSize=6.5, leading=8.8, textColor=C_TEXT, spaceAfter=0),
    ))
    return elems


def build_single_cfo_memo_pdf(S, sc):
    path = OUT_DIR / "zippto_cfo_memo.pdf"
    doc = BaseDocTemplate(str(path), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                          topMargin=12 * mm, bottomMargin=13 * mm, title="Zippto Night Owl — 1-Page CFO Memo")
    frame = Frame(MARGIN, 13 * mm, CONTENT_W, PAGE_H - 25 * mm, id="memo",
                  topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0)
    doc.addPageTemplates([PageTemplate(
        id="p1", frames=[frame],
        onPage=lambda c, d: draw_page_chrome(c, d, "Zippto Night Owl · 1-Page CFO Memo · Rahul Raj", single_page=True),
    )])
    doc.build(build_cfo_memo_elements(S, sc))
    return path


def sql_card(q: dict, S: dict, font_size: float = 4.6) -> KeepTogether:
    sql_clean = "\n".join(
        ln for ln in q["sql"].splitlines()
        if not ln.startswith("-- Q") and not ln.strip().startswith("--     ")
    ).strip()
    block = Table(
        [[Paragraph(f"<b>Q{q['id']:02d}</b> · {escape(q['short_answer'])}",
                    ParagraphStyle("qh", parent=S["body_sm"], textColor=C_TEXT, fontSize=6.0, leading=7.5, spaceAfter=0))],
         [Paragraph(escape(sql_clean).replace("\n", "<br/>").replace(" ", "&nbsp;"),
                    ParagraphStyle("qc", parent=S["code"], fontSize=font_size, leading=font_size + 1.05))]],
        colWidths=[CONTENT_W],
    )
    block.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), C_SIDE),
        ("BACKGROUND", (0, 1), (-1, 1), C_CARD),
        ("BOX", (0, 0), (-1, -1), 0.4, C_BORDER),
        ("LINEBELOW", (0, 0), (-1, 0), 0.35, C_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4.5),
        ("TOPPADDING", (0, 0), (-1, -1), 2.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.0),
    ]))
    return KeepTogether([block, Spacer(1, 2.4)])


def build_full_report_pdf(S, dq, q12, ue, exp, halo, sc, fc):
    path = OUT_DIR / "zippto_night_owl_report.pdf"
    doc = BaseDocTemplate(str(path), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                          topMargin=12.5 * mm, bottomMargin=13 * mm, title="Zippto Night Owl — Full Analytical Report")
    frame = Frame(MARGIN, 13 * mm, CONTENT_W, PAGE_H - 25.5 * mm, id="main",
                  topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0)
    doc.addPageTemplates([PageTemplate(
        id="rpt", frames=[frame],
        onPage=lambda c, d: draw_page_chrome(c, d, "Zippto Night Owl · India AI Open Round 2 · Rahul Raj"),
    )])

    elems = []

    # ---- PAGE 1: COVER ----
    elems.append(Spacer(1, 20 * mm))
    elems.append(Paragraph("INDIA AI OPEN · ROUND 2 · DATA ANALYST (GEN AI) BUILD", S["kicker"]))
    elems.append(Spacer(1, 4))
    elems.append(Paragraph("Zippto Night Owl:\nAre Late-Night Orders Making or Losing Money?",
                           ParagraphStyle("cov_t", parent=S["title"], fontSize=24.0, leading=29.5, spaceAfter=10)))
    elems.append(Paragraph(
        "A forensic audit of 340,249 raw order rows, full contribution-margin unit economics, "
        "a randomized free-delivery experiment with novelty decay, daytime habit testing, "
        "and a 4-week demand forecast across Bengaluru, Mumbai, Gurugram, and Hyderabad.",
        ParagraphStyle("cov_s", parent=S["subtitle"], fontSize=10.0, leading=14.6, textColor=C_CARD_TXT, spaceAfter=16),
    ))
    elems.append(HRFlowable(width="100%", thickness=1.5, color=C_ACCENT, spaceAfter=14))

    elems.append(kpi_strip([
        ("Clean Delivered Orders", "316,981", "16 wks · 173,726 post-launch", C_TEXT),
        ("Night Share (W9–W16)", "16.89%", "29,343 orders (00–04 IST)", C_ACCENT),
        ("Night CM / Order", "−₹21.52", "vs Day +₹97.17/order", C_CRIMSON),
        ("Free-Deliv W16 Lift", "−0.03%", "Pooled +14.86% decayed to 0", C_CRIMSON),
    ], S, pad_v=6))
    elems.append(Spacer(1, 14))
    elems.append(callout_box(
        "Headline Verdict",
        "Neither shut down Night Owl nor continue subsidizing it. Night orders are <b>variable-margin positive (+₹48.71/order; "
        "+₹61.99/order at ₹25 fee)</b>. Headline losses of <b>−₹6.32 L in 8 weeks</b> stem from half-full dark stores in "
        "Gurugram &amp; Hyderabad (84% of losses) and a free-delivery waiver whose lift collapses to zero by Week 16. "
        "Ending free delivery and consolidating Gurugram &amp; Hyderabad from 4→2 night stores turns a <b>−₹41.0 L/yr loss "
        "into +₹9.0 L/yr profit (+₹50.1 L/yr swing)</b>.",
        C_CARD, C_ACCENT, S, font_size=8.1, pad_v=7,
    ))
    elems.append(Spacer(1, 14))

    toc_rows = [
        ["Page 2", "M6 · 1-Page CFO Decision Memo", "Decision, 3 evidence pillars, scenarios, risks & 30-day plan"],
        ["Page 3", "M1 · Data Quality Audit & Fixes", "6 issues, waterfall, cross-system dupes, UTC→IST shift impact"],
        ["Page 4–5", "M2 · Unit Economics & Breakeven", "Waterfall, hour bands, city/store economics, refund sensitivity"],
        ["Page 6", "M3 · The 12 Business Questions", "Verified answer table (16/16 independent pandas assertions)"],
        ["Page 7–8", "M3 · Reproducible DuckDB SQL", "Exact SQL queries for Q01 through Q12"],
        ["Page 9", "M4 · Experiment & Novelty Readout", "SRM, balance, ITT/CUPED, weekly decay OLS, HTE, validity"],
        ["Page 10", "Bonus 1 & 2 · Day Halo & Forecast", "DiD + causal RCT check; 4-wk Holt-Winters forecast"],
        ["Page 11", "M7 · AI Judgment & Walkthrough Guide", "Where AI helped, verification log, real mistakes caught"],
    ]
    elems.append(Paragraph("Report Contents", S["h2"]))
    elems.append(styled_table(["Page", "Section", "Key Artifact"], toc_rows,
                              [CONTENT_W * 0.13, CONTENT_W * 0.37, CONTENT_W * 0.50], S, font_size=7.4, pad_v=4.0))

    elems.append(Spacer(1, 20))
    meta_box = Table([
        [Paragraph("<b>Author:</b> Rahul Raj (GitHub: Rahulraj35)", S["body_sm"]),
         Paragraph("<b>Period:</b> 3 Aug – 22 Nov 2026 (Launch: 28 Sep 2026 IST)", S["body_sm"])],
        [Paragraph("<b>Stack:</b> DuckDB SQL · Python · scipy/statsmodels · Streamlit · Plotly", S["body_sm"]),
         Paragraph("<b>Cross-check:</b> 16/16 SQL ↔ pandas assertions passed", S["body_sm"])],
    ], colWidths=[CONTENT_W * 0.5, CONTENT_W * 0.5])
    meta_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_SIDE),
        ("BOX", (0, 0), (-1, -1), 0.6, C_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    elems.append(meta_box)

    # ---- PAGE 2: 1-PAGE CFO MEMO ----
    elems.append(PageBreak())
    elems.extend(build_cfo_memo_elements(S, sc))

    # ---- PAGE 3: M1 DATA QUALITY (fits completely on 1 page!) ----
    elems.append(PageBreak())
    elems.append(Paragraph("M1 · DATA QUALITY AUDIT", S["kicker"]))
    elems.append(Paragraph("Every Issue Found, Rows Affected &amp; Cleaning Ledger", S["h1"]))
    elems.append(Paragraph(
        "Raw <code>orders.csv</code> contains 340,249 rows across 16 weeks (112 IST days). Naive aggregation breaks on three interacting traps: "
        "(1) cross-system duplicates that bypass <code>drop_duplicates()</code>, (2) 102,224 UTC timestamps that hide 29.9% of night orders, "
        "and (3) negative-GMV refund rows stamped exactly 6 hours after delivery — pushing 69 refunds across launch/window cutoffs.",
        S["body"],
    ))
    elems.append(fig_img("01_dq_waterfall.png", max_w=CONTENT_W, max_h=50 * mm))
    elems.append(Spacer(1, 3))

    iss_rows = [[i["issue"], i["severity"], f"{i['raw_rows_affected']:,}", i["detail"], i["fix"]] for i in dq["issues"]]
    elems.append(styled_table(
        ["Issue", "Sev.", "Rows", "Impact / Evidence", "Fix Applied"],
        iss_rows,
        [CONTENT_W * 0.19, CONTENT_W * 0.07, CONTENT_W * 0.08, CONTENT_W * 0.37, CONTENT_W * 0.29],
        S, right_cols={2}, font_size=5.95, pad_v=2.2,
    ))
    elems.append(Spacer(1, 3))
    elems.append(fig_img("08_utc_shift.png", max_w=CONTENT_W * 0.88, max_h=44 * mm))

    cmap_g = defaultdict(list)
    for rec in dq["city_mapping_counts"]:
        cmap_g[rec["city"]].append(f"'{rec['city_raw']}' ({rec['raw_rows']:,})")
    city_tbl_rows = [[c_name, ", ".join(cmap_g[c_name]), "0 mismatches vs dims"] for c_name in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]]
    elems.append(Paragraph("City Spelling Standardization (13 raw values → 4 canonical cities)", S["h2"]))
    elems.append(styled_table(["Canonical City", "Raw Variants (counts)", "Integrity Check"], city_tbl_rows,
                              [CONTENT_W * 0.16, CONTENT_W * 0.62, CONTENT_W * 0.22], S, font_size=6.1, pad_v=2.1))

    # ---- PAGE 4: M2 UNIT ECONOMICS ----
    elems.append(PageBreak())
    elems.append(Paragraph("M2 · UNIT ECONOMICS", S["kicker"]))
    elems.append(Paragraph("Contribution Margin Build-Up: Night vs Day &amp; Store Overhead", S["h1"]))
    elems.append(Paragraph(
        "Per <code>cost_sheet.json</code>: Net Revenue = 22% × (GMV − discount) + delivery fee. Rider costs are ₹58/order (00–04 IST), "
        "₹42/order (22–24 IST), and ₹34/order (06–22 IST). Packaging is ₹7/order. Fixed night store overhead is ₹2,300 per night-enabled "
        "store per night (16 stores × 56 nights = 896 store-nights = ₹20,60,800). Zero store-nights had zero orders (min 10, max 66); "
        "our SQL spine still enforces <code>stores CROSS JOIN post_dates</code> so zero-order nights are handled by construction.",
        S["body"],
    ))
    elems.append(fig_img("02_margin_waterfall.png", max_w=CONTENT_W, max_h=68 * mm))
    elems.append(Spacer(1, 3))

    hb_rows = [
        [r["hour_band"], f"{r['orders']:,}", f"₹{r['aov_gmv']:.1f}", f"₹{r['avg_discount']:.1f}",
         f"₹{r['avg_delivery_fee']:.1f}", f"₹{r['avg_net_revenue']:.1f}", f"₹{r['avg_rider_cost']:.0f}",
         f"₹{r['avg_store_cost']:.1f}", f"₹{r['avg_variable_cm']:+.1f}", f"₹{r['avg_contribution_margin']:+.2f}",
         f"₹{r['avg_cm_refund_22pct_adj']:+.2f}", f"{r['on_time_pct']:.1f}%", f"{r['refund_rate_pct']:.2f}%"]
        for r in ue["by_hour_band"]
    ]
    elems.append(styled_table(
        ["Hour Band", "Orders", "AOV", "Disc", "Fee", "Net Rev", "Rider", "Store", "Var CM", "CM/Ord", "CM (Ref)", "OnTime", "Ref%"],
        hb_rows,
        [CONTENT_W * f for f in [0.15, 0.075, 0.068, 0.057, 0.057, 0.078, 0.058, 0.067, 0.072, 0.082, 0.092, 0.074, 0.070]],
        S, right_cols=set(range(1, 13)), font_size=6.0, pad_v=2.6,
    ))
    elems.append(Spacer(1, 4))
    elems.append(fig_img("05_hourly_profile.png", max_w=CONTENT_W, max_h=82 * mm))

    # ---- PAGE 5: M2 CITY, STORE & SENSITIVITY ----
    elems.append(PageBreak())
    elems.append(Paragraph("M2 · UNIT ECONOMICS (CONT.)", S["kicker"]))
    elems.append(Paragraph("City Breakeven, Store Performance &amp; Refund Sensitivity", S["h1"]))
    elems.append(fig_img("03_city_cm_breakeven.png", max_w=CONTENT_W, max_h=65 * mm))
    elems.append(Spacer(1, 3))

    cd_rows = [
        [r["city"], f"{r['orders']:,}", f"₹{r['aov_gmv']:.2f}", f"₹{r['avg_delivery_fee']:.2f}",
         f"₹{r['avg_net_revenue']:.2f}", f"₹{r['avg_store_cost']:.2f}",
         f"₹{r['avg_variable_cm']:+.2f}", f"₹{r['avg_cm']:+.2f}", f"₹{r['avg_cm_refund_22pct_adj']:+.2f}",
         f"₹{r['total_cm']:+,.0f}"]
        for r in ue["by_city_daypart"] if r["daypart"] == "Night"
    ]
    elems.append(Paragraph("Night Economics by City (Post-Launch, incl. 22% Refund-Margin Sensitivity)", S["h2"]))
    elems.append(styled_table(
        ["City", "Orders", "AOV", "Avg Fee", "Net Rev", "Store/Ord", "Var CM", "CM/Ord", "CM (Ref)", "Total CM"],
        cd_rows,
        [CONTENT_W * f for f in [0.125, 0.08, 0.088, 0.08, 0.088, 0.098, 0.088, 0.096, 0.112, 0.145]],
        S, right_cols=set(range(1, 10)), font_size=6.3, pad_v=2.5,
    ))

    ng_rows = [
        [r["experiment_group"], f"{r['orders']:,}", f"₹{r['aov_gmv']:.2f}", f"₹{r['avg_delivery_fee']:.2f}",
         f"₹{r['avg_net_revenue']:.2f}", f"₹{r['avg_variable_cm']:+.2f}", f"₹{r['avg_store_cost']:.2f}",
         f"₹{r['avg_cm']:+.2f}", f"₹{r['total_cm']:+,.0f}"]
        for r in ue["night_by_experiment_group"]
    ]
    elems.append(Paragraph("Night Economics by Experiment Arm (₹25 Fee Explains the Margin Gap)", S["h2"]))
    elems.append(styled_table(
        ["Arm", "Orders", "AOV", "Fee", "Net Rev", "Var CM", "Store/Ord", "CM/Ord", "Total CM"],
        ng_rows,
        [CONTENT_W * f for f in [0.15, 0.09, 0.09, 0.08, 0.10, 0.10, 0.11, 0.11, 0.17]],
        S, right_cols=set(range(1, 9)), font_size=6.4, pad_v=2.5,
    ))

    st_rows = [
        [r["store_id"], r["city"], f"{r['night_orders']:,}", f"{r['orders_per_night']:.1f}",
         f"₹{r['aov_gmv']:.1f}", f"₹{r['avg_variable_cm']:+.2f}", f"₹{r['avg_cm']:+.2f}",
         f"₹{r['total_cm']:+,.0f}", f"{r['on_time_pct']:.1f}%", f"{r['refund_rate_pct']:.2f}%"]
        for r in sorted(ue["by_store_night"], key=lambda x: x["avg_cm"], reverse=True)
    ]
    elems.append(Paragraph("Store-Level Night Performance (All 16 Night-Enabled Stores, 56 Nights Each)", S["h2"]))
    elems.append(styled_table(
        ["Store", "City", "Orders", "Ord/Nt", "AOV", "Var CM", "CM/Ord", "Total CM", "OnTime", "Ref%"],
        st_rows,
        [CONTENT_W * f for f in [0.10, 0.12, 0.09, 0.08, 0.09, 0.10, 0.10, 0.14, 0.09, 0.09]],
        S, right_cols=set(range(2, 10)), font_size=6.2, pad_v=2.3,
    ))

    # ---- PAGE 6: M3 ANSWER TABLE ----
    elems.append(PageBreak())
    elems.append(Paragraph("M3 · THE 12 BUSINESS QUESTIONS", S["kicker"]))
    elems.append(Paragraph("Answer Table (Verified: 16/16 Independent Pandas Checks Pass)", S["h1"]))
    elems.append(Paragraph(
        "Definitions: Night = 00:00–04:00 IST; Day = everything else (06:00–24:00 IST). Since launch = ≥ 28 September 2026 00:00 IST. "
        "All answers computed on cleaned, deduplicated, non-test, IST-normalized delivered orders with refunds joined by base order_id.",
        S["body"],
    ))
    q_rows = [[f"Q{q['id']:02d}", q["question"], q["short_answer"]] for q in q12]
    elems.append(styled_table(["#", "Business Question", "Verified Answer"], q_rows,
                              [CONTENT_W * 0.06, CONTENT_W * 0.44, CONTENT_W * 0.50], S, font_size=6.9, pad_v=3.4))
    elems.append(Spacer(1, 7))
    elems.append(Paragraph("Notes on Key Definitions &amp; Nuances", S["h2"]))
    elems.append(Paragraph("• <b>Q05 (On-time %):</b> Night appears stronger (80.31% vs 66.58%) because night promises <b>15 minutes</b> vs day's <b>10 minutes</b>.", S["bullet"]))
    elems.append(Paragraph("• <b>Q06 (Contribution margin):</b> Exact <code>cost_sheet.json</code> formula yields Night −₹21.52/order vs Day +₹97.17/order. Refund sensitivities: −₹24.36 (−22% GM lost) or −₹34.44 (100% write-off).", S["bullet"]))
    elems.append(Paragraph("• <b>Q10 (Duplicate rows removed):</b> 3,702 duplicate <code>order_id</code> rows removed (1,133 exact duplicates + 2,569 cross-system/spelling pairs; 3,685 excluding 17 test dupes).", S["bullet"]))
    elems.append(Paragraph("• <b>Q11 (Raw UTC rows):</b> 102,224 raw rows end in 'Z' (100% of <code>legacy_pos</code> = 30.04% of raw CSV). After app-preferred dedup &amp; filtering, 95,320 delivered orders originated in <code>legacy_pos</code>.", S["bullet"]))

    # ---- PAGE 7: SQL Q01-Q06 ----
    elems.append(PageBreak())
    elems.append(Paragraph("M3 · REPRODUCIBLE SQL QUERIES (1 OF 2)", S["kicker"]))
    elems.append(Paragraph("Exact DuckDB SQL — Questions Q01 to Q06", S["h1"]))
    elems.append(Paragraph("Source: <code>sql/02_twelve_questions.sql</code> (runs directly against modeled tables from <code>sql/01_clean_and_model.sql</code>).", S["body_sm"]))
    for q in q12[:6]:
        elems.append(sql_card(q, S, font_size=4.55))

    # ---- PAGE 8: SQL Q07-Q12 ----
    elems.append(PageBreak())
    elems.append(Paragraph("M3 · REPRODUCIBLE SQL QUERIES (2 OF 2)", S["kicker"]))
    elems.append(Paragraph("Exact DuckDB SQL — Questions Q07 to Q12", S["h1"]))
    for q in q12[6:]:
        elems.append(sql_card(q, S, font_size=4.55))

    # ---- PAGE 9: M4 EXPERIMENT & NOVELTY ----
    elems.append(PageBreak())
    elems.append(Paragraph("M4 · FREE-DELIVERY EXPERIMENT READOUT", S["kicker"]))
    elems.append(Paragraph("Randomization Checks, Causal Effects &amp; Novelty Collapse", S["h1"]))
    elems.append(fig_img("04_novelty_decay.png", max_w=CONTENT_W, max_h=64 * mm))
    elems.append(Spacer(1, 3))

    srm = exp["srm"]
    nov = exp["novelty_regression"]
    elems.append(Paragraph(
        f"<b>Randomization &amp; SRM:</b> 21,098 free_delivery (50.23%) vs 20,902 control (49.77%), χ² = {srm['chi2']}, p = {srm['p_value']} (PASS). "
        f"All 4 cities pass individually (p ∈ [0.24, 0.96]; independence p = {srm['city_independence_p']}). "
        "Pre-launch orders (p = 0.83), GMV (p = 0.53), and CM (p = 0.48) are tightly balanced (|SMD| &lt; 0.007). "
        "Tenure shows p = 0.0088 with tiny imbalance (253.6 vs 256.6 d, SMD = −0.0255); adjusted Q12 OLS = +0.0968 (vs +0.0966 unadjusted). "
        "80%-power MDE: ±0.042 orders/user (±6.5%).",
        S["body_sm"],
    ))
    itt_rows = [
        [r["metric"], f"{r['mean_treat']:.4f}", f"{r['mean_ctrl']:.4f}", f"{r['diff']:+.4f}",
         f"[{r['ci_low']:+.4f}, {r['ci_high']:+.4f}]", f"{r['rel_lift_pct']:+.2f}%", f"{r['p_value']:.2e}"]
        for r in exp["itt_metrics"]
    ]
    elems.append(Paragraph("ITT Treatment Effects (All 42,000 Assigned Users, W9–W16)", S["h2"]))
    elems.append(styled_table(["Metric", "Treat", "Control", "Diff", "95% CI", "Rel Lift", "p-value"], itt_rows,
                              [CONTENT_W * f for f in [0.30, 0.10, 0.10, 0.10, 0.20, 0.10, 0.10]],
                              S, right_cols={1, 2, 3, 4, 5, 6}, font_size=6.0, pad_v=2.1))
    wk_rows = [
        [r["week_label"], f"{r['treat_orders']:,}", f"{r['ctrl_orders']:,}",
         f"{r['treat_opu']:.4f}", f"{r['ctrl_opu']:.4f}", f"{r['opu_lift_pct']:+.2f}%",
         f"[{r['opu_lift_ci_low']:+.1f}%, {r['opu_lift_ci_high']:+.1f}%]", f"{r['opu_p_value']:.3g}",
         f"₹{r['treat_cm_per_user']:+.2f}", f"₹{r['ctrl_cm_per_user']:+.2f}"]
        for r in exp["weekly_novelty"]
    ]
    elems.append(Paragraph(f"Weekly Novelty Decay (Clustered OLS treat×week = {nov['interaction_treat_x_week']:+.5f}, p = 5.4×10⁻¹⁴, zero at W{nov['implied_breakeven_zero_week']:.1f})", S["h2"]))
    elems.append(styled_table(["Wk", "Tr Ord", "Ct Ord", "Tr OPU", "Ct OPU", "Lift%", "95% Lift CI", "p-val", "Tr CM/u", "Ct CM/u"], wk_rows,
                              [CONTENT_W * f for f in [0.06, 0.09, 0.09, 0.09, 0.09, 0.09, 0.19, 0.09, 0.10, 0.11]],
                              S, right_cols=set(range(1, 10)), font_size=6.0, pad_v=2.0))
    elems.append(Spacer(1, 3))
    elems.append(callout_box(
        "Could the Experiment Result Be Wrong?",
        "<b>1. Novelty decay (confirmed):</b> Pooled +14.9% lift overstates steady state; W16 is −0.03% (95% CI [−7.5%, +7.4%]). "
        "<b>2. SUTVA / rider interference:</b> Shared pool of 240 riders &amp; 16 night stores; launch spikes could slightly crowd control, though cancel rates are close (4.24% vs 3.93%). "
        "<b>3. Composition / AOV:</b> AOV is flat (₹475.54 vs ₹474.54, p = 0.71) and conversion is flat (21.53% vs 21.18%, p = 0.38). "
        "<b>4. CUPED:</b> Pre-launch day orders reduce variance by only 0.01% (θ = 0.0042) — confirming night ordering is uncorrelated with daytime habits.",
        C_OCHRE_SOFT, C_OCHRE, S, font_size=6.8, pad_v=4.2,
    ))

    # ---- PAGE 10: BONUS 1 & 2 ----
    elems.append(PageBreak())
    elems.append(Paragraph("BONUS ANALYSES · DAY HALO &amp; 4-WEEK FORECAST", S["kicker"]))
    elems.append(Paragraph("Daytime Habit Test (DiD + RCT) &amp; 4-Week Night Forecast", S["h1"]))
    elems.append(Paragraph(
        f"<b>Bonus 1 — Do night users order more during the day too?</b> Naive post-launch difference is {halo['naive_post_day_orders']['diff']:+.3f} orders (p = {halo['naive_post_day_orders']['p_value']:.2f}). "
        f"Night adopters were already {halo['pre_launch_baseline_gap']['diff']:+.3f} orders ahead pre-launch (p = {halo['pre_launch_baseline_gap']['p_value']:.2f}). "
        f"Controlled Difference-in-Differences yields <b>{halo['did_ols_coef']:+.3f} orders (SE = {halo['did_ols_se']:.3f}, p = {halo['did_ols_p']:.3f})</b> — "
        f"no daytime halo. Randomized RCT check agrees: free delivery shifted day-order delta by {halo['rct_causal_day_order_delta']['diff']:+.3f} (p = {halo['rct_causal_day_order_delta']['p_value']:.3f}, not sig).",
        S["body"],
    ))
    elems.append(fig_img("07_day_halo_did.png", max_w=CONTENT_W, max_h=54 * mm))
    elems.append(Spacer(1, 4))
    elems.append(Paragraph(
        f"<b>Bonus 2 — 4-Week Night Demand Forecast (23 Nov – 20 Dec 2026):</b> Four models compared on a 14-day out-of-sample holdout (train W9–W14, test W15–W16). "
        f"<b>{fc['selected_model']}</b> won (MAE = 15.49 orders/day, MAPE = 3.12%). "
        f"Forecast: <b>{fc['total_forecast_orders_4w']:,.0f} orders (95% PI: {fc['total_forecast_lo95_4w']:,.0f} – {fc['total_forecast_hi95_4w']:,.0f})</b>. "
        f"4-week status quo CM: <b>₹{fc['projected_cm_status_quo_4w']:+,.0f}</b> vs recommended: <b>₹{sc['forecast_4w_recommended_cm']:+,.0f}</b> (+₹{sc['forecast_4w_swing']:,.0f} swing).",
        S["body"],
    ))
    elems.append(fig_img("06_forecast_scenarios.png", max_w=CONTENT_W, max_h=62 * mm))
    lb_rows = [[m["model"], f"{m['mae']:.2f}", f"{m['rmse']:.2f}", f"{m['mape_pct']:.2f}%"] for m in fc["leaderboard"]]
    elems.append(Paragraph("14-Day Out-of-Sample Forecast Leaderboard", S["h2"]))
    elems.append(styled_table(["Model", "MAE (ord/day)", "RMSE", "MAPE"], lb_rows,
                              [CONTENT_W * 0.46, CONTENT_W * 0.18, CONTENT_W * 0.18, CONTENT_W * 0.18],
                              S, right_cols={1, 2, 3}, font_size=6.6, pad_v=2.6))
    elems.append(Spacer(1, 4))
    elems.append(callout_box(
        "Bonus 3 — 'Ask the Data' Chat (Live in Streamlit App)",
        "The live dashboard includes an interactive natural-language query tab backed by read-only DuckDB views over cleaned Parquet tables. "
        "It blocks write/DDL keywords, enforces row caps, prints the exact executed SQL for every answer, and works with zero external API keys "
        "(with optional Gemini Flash NL-to-SQL upgrade via Streamlit Secrets).",
        C_CARD, C_SAGE, S, font_size=7.0, pad_v=4.6,
    ))

    # ---- PAGE 11: M7 AI JUDGMENT & WALKTHROUGH ----
    elems.append(PageBreak())
    elems.append(Paragraph("M7 · AI JUDGMENT &amp; VERIFICATION LOG", S["kicker"]))
    elems.append(Paragraph("Where AI Helped, How I Checked It &amp; One Place It Was Wrong", S["h1"]))
    ai_rows = [
        ["Where AI helped",
         "Drafted DuckDB SQL models (including the 896-row store-night spine), statistical tests (SRM, clustered OLS novelty slope, DiD, Holt-Winters backtest), warm editorial Matplotlib/Plotly visuals, and the Streamlit + ReportLab deliverables."],
        ["How I verified it",
         "(1) Independent raw-CSV pandas cross-check covering all 12 questions (16/16 exact matches). "
         "(2) Checked duplicate column diffs, UTC→IST shifts, refund lag (exact 6.0 h), zero-order store-nights, and city integrity. "
         "(3) Ran pip check (caught Pillow 13 vs Streamlit 1.62 conflict, pinned ReportLab 4.x) and visually inspected every rendered PDF page."],
        ["One place it was wrong\n(real catch #1)",
         "The initial forensic check for 'discount > gmv' ran on the deduplicated table WITHOUT excluding negative REFUNDED rows, falsely flagging 10,005 real orders as bad discounts (since ₹0 discount > negative refund GMV). Filtering out refunds showed all 168 true anomalies were QA test rows (is_test = TRUE, ₹75 coupon on ₹1 order)."],
        ["Other real catches",
         "(a) Naive drop_duplicates() removes only 1,133 rows vs 3,702 true duplicate order_ids (2,569 crossed app IST & legacy_pos UTC with differing city spellings). "
         "(b) First draft of the UTC chart cited pre-app-dedup 30.1% (8,835 orders) instead of post-dedup 29.9% (8,769 orders) — caught during visual inspection. "
         "(c) Constant-volume counterfactual made Mumbai look +₹38.2k profitable; zero-lift control × 2 showed Mumbai actually sits at −₹11.4k (−₹1.41/order)."],
    ]
    elems.append(styled_table(["Dimension", "Specific Account"], ai_rows, [CONTENT_W * 0.23, CONTENT_W * 0.77], S, font_size=7.2, pad_v=4.0))

    elems.append(Spacer(1, 10))
    elems.append(Paragraph("20-Minute Walkthrough Prep: Core Questions &amp; Crisp Answers", S["h2"]))
    wt_rows = [
        ["Cleaning decision", "Why deduplicate on order_id after normalizing city & UTC→IST? Because 2,569 of 3,702 duplicate pairs came from two systems (app IST vs legacy_pos UTC) with different city spellings; 0 pairs differed in true IST instant. Joining refunds via base order_id avoids misattributing 69 boundary-crossing refunds."],
        ["Margin calculation", "Net Rev = 22% × (GMV − discount) + delivery fee. Subtract rider (₹58 night / ₹42 late-eve / ₹34 day), packaging (₹7), and fixed night store overhead (₹2,300/store-night across an explicit 896-row spine). Key insight: Night earns +₹48.71 variable CM (+₹61.99 at ₹25 fee) before ₹70.23 store overhead flips it to −₹21.52."],
        ["Could the experiment be wrong?", "Yes — pooled +14.9% overstates steady state! W16 lift is −0.03% (p = 0.994; 95% CI [−7.5%, +7.4%]). SRM passes (p = 0.34), pre-launch balance holds (tenure SMD = −0.026, adjusted coef unchanged), cancel rates are close (4.24% vs 3.93%), and day spillover is not sig (p = 0.28)."],
    ]
    elems.append(styled_table(["Walkthrough Prompt", "Grounded Explanation"], wt_rows, [CONTENT_W * 0.24, CONTENT_W * 0.76], S, font_size=7.2, pad_v=4.0))

    doc.build(elems)
    return path


def main():
    S = make_styles()
    dq = json.loads((ROOT / "outputs" / "data_quality_ledger.json").read_text(encoding="utf-8"))
    q12 = json.loads((ROOT / "outputs" / "twelve_questions.json").read_text(encoding="utf-8"))
    ue = json.loads((ROOT / "outputs" / "unit_economics.json").read_text(encoding="utf-8"))
    exp = json.loads((ROOT / "outputs" / "experiment_analysis.json").read_text(encoding="utf-8"))
    halo = json.loads((ROOT / "outputs" / "bonus_day_halo.json").read_text(encoding="utf-8"))
    fc = json.loads((ROOT / "outputs" / "bonus_forecast.json").read_text(encoding="utf-8"))
    sc = json.loads((ROOT / "outputs" / "scenarios.json").read_text(encoding="utf-8"))

    memo_path = build_single_cfo_memo_pdf(S, sc)
    rpt_path = build_full_report_pdf(S, dq, q12, ue, exp, halo, sc, fc)
    print(f"Built CFO Memo: {memo_path} ({memo_path.stat().st_size / 1024:.1f} KB)")
    print(f"Built Full Report: {rpt_path} ({rpt_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
