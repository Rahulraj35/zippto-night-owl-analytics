"""Zippto Night Owl — Interactive Analytics Dashboard & Ask-the-Data App.

Editorial warm-cream visual identity (#F7F3EA, #39372F, #777064, #625F55, #FFFDF8, #D5C5B5).
Zero AI blue, zero harsh black, zero sterile white.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from theme import (
    PALETTE,
    CITY_COLORS,
    DAYPART_COLORS,
    EXPERIMENT_COLORS,
    HOUR_BAND_ORDER,
    format_inr,
    format_inr_compact,
)
from ask_data import SUGGESTED_QUESTIONS, answer_question

PROC = ROOT / "data" / "processed"
OUT = ROOT / "outputs"

# Forward Streamlit Cloud secret into env if present (optional LLM upgrade for Ask-the-Data)
try:
    if "GEMINI_API_KEY" in st.secrets and not os.environ.get("GEMINI_API_KEY"):
        os.environ["GEMINI_API_KEY"] = st.secrets["GEMINI_API_KEY"]
except Exception:
    pass

st.set_page_config(
    page_title="Zippto Night Owl · Profitability & Experiment",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# -----------------------------------------------------------------------------
# Custom Editorial Warm-Cream CSS
# -----------------------------------------------------------------------------
st.markdown(f"""
<style>
    /* Global canvas & typography */
    .stApp, [data-testid="stAppViewContainer"] {{
        background-color: {PALETTE["bg"]};
        color: {PALETTE["text"]};
        font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif;
    }}
    [data-testid="stHeader"] {{
        background-color: rgba(247, 243, 234, 0.92);
        border-bottom: 1px solid {PALETTE["border_subtle"]};
    }}
    [data-testid="stSidebar"] {{
        background-color: {PALETTE["bg_sidebar"]};
        border-right: 1px solid {PALETTE["border"]};
    }}
    [data-testid="stSidebar"] label, [data-testid="stSidebar"] p, [data-testid="stSidebar"] span {{
        color: {PALETTE["text"]};
    }}
    h1, h2, h3, .editorial-serif {{
        font-family: Georgia, 'Times New Roman', serif !important;
        color: {PALETTE["text"]} !important;
        letter-spacing: -0.015em;
    }}
    /* Masthead */
    .masthead {{
        border-top: 3px solid {PALETTE["text"]};
        border-bottom: 1px solid {PALETTE["border"]};
        padding: 14px 0 12px 0;
        margin-bottom: 18px;
    }}
    .masthead-kicker {{
        font-size: 0.72rem;
        text-transform: uppercase;
        letter-spacing: 0.14em;
        color: {PALETTE["accent"]};
        font-weight: 700;
        margin-bottom: 4px;
    }}
    .masthead-title {{
        font-family: Georgia, 'Times New Roman', serif;
        font-size: 2.05rem;
        line-height: 1.15;
        font-weight: 700;
        color: {PALETTE["text"]};
        margin: 0;
    }}
    .masthead-sub {{
        color: {PALETTE["text_muted"]};
        font-size: 0.96rem;
        margin-top: 6px;
        line-height: 1.45;
    }}
    /* Verdict banner */
    .verdict-box {{
        background-color: {PALETTE["card_bg"]};
        border: 1px solid {PALETTE["border"]};
        border-left: 4px solid {PALETTE["accent"]};
        border-radius: 6px;
        padding: 14px 18px;
        margin-bottom: 18px;
        color: {PALETTE["text_card"]};
        font-size: 0.93rem;
        line-height: 1.5;
    }}
    .verdict-box strong {{
        color: {PALETTE["text"]};
    }}
    /* KPI cards */
    .kpi-card {{
        background-color: {PALETTE["card_bg"]};
        border: 1px solid {PALETTE["border"]};
        border-radius: 6px;
        padding: 14px 16px;
        height: 100%;
    }}
    .kpi-label {{
        font-size: 0.73rem;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: {PALETTE["text_muted"]};
        font-weight: 600;
        margin-bottom: 6px;
    }}
    .kpi-value {{
        font-family: Georgia, 'Times New Roman', serif;
        font-size: 1.62rem;
        font-weight: 700;
        color: {PALETTE["text"]};
        font-variant-numeric: tabular-nums;
        line-height: 1.15;
    }}
    .kpi-value.neg {{ color: {PALETTE["crimson"]}; }}
    .kpi-value.pos {{ color: {PALETTE["sage"]}; }}
    .kpi-delta {{
        font-size: 0.79rem;
        color: {PALETTE["text_card"]};
        margin-top: 6px;
        line-height: 1.3;
    }}
    /* Section rule */
    .sec-head {{
        font-family: Georgia, 'Times New Roman', serif;
        font-size: 1.28rem;
        font-weight: 700;
        color: {PALETTE["text"]};
        border-bottom: 1px solid {PALETTE["border"]};
        padding-bottom: 6px;
        margin: 18px 0 12px 0;
    }}
    .sec-note {{
        font-size: 0.85rem;
        color: {PALETTE["text_muted"]};
        margin-top: -6px;
        margin-bottom: 12px;
    }}
    /* Callout cards */
    .callout {{
        background-color: {PALETTE["card_bg"]};
        border: 1px solid {PALETTE["border"]};
        border-radius: 6px;
        padding: 14px 16px;
        color: {PALETTE["text_card"]};
        font-size: 0.88rem;
        line-height: 1.5;
        margin-bottom: 12px;
    }}
    .callout-sage {{
        background-color: {PALETTE["sage_soft"]};
        border-color: #B9CBC3;
        border-left: 4px solid {PALETTE["sage"]};
    }}
    .callout-crimson {{
        background-color: {PALETTE["crimson_soft"]};
        border-color: #DFBFBC;
        border-left: 4px solid {PALETTE["crimson"]};
    }}
    .callout-ochre {{
        background-color: {PALETTE["ochre_soft"]};
        border-color: #DECFA8;
        border-left: 4px solid {PALETTE["ochre"]};
    }}
    /* Tabs styling */
    .stTabs [data-baseweb="tab-list"] {{
        gap: 6px;
        border-bottom: 1px solid {PALETTE["border"]};
        padding-bottom: 4px;
    }}
    .stTabs [data-baseweb="tab"] {{
        background-color: transparent;
        color: {PALETTE["text_muted"]};
        border: 1px solid transparent;
        border-radius: 6px 6px 0 0;
        padding: 8px 14px;
        font-weight: 600;
        font-size: 0.86rem;
    }}
    .stTabs [aria-selected="true"] {{
        background-color: {PALETTE["card_bg"]} !important;
        color: {PALETTE["text"]} !important;
        border: 1px solid {PALETTE["border"]} !important;
        border-bottom: 2px solid {PALETTE["accent"]} !important;
    }}
    /* Inputs */
    .stTextInput input, .stSelectbox div[data-baseweb="select"] > div,
    .stMultiSelect div[data-baseweb="select"] > div, .stTextArea textarea {{
        background-color: {PALETTE["card_bg"]} !important;
        border-color: {PALETTE["border"]} !important;
        color: {PALETTE["text"]} !important;
    }}
    /* Buttons */
    .stButton > button {{
        background-color: {PALETTE["card_bg"]};
        color: {PALETTE["text"]};
        border: 1px solid {PALETTE["border"]};
        border-radius: 5px;
        font-size: 0.82rem;
    }}
    .stButton > button:hover {{
        border-color: {PALETTE["accent"]};
        color: {PALETTE["accent_dark"]};
        background-color: {PALETTE["accent_soft"]};
    }}
    /* Dataframe warmth */
    [data-testid="stDataFrame"] {{
        border: 1px solid {PALETTE["border"]};
        border-radius: 6px;
        background-color: {PALETTE["card_bg"]};
    }}
    /* Tags / pills */
    .pill {{
        display: inline-block;
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.03em;
    }}
    .pill-sage {{ background: {PALETTE["sage_soft"]}; color: {PALETTE["sage"]}; }}
    .pill-crimson {{ background: {PALETTE["crimson_soft"]}; color: {PALETTE["crimson"]}; }}
    .pill-accent {{ background: {PALETTE["accent_soft"]}; color: {PALETTE["accent_dark"]}; }}
    .pill-ochre {{ background: {PALETTE["ochre_soft"]}; color: #8A6518; }}
</style>
""", unsafe_allow_html=True)


# -----------------------------------------------------------------------------
# Data & JSON Loaders (cached)
# -----------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_orders() -> pd.DataFrame:
    cols = [
        "order_id", "customer_id", "store_id", "city", "order_date_ist",
        "hour_ist", "day_name", "iso_dow", "week_num", "is_post_launch",
        "is_night", "daypart", "hour_band", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "is_on_time",
        "refund_gmv", "is_refunded", "net_gmv", "experiment_group",
        "rider_cost", "packaging_cost", "night_store_cost",
        "goods_gross_profit", "net_revenue", "variable_cm",
        "contribution_margin", "cm_refund_gm_adj", "cm_refund_full_adj",
    ]
    df = pd.read_parquet(PROC / "orders_delivered.parquet", columns=cols)
    return df


@st.cache_data(show_spinner=False)
def load_cancelled() -> pd.DataFrame:
    return pd.read_parquet(PROC / "orders_cancelled.parquet")


@st.cache_data(show_spinner=False)
def load_store_nights() -> pd.DataFrame:
    return pd.read_parquet(PROC / "store_nights.parquet")


@st.cache_data(show_spinner=False)
def load_json(name: str) -> dict | list:
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def style_plotly(fig: go.Figure, height: int = 360, title: str = "") -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(family="Georgia, serif", size=15, color=PALETTE["text"]), x=0.01, xanchor="left"),
        height=height,
        paper_bgcolor=PALETTE["card_bg"],
        plot_bgcolor=PALETTE["card_bg"],
        font=dict(color=PALETTE["text"], family="Segoe UI, Arial, sans-serif", size=12),
        margin=dict(l=46, r=24, t=52 if title else 24, b=42),
        legend=dict(
            bgcolor="rgba(255,253,248,0.88)",
            bordercolor=PALETTE["border_subtle"],
            borderwidth=1,
            font=dict(size=11, color=PALETTE["text_card"]),
        ),
        xaxis=dict(gridcolor=PALETTE["border_subtle"], linecolor=PALETTE["border"], tickfont=dict(color=PALETTE["text_muted"])),
        yaxis=dict(gridcolor=PALETTE["border_subtle"], linecolor=PALETTE["border"], tickfont=dict(color=PALETTE["text_muted"])),
    )
    return fig


def kpi_card(label: str, value: str, delta: str = "", tone: str = ""):
    cls = f"kpi-value {tone}" if tone else "kpi-value"
    st.markdown(
        f"""<div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="{cls}">{value}</div>
            <div class="kpi-delta">{delta}</div>
        </div>""",
        unsafe_allow_html=True,
    )


def compute_summary(df: pd.DataFrame) -> dict:
    if len(df) == 0:
        return {"orders": 0, "gmv": 0, "net_gmv": 0, "aov": 0, "cm_per_ord": 0, "var_cm_per_ord": 0,
                "total_cm": 0, "repeat_pct": 0, "on_time_pct": 0, "refund_pct": 0, "night_share": 0}
    orders = len(df)
    gmv = float(df["gmv"].sum())
    net_gmv = float(df["net_gmv"].sum())
    cust_cnt = df.groupby("customer_id").size()
    repeat_pct = 100.0 * float((cust_cnt >= 2).mean()) if len(cust_cnt) else 0.0
    return {
        "orders": orders,
        "gmv": gmv,
        "net_gmv": net_gmv,
        "aov": gmv / orders,
        "cm_per_ord": float(df["contribution_margin"].sum()) / orders,
        "var_cm_per_ord": float(df["variable_cm"].sum()) / orders,
        "total_cm": float(df["contribution_margin"].sum()),
        "repeat_pct": repeat_pct,
        "on_time_pct": 100.0 * float(df["is_on_time"].mean()),
        "refund_pct": 100.0 * float(df["refund_gmv"].sum()) / gmv if gmv > 0 else 0.0,
        "night_share": 100.0 * float(df["is_night"].mean()),
    }


# -----------------------------------------------------------------------------
# Load All Datasets & Precomputed Analytics
# -----------------------------------------------------------------------------
orders_all = load_orders()
cancelled_all = load_cancelled()
dq = load_json("data_quality_ledger.json")
q12 = load_json("twelve_questions.json")
ue = load_json("unit_economics.json")
exp = load_json("experiment_analysis.json")
halo = load_json("bonus_day_halo.json")
fc = load_json("bonus_forecast.json")
sc = load_json("scenarios.json")

# -----------------------------------------------------------------------------
# Sidebar Filters (M5 requirement: city, hour band, week, experiment group)
# -----------------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        f"""<div style="padding:4px 0 10px 0; border-bottom:1px solid {PALETTE['border']}; margin-bottom:12px;">
            <div style="font-family:Georgia,serif; font-size:1.25rem; font-weight:700; color:{PALETTE['text']};">
                🦉 Zippto Night Owl
            </div>
            <div style="font-size:0.78rem; color:{PALETTE['text_muted']}; margin-top:2px;">
                16-week analytics · Aug 3 – Nov 22, 2026 (IST)
            </div>
        </div>""",
        unsafe_allow_html=True,
    )

    period_mode = st.radio(
        "Period",
        ["Since launch (W9–W16)", "All 16 weeks (W1–W16)", "Pre-launch (W1–W8)"],
        index=0,
        help="Night delivery launched on 28 September 2026 (start of Week 9).",
    )

    all_cities = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    sel_cities = st.multiselect("City", all_cities, default=all_cities)

    sel_bands = st.multiselect("Hour band (IST)", HOUR_BAND_ORDER, default=HOUR_BAND_ORDER)

    all_weeks = list(range(1, 17))
    if period_mode == "Since launch (W9–W16)":
        wk_min, wk_max = 9, 16
    elif period_mode == "Pre-launch (W1–W8)":
        wk_min, wk_max = 1, 8
    else:
        wk_min, wk_max = 1, 16
    sel_weeks = st.slider("Week range", min_value=1, max_value=16, value=(wk_min, wk_max))

    sel_groups = st.multiselect(
        "Experiment group",
        ["free_delivery", "control"],
        default=["free_delivery", "control"],
        format_func=lambda g: "Free delivery (₹0 night fee)" if g == "free_delivery" else "Control (₹25 night fee)",
    )

    cm_basis = st.radio(
        "Margin basis",
        ["Brief formula (cost_sheet.json)", "Refund-adjusted (−22% GM)", "Strict refund (−100% GMV)"],
        index=0,
        help="Primary Q6 uses exact cost_sheet.json formula; sensitivity options deduct lost margin or full refunded GMV.",
    )

    st.markdown("---")
    st.markdown(
        f"""<div style="font-size:0.75rem; color:{PALETTE['text_muted']}; line-height:1.5;">
            <strong style="color:{PALETTE['text']};">Data hygiene verified</strong><br>
            • 340,249 raw → 316,981 delivered<br>
            • 3,702 dup order_ids removed<br>
            • 102,224 UTC → IST (+5h30m)<br>
            • 13 city variants → 4 cities<br>
            • 16/16 SQL ↔ pandas checks pass
        </div>""",
        unsafe_allow_html=True,
    )

# Apply filters
mask = (
    orders_all["city"].isin(sel_cities)
    & orders_all["hour_band"].isin(sel_bands)
    & orders_all["week_num"].between(sel_weeks[0], sel_weeks[1])
    & orders_all["experiment_group"].isin(sel_groups)
)
filtered = orders_all.loc[mask].copy()
if cm_basis == "Refund-adjusted (−22% GM)":
    filtered["active_cm"] = filtered["cm_refund_gm_adj"]
elif cm_basis == "Strict refund (−100% GMV)":
    filtered["active_cm"] = filtered["cm_refund_full_adj"]
else:
    filtered["active_cm"] = filtered["contribution_margin"]

# -----------------------------------------------------------------------------
# Masthead & Headline Verdict
# -----------------------------------------------------------------------------
st.markdown(
    """<div class="masthead">
        <div class="masthead-kicker">Zippto · India AI Open Round 2 · Unit Economics & Experiment Readout</div>
        <div class="masthead-title">Night Owl: Fix It — Don't Kill It, Don't Subsidize It</div>
        <div class="masthead-sub">
            Midnight-to-4 AM grocery delivery across 4 cities (28 Sep – 22 Nov 2026). All figures computed on cleaned, deduplicated, IST-normalized delivered orders via DuckDB SQL.
        </div>
    </div>""",
    unsafe_allow_html=True,
)

st.markdown(
    """<div class="verdict-box">
        <strong>Executive verdict:</strong> Late-night orders lose <strong>−₹21.52/order</strong> (−₹6.32 L in 8 weeks), but they are
        <strong>variable-margin positive (+₹48.71/order; +₹61.99 without free delivery)</strong>. Two things sink the headline P&amp;L:
        (1) <strong>free delivery</strong> waives ₹25/order while its lift decays from <strong>+36.6% (W9) to −0.03% (W16, p = 0.994)</strong>, and
        (2) <strong>84% of losses</strong> come from running 4 half-full stores each in Gurugram &amp; Hyderabad (~23 orders/store-night vs 37.1 needed at ₹25 fee).
        <strong>Action:</strong> End free delivery immediately and consolidate Gurugram &amp; Hyderabad from 4→2 night stores. Projected 8-week swing: <strong>−₹6.32 L → +₹1.39 L (+₹50.1 L/yr run-rate)</strong>.
    </div>""",
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# Main Navigation Tabs
# -----------------------------------------------------------------------------
tabs = st.tabs([
    "Overview",
    "Unit Economics (M2)",
    "Experiment & Novelty (M4)",
    "12 Questions (M3)",
    "Data Quality (M1)",
    "Day Halo & Forecast (Bonus)",
    "Ask the Data (Bonus)",
    "CFO Memo & AI Notes",
])

# =============================================================================
# TAB 1: OVERVIEW (M5 Core KPIs + Drill-down)
# =============================================================================
with tabs[0]:
    if len(filtered) == 0:
        st.warning("No orders match the current sidebar filters. Please broaden your selection.")
    else:
        n_ord = len(filtered)
        gmv_sum = float(filtered["gmv"].sum())
        net_gmv_sum = float(filtered["net_gmv"].sum())
        aov = gmv_sum / n_ord
        cm_per_ord = float(filtered["active_cm"].sum()) / n_ord
        tot_cm = float(filtered["active_cm"].sum())
        cust_counts = filtered.groupby("customer_id").size()
        rep_pct = 100.0 * float((cust_counts >= 2).mean())
        on_time = 100.0 * float(filtered["is_on_time"].mean())
        ref_pct = 100.0 * float(filtered["refund_gmv"].sum()) / gmv_sum
        night_pct = 100.0 * float(filtered["is_night"].mean())

        c1, c2, c3, c4, c5, c6 = st.columns(6)
        with c1:
            kpi_card("Delivered orders", f"{n_ord:,}", f"Night share: {night_pct:.1f}%")
        with c2:
            kpi_card("Net GMV", format_inr_compact(net_gmv_sum), f"Gross: {format_inr_compact(gmv_sum)}")
        with c3:
            kpi_card("AOV (GMV)", format_inr(aov, 2), f"Refund rate: {ref_pct:.2f}%")
        with c4:
            kpi_card("CM / order", f"₹{cm_per_ord:+,.2f}", f"Total: {format_inr_compact(tot_cm)}", tone="neg" if cm_per_ord < 0 else "pos")
        with c5:
            kpi_card("Repeat rate", f"{rep_pct:.2f}%", f"{int((cust_counts >= 2).sum()):,} / {len(cust_counts):,} users")
        with c6:
            kpi_card("On-time %", f"{on_time:.2f}%", "SLA: 15m night · 10m day")

        st.markdown('<div class="sec-head">Weekly volume & margin trend</div>', unsafe_allow_html=True)
        col_l, col_r = st.columns([1.25, 1])
        with col_l:
            wk_agg = (
                filtered.groupby(["week_num", "daypart"], as_index=False)
                .agg(orders=("order_id", "count"), cm=("active_cm", "sum"), net_gmv=("net_gmv", "sum"))
            )
            wk_agg["cm_per_ord"] = wk_agg["cm"] / wk_agg["orders"]
            fig_wk = px.bar(
                wk_agg, x="week_num", y="orders", color="daypart",
                color_discrete_map=DAYPART_COLORS, barmode="stack",
                labels={"week_num": "Week", "orders": "Delivered orders", "daypart": "Daypart"},
            )
            fig_wk.update_xaxes(dtick=1, tickprefix="W")
            st.plotly_chart(style_plotly(fig_wk, 330, "Delivered orders by week & daypart"), width="stretch")

        with col_r:
            city_agg = (
                filtered.groupby(["city", "daypart"], as_index=False)
                .agg(orders=("order_id", "count"), net_gmv=("net_gmv", "sum"), cm=("active_cm", "sum"))
            )
            city_agg["cm_per_ord"] = city_agg["cm"] / city_agg["orders"]
            fig_city = px.bar(
                city_agg, x="city", y="cm_per_ord", color="daypart",
                color_discrete_map=DAYPART_COLORS, barmode="group",
                labels={"city": "City", "cm_per_ord": "CM / order (₹)", "daypart": "Daypart"},
                text=city_agg["cm_per_ord"].apply(lambda v: f"₹{v:+.0f}"),
            )
            fig_city.add_hline(y=0, line_color=PALETTE["text"], line_width=1)
            fig_city.update_traces(textposition="outside", textfont_size=10)
            st.plotly_chart(style_plotly(fig_city, 330, "Contribution margin / order by city"), width="stretch")

        # Interactive drill-down (M5 requirement!)
        st.markdown('<div class="sec-head">Interactive drill-down</div>', unsafe_allow_html=True)
        drill_dim = st.selectbox(
            "Group filtered orders by:",
            ["City × Daypart", "City × Store ID", "City × Hour Band", "Hour of Day (IST)", "Week × Experiment Group", "Promo Code × Daypart", "Day of Week"],
            index=1,
        )
        dim_map = {
            "City × Daypart": ["city", "daypart"],
            "City × Store ID": ["city", "store_id", "daypart"],
            "City × Hour Band": ["city", "hour_band"],
            "Hour of Day (IST)": ["hour_ist", "daypart"],
            "Week × Experiment Group": ["week_num", "experiment_group", "daypart"],
            "Promo Code × Daypart": ["daypart", "promo_code"],
            "Day of Week": ["iso_dow", "day_name", "daypart"],
        }
        gcols = dim_map[drill_dim]
        dd = (
            filtered.groupby(gcols, as_index=False)
            .agg(
                orders=("order_id", "count"),
                customers=("customer_id", "nunique"),
                gross_gmv=("gmv", "sum"),
                net_gmv=("net_gmv", "sum"),
                aov=("gmv", "mean"),
                avg_fee=("delivery_fee", "mean"),
                var_cm_per_ord=("variable_cm", "mean"),
                cm_per_ord=("active_cm", "mean"),
                total_cm=("active_cm", "sum"),
                on_time_pct=("is_on_time", lambda s: 100.0 * s.mean()),
                refund_gmv=("refund_gmv", "sum"),
            )
        )
        dd["refund_pct"] = np.where(dd["gross_gmv"] > 0, 100.0 * dd["refund_gmv"] / dd["gross_gmv"], 0.0)
        dd = dd.drop(columns=["refund_gmv"]).sort_values("cm_per_ord")
        st.dataframe(
            dd.style.format({
                "orders": "{:,.0f}", "customers": "{:,.0f}", "gross_gmv": "₹{:,.0f}",
                "net_gmv": "₹{:,.0f}", "aov": "₹{:,.2f}", "avg_fee": "₹{:,.2f}",
                "var_cm_per_ord": "₹{:+,.2f}", "cm_per_ord": "₹{:+,.2f}",
                "total_cm": "₹{:+,.0f}", "on_time_pct": "{:.2f}%", "refund_pct": "{:.2f}%",
            }),
            width="stretch", height=340,
        )

# =============================================================================
# TAB 2: UNIT ECONOMICS (M2)
# =============================================================================
with tabs[1]:
    st.markdown('<div class="sec-head">Night vs Day contribution margin build-up (post-launch)</div>', unsafe_allow_html=True)
    st.markdown('<div class="sec-note">Exact cost_sheet.json formula: Net Revenue = 22% × (GMV − discount) + delivery fee; CM = Net Revenue − rider − ₹7 packaging − ₹2,300/store-night fixed overhead (16 stores × 56 nights = 896 store-nights; 0 zero-order nights).</div>', unsafe_allow_html=True)

    hb_df = pd.DataFrame(ue["by_hour_band"])
    night_r = hb_df[hb_df["hour_band"] == "Night (00–04)"].iloc[0]
    day_df = hb_df[hb_df["hour_band"] != "Night (00–04)"]
    day_wt = day_df["orders"].sum()
    day_gp = (day_df["avg_goods_gp_22pct"] * day_df["orders"]).sum() / day_wt
    day_rider = (day_df["avg_rider_cost"] * day_df["orders"]).sum() / day_wt
    day_cm = day_gp + 15.0 - day_rider - 7.0

    w1, w2 = st.columns(2)
    with w1:
        wf_n = go.Figure(go.Waterfall(
            x=["Goods GP (22%)", "Delivery Fee", "Rider Cost", "Packaging", "Night Store", "CM / Order"],
            y=[night_r["avg_goods_gp_22pct"], night_r["avg_delivery_fee"], -night_r["avg_rider_cost"],
               -night_r["avg_packaging_cost"], -night_r["avg_store_cost"], 0],
            measure=["relative", "relative", "relative", "relative", "relative", "total"],
            text=[f"₹{night_r['avg_goods_gp_22pct']:.1f}", f"+₹{night_r['avg_delivery_fee']:.1f}",
                  f"−₹{night_r['avg_rider_cost']:.1f}", "−₹7.0", f"−₹{night_r['avg_store_cost']:.1f}",
                  f"₹{night_r['avg_contribution_margin']:+.2f}"],
            textposition="outside",
            increasing=dict(marker=dict(color=PALETTE["sage"])),
            decreasing=dict(marker=dict(color=PALETTE["accent"])),
            totals=dict(marker=dict(color=PALETTE["crimson"])),
            connector=dict(line=dict(color=PALETTE["border"], width=1)),
        ))
        wf_n.update_yaxes(range=[-45, 165], title="₹ / order")
        st.plotly_chart(style_plotly(wf_n, 360, "Night (00:00–04:00 IST) · 29,343 orders"), width="stretch")

    with w2:
        wf_d = go.Figure(go.Waterfall(
            x=["Goods GP (22%)", "Delivery Fee", "Rider Cost", "Packaging", "Night Store", "CM / Order"],
            y=[day_gp, 15.0, -day_rider, -7.0, 0.0, 0],
            measure=["relative", "relative", "relative", "relative", "relative", "total"],
            text=[f"₹{day_gp:.1f}", "+₹15.0", f"−₹{day_rider:.1f}", "−₹7.0", "₹0.0", f"₹{day_cm:+.2f}"],
            textposition="outside",
            increasing=dict(marker=dict(color=PALETTE["sage"])),
            decreasing=dict(marker=dict(color=PALETTE["ochre"])),
            totals=dict(marker=dict(color=PALETTE["sage"])),
            connector=dict(line=dict(color=PALETTE["border"], width=1)),
        ))
        wf_d.update_yaxes(range=[-45, 165], title="₹ / order")
        st.plotly_chart(style_plotly(wf_d, 360, "Day (06:00–24:00 IST) · 144,383 orders"), width="stretch")

    st.markdown('<div class="sec-head">Hour-band table & refund-adjusted sensitivity</div>', unsafe_allow_html=True)
    st.dataframe(
        hb_df[[
            "hour_band", "orders", "order_share_pct", "aov_gmv", "avg_discount",
            "avg_delivery_fee", "avg_net_revenue", "avg_rider_cost", "avg_packaging_cost",
            "avg_store_cost", "avg_variable_cm", "avg_contribution_margin",
            "avg_cm_refund_22pct_adj", "avg_cm_refund_100pct_adj", "on_time_pct", "refund_rate_pct",
        ]].style.format({
            "orders": "{:,.0f}", "order_share_pct": "{:.2f}%", "aov_gmv": "₹{:,.2f}",
            "avg_discount": "₹{:,.2f}", "avg_delivery_fee": "₹{:,.2f}", "avg_net_revenue": "₹{:,.2f}",
            "avg_rider_cost": "₹{:,.2f}", "avg_packaging_cost": "₹{:,.2f}", "avg_store_cost": "₹{:,.2f}",
            "avg_variable_cm": "₹{:+,.2f}", "avg_contribution_margin": "₹{:+,.2f}",
            "avg_cm_refund_22pct_adj": "₹{:+,.2f}", "avg_cm_refund_100pct_adj": "₹{:+,.2f}",
            "on_time_pct": "{:.2f}%", "refund_rate_pct": "{:.2f}%",
        }),
        width="stretch",
    )

    st.markdown('<div class="sec-head">Why Gurugram & Hyderabad lose ~₹51/order (store utilization & breakeven)</div>', unsafe_allow_html=True)
    be_df = pd.DataFrame(ue["breakeven_by_city"])
    sc_df = pd.DataFrame(sc["by_city_8w"])
    col_a, col_b = st.columns(2)
    with col_a:
        hr_df = pd.DataFrame(ue["by_hour"])
        fig_hr = go.Figure()
        fig_hr.add_trace(go.Bar(
            x=hr_df["hour_ist"], y=hr_df["avg_cm"],
            marker_color=[PALETTE["crimson"] if v < 0 else PALETTE["sage"] for v in hr_df["avg_cm"]],
            text=hr_df["avg_cm"].apply(lambda v: f"₹{v:+.0f}"),
            textposition="outside",
        ))
        fig_hr.add_hline(y=0, line_color=PALETTE["text"], line_width=1)
        fig_hr.update_xaxes(dtick=1, title="Hour of day (IST)")
        fig_hr.update_yaxes(title="CM / order (₹)", range=[-38, 120])
        st.plotly_chart(style_plotly(fig_hr, 340, "Contribution margin per order by hour (IST)"), width="stretch")

    with col_b:
        st_df = pd.DataFrame(ue["by_store_night"])
        fig_st = px.scatter(
            st_df, x="orders_per_night", y="avg_cm", color="city", size="night_orders",
            color_discrete_map=CITY_COLORS, hover_name="store_id",
            labels={"orders_per_night": "Orders / store-night", "avg_cm": "CM / night order (₹)", "city": "City"},
        )
        fig_st.add_hline(y=0, line_color=PALETTE["text"], line_width=1)
        fig_st.add_vline(x=37.1, line_dash="dash", line_color=PALETTE["sage"],
                         annotation_text="Breakeven w/ ₹25 fee (37.1)", annotation_position="bottom right")
        fig_st.add_vline(x=47.2, line_dash="dot", line_color=PALETTE["crimson"],
                         annotation_text="Current mix (47.2)", annotation_position="top left")
        st.plotly_chart(style_plotly(fig_st, 340, "All 16 night-enabled stores: volume vs margin"), width="stretch")

    st.markdown('<div class="sec-head">Counterfactual profitability simulator (8-week basis)</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="sec-note">Conservative counterfactual uses <strong>control × 2</strong> volume (zero free-delivery subsidy lift, matching Week 16 steady state of −0.03%).</div>',
        unsafe_allow_html=True,
    )
    st.dataframe(
        sc_df[[
            "city", "actual_orders", "actual_stores", "rec_stores", "actual_orders_per_sn",
            "rec_orders_per_sn", "breakeven_orders_at_25_fee", "cm_status_quo", "cm_all_ctrl_4st",
            "cm_recommended", "cm_recommended_per_ord", "cm_rec_10pct_consol_drop",
        ]].style.format({
            "actual_orders": "{:,.0f}", "actual_orders_per_sn": "{:.1f}", "rec_orders_per_sn": "{:.1f}",
            "breakeven_orders_at_25_fee": "{:.1f}", "cm_status_quo": "₹{:+,.0f}",
            "cm_all_ctrl_4st": "₹{:+,.0f}", "cm_recommended": "₹{:+,.0f}",
            "cm_recommended_per_ord": "₹{:+,.2f}", "cm_rec_10pct_consol_drop": "₹{:+,.0f}",
        }),
        width="stretch",
    )
    st.markdown(
        f"""<div class="callout callout-sage">
            <strong>Takeaway on Mumbai:</strong> With zero subsidy lift (control × 2), ending free delivery takes Mumbai from
            <strong>−₹84,422 (−₹9.41/order)</strong> to <strong>−₹11,442 (−₹1.41/order)</strong> — essentially breakeven.
            Just +0.6 extra orders/store-night or a modest minimum-order value / ₹29 night fee pushes Mumbai firmly positive.
            Meanwhile <strong>total 8-week night CM swings from −₹6.32 L to +₹1.39 L (+₹50.1 L annualized!)</strong>
        </div>""",
        unsafe_allow_html=True,
    )

# =============================================================================
# TAB 3: EXPERIMENT & NOVELTY (M4)
# =============================================================================
with tabs[2]:
    srm = exp["srm"]
    nov = exp["novelty_regression"]
    econ = exp["economics_of_experiment"]

    e1, e2, e3, e4 = st.columns(4)
    with e1:
        kpi_card("Pooled lift (W9–W16)", "+14.86%", "95% CI: [+10.0%, +19.7%] · p = 1.7e-10")
    with e2:
        kpi_card("Week 16 lift", f"{exp['weekly_novelty'][-1]['opu_lift_pct']:+.2f}%", "p = 0.994 · completely decayed!", tone="neg")
    with e3:
        kpi_card("SRM check (50/50)", "PASS", f"21,098 vs 20,902 · χ² = {srm['chi2']} (p = {srm['p_value']})", tone="pos")
    with e4:
        kpi_card("Subsidy / inc. order", format_inr(econ["subsidy_cost_per_incremental_order_inr"], 2), f"₹3.94 L waived for {econ['incremental_night_orders']:,.0f} orders", tone="neg")

    wk_df = pd.DataFrame(exp["weekly_novelty"])
    cl, cr = st.columns(2)
    with cl:
        fig_l = go.Figure()
        fig_l.add_trace(go.Scatter(
            x=wk_df["week_label"].tolist() + wk_df["week_label"].tolist()[::-1],
            y=wk_df["opu_lift_ci_high"].tolist() + wk_df["opu_lift_ci_low"].tolist()[::-1],
            fill="toself", fillcolor="rgba(184,90,43,0.16)", line=dict(width=0),
            name="95% CI", hoverinfo="skip",
        ))
        fig_l.add_trace(go.Scatter(
            x=wk_df["week_label"], y=wk_df["opu_lift_pct"],
            mode="lines+markers+text", text=[f"{v:+.1f}%" for v in wk_df["opu_lift_pct"]],
            textposition="top center", line=dict(color=PALETTE["accent"], width=2.5),
            marker=dict(size=8, color=PALETTE["accent"]), name="Weekly lift (%)",
        ))
        fig_l.add_hline(y=14.86, line_dash="dash", line_color=PALETTE["ochre"], annotation_text="Pooled +14.9%")
        fig_l.add_hline(y=0, line_color=PALETTE["text"], line_width=1)
        fig_l.update_yaxes(title="Lift in night orders / user (%)", range=[-15, 52])
        st.plotly_chart(style_plotly(fig_l, 360, "Novelty decay: weekly lift with 95% CI"), width="stretch")

    with cr:
        fig_u = go.Figure()
        fig_u.add_trace(go.Scatter(
            x=wk_df["week_label"], y=wk_df["treat_opu"], mode="lines+markers",
            name="Free delivery (₹0 fee)", line=dict(color=PALETTE["accent"], width=2.5), marker=dict(size=7),
        ))
        fig_u.add_trace(go.Scatter(
            x=wk_df["week_label"], y=wk_df["ctrl_opu"], mode="lines+markers",
            name="Control (₹25 fee)", line=dict(color=PALETTE["sage"], width=2.5), marker=dict(size=7, symbol="square"),
        ))
        fig_u.update_yaxes(title="Night orders / assigned user / week", range=[0.07, 0.115])
        st.plotly_chart(style_plotly(fig_u, 360, "Orders/user: control holds flat, treatment fades"), width="stretch")

    st.markdown(
        f"""<div class="callout callout-crimson">
            <strong>Clustered OLS novelty test:</strong> <code>n_ord ~ treat + week_c + treat:week_c</code> (clustered by <code>customer_id</code>, 336,000 user-weeks).
            Interaction slope = <strong>{nov['interaction_treat_x_week']:+.5f} orders/user/week</strong> (SE = {nov['interaction_se']:.5f}, <strong>p = 5.4 × 10⁻¹⁴</strong>).
            Implied zero-lift crossing: <strong>Week {nov['implied_breakeven_zero_week']:.1f}</strong>. Free delivery buys a launch spike — <em>not</em> a permanent habit.
        </div>""",
        unsafe_allow_html=True,
    )

    st.markdown('<div class="sec-head">ITT treatment effects (42,000 assigned users) & conditional checks</div>', unsafe_allow_html=True)
    itt_df = pd.DataFrame(exp["itt_metrics"])
    st.dataframe(
        itt_df[["metric", "mean_treat", "mean_ctrl", "diff", "ci_low", "ci_high", "rel_lift_pct", "p_value"]].style.format({
            "mean_treat": "{:.4f}", "mean_ctrl": "{:.4f}", "diff": "{:+.4f}",
            "ci_low": "{:+.4f}", "ci_high": "{:+.4f}", "rel_lift_pct": "{:+.2f}%", "p_value": "{:.3e}",
        }),
        width="stretch",
    )

    cc1, cc2 = st.columns(2)
    with cc1:
        st.markdown('<div class="sec-head">Pre-launch covariate balance</div>', unsafe_allow_html=True)
        bal_df = pd.DataFrame(exp["covariate_balance"])
        st.dataframe(
            bal_df[["metric", "mean_treat", "mean_ctrl", "diff", "smd", "p_value"]].style.format({
                "mean_treat": "{:,.3f}", "mean_ctrl": "{:,.3f}", "diff": "{:+,.3f}", "smd": "{:+.4f}", "p_value": "{:.4f}",
            }),
            width="stretch",
        )
        st.caption(
            "Tenure at launch shows p = 0.0088 but tiny SMD = −0.0255 (well below 0.10). "
            "Adjusting Q12 OLS for tenure, city, and pre-launch orders gives +0.0968 orders/user (vs +0.0966 unadjusted; p = 1.5e-10)."
        )
    with cc2:
        st.markdown('<div class="sec-head">City-level heterogeneous treatment effect</div>', unsafe_allow_html=True)
        hte_df = pd.DataFrame(exp["city_hte"])
        st.dataframe(
            hte_df[["city", "treat_opu", "ctrl_opu", "lift_pct", "lift_ci_low", "lift_ci_high", "p_value", "cm_user_diff"]].style.format({
                "treat_opu": "{:.4f}", "ctrl_opu": "{:.4f}", "lift_pct": "{:+.2f}%",
                "lift_ci_low": "{:+.1f}%", "lift_ci_high": "{:+.1f}%", "p_value": "{:.4f}", "cm_user_diff": "₹{:+.2f}",
            }),
            width="stretch",
        )
        st.caption("Notice every single city loses −₹16 to −₹24 of night contribution margin per assigned user in the free-delivery arm.")

    st.markdown(
        """<div class="callout callout-ochre">
            <strong>Could the experiment result still be wrong? (Walkthrough checklist)</strong><br>
            1. <strong>Novelty vs true equilibrium:</strong> Pooled W9–W16 overstates steady state; W16 lift is −0.03% (p = 0.994), and even W16's 95% CI is [−7.5%, +7.4%], ruling out large long-run lift (>+7.5%).<br>
            2. <strong>SUTVA / rider interference:</strong> Both groups share the same 240 riders & 16 dark stores — free-delivery spikes in W9–W10 could slightly crowd control orders, though night cancel rates are close (4.24% vs 3.93%).<br>
            3. <strong>Conditional AOV / composition:</strong> AOV is flat (₹475.54 vs ₹474.54, p = 0.71) and conversion is flat (21.53% vs 21.18%, p = 0.38), meaning free delivery nudged frequency among existing night shoppers rather than acquiring new ones.<br>
            4. <strong>Day-order spillover & seasonality:</strong> No statistically significant lift in day orders (+0.033, p = 0.28). 8 weeks in Oct–Nov excludes major monsoon/exam-season swings.
        </div>""",
        unsafe_allow_html=True,
    )

# =============================================================================
# TAB 4: THE 12 BUSINESS QUESTIONS (M3)
# =============================================================================
with tabs[3]:
    st.markdown('<div class="sec-head">Answer table — all 12 business questions (verified SQL ↔ pandas)</div>', unsafe_allow_html=True)
    summary_rows = [{"#": f"Q{q['id']:02d}", "Question": q["question"], "Answer": q["short_answer"]} for q in q12]
    st.dataframe(pd.DataFrame(summary_rows), width="stretch", hide_index=True, height=460)

    st.markdown('<div class="sec-head">Inspect exact DuckDB SQL & raw output</div>', unsafe_allow_html=True)
    sel_q = st.selectbox("Select question:", [f"Q{q['id']:02d}: {q['question']}" for q in q12])
    q_obj = q12[int(sel_q[1:3]) - 1]
    st.markdown(f"**Answer:** {q_obj['short_answer']}")
    st.code(q_obj["sql"], language="sql")
    st.dataframe(pd.DataFrame(q_obj["data"]), width="stretch", hide_index=True)

# =============================================================================
# TAB 5: DATA QUALITY AUDIT (M1)
# =============================================================================
with tabs[4]:
    wf = dq["waterfall"]
    st.markdown('<div class="sec-head">Cleaning waterfall: 340,249 raw rows → 316,981 clean delivered orders</div>', unsafe_allow_html=True)
    wf_fig = go.Figure(go.Waterfall(
        x=[w["stage"] for w in wf],
        y=[wf[0]["rows"]] + [w["delta"] for w in wf[1:]],
        measure=["absolute"] + ["relative"] * (len(wf) - 1),
        text=[f"{wf[0]['rows']:,}"] + [f"{w['delta']:,}" for w in wf[1:]],
        textposition="outside",
        increasing=dict(marker=dict(color=PALETTE["sage"])),
        decreasing=dict(marker=dict(color=PALETTE["crimson"])),
        connector=dict(line=dict(color=PALETTE["border"], width=1)),
    ))
    wf_fig.update_yaxes(range=[290000, 355000], title="Rows")
    st.plotly_chart(style_plotly(wf_fig, 340, "Row-by-row cleaning ledger"), width="stretch")

    st.markdown('<div class="sec-head">Every issue found, rows affected, and fix</div>', unsafe_allow_html=True)
    st.dataframe(pd.DataFrame(dq["issues"])[["issue", "severity", "raw_rows_affected", "detail", "fix"]],
                 width="stretch", hide_index=True, height=300)

    dq1, dq2 = st.columns(2)
    with dq1:
        st.markdown('<div class="sec-head">City spelling standardization (13 → 4)</div>', unsafe_allow_html=True)
        st.dataframe(pd.DataFrame(dq["city_mapping_counts"]), width="stretch", hide_index=True)
    with dq2:
        st.markdown('<div class="sec-head">UTC → IST misclassification prevented</div>', unsafe_allow_html=True)
        sh = dq["utc_ist_boundary_shifts_post_launch"]
        sh_df = pd.DataFrame([
            {"Impact": "Hidden night orders (showed as Day in raw UTC)", "Orders": sh["hidden_night_shifted_from_day"]},
            {"Impact": "False night orders (actually 06–09:30 AM IST)", "Orders": sh["false_night_shifted_to_day"]},
            {"Impact": "Crossed Sep 28 launch cutoff", "Orders": sh["crossed_launch_date_sep28"]},
        ])
        st.dataframe(sh_df, width="stretch", hide_index=True)
        st.markdown(
            f"""<div class="callout callout-ochre">
                <strong>Why naive <code>drop_duplicates()</code> fails:</strong> Only <strong>1,133</strong> rows are exact all-column duplicates.
                The remaining <strong>2,569</strong> duplicate <code>order_id</code> pairs differ in city spelling (1,794 pairs) or
                <code>app</code> IST vs <code>legacy_pos</code> UTC timestamp format (1,547 pairs) — <strong>0 pairs differ in true IST instant!</strong>
            </div>""",
            unsafe_allow_html=True,
        )

# =============================================================================
# TAB 6: BONUS — DAY HALO & 4-WEEK FORECAST
# =============================================================================
with tabs[5]:
    st.markdown('<div class="sec-head">Bonus 1: Do night users order more during the day too?</div>', unsafe_allow_html=True)
    h1, h2, h3, h4 = st.columns(4)
    with h1:
        kpi_card("Naive post-launch diff", f"{halo['naive_post_day_orders']['diff']:+.3f}", f"p = {halo['naive_post_day_orders']['p_value']:.2f} (not sig)")
    with h2:
        kpi_card("Pre-launch gap (W1–W8)", f"{halo['pre_launch_baseline_gap']['diff']:+.3f}", f"p = {halo['pre_launch_baseline_gap']['p_value']:.2f}")
    with h3:
        kpi_card("Controlled DiD OLS", f"{halo['did_ols_coef']:+.3f}", f"p = {halo['did_ols_p']:.3f} (no halo)", tone="neg")
    with h4:
        kpi_card("Causal RCT check", f"{halo['rct_causal_day_order_delta']['diff']:+.3f}", f"p = {halo['rct_causal_day_order_delta']['p_value']:.3f} (not sig)")

    wk_h = pd.DataFrame(halo["weekly_day_orders_per_user"])
    wk_h["Group"] = wk_h["is_night_user"].map({1: "Night adopters (≥1 night order)", 0: "Non-night users"})
    fig_h = px.line(
        wk_h, x="week_num", y="day_orders_per_user", color="Group", markers=True,
        color_discrete_map={"Night adopters (≥1 night order)": PALETTE["accent"], "Non-night users": PALETTE["sage"]},
        labels={"week_num": "Week", "day_orders_per_user": "Day orders / user / week"},
    )
    fig_h.add_vline(x=8.5, line_dash="dash", line_color=PALETTE["text_muted"], annotation_text="Night launch (W9)")
    fig_h.update_xaxes(dtick=1, tickprefix="W")
    st.plotly_chart(style_plotly(fig_h, 330, "Parallel-trends check: daytime orders per user (W1–W16)"), width="stretch")

    st.markdown(
        """<div class="callout callout-ochre">
            <strong>Verdict on day-halo:</strong> Not supported. Night adopters are slightly heavier day users before launch (+0.055 orders, p = 0.13),
            but after launch their day orders show <strong>zero positive lift</strong> (DiD = −0.053, p = 0.087). Even the randomized free-delivery arm
            shows no statistically significant daytime spillover (+0.039 orders, p = 0.125). <strong>Night Owl must pay for itself.</strong>
        </div>""",
        unsafe_allow_html=True,
    )

    st.markdown('<div class="sec-head">Bonus 2: 4-week night demand forecast (Weeks 17–20 · Nov 23 – Dec 20, 2026)</div>', unsafe_allow_html=True)
    fc_df = pd.DataFrame(fc["daily_history_and_forecast"])
    fc_df["date"] = pd.to_datetime(fc_df["date"])
    hist = fc_df[fc_df["kind"] == "actual"]
    fcast = fc_df[fc_df["kind"] == "forecast"]

    f1, f2, f3, f4 = st.columns(4)
    with f1:
        kpi_card("Winning model", "Holt-Winters", f"14d holdout MAPE: {min(m['mape_pct'] for m in fc['leaderboard']):.2f}%")
    with f2:
        kpi_card("Forecast (4 weeks)", f"{fc['total_forecast_orders_4w']:,.0f}", f"95% CI: {fc['total_forecast_lo95_4w']:,.0f}–{fc['total_forecast_hi95_4w']:,.0f}")
    with f3:
        kpi_card("Projected CM (status quo)", format_inr_compact(fc["projected_cm_status_quo_4w"]), "Next 28 days, 16 stores + free deliv", tone="neg")
    with f4:
        kpi_card("Projected CM (recommended)", format_inr_compact(sc["forecast_4w_recommended_cm"]), f"Swing: +{format_inr_compact(sc['forecast_4w_swing'])}", tone="pos")

    fig_fc = go.Figure()
    fig_fc.add_trace(go.Scatter(x=hist["date"], y=hist["orders"], mode="lines", name="Actual", line=dict(color=PALETTE["text"], width=2)))
    fig_fc.add_trace(go.Scatter(
        x=fcast["date"].tolist() + fcast["date"].tolist()[::-1],
        y=fcast["hi95"].tolist() + fcast["lo95"].tolist()[::-1],
        fill="toself", fillcolor="rgba(184,90,43,0.14)", line=dict(width=0), name="95% PI",
    ))
    fig_fc.add_trace(go.Scatter(
        x=fcast["date"].tolist() + fcast["date"].tolist()[::-1],
        y=fcast["hi80"].tolist() + fcast["lo80"].tolist()[::-1],
        fill="toself", fillcolor="rgba(184,90,43,0.24)", line=dict(width=0), name="80% PI",
    ))
    fig_fc.add_trace(go.Scatter(x=fcast["date"], y=fcast["orders"], mode="lines", name="Forecast", line=dict(color=PALETTE["accent"], width=2.4)))
    fig_fc.add_vline(x="2026-11-22", line_dash="dash", line_color=PALETTE["border"])
    fig_fc.update_yaxes(title="Daily night orders", range=[330, 740])
    st.plotly_chart(style_plotly(fig_fc, 360, "Daily night orders: actuals + 28-day Holt-Winters forecast"), width="stretch")

    bl, br = st.columns(2)
    with bl:
        st.caption("14-day out-of-sample holdout backtest (train W9–W14, test W15–W16)")
        st.dataframe(pd.DataFrame(fc["leaderboard"]), width="stretch", hide_index=True)
    with br:
        st.caption("City-level 4-week projection (status quo vs ending free delivery)")
        st.dataframe(pd.DataFrame(fc["city_forecast_4w"]), width="stretch", hide_index=True)

# =============================================================================
# TAB 7: BONUS 3 — ASK THE DATA CHAT
# =============================================================================
with tabs[6]:
    st.markdown('<div class="sec-head">Ask the Data — grounded read-only DuckDB SQL chat</div>', unsafe_allow_html=True)
    llm_active = bool(os.environ.get("GEMINI_API_KEY"))
    st.caption(
        f"Engine: {'Gemini Flash live NL-to-SQL + safe read-only fallback' if llm_active else 'Built-in grounded DuckDB SQL router (zero API key required; set GEMINI_API_KEY in secrets for open-ended LLM SQL)'}. "
        "Every answer shows the exact SQL executed against cleaned Parquet tables."
    )

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    st.markdown("**Try a quick question:**")
    qcols = st.columns(2)
    clicked_q = None
    for idx, sq in enumerate(SUGGESTED_QUESTIONS[:6]):
        if qcols[idx % 2].button(sq, key=f"sq_{idx}", width="stretch"):
            clicked_q = sq

    user_q = st.chat_input("Ask about margin, cities, stores, promos, refunds, repeat rate, SLA, or weekly experiment lift…")
    active_q = clicked_q or user_q

    if active_q:
        res = answer_question(active_q, use_llm=llm_active)
        st.session_state.chat_history.append(res)

    for turn in reversed(st.session_state.chat_history[-6:]):
        with st.chat_message("user"):
            st.write(turn.get("question", ""))
        with st.chat_message("assistant"):
            if turn.get("error"):
                st.error(f"Could not run query: {turn['error']}")
                st.code(turn.get("sql", ""), language="sql")
            else:
                st.markdown(f"{turn['explanation']}  \n<span class='pill pill-ochre'>{turn['engine']}</span>", unsafe_allow_html=True)
                st.dataframe(turn["df"], width="stretch", hide_index=True)
                with st.expander("View executed DuckDB SQL"):
                    st.code(turn["sql"], language="sql")

# =============================================================================
# TAB 8: CFO MEMO (M6) & AI JUDGMENT (M7)
# =============================================================================
with tabs[7]:
    m_left, m_right = st.columns([1.2, 1])
    with m_left:
        st.markdown(
            """<div class="callout" style="border-left:4px solid #39372F; padding:18px 20px;">
                <div style="font-size:0.72rem; letter-spacing:0.12em; text-transform:uppercase; color:#B85A2B; font-weight:700;">1-Page CFO Decision Memo · Nov 2026</div>
                <h3 style="margin:6px 0 8px 0;">Decision: Keep Night Owl — end free delivery & consolidate low-volume stores</h3>
                <p><strong>Do not shut down Night Owl, and do not extend free delivery.</strong> At current pricing and store footprint, night orders lose <strong>−₹21.52/order (−₹6.32 L over 8 weeks)</strong>. Yet the business is fundamentally sound before fixed overhead and subsidies. Executing two changes flips Night Owl from <strong>−₹41.0 L/yr run-rate loss to +₹9.0 L/yr profit (+₹50.1 L/yr swing)</strong>.</p>
                <p><strong>Three pieces of evidence:</strong></p>
                <ol style="margin-top:4px;">
                    <li><strong>Night is variable-margin positive (+₹61.99/order at ₹25 fee):</strong> Headline losses come from spreading ₹2,300/store-night across half-full dark stores. Gurugram (23.4 ord/store-night, −₹50.65/ord) and Hyderabad (22.6 ord/store-night, −₹52.14/ord) drive <strong>84% of losses</strong> (−₹5.29 L of −₹6.32 L). Consolidating 4→2 night stores there halves fixed overhead per order.</li>
                    <li><strong>Free delivery is pure novelty burn:</strong> Pooled +14.86% lift hides a steep decay — <strong>+36.6% (W9) → −0.03% (W16, p = 0.994)</strong>, treat × week p = 5.4×10⁻¹⁴. It cost <strong>₹193 in waived fees per incremental order</strong> on a ₹62 variable-margin basket (−₹2.63 L destroyed).</li>
                    <li><strong>No daytime habit halo exists:</strong> DiD daytime orders delta is −0.053 (p = 0.087) and randomized RCT day delta is +0.039 (p = 0.125). Night Owl cannot rely on day cross-subsidies — it must be profitable standalone.</li>
                </ol>
                <p><strong>Key risks & mitigations:</strong> (a) Longer radius in consolidated Gurugram/Hyderabad stores may erode 15-min SLA (80.3% today) or trim demand — even at <strong>−10% demand attrition</strong>, the plan still yields <strong>+₹79.5k</strong> / 8 weeks. (b) Refund rate is 50% higher at night (2.72% vs 1.81%) — audit night picking/stockouts. (c) Mumbai sits at −₹1.41/order under zero-lift volume; test a ₹29 fee or ₹350+ MOV to push it past breakeven. (d) 8-week Oct–Nov window omits peak monsoon/summer effects.</p>
            </div>""",
            unsafe_allow_html=True,
        )
    with m_right:
        st.markdown(
            """<div class="callout" style="border-left:4px solid #7B5064; padding:18px 20px;">
                <div style="font-size:0.72rem; letter-spacing:0.12em; text-transform:uppercase; color:#7B5064; font-weight:700;">M7 · AI Judgment & Verification</div>
                <h3 style="margin:6px 0 8px 0;">Where AI helped, how I verified, & where it was wrong</h3>
                <p><strong>Where AI helped:</strong> Accelerated DuckDB SQL scaffolding for the 896-row store-night spine, built reproducible statistical tests (SRM, clustered OLS novelty slope, DiD, Holt-Winters backtest), and formatted the Streamlit UI + PDF report templates cleanly.</p>
                <p><strong>How I checked it:</strong> Every one of the 12 SQL answers was independently re-computed from raw CSVs in pandas (<strong>16/16 exact matches</strong> within tolerance). I audited raw schemas, duplicate column diffs, UTC→IST hour shifts, refund lag distributions, and ran <code>pip check</code> & end-to-end tests.</p>
                <p><strong>One real mistake caught & fixed:</strong></p>
                <ul style="margin-top:4px;">
                    <li>During raw profiling, the first audit script checked <code>discount &gt; gmv</code> on the deduplicated table without filtering out negative <code>REFUNDED</code> rows, falsely flagging <strong>10,005 real orders</strong> as bad discounts (when 0 &gt; negative GMV!). Re-checking non-refund rows proved 100% of true anomalies (168 deduped) were <code>is_test = TRUE</code> QA orders (₹75 coupon on ₹1 test basket).</li>
                    <li>Similarly, a naive <code>drop_duplicates()</code> removes only <strong>1,133</strong> rows instead of <strong>3,702</strong> duplicate <code>order_id</code>s because 2,569 pairs arrived across both <code>app</code> (IST) and <code>legacy_pos</code> (UTC) with different city spellings!</li>
                    <li>And in the profitability counterfactual, using "same order volume" made Mumbai look comfortably profitable (+₹38.2k), whereas checking <code>control × 2</code> (no subsidy lift) caught that Mumbai actually sits near breakeven at <strong>−₹11.4k (−₹1.41/order)</strong>.</li>
                </ul>
            </div>""",
            unsafe_allow_html=True,
        )
        memo_pdf = ROOT / "reports" / "zippto_cfo_memo.pdf"
        rep_pdf = ROOT / "reports" / "zippto_night_owl_report.pdf"
        if memo_pdf.exists():
            st.download_button("Download 1-Page CFO Memo (PDF)", memo_pdf.read_bytes(), file_name="zippto_cfo_memo.pdf", mime="application/pdf", width="stretch")
        if rep_pdf.exists():
            st.download_button("Download Full Analytical Report (PDF)", rep_pdf.read_bytes(), file_name="zippto_night_owl_report.pdf", mime="application/pdf", width="stretch")

st.markdown(
    f"""<div style="border-top:1px solid {PALETTE['border']}; margin-top:28px; padding-top:10px;
        font-size:0.78rem; color:{PALETTE['text_muted']}; display:flex; justify-content:space-between;">
        <span>Zippto Night Owl Analysis · Built by Rahul Raj (India AI Open Round 2)</span>
        <span>DuckDB · Python · Streamlit · Plotly · Warm Cream editorial theme</span>
    </div>""",
    unsafe_allow_html=True,
)
