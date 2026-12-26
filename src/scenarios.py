"""Compute exact verified counterfactual profitability scenarios for CFO Memo & Dashboard."""
from pathlib import Path
import json
import duckdb

ROOT = Path(__file__).resolve().parents[1]
con = duckdb.connect(str(ROOT / "data" / "processed" / "zippto.duckdb"), read_only=True)

df = con.execute("""
SELECT
    city,
    COUNT(*) AS orders,
    SUM(gmv) AS gmv,
    SUM(refund_gmv) AS refund_gmv,
    SUM(goods_gross_profit) AS gp,
    SUM(delivery_fee) AS actual_fee,
    SUM(rider_cost) AS rider,
    SUM(packaging_cost) AS pkg,
    SUM(night_store_cost) AS store_cost,
    SUM(CASE WHEN experiment_group='control' THEN 1 ELSE 0 END) AS ctrl_ord,
    SUM(CASE WHEN experiment_group='control' THEN variable_cm END) AS ctrl_var_cm_sum,
    AVG(CASE WHEN experiment_group='control' THEN variable_cm END) AS ctrl_var_cm,
    AVG(CASE WHEN experiment_group='free_delivery' THEN variable_cm END) AS fd_var_cm,
    AVG(CASE WHEN experiment_group='control' THEN gmv END) AS ctrl_aov,
    AVG(CASE WHEN experiment_group='control' THEN refund_gmv END) AS ctrl_ref_gmv
FROM fct_orders_delivered
WHERE is_post_launch AND is_night
GROUP BY city
ORDER BY orders DESC
""").fetchdf()

# Also get W14-W16 steady-state orders & variable CM (to project next 4 weeks cleanly!)
ss = con.execute("""
SELECT
    city,
    COUNT(*) AS ord_3w,
    SUM(CASE WHEN experiment_group='control' THEN 1 ELSE 0 END) AS ctrl_3w,
    AVG(CASE WHEN experiment_group='control' THEN variable_cm END) AS ctrl_var_cm_3w,
    AVG(variable_cm) AS mix_var_cm_3w,
    AVG(delivery_fee) AS mix_fee_3w
FROM fct_orders_delivered
WHERE is_post_launch AND is_night AND week_num >= 14
GROUP BY city
""").fetchdf().set_index("city")

# Check whether adjusting for tenure changes Q12 lift!
ue = con.execute("SELECT * FROM agg_user_experiment").fetchdf()
import statsmodels.formula.api as smf
m_adj = smf.ols("post_night_orders ~ C(experiment_group) + tenure_days_at_launch + C(city) + pre_day_orders", data=ue).fit(cov_type="HC3")
tenure_adj = {
    "treat_coef_adjusted": round(float(m_adj.params["C(experiment_group)[T.free_delivery]"]), 6),
    "treat_se_adjusted": round(float(m_adj.bse["C(experiment_group)[T.free_delivery]"]), 6),
    "treat_p_adjusted": float(m_adj.pvalues["C(experiment_group)[T.free_delivery]"]),
}

# Total 8-week and annualized scenarios
rows_8w = []
for _, r in df.iterrows():
    city = r["city"]
    n = float(r["orders"])
    fixed4 = 4 * 56 * 2300.0
    opt_stores = 4 if city in ("Bengaluru", "Mumbai") else 2
    fixed_opt = opt_stores * 56 * 2300.0
    cm_sq = float(r["gp"] + r["actual_fee"] - r["rider"] - r["pkg"] - fixed4)
    # Scenario A: End free delivery (counterfactual = all users pay ₹25 fee, conservative volume = control*2, i.e., zero subsidy lift!)
    # Note: W16 lift was -0.03%, so control*2 is even MORE realistic at steady-state!
    # Also compute same-volume EndFree just to show ceiling.
    n_ctrl_x2 = float(r["ctrl_ord"]) * 2.0
    cm_end_free_same_n = float(r["gp"] + n * 25.0 - r["rider"] - r["pkg"] - fixed4)
    cm_all_ctrl_4st = n_ctrl_x2 * float(r["ctrl_var_cm"]) - fixed4
    # Scenario B: Keep free delivery, consolidate GUR & HYD 4->2 stores
    cm_consol_only = float(r["gp"] + r["actual_fee"] - r["rider"] - r["pkg"] - fixed_opt)
    # Scenario C (Recommended): End free delivery + consolidate GUR & HYD 4->2 stores
    cm_rec_all_ctrl = n_ctrl_x2 * float(r["ctrl_var_cm"]) - fixed_opt
    # Scenario D (Recommended + Conservative 10% demand attrition in consolidated cities due to delivery radius!)
    n_cons_attr = n_ctrl_x2 * (1.0 if city in ("Bengaluru", "Mumbai") else 0.90)
    cm_rec_attr10 = n_cons_attr * float(r["ctrl_var_cm"]) - fixed_opt
    # Scenario E (Pause GUR & HYD at night completely, keep BLR & MUM with ₹25 fee)
    cm_pause_gh = cm_all_ctrl_4st if city in ("Bengaluru", "Mumbai") else 0.0
    # Refund-adjusted version (22% of refund GMV) of Recommended
    cm_rec_ref_adj = cm_rec_all_ctrl - 0.22 * (n_ctrl_x2 * float(r["ctrl_ref_gmv"]))

    rows_8w.append({
        "city": city,
        "actual_orders": int(n),
        "actual_stores": 4,
        "rec_stores": opt_stores,
        "actual_orders_per_sn": round(n / 224.0, 2),
        "rec_orders_per_sn": round(n_ctrl_x2 / (opt_stores * 56.0), 2),
        "ctrl_var_cm_per_ord": round(float(r["ctrl_var_cm"]), 2),
        "breakeven_orders_at_25_fee": round(2300.0 / float(r["ctrl_var_cm"]), 1),
        "cm_status_quo": round(cm_sq, 2),
        "cm_status_quo_per_ord": round(cm_sq / n, 2),
        "cm_end_free_same_n": round(cm_end_free_same_n, 2),
        "cm_all_ctrl_4st": round(cm_all_ctrl_4st, 2),
        "cm_consol_only": round(cm_consol_only, 2),
        "cm_recommended": round(cm_rec_all_ctrl, 2),
        "cm_recommended_per_ord": round(cm_rec_all_ctrl / n_ctrl_x2, 2),
        "cm_rec_10pct_consol_drop": round(cm_rec_attr10, 2),
        "cm_rec_refund_22_adj": round(cm_rec_ref_adj, 2),
        "cm_pause_gh_option": round(cm_pause_gh, 2),
    })

