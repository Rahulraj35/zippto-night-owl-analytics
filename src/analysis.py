"""Statistical analysis engine for M4 Experiment, Bonus 1 Day-Halo & Bonus 2 4-Week Forecast."""
from __future__ import annotations

import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats
import statsmodels.api as sm
import statsmodels.formula.api as smf
from statsmodels.tsa.holtwinters import ExponentialSmoothing

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
OUT_JSON = ROOT / "outputs"
OUT_DATA = ROOT / "data" / "processed"
OUT_JSON.mkdir(parents=True, exist_ok=True)


def welch_ci(a: np.ndarray, b: np.ndarray, alpha: float = 0.05) -> dict:
    """Welch two-sample t-test with difference CI and relative lift (delta method)."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    ma, mb = float(a.mean()), float(b.mean())
    va, vb = float(a.var(ddof=1)), float(b.var(ddof=1))
    na, nb = len(a), len(b)
    diff = ma - mb
    se = np.sqrt(va / na + vb / nb)
    if se == 0:
        return {"mean_treat": ma, "mean_ctrl": mb, "diff": diff, "se": 0.0, "ci_low": diff, "ci_high": diff, "t_stat": 0.0, "p_value": 1.0, "rel_lift_pct": 0.0, "rel_ci_low": 0.0, "rel_ci_high": 0.0}
    df_num = (va / na + vb / nb) ** 2
    df_den = ((va / na) ** 2) / (na - 1) + ((vb / nb) ** 2) / (nb - 1)
    df_w = df_num / df_den
    t_crit = stats.t.ppf(1 - alpha / 2, df_w)
    t_stat = diff / se
    p_val = 2 * stats.t.sf(abs(t_stat), df_w)

    # Delta-method CI for relative lift (ma/mb - 1)
    rel_lift = (diff / mb) * 100.0 if mb != 0 else np.nan
    if mb != 0:
        grad_a = 1.0 / mb
        grad_b = -ma / (mb ** 2)
        se_rel = np.sqrt((grad_a ** 2) * (va / na) + (grad_b ** 2) * (vb / nb)) * 100.0
        rel_low = rel_lift - 1.96 * se_rel
        rel_high = rel_lift + 1.96 * se_rel
    else:
        rel_low = rel_high = np.nan

    return {
        "mean_treat": round(ma, 6),
        "mean_ctrl": round(mb, 6),
        "diff": round(diff, 6),
        "se": round(float(se), 6),
        "ci_low": round(float(diff - t_crit * se), 6),
        "ci_high": round(float(diff + t_crit * se), 6),
        "t_stat": round(float(t_stat), 4),
        "p_value": float(p_val),
        "rel_lift_pct": round(float(rel_lift), 4) if not np.isnan(rel_lift) else None,
        "rel_ci_low": round(float(rel_low), 4) if not np.isnan(rel_low) else None,
        "rel_ci_high": round(float(rel_high), 4) if not np.isnan(rel_high) else None,
    }


def bootstrap_diff_ci(a: np.ndarray, b: np.ndarray, n_boot: int = 1000, seed: int = 42) -> tuple[float, float]:
    """Fast vectorized bootstrap 95% CI for mean(a) - mean(b)."""
    rng = np.random.default_rng(seed)
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    na, nb = len(a), len(b)
    diffs = np.empty(n_boot)
    chunk = 100
    for start in range(0, n_boot, chunk):
        k = min(chunk, n_boot - start)
        idx_a = rng.integers(0, na, size=(k, na))
        idx_b = rng.integers(0, nb, size=(k, nb))
        diffs[start:start + k] = a[idx_a].mean(axis=1) - b[idx_b].mean(axis=1)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return round(float(lo), 6), round(float(hi), 6)


def smd(a: np.ndarray, b: np.ndarray) -> float:
    denom = np.sqrt((np.var(a, ddof=1) + np.var(b, ddof=1)) / 2.0)
    return float((np.mean(a) - np.mean(b)) / denom) if denom > 0 else 0.0


def run_experiment_analysis(con: duckdb.DuckDBPyConnection) -> dict:
    ue = con.execute("SELECT * FROM agg_user_experiment").fetchdf()
    orders_night = con.execute("""
        SELECT * FROM fct_orders_delivered WHERE is_post_launch AND is_night
    """).fetchdf()
    orders_day_post = con.execute("""
        SELECT * FROM fct_orders_delivered WHERE is_post_launch AND NOT is_night
    """).fetchdf()

    treat = ue[ue["experiment_group"] == "free_delivery"]
    ctrl = ue[ue["experiment_group"] == "control"]

    # 1. Sample Ratio Mismatch (SRM) overall & by city
    n_t, n_c = len(treat), len(ctrl)
    chi2_srm, p_srm = stats.chisquare([n_t, n_c], f_exp=[(n_t + n_c) / 2, (n_t + n_c) / 2])
    srm_by_city = []
    for city, g in ue.groupby("city"):
        nt_c = int((g["experiment_group"] == "free_delivery").sum())
        nc_c = int((g["experiment_group"] == "control").sum())
        c2, pv = stats.chisquare([nt_c, nc_c], f_exp=[(nt_c + nc_c) / 2, (nt_c + nc_c) / 2])
        srm_by_city.append({
            "city": city, "free_delivery": nt_c, "control": nc_c,
            "treat_share_pct": round(100.0 * nt_c / (nt_c + nc_c), 3),
            "chi2": round(float(c2), 4), "p_value": round(float(pv), 4), "pass": bool(pv >= 0.01)
        })

    # City-group independence chi-square
    ct_city = pd.crosstab(ue["city"], ue["experiment_group"])
    chi2_city, p_city, _, _ = stats.chi2_contingency(ct_city)

    # 2. Covariate balance (pre-launch!)
    balance = []
    for col, label in [
        ("pre_day_orders", "Pre-launch orders (W1–W8)"),
        ("pre_day_gmv", "Pre-launch GMV (₹)"),
        ("pre_day_cm", "Pre-launch CM (₹)"),
        ("tenure_days_at_launch", "Tenure at launch (days)"),
    ]:
        res = welch_ci(treat[col].values, ctrl[col].values)
        res["metric"] = label
        res["smd"] = round(smd(treat[col].values, ctrl[col].values), 4)
        balance.append(res)

    # 3. Primary & secondary ITT + conditional metrics
    metrics = []
    itt_defs = [
        ("converted_night", "Night conversion (≥1 order)", "proportion"),
        ("post_night_orders", "Night orders / assigned user (Q12)", "count"),
        ("repeat_night", "Repeat night user (≥2 orders, ITT)", "proportion"),
        ("post_night_gmv", "Night GMV / assigned user (₹)", "inr"),
        ("post_night_net_rev", "Night net revenue / assigned user (₹)", "inr"),
        ("post_night_cm", "Night CM / assigned user (₹)", "inr"),
        ("post_night_var_cm", "Night variable CM / assigned user (₹)", "inr"),
        ("post_day_orders", "Day orders / assigned user (W9–W16)", "count"),
        ("post_day_cm", "Day CM / assigned user (₹)", "inr"),
        ("post_total_orders", "Total orders / assigned user (W9–W16)", "count"),
        ("post_total_cm", "Total CM / assigned user (₹)", "inr"),
    ]
    for col, label, kind in itt_defs:
        a = treat[col].astype(float).values
        b = ctrl[col].astype(float).values
        r = welch_ci(a, b)
        r["metric"] = label
        r["level"] = "ITT (42,000 users)"
        r["kind"] = kind
        if col in ("post_night_orders", "post_night_cm", "post_total_cm"):
            bl, bh = bootstrap_diff_ci(a, b, n_boot=1000, seed=42)
            r["boot_ci_low"] = bl
            r["boot_ci_high"] = bh
        if col == "post_night_orders":
            mw_stat, mw_p = stats.mannwhitneyu(a, b, alternative="two-sided")
            r["mann_whitney_p"] = float(mw_p)
            # CUPED using pre_day_orders as pre-experiment covariate
            x = ue["pre_day_orders"].astype(float).values
            y = ue["post_night_orders"].astype(float).values
            theta = np.cov(y, x)[0, 1] / np.var(x, ddof=1)
            y_cuped = y - theta * (x - x.mean())
            is_t = (ue["experiment_group"] == "free_delivery").values
            cuped_res = welch_ci(y_cuped[is_t], y_cuped[~is_t])
            cuped_res["theta"] = round(float(theta), 6)
            cuped_res["var_reduction_pct"] = round(float((1 - np.var(y_cuped) / np.var(y)) * 100), 2)
            cuped = cuped_res
        metrics.append(r)

    # Conditional night order-level & converter-level metrics (WARN: potential selection bias!)
    nt_ord = orders_night[orders_night["experiment_group"] == "free_delivery"]
    nc_ord = orders_night[orders_night["experiment_group"] == "control"]
    cond_metrics = []
    for col, label, kind in [
        ("gmv", "AOV / GMV per night order (₹)", "inr"),
        ("discount", "Discount per night order (₹)", "inr"),
        ("delivery_fee", "Delivery fee per night order (₹)", "inr"),
        ("net_revenue", "Net revenue per night order (₹)", "inr"),
        ("variable_cm", "Variable CM per night order (₹)", "inr"),
        ("contribution_margin", "CM per night order (₹)", "inr"),
        ("cm_refund_gm_adj", "CM per night order, 22% refund adj (₹)", "inr"),
        ("is_on_time", "On-time % (15m SLA)", "proportion"),
        ("refund_gmv", "Refund GMV per night order (₹)", "inr"),
    ]:
        r = welch_ci(nt_ord[col].astype(float).values, nc_ord[col].astype(float).values)
        r["metric"] = label
        r["level"] = "Order-level (conditional)"
        r["kind"] = kind
        cond_metrics.append(r)

    # Conditional repeat rate & orders per converter
    conv_t = treat[treat["post_night_orders"] >= 1]
    conv_c = ctrl[ctrl["post_night_orders"] >= 1]
    cond_user = [
        {**welch_ci(conv_t["post_night_orders"].values, conv_c["post_night_orders"].values),
         "metric": "Night orders per night converter", "level": "Converter-level (conditional)", "kind": "count"},
        {**welch_ci((conv_t["post_night_orders"] >= 2).astype(float).values, (conv_c["post_night_orders"] >= 2).astype(float).values),
         "metric": "Repeat rate among night converters (≥2)", "level": "Converter-level (conditional)", "kind": "proportion"},
    ]

    # 4. Power & Minimum Detectable Effect (MDE) for 80% power, alpha=0.05
    p_ctrl = float(ctrl["converted_night"].mean())
    m_ctrl = float(ctrl["post_night_orders"].mean())
    sd_ctrl = float(ctrl["post_night_orders"].std(ddof=1))
    z_eff = stats.norm.ppf(0.975) + stats.norm.ppf(0.80)
    mde_opu_abs = z_eff * sd_ctrl * np.sqrt(1 / n_t + 1 / n_c)
    mde_opu_rel = 100.0 * mde_opu_abs / m_ctrl
    mde_conv_abs = z_eff * np.sqrt(p_ctrl * (1 - p_ctrl) * (1 / n_t + 1 / n_c))

    # 5. Weekly novelty effect analysis (W9–W16)
    weekly = con.execute("""
        WITH wk AS (
            SELECT
                o.week_num,
                o.customer_id,
                COUNT(*) AS n_ord,
                SUM(o.gmv) AS gmv,
                SUM(o.contribution_margin) AS cm
            FROM fct_orders_delivered o
            WHERE o.is_post_launch AND o.is_night
            GROUP BY 1, 2
        )
        SELECT
            w.week_num,
            e.customer_id,
            e.experiment_group,
            COALESCE(wk.n_ord, 0) AS n_ord,
            COALESCE(wk.gmv, 0.0) AS gmv,
            COALESCE(wk.cm, 0.0) AS cm
        FROM (SELECT UNNEST(range(9, 17)) AS week_num) w
        CROSS JOIN dim_experiment e
        LEFT JOIN wk ON e.customer_id = wk.customer_id AND w.week_num = wk.week_num
    """).fetchdf()

    weekly_rows = []
    for wk_num in range(9, 17):
        sub = weekly[weekly["week_num"] == wk_num]
        st = sub[sub["experiment_group"] == "free_delivery"]
        sc = sub[sub["experiment_group"] == "control"]
        opu = welch_ci(st["n_ord"].values, sc["n_ord"].values)
        conv = welch_ci((st["n_ord"] >= 1).astype(float).values, (sc["n_ord"] >= 1).astype(float).values)
        cm_u = welch_ci(st["cm"].values, sc["cm"].values)
        o_wk_t = orders_night[(orders_night["week_num"] == wk_num) & (orders_night["experiment_group"] == "free_delivery")]
        o_wk_c = orders_night[(orders_night["week_num"] == wk_num) & (orders_night["experiment_group"] == "control")]
        weekly_rows.append({
            "week_num": wk_num,
            "week_label": f"W{wk_num}",
            "treat_orders": int(st["n_ord"].sum()),
            "ctrl_orders": int(sc["n_ord"].sum()),
            "treat_opu": opu["mean_treat"],
            "ctrl_opu": opu["mean_ctrl"],
            "opu_diff": opu["diff"],
            "opu_ci_low": opu["ci_low"],
            "opu_ci_high": opu["ci_high"],
            "opu_lift_pct": opu["rel_lift_pct"],
            "opu_lift_ci_low": opu["rel_ci_low"],
            "opu_lift_ci_high": opu["rel_ci_high"],
            "opu_p_value": opu["p_value"],
            "treat_conv_pct": round(conv["mean_treat"] * 100, 3),
            "ctrl_conv_pct": round(conv["mean_ctrl"] * 100, 3),
            "treat_aov": round(float(o_wk_t["gmv"].mean()), 2),
            "ctrl_aov": round(float(o_wk_c["gmv"].mean()), 2),
            "treat_cm_per_order": round(float(o_wk_t["contribution_margin"].mean()), 2),
            "ctrl_cm_per_order": round(float(o_wk_c["contribution_margin"].mean()), 2),
            "treat_cm_per_user": cm_u["mean_treat"],
            "ctrl_cm_per_user": cm_u["mean_ctrl"],
            "cm_user_diff": cm_u["diff"],
        })

    # Formal novelty decay regression: n_ord ~ treat + week_c + treat:week_c (clustered by customer_id!)
    weekly["treat"] = (weekly["experiment_group"] == "free_delivery").astype(int)
    weekly["week_c"] = weekly["week_num"] - 9
    nov_model = smf.ols("n_ord ~ treat * week_c", data=weekly).fit(
        cov_type="cluster", cov_kwds={"groups": weekly["customer_id"]}
    )
    # Also Early (W9–10) vs Mid (W11–13) vs Late (W14–16) vs Final (W16)
    periods = []
    for label, wks in [("Launch (W9–W10)", [9, 10]), ("Mid (W11–W13)", [11, 12, 13]), ("Late (W14–W16)", [14, 15, 16]), ("Final (W16)", [16])]:
        p_sub = weekly[weekly["week_num"].isin(wks)].groupby(["customer_id", "experiment_group"], as_index=False)["n_ord"].sum()
        # normalize to per-user-per-week
        n_w = len(wks)
        pt = p_sub[p_sub["experiment_group"] == "free_delivery"]["n_ord"].values / n_w
        pc = p_sub[p_sub["experiment_group"] == "control"]["n_ord"].values / n_w
        rr = welch_ci(pt, pc)
        rr["period"] = label
        periods.append(rr)

    # 6. City-level heterogeneous treatment effect
    city_hte = []
    for city, g in ue.groupby("city"):
        gt = g[g["experiment_group"] == "free_delivery"]
        gc = g[g["experiment_group"] == "control"]
        opu_c = welch_ci(gt["post_night_orders"].values, gc["post_night_orders"].values)
        cm_c = welch_ci(gt["post_night_cm"].values, gc["post_night_cm"].values)
        city_hte.append({
            "city": city,
            "users_treat": len(gt),
            "users_ctrl": len(gc),
            "treat_opu": opu_c["mean_treat"],
            "ctrl_opu": opu_c["mean_ctrl"],
            "lift_pct": opu_c["rel_lift_pct"],
            "lift_ci_low": opu_c["rel_ci_low"],
            "lift_ci_high": opu_c["rel_ci_high"],
            "p_value": opu_c["p_value"],
            "cm_user_diff": cm_c["diff"],
            "cm_user_p": cm_c["p_value"],
        })

    # 7. Check whether night conversion differs in day-order baseline (sanity check on randomization & conversion composition)
    pre_by_night_grp = (
        ue.groupby(["experiment_group", ue["post_night_orders"] >= 1])["pre_day_orders"]
        .agg(["count", "mean"])
        .reset_index()
        .rename(columns={"post_night_orders": "converted_night"})
    )
    # Check free delivery cancellation rate vs control cancellation rate (night)
    canc_night = con.execute("""
        SELECT experiment_group, COUNT(*) AS cancelled_orders
        FROM fct_orders_cancelled
        WHERE is_post_launch AND is_night
        GROUP BY 1
    """).fetchdf().set_index("experiment_group")["cancelled_orders"].to_dict()
    deliv_night_cnt = orders_night.groupby("experiment_group").size().to_dict()
    cancel_rates = {}
    for g in ["free_delivery", "control"]:
        c_n = int(canc_night.get(g, 0))
        d_n = int(deliv_night_cnt.get(g, 0))
        cancel_rates[g] = {"cancelled": c_n, "delivered": d_n, "cancel_rate_pct": round(100.0 * c_n / (c_n + d_n), 2)}

    # Incremental cost of free delivery
    total_fee_waived = float(len(nt_ord) * 25.0)
    ctrl_opu_val = float(ctrl["post_night_orders"].mean())
    expected_treat_orders_at_ctrl = ctrl_opu_val * len(treat)
    incremental_orders = len(nt_ord) - expected_treat_orders_at_ctrl
    # Check pure variable CM impact ignoring fixed store cost (which stays fixed either way!)
    treat_var_cm = float(nt_ord["variable_cm"].sum())
    ctrl_var_cm_scaled = float(nc_ord["variable_cm"].sum()) * (len(treat) / len(ctrl))
    incremental_var_cm = treat_var_cm - ctrl_var_cm_scaled

    return {
        "sample_sizes": {
            "total": int(n_t + n_c),
            "free_delivery": int(n_t),
            "control": int(n_c),
            "treat_share_pct": round(100.0 * n_t / (n_t + n_c), 3),
        },
        "srm": {
            "chi2": round(float(chi2_srm), 4),
            "p_value": round(float(p_srm), 4),
            "pass": bool(p_srm >= 0.01),
            "city_independence_chi2": round(float(chi2_city), 4),
            "city_independence_p": round(float(p_city), 4),
            "by_city": srm_by_city,
        },
        "covariate_balance": balance,
        "itt_metrics": metrics,
        "cuped_night_orders_per_user": cuped,
        "conditional_order_metrics": cond_metrics,
        "conditional_converter_metrics": cond_user,
        "power_mde": {
            "alpha": 0.05,
            "power": 0.80,
            "mde_orders_per_user_abs": round(float(mde_opu_abs), 4),
            "mde_orders_per_user_rel_pct": round(float(mde_opu_rel), 2),
            "mde_conversion_pp": round(float(mde_conv_abs * 100), 2),
        },
        "weekly_novelty": weekly_rows,
        "novelty_regression": {
            "intercept": round(float(nov_model.params["Intercept"]), 6),
            "treat_week9_effect": round(float(nov_model.params["treat"]), 6),
            "treat_week9_p": float(nov_model.pvalues["treat"]),
            "week_slope_control": round(float(nov_model.params["week_c"]), 6),
            "week_slope_control_p": float(nov_model.pvalues["week_c"]),
            "interaction_treat_x_week": round(float(nov_model.params["treat:week_c"]), 6),
            "interaction_se": round(float(nov_model.bse["treat:week_c"]), 6),
            "interaction_p_value": float(nov_model.pvalues["treat:week_c"]),
            "implied_breakeven_zero_week": round(float(9 - nov_model.params["treat"] / nov_model.params["treat:week_c"]), 2),
        },
        "period_decay": periods,
        "city_hte": city_hte,
        "cancellation_rates_night": cancel_rates,
        "pre_by_night_grp": pre_by_night_grp.to_dict(orient="records"),
        "economics_of_experiment": {
            "total_delivery_fee_waived_inr": round(total_fee_waived, 2),
            "expected_orders_at_control_rate": round(expected_treat_orders_at_ctrl, 1),
            "incremental_night_orders": round(incremental_orders, 1),
            "treat_total_variable_cm_inr": round(treat_var_cm, 2),
            "ctrl_scaled_variable_cm_inr": round(ctrl_var_cm_scaled, 2),
            "incremental_variable_cm_inr": round(incremental_var_cm, 2),
            "subsidy_cost_per_incremental_order_inr": round(total_fee_waived / incremental_orders, 2) if incremental_orders > 0 else None,
        },
    }


def run_day_halo_bonus(con: duckdb.DuckDBPyConnection) -> dict:
    """Bonus 1: Do night users order more during the day too? (Naive + DiD + Causal RCT ITT!)"""
    ue = con.execute("SELECT * FROM agg_user_experiment").fetchdf()
    ue["is_night_user"] = (ue["post_night_orders"] >= 1).astype(int)
    ue["day_order_delta"] = ue["post_day_orders"] - ue["pre_day_orders"]
    ue["day_gmv_delta"] = ue["post_day_gmv"] - ue["pre_day_gmv"]
    ue["day_cm_delta"] = ue["post_day_cm"] - ue["pre_day_cm"]
    ue["treat"] = (ue["experiment_group"] == "free_delivery").astype(int)

    nu = ue[ue["is_night_user"] == 1]
    nnu = ue[ue["is_night_user"] == 0]

    # 1. Naive cross-sectional post-launch comparison (CONFOUNDED by selection!)
    naive_post = welch_ci(nu["post_day_orders"].values, nnu["post_day_orders"].values)
    # 2. Pre-launch baseline gap (proves selection bias!)
    pre_gap = welch_ci(nu["pre_day_orders"].values, nnu["pre_day_orders"].values)
    # 3. Difference-in-Differences (post_day - pre_day) comparing night users vs non-night users
    did_raw = welch_ci(nu["day_order_delta"].values, nnu["day_order_delta"].values)
    did_gmv = welch_ci(nu["day_gmv_delta"].values, nnu["day_gmv_delta"].values)
    did_cm = welch_ci(nu["day_cm_delta"].values, nnu["day_cm_delta"].values)

    # 4. Controlled DiD OLS regression (city + tenure + experiment group + pre_day_orders)
    m_did = smf.ols(
        "day_order_delta ~ is_night_user + C(city) + tenure_days_at_launch + treat",
        data=ue
    ).fit(cov_type="HC3")

    # 5. Controlled post_day regression adjusting for pre_day_orders (ANCOVA)
    m_ancova = smf.ols(
        "post_day_orders ~ is_night_user + pre_day_orders + C(city) + tenure_days_at_launch + treat",
        data=ue
    ).fit(cov_type="HC3")

    # 6. Causal RCT check: Did random assignment to free_delivery (which raised night orders)
    #    raise day orders change (day_order_delta)?
    tr = ue[ue["treat"] == 1]
    ct = ue[ue["treat"] == 0]
    rct_day_delta = welch_ci(tr["day_order_delta"].values, ct["day_order_delta"].values)
    rct_day_post = welch_ci(tr["post_day_orders"].values, ct["post_day_orders"].values)
    rct_day_cm_delta = welch_ci(tr["day_cm_delta"].values, ct["day_cm_delta"].values)

    # 7. Dose-response (0, 1, 2, 3, 4+ night orders)
    def bucket(n):
        if n == 0:
            return "0 night orders"
        if n == 1:
            return "1 night order"
        if n == 2:
            return "2 night orders"
        if n == 3:
            return "3 night orders"
        return "4+ night orders"

    ue["night_bucket"] = ue["post_night_orders"].map(bucket)
    order_b = ["0 night orders", "1 night order", "2 night orders", "3 night orders", "4+ night orders"]
    dose = (
        ue.groupby("night_bucket")
        .agg(
            users=("customer_id", "count"),
            avg_pre_day_orders=("pre_day_orders", "mean"),
            avg_post_day_orders=("post_day_orders", "mean"),
            avg_delta_day_orders=("day_order_delta", "mean"),
            avg_pre_day_gmv=("pre_day_gmv", "mean"),
            avg_post_day_gmv=("post_day_gmv", "mean"),
            avg_post_day_cm=("post_day_cm", "mean"),
            avg_post_night_cm=("post_night_cm", "mean"),
        )
        .reindex(order_b)
        .reset_index()
    )

    # 8. Also check exact weekly day orders trend for future night users vs non-night users (parallel trends!)
    wk_day = con.execute("""
        WITH night_flag AS (
            SELECT customer_id,
                   MAX(CASE WHEN is_post_launch AND is_night THEN 1 ELSE 0 END) AS is_night_user
            FROM fct_orders_delivered
            GROUP BY 1
        ),
        grp_sizes AS (
            SELECT COALESCE(nf.is_night_user, 0) AS is_night_user, COUNT(*) AS users
            FROM dim_customers c
            LEFT JOIN night_flag nf USING (customer_id)
            GROUP BY 1
        ),
        wk_orders AS (
            SELECT
                o.week_num,
                COALESCE(nf.is_night_user, 0) AS is_night_user,
                COUNT(*) AS day_orders
            FROM fct_orders_delivered o
            LEFT JOIN night_flag nf USING (customer_id)
            WHERE NOT o.is_night
            GROUP BY 1, 2
        )
        SELECT
            w.week_num,
            w.is_night_user,
            w.day_orders,
            g.users,
            ROUND(1.0 * w.day_orders / g.users, 4) AS day_orders_per_user
        FROM wk_orders w
        JOIN grp_sizes g USING (is_night_user)
        ORDER BY w.week_num, w.is_night_user
    """).fetchdf()

    # Parallel trends check in pre-launch (W1-W8)
    pt_pre = wk_day[wk_day["week_num"] <= 8].copy()
    pt_fit = smf.ols("day_orders_per_user ~ is_night_user * week_num", data=pt_pre).fit()

    return {
        "counts": {
            "night_users": int(len(nu)),
            "non_night_users": int(len(nnu)),
        },
        "naive_post_day_orders": naive_post,
        "pre_launch_baseline_gap": pre_gap,
        "did_day_orders": did_raw,
        "did_day_gmv": did_gmv,
        "did_day_cm": did_cm,
        "did_ols_coef": round(float(m_did.params["is_night_user"]), 4),
        "did_ols_se": round(float(m_did.bse["is_night_user"]), 4),
        "did_ols_p": float(m_did.pvalues["is_night_user"]),
        "ancova_coef": round(float(m_ancova.params["is_night_user"]), 4),
        "ancova_se": round(float(m_ancova.bse["is_night_user"]), 4),
        "ancova_p": float(m_ancova.pvalues["is_night_user"]),
        "rct_causal_day_order_delta": rct_day_delta,
        "rct_causal_day_post_orders": rct_day_post,
        "rct_causal_day_cm_delta": rct_day_cm_delta,
        "parallel_trends_pre_interaction": round(float(pt_fit.params["is_night_user:week_num"]), 5),
        "parallel_trends_pre_p": float(pt_fit.pvalues["is_night_user:week_num"]),
        "dose_response": dose.round(4).to_dict(orient="records"),
        "weekly_day_orders_per_user": wk_day.to_dict(orient="records"),
    }


def run_forecast_bonus(con: duckdb.DuckDBPyConnection) -> dict:
    """Bonus 2: 4-week night demand forecast (Weeks 17–20: 23 Nov – 20 Dec 2026)."""
    daily = con.execute("""
        SELECT
            order_date_ist AS ds,
            COUNT(*) AS y,
            SUM(gmv) AS gmv,
            SUM(contribution_margin) AS cm,
            SUM(CASE WHEN experiment_group = 'free_delivery' THEN 1 ELSE 0 END) AS y_free_deliv,
            SUM(CASE WHEN experiment_group = 'control' THEN 1 ELSE 0 END) AS y_control
        FROM fct_orders_delivered
        WHERE is_post_launch AND is_night
        GROUP BY 1
        ORDER BY 1
    """).fetchdf()
    daily["ds"] = pd.to_datetime(daily["ds"])
    daily = daily.set_index("ds").asfreq("D")
    daily["dow"] = daily.index.dayofweek
    daily["t"] = np.arange(len(daily))
    daily["is_launch_bump"] = (daily["t"] < 14).astype(int)  # W9-W10 novelty phase

    # Holdout backtest: train first 42 days (W9-W14), validate last 14 days (W15-W16)
    h = 14
    train = daily.iloc[:-h].copy()
    test = daily.iloc[-h:].copy()

    def eval_metrics(actual, pred):
        actual = np.asarray(actual, dtype=float)
        pred = np.asarray(pred, dtype=float)
        mae = float(np.mean(np.abs(actual - pred)))
        rmse = float(np.sqrt(np.mean((actual - pred) ** 2)))
        mape = float(np.mean(np.abs((actual - pred) / actual)) * 100.0)
        return {"mae": round(mae, 2), "rmse": round(rmse, 2), "mape_pct": round(mape, 2)}

    # Model 1: Seasonal Naive (repeat last 7 days twice)
    sn_pred = np.tile(train["y"].values[-7:], 2)
    m1_scores = eval_metrics(test["y"].values, sn_pred)

    # Model 2: Holt-Winters Damped Additive Trend + Weekly Seasonality
    hw_fit = ExponentialSmoothing(
        train["y"], trend="add", damped_trend=True, seasonal="add", seasonal_periods=7
    ).fit(optimized=True)
    hw_pred = hw_fit.forecast(h).values
    m2_scores = eval_metrics(test["y"].values, hw_pred)

    # Model 3: Interpretable OLS (trend + day-of-week + launch novelty bump)
    ols_bt = smf.ols("y ~ t + C(dow) + is_launch_bump", data=train).fit()
    ols_pred = ols_bt.predict(test).values
    m3_scores = eval_metrics(test["y"].values, ols_pred)

    # Model 4: Steady-state DOW mean + linear post-novelty trend (excluding W9-W10 spike)
    train_ss = train[train["t"] >= 14].copy()
    ols_ss_bt = smf.ols("y ~ t + C(dow)", data=train_ss).fit()
    ols_ss_pred = ols_ss_bt.predict(test).values
    m4_scores = eval_metrics(test["y"].values, ols_ss_pred)

    leaderboard = [
        {"model": "Seasonal Naive (lag-7)", **m1_scores},
        {"model": "Holt-Winters (damped + weekly)", **m2_scores},
        {"model": "OLS (trend + DOW + W9–10 bump)", **m3_scores},
        {"model": "Post-Novelty OLS (W11+ trend + DOW)", **m4_scores},
    ]
    best_model_name = min(leaderboard, key=lambda x: x["mae"])["model"]

    # Refit winning model + Holt-Winters for comparison on all 56 days -> forecast 28 days (W17-W20)
    future_dates = pd.date_range(daily.index.max() + pd.Timedelta(days=1), periods=28, freq="D")
    future_df = pd.DataFrame({"ds": future_dates})
    future_df["dow"] = future_df["ds"].dt.dayofweek
    future_df["t"] = np.arange(len(daily), len(daily) + 28)
    future_df["is_launch_bump"] = 0

    # Refit Holt-Winters full
    hw_full = ExponentialSmoothing(
        daily["y"], trend="add", damped_trend=True, seasonal="add", seasonal_periods=7
    ).fit(optimized=True)
    hw_fc = hw_full.forecast(28).values
    resid_sd_hw = float(np.std(daily["y"].values - hw_full.fittedvalues.values, ddof=1))

    # Refit OLS full (trend + DOW + launch bump)
    ols_full = smf.ols("y ~ t + C(dow) + is_launch_bump", data=daily).fit()
    ols_pred_obj = ols_full.get_prediction(future_df).summary_frame(alpha=0.05)
    ols_pred_80 = ols_full.get_prediction(future_df).summary_frame(alpha=0.20)

    # Refit post-novelty OLS full
    ss_full = daily[daily["t"] >= 14].copy()
    ss_ols = smf.ols("y ~ t + C(dow)", data=ss_full).fit()
    ss_pred_95 = ss_ols.get_prediction(future_df).summary_frame(alpha=0.05)
    ss_pred_80 = ss_ols.get_prediction(future_df).summary_frame(alpha=0.20)

    # Use actual winning model for primary forecast!
    if best_model_name == "OLS (trend + DOW + W9–10 bump)":
        fc_mean = ols_pred_obj["mean"].values
        lo95, hi95 = ols_pred_obj["obs_ci_lower"].values, ols_pred_obj["obs_ci_upper"].values
        lo80, hi80 = ols_pred_80["obs_ci_lower"].values, ols_pred_80["obs_ci_upper"].values
        trend_slope = float(ols_full.params["t"])
        trend_p = float(ols_full.pvalues["t"])
    elif best_model_name == "Post-Novelty OLS (W11+ trend + DOW)":
        fc_mean = ss_pred_95["mean"].values
        lo95, hi95 = ss_pred_95["obs_ci_lower"].values, ss_pred_95["obs_ci_upper"].values
        lo80, hi80 = ss_pred_80["obs_ci_lower"].values, ss_pred_80["obs_ci_upper"].values
        trend_slope = float(ss_ols.params["t"])
        trend_p = float(ss_ols.pvalues["t"])
    elif best_model_name == "Holt-Winters (damped + weekly)":
        steps = np.arange(1, 29)
        fc_mean = hw_fc
        # expanding uncertainty band (conservative)
        sigma = resid_sd_hw * np.sqrt(1 + 0.03 * steps)
        lo95, hi95 = fc_mean - 1.96 * sigma, fc_mean + 1.96 * sigma
        lo80, hi80 = fc_mean - 1.2816 * sigma, fc_mean + 1.2816 * sigma
        trend_slope = float((fc_mean[-1] - fc_mean[0]) / 27.0)
        trend_p = None
    else:
        fc_mean = np.tile(daily["y"].values[-7:], 4)
        resid_sd_sn = float(np.std(daily["y"].values[7:] - daily["y"].values[:-7], ddof=1))
        lo95, hi95 = fc_mean - 1.96 * resid_sd_sn, fc_mean + 1.96 * resid_sd_sn
        lo80, hi80 = fc_mean - 1.2816 * resid_sd_sn, fc_mean + 1.2816 * resid_sd_sn
        trend_slope = 0.0
        trend_p = None

    # Build combined actual + forecast table
    hist_rows = []
    for dt, row in daily.iterrows():
        wk_n = int((dt - pd.Timestamp("2026-08-03")).days // 7) + 1
        hist_rows.append({
            "date": dt.strftime("%Y-%m-%d"),
            "week_num": wk_n,
            "kind": "actual",
            "orders": float(row["y"]),
            "lo80": None, "hi80": None, "lo95": None, "hi95": None,
            "free_delivery": float(row["y_free_deliv"]),
            "control": float(row["y_control"]),
        })

    fc_rows = []
    for i, dt in enumerate(future_dates):
        wk_n = int((dt - pd.Timestamp("2026-08-03")).days // 7) + 1
        fc_rows.append({
            "date": dt.strftime("%Y-%m-%d"),
            "week_num": wk_n,
            "kind": "forecast",
            "orders": round(float(fc_mean[i]), 1),
            "lo80": round(float(max(0, lo80[i])), 1),
            "hi80": round(float(hi80[i]), 1),
            "lo95": round(float(max(0, lo95[i])), 1),
            "hi95": round(float(hi95[i]), 1),
            "free_delivery": None, "control": None,
        })

    # Weekly forecast rollup + implied cash burn at steady-state CM/order (W14–W16 avg)
    recent_cm = con.execute("""
        SELECT
            AVG(variable_cm) AS avg_var_cm,
            AVG(contribution_margin) AS avg_cm
        FROM fct_orders_delivered
        WHERE is_post_launch AND is_night AND week_num >= 14
    """).fetchone()
    avg_var_cm_recent = float(recent_cm[0])
    total_fc_orders = float(np.sum(fc_mean))
    total_fc_lo95 = float(np.sum(np.maximum(0, lo95)))
    total_fc_hi95 = float(np.sum(hi95))
    fixed_store_cost_28d = 16 * 28 * 2300.0
    projected_cm_status_quo = total_fc_orders * avg_var_cm_recent - fixed_store_cost_28d

    # City-share forecast using W13-W16 steady-state mix
    city_shares = con.execute("""
        SELECT city,
               COUNT(*) AS n,
               AVG(variable_cm) AS avg_var_cm,
               AVG(delivery_fee) AS avg_fee
        FROM fct_orders_delivered
        WHERE is_post_launch AND is_night AND week_num >= 13
        GROUP BY 1
        ORDER BY 2 DESC
    """).fetchdf()
    city_shares["share"] = city_shares["n"] / city_shares["n"].sum()
    city_fc = []
    for _, r in city_shares.iterrows():
        c_ord = total_fc_orders * r["share"]
        c_fixed = 4 * 28 * 2300.0
        c_cm_sq = c_ord * r["avg_var_cm"] - c_fixed
        # Scenario: end free delivery (all orders pay ₹25 fee instead of mix)
        fee_uplift_per_ord = 25.0 - float(r["avg_fee"])
        c_cm_no_free = c_ord * (r["avg_var_cm"] + fee_uplift_per_ord) - c_fixed
        city_fc.append({
            "city": r["city"],
            "share_pct": round(float(r["share"] * 100), 2),
            "fc_orders_4w": round(float(c_ord), 0),
            "fc_orders_per_store_night": round(float(c_ord / (4 * 28)), 2),
            "projected_cm_status_quo": round(float(c_cm_sq), 0),
            "projected_cm_end_free_deliv": round(float(c_cm_no_free), 0),
        })

    # Holdout chart series
    bt_rows = []
    for i, (dt, row) in enumerate(test.iterrows()):
        bt_rows.append({
            "date": dt.strftime("%Y-%m-%d"),
            "actual": float(row["y"]),
            "seasonal_naive": round(float(sn_pred[i]), 1),
            "holt_winters": round(float(hw_pred[i]), 1),
            "ols_full": round(float(ols_pred[i]), 1),
            "ols_post_novelty": round(float(ols_ss_pred[i]), 1),
        })

    # Save forecast parquet for Streamlit
    fc_df_all = pd.DataFrame(hist_rows + fc_rows)
    fc_df_all.to_parquet(OUT_DATA / "night_forecast.parquet", index=False)

    # Weekly rollup of forecast
    fc_weekly = (
        pd.DataFrame(fc_rows)
        .groupby("week_num", as_index=False)
        .agg(orders=("orders", "sum"), lo95=("lo95", "sum"), hi95=("hi95", "sum"), lo80=("lo80", "sum"), hi80=("hi80", "sum"))
    )
    fc_weekly["week_label"] = fc_weekly["week_num"].apply(lambda w: f"W{w}")
    fc_weekly["fixed_store_cost"] = 16 * 7 * 2300.0
    fc_weekly["projected_cm"] = fc_weekly["orders"] * avg_var_cm_recent - fc_weekly["fixed_store_cost"]

    return {
        "selected_model": best_model_name,
        "leaderboard": leaderboard,
        "horizon_days": 28,
        "forecast_start": future_dates[0].strftime("%Y-%m-%d"),
        "forecast_end": future_dates[-1].strftime("%Y-%m-%d"),
        "trend_slope_orders_per_day": round(trend_slope, 3),
        "trend_p_value": round(trend_p, 4) if trend_p is not None else None,
        "total_forecast_orders_4w": round(total_fc_orders, 0),
        "total_forecast_lo95_4w": round(total_fc_lo95, 0),
        "total_forecast_hi95_4w": round(total_fc_hi95, 0),
        "avg_daily_forecast_orders": round(total_fc_orders / 28.0, 1),
        "recent_avg_var_cm_per_order": round(avg_var_cm_recent, 2),
        "fixed_store_cost_4w": round(fixed_store_cost_28d, 0),
        "projected_cm_status_quo_4w": round(projected_cm_status_quo, 0),
        "city_forecast_4w": city_fc,
        "weekly_forecast": fc_weekly.round(1).to_dict(orient="records"),
        "backtest_series": bt_rows,
        "daily_history_and_forecast": hist_rows + fc_rows,
    }


def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    exp = run_experiment_analysis(con)
    halo = run_day_halo_bonus(con)
    fc = run_forecast_bonus(con)
    con.close()

    (OUT_JSON / "experiment_analysis.json").write_text(json.dumps(exp, indent=2, default=str), encoding="utf-8")
    (OUT_JSON / "bonus_day_halo.json").write_text(json.dumps(halo, indent=2, default=str), encoding="utf-8")
    (OUT_JSON / "bonus_forecast.json").write_text(json.dumps(fc, indent=2, default=str), encoding="utf-8")

    print("=== STATISTICAL ANALYSIS COMPLETE ===")
    print(f"SRM pass: {exp['srm']['pass']} (chi2={exp['srm']['chi2']}, p={exp['srm']['p_value']})")
    print("Novelty regression treat x week:", exp["novelty_regression"])
    print("\nWeekly lift:")
    for r in exp["weekly_novelty"]:
        print(f"  {r['week_label']}: treat={r['treat_opu']:.4f}, ctrl={r['ctrl_opu']:.4f}, lift={r['opu_lift_pct']:+.2f}%, p={r['opu_p_value']:.4g}, treat_cm/u={r['treat_cm_per_user']:+.2f}, ctrl_cm/u={r['ctrl_cm_per_user']:+.2f}")
    print("\nEconomics of experiment:", exp["economics_of_experiment"])
    print("\nBonus 1 Day Halo:")
    print(f"  Naive post diff: {halo['naive_post_day_orders']['diff']:+.3f} (p={halo['naive_post_day_orders']['p_value']:.3g})")
    print(f"  Pre-launch gap : {halo['pre_launch_baseline_gap']['diff']:+.3f} (p={halo['pre_launch_baseline_gap']['p_value']:.3g})")
    print(f"  Raw DiD delta  : {halo['did_day_orders']['diff']:+.3f} (p={halo['did_day_orders']['p_value']:.3g})")
    print(f"  OLS DiD coef   : {halo['did_ols_coef']:+.4f} (SE={halo['did_ols_se']:.4f}, p={halo['did_ols_p']:.3g})")
    print(f"  RCT causal day : {halo['rct_causal_day_order_delta']['diff']:+.4f} (p={halo['rct_causal_day_order_delta']['p_value']:.3g})")
    print("\nBonus 2 Forecast:")
    print(f"  Selected model : {fc['selected_model']}")
    print("  Leaderboard    :", fc["leaderboard"])
    print(f"  4-week total   : {fc['total_forecast_orders_4w']:,.0f} (95% CI: {fc['total_forecast_lo95_4w']:,.0f} – {fc['total_forecast_hi95_4w']:,.0f})")
    print(f"  Projected CM SQ: ₹{fc['projected_cm_status_quo_4w']:+,.0f}")


if __name__ == "__main__":
    main()
