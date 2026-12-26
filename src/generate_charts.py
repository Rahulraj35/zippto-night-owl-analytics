"""Generate editorial print-quality Matplotlib charts (Warm Cream palette, zero blue/black/white)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from theme import PALETTE, CITY_COLORS, HOUR_BAND_ORDER

OUT = ROOT / "reports" / "figures"
OUT.mkdir(parents=True, exist_ok=True)


def setup_style():
    plt.rcParams.update({
        "figure.facecolor": PALETTE["bg"],
        "axes.facecolor": PALETTE["card_bg"],
        "savefig.facecolor": PALETTE["bg"],
        "axes.edgecolor": PALETTE["border"],
        "axes.linewidth": 0.8,
        "axes.labelcolor": PALETTE["text"],
        "text.color": PALETTE["text"],
        "xtick.color": PALETTE["text_muted"],
        "ytick.color": PALETTE["text_muted"],
        "grid.color": PALETTE["border_subtle"],
        "grid.linestyle": "-",
        "grid.linewidth": 0.65,
        "font.family": "serif",
        "font.serif": ["Georgia", "DejaVu Serif", "Times New Roman"],
        "axes.titlesize": 12.5,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.frameon": True,
        "legend.facecolor": PALETTE["card_bg"],
        "legend.edgecolor": PALETTE["border"],
        "legend.fontsize": 8.5,
        "figure.dpi": 180,
    })


def clean_axes(ax, grid_axis="y"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(PALETTE["border"])
    ax.spines["bottom"].set_color(PALETTE["border"])
    ax.grid(axis=grid_axis, zorder=0)
    ax.set_axisbelow(True)


def chart_01_dq_waterfall(dq: dict):
    fig, ax = plt.subplots(figsize=(8.6, 3.6))
    stages = [
        "Raw orders.csv\nrows",
        "Remove dup\norder_ids",
        "Remove QA\ntest orders",
        "Collapse (-R)\nrefund rows",
        "Exclude\ncancelled",
        "Final delivered\n(16 weeks)",
    ]
    wf = dq["waterfall"]
    vals = [wf[0]["rows"], wf[1]["delta"], wf[2]["delta"], wf[3]["delta"], wf[4]["delta"], wf[4]["rows"]]
    bottoms = [0, wf[1]["rows"], wf[2]["rows"], wf[3]["rows"], wf[4]["rows"], 0]
    heights = [wf[0]["rows"], abs(wf[1]["delta"]), abs(wf[2]["delta"]), abs(wf[3]["delta"]), abs(wf[4]["delta"]), wf[4]["rows"]]
    colors = [PALETTE["text_muted"], PALETTE["crimson"], PALETTE["crimson"], PALETTE["ochre"], PALETTE["accent"], PALETTE["sage"]]

    x = np.arange(len(stages))
    bars = ax.bar(x, heights, bottom=bottoms, width=0.58, color=colors, edgecolor=PALETTE["card_bg"], linewidth=0.8, zorder=3)

    # Connector hairlines
    for i in range(len(stages) - 1):
        y_conn = wf[i]["rows"] if i < 5 else wf[4]["rows"]
        if i == 0:
            y_conn = wf[0]["rows"]
        ax.plot([i + 0.29, i + 0.71], [y_conn, y_conn], color=PALETTE["border"], lw=0.9, ls="--", zorder=2)

    for i, (b, h, v) in enumerate(zip(bottoms, heights, vals)):
        lbl = f"{v:,}" if i in (0, 5) else f"{v:,}"
        y_pos = b + h + 5500
        ax.text(i, y_pos, lbl, ha="center", va="bottom", fontsize=8.5, fontweight="bold",
                color=PALETTE["text"] if i in (0, 5) else PALETTE["crimson"] if i in (1, 2) else PALETTE["text_card"])

    ax.set_xticks(x)
    ax.set_xticklabels(stages, fontsize=8.2, color=PALETTE["text"])
    ax.set_ylim(0, 395000)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda y, _: f"{int(y/1000)}k"))
    ax.set_title("From 340,249 raw rows to 316,981 clean delivered orders", pad=18)
    fig.text(0.09, 0.90, "23,268 rows removed or folded back onto base orders (102,224 UTC timestamps also shifted +5h30m to IST)", fontsize=8.3, color=PALETTE["text_muted"])
    clean_axes(ax, "y")
    plt.tight_layout(rect=[0, 0, 1, 0.89])
    fig.savefig(OUT / "01_dq_waterfall.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def chart_02_margin_waterfall(ue: dict):
    """Side-by-side waterfall: Night vs Day contribution margin build-up per order."""
    hb = {r["hour_band"]: r for r in ue["by_hour_band"]}
    n = hb["Night (00–04)"]
    d = {
        "gp": sum(r["avg_goods_gp_22pct"] * r["orders"] for r in ue["by_hour_band"] if r["hour_band"] != "Night (00–04)")
              / sum(r["orders"] for r in ue["by_hour_band"] if r["hour_band"] != "Night (00–04)"),
        "fee": 15.0,
        "rider": sum(r["avg_rider_cost"] * r["orders"] for r in ue["by_hour_band"] if r["hour_band"] != "Night (00–04)")
                 / sum(r["orders"] for r in ue["by_hour_band"] if r["hour_band"] != "Night (00–04)"),
        "pkg": 7.0,
        "store": 0.0,
    }
    d["cm"] = d["gp"] + d["fee"] - d["rider"] - d["pkg"]

    fig, axes = plt.subplots(1, 2, figsize=(9.2, 4.0), sharey=True)
    panels = [
        ("Night Orders (00:00–04:00 IST)", n["avg_goods_gp_22pct"], n["avg_delivery_fee"], n["avg_rider_cost"], n["avg_packaging_cost"], n["avg_store_cost"], n["avg_contribution_margin"]),
        ("Day Orders (06:00–24:00 IST)", d["gp"], d["fee"], d["rider"], d["pkg"], d["store"], d["cm"]),
    ]
    labels = ["Goods GP\n(22%)", "Delivery\nfee", "Rider\ncost", "Pack-\naging", "Night store\noverhead", "CM /\norder"]

    for ax, (title, gp, fee, rider, pkg, store, cm) in zip(axes, panels):
        steps = [gp, fee, -rider, -pkg, -store, cm]
        cum = 0.0
        bottoms, heights, colors = [], [], []
        for idx, val in enumerate(steps):
            if idx == 5:
                bottoms.append(min(0, val))
                heights.append(abs(val))
                colors.append(PALETTE["crimson"] if val < 0 else PALETTE["sage"])
            else:
                if val >= 0:
                    bottoms.append(cum)
                    heights.append(val)
                    colors.append(PALETTE["sage"] if idx == 0 else PALETTE["ochre"])
                else:
                    bottoms.append(cum + val)
                    heights.append(abs(val))
                    colors.append(PALETTE["crimson"] if idx == 4 else PALETTE["accent"])
                cum += val

        x = np.arange(len(labels))
        ax.bar(x, heights, bottom=bottoms, width=0.58, color=colors, edgecolor=PALETTE["card_bg"], lw=0.7, zorder=3)
        ax.axhline(0, color=PALETTE["text"], lw=0.9, zorder=2)

        for i, (b, h, v) in enumerate(zip(bottoms, heights, steps)):
            txt = f"₹{v:+.1f}" if i in (1, 2, 3, 4, 5) else f"₹{v:.1f}"
            if i == 5 and v < 0:
                ax.text(i, v - 5, txt, ha="center", va="top", fontsize=8.0, fontweight="bold", color=PALETTE["crimson"])
            elif v < 0:
                ax.text(i, b - 4.5, txt, ha="center", va="top", fontsize=7.6, color=PALETTE["text_card"], fontweight="bold")
            else:
                ax.text(i, b + h + 3.5, txt, ha="center", va="bottom", fontsize=7.8, color=PALETTE["text"], fontweight="bold")

        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=7.8)
        ax.set_title(title, fontsize=10.5, pad=10, color=PALETTE["accent"] if "Night" in title else PALETTE["sage"])
        clean_axes(ax, "y")

    axes[0].set_ylabel("₹ per delivered order", fontsize=9)
    axes[0].set_ylim(-42, 165)
    fig.suptitle("Per-order economics: Night earns +₹48.7 variable CM, then ₹70.2 store overhead flips it negative",
                 x=0.06, ha="left", fontsize=11.5, fontweight="bold", y=1.01)
    plt.tight_layout()
    fig.savefig(OUT / "02_margin_waterfall.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def chart_03_city_cm_and_breakeven(ue: dict):
    rows = [r for r in ue["by_city_daypart"] if r["daypart"] == "Night"]
    rows.sort(key=lambda r: r["avg_cm"])
    be = {r["city"]: r for r in ue["breakeven_by_city"]}

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.2, 3.8))
    cities = [r["city"] for r in rows]
    cms = [r["avg_cm"] for r in rows]
    y = np.arange(len(cities))
    # Clean outside labels for guaranteed readability
    ax1.barh(y, cms, height=0.56, color=[PALETTE["crimson"] if c < -20 else PALETTE["accent"] for c in cms], zorder=3)
    ax1.axvline(0, color=PALETTE["text"], lw=0.9, zorder=4)
    for i, (cm, r) in enumerate(zip(cms, rows)):
        ax1.text(cm - 1.3, i, f"₹{cm:+.2f}", ha="right", va="center", fontsize=8.3, fontweight="bold", color=PALETTE["text"])
        ax1.text(1.5, i, f"Total: -₹{abs(r['total_cm'])/1e5:.2f} L", ha="left", va="center", fontsize=7.8, color=PALETTE["text_muted"])
    ax1.set_yticks(y)
    ax1.set_yticklabels(cities, fontsize=9, fontweight="bold", color=PALETTE["text"])
    ax1.set_xlim(-69, 34)
    ax1.set_xlabel("Contribution margin per night order (₹)")
    ax1.set_title("CM per night order by city", fontsize=10.5, pad=10)
    clean_axes(ax1, "x")

    # Right panel: orders per store-night vs breakeven threshold!
    actual_sn = [be[c]["actual_orders_per_store_night"] for c in cities]
    be_cur = [be[c]["breakeven_orders_per_store_night"] for c in cities]
    ax2.barh(y, actual_sn, height=0.56, color=[PALETTE["sage"] if a >= 37.1 else PALETTE["ochre"] for a in actual_sn], zorder=3, label="Actual orders / store-night")
    ax2.axvline(37.1, color=PALETTE["sage"], lw=1.6, ls="--", zorder=4, label="Breakeven w/ ₹25 fee (37.1)")
    ax2.axvline(47.2, color=PALETTE["crimson"], lw=1.4, ls=":", zorder=4, label="Breakeven w/ 50% free (47.2)")
    for i, a in enumerate(actual_sn):
        ax2.text(a + 0.9, i, f"{a:.1f}", va="center", fontsize=8.2, fontweight="bold", color=PALETTE["text"])
    ax2.set_yticks(y)
    ax2.set_yticklabels(cities, fontsize=9, fontweight="bold", color=PALETTE["text"])
    ax2.set_xlim(0, 56)
    ax2.set_xlabel("Delivered night orders per store-night")
    ax2.set_title("Store utilization drives 84% of losses", fontsize=10.5, pad=10)
    ax2.legend(loc="lower right", fontsize=7.2)
    clean_axes(ax2, "x")

    fig.suptitle("Gurugram & Hyderabad generate ₹5.29 L of the ₹6.32 L night loss (84%) due to half-full stores",
                 x=0.05, ha="left", fontsize=11.3, fontweight="bold", y=1.02)
    plt.tight_layout()
    fig.savefig(OUT / "03_city_cm_breakeven.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def chart_04_novelty_decay(exp: dict):
    wk = exp["weekly_novelty"]
    weeks = [r["week_num"] for r in wk]
    lifts = [r["opu_lift_pct"] for r in wk]
    ci_lo = [r["opu_lift_ci_low"] for r in wk]
    ci_hi = [r["opu_lift_ci_high"] for r in wk]
    t_opu = [r["treat_opu"] for r in wk]
    c_opu = [r["ctrl_opu"] for r in wk]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.4, 3.85))
    # Panel 1: Weekly % lift with 95% CI
    ax1.axhline(0, color=PALETTE["text"], lw=0.9, zorder=2)
    ax1.fill_between(weeks, ci_lo, ci_hi, color=PALETTE["accent"], alpha=0.16, zorder=2, label="95% CI")
    ax1.plot(weeks, lifts, marker="o", ms=6, lw=2.2, color=PALETTE["accent"], zorder=4, label="Weekly lift (%)")
    ax1.axhline(14.86, color=PALETTE["ochre"], lw=1.3, ls="--", zorder=3, label="Naive pooled lift (+14.9%)")
    for w, l in zip(weeks, lifts):
        offset = 3.6 if w not in (11, 13, 16) else -5.4
        ax1.text(w, l + offset, f"{l:+.1f}%", ha="center", fontsize=7.5, fontweight="bold",
                 color=PALETTE["crimson"] if l <= 0 else PALETTE["text"])
    ax1.set_xticks(weeks)
    ax1.set_xticklabels([f"W{w}" for w in weeks])
    ax1.set_ylim(-14, 52)
    ax1.set_ylabel("Lift in night orders / user (%)")
    ax1.set_title("Weekly lift collapses to 0% by Week 16", fontsize=10.4, pad=10)
    ax1.legend(loc="upper right", fontsize=7.5)
    clean_axes(ax1, "y")

    # Panel 2: Orders/user curves
    ax2.plot(weeks, t_opu, marker="o", ms=5.5, lw=2.1, color=PALETTE["accent"], label="Free delivery (₹0 fee)")
    ax2.plot(weeks, c_opu, marker="s", ms=5.0, lw=2.0, color=PALETTE["sage"], label="Control (₹25 fee)")
    ax2.fill_between(weeks, c_opu, t_opu, color=PALETTE["accent"], alpha=0.11)
    ax2.set_xticks(weeks)
    ax2.set_xticklabels([f"W{w}" for w in weeks])
    ax2.set_ylim(0.068, 0.118)
    ax2.set_ylabel("Night orders per assigned user / week")
    ax2.set_title("Control holds steady; Free Delivery fades", fontsize=10.4, pad=10)
    ax2.annotate("W16: 0.0842 vs 0.0843\n(p = 0.994)", xy=(16, 0.0842), xytext=(12.2, 0.072),
                 arrowprops=dict(arrowstyle="->", color=PALETTE["text_muted"], lw=1.0),
                 fontsize=7.6, color=PALETTE["crimson"], fontweight="bold",
                 bbox=dict(boxstyle="round,pad=0.3", fc=PALETTE["card_bg"], ec=PALETTE["border"], lw=0.7))
    ax2.legend(loc="upper right", fontsize=7.6)
    clean_axes(ax2, "y")

    fig.suptitle(r"Free-delivery novelty decay: treat × week interaction p = $5.4 \times 10^{-14}$ (crosses zero at W16.1)",
                 x=0.05, ha="left", fontsize=11.3, fontweight="bold", y=1.02)
    plt.tight_layout()
    fig.savefig(OUT / "04_novelty_decay.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def chart_05_hourly_profile(ue: dict):
    hrs = ue["by_hour"]
    x = [r["hour_ist"] for r in hrs]
    ord_vals = [r["orders"] for r in hrs]
    cm_vals = [r["avg_cm"] for r in hrs]
    cols = [PALETTE["accent"] if r["daypart"] == "Night" else PALETTE["sage"] for r in hrs]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9.0, 4.6), sharex=True, gridspec_kw={"height_ratios": [1.05, 1]})
    ax1.bar(x, ord_vals, width=0.72, color=cols, zorder=3)
    ax1.axvspan(-0.5, 3.5, color=PALETTE["accent_soft"], alpha=0.55, zorder=0)
    ax1.axvspan(3.5, 5.5, color=PALETTE["border_subtle"], alpha=0.45, zorder=0)
    ax1.text(4.5, 7000, "Closed\n(04–06)", ha="center", va="center", fontsize=6.8, color=PALETTE["text_muted"])
    ax1.set_ylabel("Delivered orders\n(8 weeks)")
    ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda y, _: f"{int(y/1000)}k"))
    ax1.set_title("Hourly demand & contribution margin (post-launch, IST)", fontsize=11.2, pad=10)
    ax1.legend(handles=[Patch(color=PALETTE["accent"], label="Night (00–04, ₹58 rider + store cost)"),
                        Patch(color=PALETTE["sage"], label="Day (06–24, ₹34–42 rider, ₹0 night overhead)")],
               loc="upper left", fontsize=7.6)
    clean_axes(ax1, "y")

    ax2.axhline(0, color=PALETTE["text"], lw=0.9, zorder=2)
    ax2.axvspan(-0.5, 3.5, color=PALETTE["accent_soft"], alpha=0.55, zorder=0)
    ax2.axvspan(3.5, 5.5, color=PALETTE["border_subtle"], alpha=0.45, zorder=0)
    cm_cols = [PALETTE["crimson"] if c < 0 else PALETTE["sage"] for c in cm_vals]
    ax2.bar(x, cm_vals, width=0.72, color=cm_cols, zorder=3)
    ax2.set_ylabel("CM / order (₹)")
    ax2.set_xlabel("Order hour (IST)")
    ax2.set_xticks(range(0, 24))
    ax2.set_xticklabels([f"{h:02d}" for h in range(0, 24)], fontsize=7.8)
    ax2.set_ylim(-32, 118)
    clean_axes(ax2, "y")

    plt.tight_layout()
    fig.savefig(OUT / "05_hourly_profile.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def chart_06_forecast_and_scenarios(fc: dict, sc: dict):
    df = pd.DataFrame(fc["daily_history_and_forecast"])
    df["date"] = pd.to_datetime(df["date"])
    hist = df[df["kind"] == "actual"]
    fcast = df[df["kind"] == "forecast"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.4, 3.9), gridspec_kw={"width_ratios": [1.35, 1]})
    ax1.plot(hist["date"], hist["orders"], color=PALETTE["text"], lw=1.45, label="Actual daily night orders", zorder=4)
    ax1.plot(fcast["date"], fcast["orders"], color=PALETTE["accent"], lw=2.0, ls="-", label="Holt-Winters forecast (MAPE 3.1%)", zorder=5)
    ax1.fill_between(fcast["date"], fcast["lo95"], fcast["hi95"], color=PALETTE["accent"], alpha=0.14, label="95% PI", zorder=2)
    ax1.fill_between(fcast["date"], fcast["lo80"], fcast["hi80"], color=PALETTE["accent"], alpha=0.25, label="80% PI", zorder=3)
    ax1.axvline(pd.Timestamp("2026-11-22 12:00"), color=PALETTE["border"], ls="--", lw=1.1, zorder=1)
    ax1.set_title("4-week night demand forecast (W17–W20)", fontsize=10.3, pad=10)
    ax1.set_ylabel("Night orders / day")
    ax1.set_ylim(340, 740)
    ax1.legend(loc="upper right", fontsize=7.1)
    ax1.tick_params(axis="x", rotation=25, labelsize=7.5)
    clean_axes(ax1, "y")

    # Right panel: 8-week scenario swing (in ₹ lakhs)
    t = sc["totals_8w"]
    sc_names = [
        "Status Quo\n(50% free, 16 st)",
        "Consolidate only\n(50% free, 12 st)",
        "End free deliv\n(₹25 fee, 16 st)",
        "Pause GUR/HYD\n(BLR+MUM only)",
        "Recommended\n(₹25 + 12 st)",
        "Recommended\n(−10% consol drop)",
    ]
    sc_vals = [
        t["cm_status_quo"] / 1e5,
        t["cm_consol_only"] / 1e5,
        t["cm_all_ctrl_4st"] / 1e5,
        t["cm_pause_gh_option"] / 1e5,
        t["cm_recommended"] / 1e5,
        t["cm_rec_10pct_consol_drop"] / 1e5,
    ]
    y = np.arange(len(sc_names))
    sc_cols = [PALETTE["crimson"] if v < 0 else PALETTE["sage"] for v in sc_vals]
    ax2.barh(y, sc_vals, height=0.58, color=sc_cols, zorder=3)
    ax2.axvline(0, color=PALETTE["text"], lw=0.9, zorder=4)
    for i, v in enumerate(sc_vals):
        ax2.text(v + (0.2 if v >= 0 else -0.2), i, f"₹{v:+.2f} L",
                 ha="left" if v >= 0 else "right", va="center", fontsize=7.4, fontweight="bold",
                 color=PALETTE["sage"] if v >= 0 else PALETTE["crimson"])
    ax2.set_yticks(y)
    ax2.set_yticklabels(sc_names, fontsize=7.5, color=PALETTE["text"])
    ax2.set_xlim(-8.8, 6.2)
    ax2.set_xlabel("8-week total night CM (₹ lakhs)")
    ax2.set_title("Profitability levers (8-week basis)", fontsize=10.3, pad=10)
    clean_axes(ax2, "x")

    plt.tight_layout()
    fig.savefig(OUT / "06_forecast_scenarios.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def chart_07_day_halo(halo: dict):
    wk = pd.DataFrame(halo["weekly_day_orders_per_user"])
    w_n = wk[wk["is_night_user"] == 1].sort_values("week_num")
    w_o = wk[wk["is_night_user"] == 0].sort_values("week_num")

    fig, ax = plt.subplots(figsize=(8.6, 3.35))
    ax.axvline(8.5, color=PALETTE["accent"], ls="--", lw=1.2, zorder=2)
    ax.text(8.62, 0.453, "Night launch (W9)", fontsize=7.6, color=PALETTE["accent"], fontweight="bold")
    ax.plot(w_n["week_num"], w_n["day_orders_per_user"], marker="o", ms=5, lw=2.0, color=PALETTE["accent"], label="Night adopters (≥1 night order W9–16)")
    ax.plot(w_o["week_num"], w_o["day_orders_per_user"], marker="s", ms=4.5, lw=1.9, color=PALETTE["sage"], label="Non-night users (0 night orders)")
    ax.set_xticks(range(1, 17))
    ax.set_xticklabels([f"W{i}" for i in range(1, 17)], fontsize=8)
    ax.set_ylim(0.39, 0.465)
    ax.set_ylabel("Day orders per user / week")
    ax.set_title("Bonus check: Night adopters show no daytime order halo (DiD = −0.053, p = 0.087)", fontsize=10.6, pad=10)
    ax.legend(loc="lower left", fontsize=7.8)
    clean_axes(ax, "y")
    plt.tight_layout()
    fig.savefig(OUT / "07_day_halo_did.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def chart_08_utc_impact(dq: dict):
    s = dq["utc_ist_boundary_shifts_post_launch"]
    fig, ax = plt.subplots(figsize=(7.6, 3.1))
    cats = ["Hidden night orders\n(appeared as Day in UTC)", "False night orders\n(actually 06–09:30 IST)", "Crossed Sep 28\nlaunch date"]
    vals = [s["hidden_night_shifted_from_day"], s["false_night_shifted_to_day"], s["crossed_launch_date_sep28"]]
    cols = [PALETTE["accent"], PALETTE["crimson"], PALETTE["ochre"]]
    bars = ax.barh(range(3), vals, color=cols, height=0.52, zorder=3)
    for i, v in enumerate(vals):
        ax.text(v + 180, i, f"{v:,} delivered orders", va="center", fontsize=8.4, fontweight="bold", color=PALETTE["text"])
    ax.set_yticks(range(3))
    ax.set_yticklabels(cats, fontsize=8.4, color=PALETTE["text"])
    ax.invert_yaxis()
    ax.set_xlim(0, 11400)
    ax.set_title("Why UTC-to-IST matters: 29.9% of post-launch night orders vanished in raw UTC", fontsize=10.6, pad=10)
    ax.set_xlabel("Legacy POS delivered orders misclassified before +05:30 shift")
    clean_axes(ax, "x")
    plt.tight_layout()
    fig.savefig(OUT / "08_utc_shift.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def main():
    setup_style()
    dq = json.loads((ROOT / "outputs" / "data_quality_ledger.json").read_text(encoding="utf-8"))
    ue = json.loads((ROOT / "outputs" / "unit_economics.json").read_text(encoding="utf-8"))
    exp = json.loads((ROOT / "outputs" / "experiment_analysis.json").read_text(encoding="utf-8"))
    halo = json.loads((ROOT / "outputs" / "bonus_day_halo.json").read_text(encoding="utf-8"))
    fc = json.loads((ROOT / "outputs" / "bonus_forecast.json").read_text(encoding="utf-8"))
    sc = json.loads((ROOT / "outputs" / "scenarios.json").read_text(encoding="utf-8"))

    chart_01_dq_waterfall(dq)
    chart_02_margin_waterfall(ue)
    chart_03_city_cm_and_breakeven(ue)
    chart_04_novelty_decay(exp)
    chart_05_hourly_profile(ue)
    chart_06_forecast_and_scenarios(fc, sc)
    chart_07_day_halo(halo)
    chart_08_utc_impact(dq)
    print(f"Generated 8 editorial charts in {OUT}")


if __name__ == "__main__":
    main()