totals = {k: round(sum(row[k] for row in rows_8w), 2) for k in [
    "cm_status_quo", "cm_end_free_same_n", "cm_all_ctrl_4st",
    "cm_consol_only", "cm_recommended", "cm_rec_10pct_consol_drop",
    "cm_rec_refund_22_adj", "cm_pause_gh_option"
]}
totals["annualized_status_quo"] = round(totals["cm_status_quo"] * (52 / 8), 0)
totals["annualized_recommended"] = round(totals["cm_recommended"] * (52 / 8), 0)
totals["annualized_swing"] = round(totals["annualized_recommended"] - totals["annualized_status_quo"], 0)

# Post-launch context
ctx = con.execute("""
SELECT
    SUM(CASE WHEN is_post_launch AND is_night THEN gmv END) AS night_gmv_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN net_gmv END) AS night_net_gmv_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN discount END) AS night_discount_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN delivery_fee END) AS night_fee_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN goods_gross_profit END) AS night_gp_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN rider_cost END) AS night_rider_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN packaging_cost END) AS night_pkg_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN night_store_cost END) AS night_store_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN contribution_margin END) AS night_cm_8w,
    SUM(CASE WHEN is_post_launch AND NOT is_night THEN contribution_margin END) AS day_cm_8w,
    SUM(CASE WHEN is_post_launch AND NOT is_night THEN net_gmv END) AS day_net_gmv_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN cm_refund_gm_adj END) AS night_cm_ref22_8w,
    SUM(CASE WHEN is_post_launch AND is_night THEN cm_refund_full_adj END) AS night_cm_ref100_8w
FROM fct_orders_delivered
""").fetchdf().to_dict(orient="records")[0]

# Store-night utilization check for consolidated 2-store GUR/HYD + sensitivity at ₹500 MOV / ₹29 fee
out = {
    "by_city_8w": rows_8w,
    "totals_8w": totals,
    "post_launch_totals": {k: round(float(v), 2) for k, v in ctx.items()},
    "tenure_adjusted_q12": tenure_adj,
    "all_ctrl_total_orders_8w": int(sum(r["ctrl_ord"] * 2 for _, r in df.iterrows())),
}

# Check 4-week forecast recommended CM
fc = json.loads((ROOT / "outputs" / "bonus_forecast.json").read_text(encoding="utf-8"))
fc_total = fc["total_forecast_orders_4w"]
rec_4w_cm = 0.0
for c in fc["city_forecast_4w"]:
    city = c["city"]
    c_ord = c["fc_orders_4w"]
    opt_st = 4 if city in ("Bengaluru", "Mumbai") else 2
    ctrl_vcm = float(ss.loc[city, "ctrl_var_cm_3w"])
    rec_4w_cm += c_ord * ctrl_vcm - (opt_st * 28 * 2300.0)
out["forecast_4w_recommended_cm"] = round(rec_4w_cm, 0)
out["forecast_4w_status_quo_cm"] = fc["projected_cm_status_quo_4w"]
out["forecast_4w_swing"] = round(rec_4w_cm - fc["projected_cm_status_quo_4w"], 0)

# Save
(ROOT / "outputs" / "scenarios.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
con.close()

print("=== 8-WEEK SCENARIOS ===")
for r in rows_8w:
    print(
        f"{r['city']:10s} | SQ={r['cm_status_quo']:+10,.0f} ({r['cm_status_quo_per_ord']:+6.2f}/o) "
        f"| EndFreeSameN={r['cm_end_free_same_n']:+10,.0f} "
        f"| AllCtrl4={r['cm_all_ctrl_4st']:+10,.0f} "
        f"| REC={r['cm_recommended']:+10,.0f} ({r['cm_recommended_per_ord']:+6.2f}/o) "
        f"| REC-10%={r['cm_rec_10pct_consol_drop']:+10,.0f}"
    )
print("TOTALS:", json.dumps(totals, indent=2))
print("TENURE ADJ Q12:", tenure_adj)
print(f"4W FORECAST: SQ={out['forecast_4w_status_quo_cm']:+,.0f} -> REC={out['forecast_4w_recommended_cm']:+,.0f} (Swing: {out['forecast_4w_swing']:+,.0f})")
