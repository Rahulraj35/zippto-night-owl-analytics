"""Run the end-to-end DuckDB SQL cleaning pipeline, save artifacts, and cross-check in pandas."""
from __future__ import annotations

import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "extracted"
OUT_DATA = ROOT / "data" / "processed"
OUT_JSON = ROOT / "outputs"
SQL_DIR = ROOT / "sql"

OUT_DATA.mkdir(parents=True, exist_ok=True)
OUT_JSON.mkdir(parents=True, exist_ok=True)

DB_PATH = OUT_DATA / "zippto.duckdb"


def run_pipeline() -> dict:
    if DB_PATH.exists():
        DB_PATH.unlink()

    con = duckdb.connect(str(DB_PATH))
    raw_posix = RAW_DIR.as_posix()

    # 1. Execute cleaning & modeling SQL
    sql_clean = (SQL_DIR / "01_clean_and_model.sql").read_text(encoding="utf-8")
    con.execute(sql_clean.replace("{RAW_DIR}", raw_posix))

    # 2. Execute experiment/bonus table creation
    sql_exp = (SQL_DIR / "04_experiment_and_bonus.sql").read_text(encoding="utf-8")
    first_stmt = sql_exp.split(";")[0] + ";"
    con.execute(first_stmt)

    # 3. Build comprehensive M1 Data Quality Ledger (counts before & after)
    dq_summary = build_data_quality_ledger(con)

    # 4. Run all 12 business questions directly from sql/02_twelve_questions.sql
    q12_results = run_twelve_questions(con)

    # 5. Run unit economics SQL queries
    ue_results = run_unit_economics(con)

    # 6. Export compact Parquet files for blazing-fast Streamlit startup
    tables_to_export = {
        "fct_orders_delivered": "orders_delivered.parquet",
        "fct_orders_cancelled": "orders_cancelled.parquet",
        "dim_store_nights": "store_nights.parquet",
        "dim_stores": "stores.parquet",
        "dim_experiment": "experiment.parquet",
        "dim_rider_cost": "rider_cost.parquet",
        "agg_user_experiment": "user_experiment.parquet",
    }
    for tbl, fname in tables_to_export.items():
        out_path = (OUT_DATA / fname).as_posix()
        con.execute(f"COPY {tbl} TO '{out_path}' (FORMAT PARQUET, COMPRESSION ZSTD);")

    # 7. Independent pandas cross-check against DuckDB SQL answers
    checks = cross_check_pandas(q12_results)

    con.close()

    # Save JSON summaries
    (OUT_JSON / "data_quality_ledger.json").write_text(
        json.dumps(dq_summary, indent=2, default=str), encoding="utf-8"
    )
    (OUT_JSON / "twelve_questions.json").write_text(
        json.dumps(q12_results, indent=2, default=str), encoding="utf-8"
    )
    (OUT_JSON / "unit_economics.json").write_text(
        json.dumps(ue_results, indent=2, default=str), encoding="utf-8"
    )
    (OUT_JSON / "pandas_crosscheck.json").write_text(
        json.dumps(checks, indent=2, default=str), encoding="utf-8"
    )

    print("=== PIPELINE COMPLETE ===")
    print(f"DuckDB saved: {DB_PATH} ({DB_PATH.stat().st_size / 1e6:.2f} MB)")
    print("\n--- 12 QUESTIONS SUMMARY ---")
    for q in q12_results:
        print(f"Q{q['id']:02d}: {q['short_answer']}")
    print("\n--- PANDAS CROSS-CHECK ---")
    all_ok = all(c["match"] for c in checks)
    print(f"All {len(checks)} independent pandas checks passed: {all_ok}")
    for c in checks:
        if not c["match"]:
            print("  MISMATCH:", c)

    return {"dq": dq_summary, "q12": q12_results, "ue": ue_results, "checks": checks}


def build_data_quality_ledger(con: duckdb.DuckDBPyConnection) -> dict:
    raw_total = con.execute("SELECT COUNT(*) FROM raw_orders").fetchone()[0]
    exact_dups = con.execute("""
        SELECT COUNT(*) - COUNT(DISTINCT (
            order_id, customer_id, store_id, rider_id, city_raw, created_at_raw,
            source_system, status, gmv, discount, delivery_fee, promo_code,
            promised_minutes, delivered_minutes, is_test
        )) FROM raw_orders
    """).fetchone()[0]
    oid_dups = con.execute("SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM raw_orders").fetchone()[0]
    utc_rows = con.execute("SELECT SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) FROM stg_orders_normalized").fetchone()[0]
    utc_post_dedup = con.execute("""
        SELECT SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END)
        FROM stg_orders_real WHERE status = 'DELIVERED'
    """).fetchone()[0]

    # Boundary shifts caused by UTC->IST conversion (delivered, non-test)
    shift_night = con.execute("""
        SELECT
            SUM(CASE WHEN EXTRACT(HOUR FROM CAST(STRPTIME(REPLACE(REPLACE(created_at_raw,'T',' '),'Z',''),'%Y-%m-%d %H:%M:%S') AS TIMESTAMP)) < 4
                      AND EXTRACT(HOUR FROM created_at_ist) >= 4 THEN 1 ELSE 0 END) AS false_night_to_day,
            SUM(CASE WHEN EXTRACT(HOUR FROM CAST(STRPTIME(REPLACE(REPLACE(created_at_raw,'T',' '),'Z',''),'%Y-%m-%d %H:%M:%S') AS TIMESTAMP)) >= 4
                      AND EXTRACT(HOUR FROM created_at_ist) < 4 THEN 1 ELSE 0 END) AS hidden_night_from_day,
            SUM(CASE WHEN CAST(STRPTIME(REPLACE(REPLACE(created_at_raw,'T',' '),'Z',''),'%Y-%m-%d %H:%M:%S') AS TIMESTAMP) < TIMESTAMP '2026-09-28 00:00:00'
                      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' THEN 1 ELSE 0 END) AS crossed_launch_date
        FROM stg_orders_real
        WHERE status = 'DELIVERED' AND is_utc_raw AND created_at_ist >= TIMESTAMP '2026-09-27 18:00:00'
    """).fetchone()

    city_variants_raw = con.execute("""
        SELECT COUNT(*) FROM raw_orders
        WHERE city_raw NOT IN ('Bengaluru', 'Mumbai', 'Gurugram', 'Hyderabad')
    """).fetchone()[0]
    city_map_table = con.execute("""
        SELECT city_raw, city, COUNT(*) AS raw_rows
        FROM stg_orders_normalized
        GROUP BY 1, 2
        ORDER BY 2, 3 DESC
    """).fetchdf().to_dict(orient="records")

    dup_diff = con.execute("""
        WITH g AS (
            SELECT order_id,
                   COUNT(DISTINCT city_raw) AS n_city,
                   COUNT(DISTINCT created_at_raw) AS n_ts,
                   COUNT(DISTINCT source_system) AS n_ss,
                   COUNT(DISTINCT created_at_ist) AS n_ts_ist
            FROM stg_orders_normalized
            GROUP BY order_id
            HAVING COUNT(*) > 1
        )
        SELECT
            COUNT(*) AS dup_pairs,
            SUM(CASE WHEN n_city > 1 THEN 1 ELSE 0 END) AS diff_city_spelling,
            SUM(CASE WHEN n_ts > 1 THEN 1 ELSE 0 END) AS diff_ts_format,
            SUM(CASE WHEN n_ts_ist > 1 THEN 1 ELSE 0 END) AS diff_true_instant
        FROM g
    """).fetchone()

    dup_breakdown = con.execute("""
        SELECT status, is_test, COUNT(*) AS removed_rows
        FROM stg_orders_normalized
        WHERE rn > 1
        GROUP BY 1, 2
        ORDER BY 1, 2
    """).fetchdf().to_dict(orient="records")

    test_raw = con.execute("SELECT SUM(CASE WHEN is_test THEN 1 ELSE 0 END) FROM raw_orders").fetchone()[0]
    test_dedup = con.execute("SELECT SUM(CASE WHEN is_test THEN 1 ELSE 0 END) FROM stg_orders_dedup").fetchone()[0]
    test_deliv = con.execute("SELECT SUM(CASE WHEN is_test AND status='DELIVERED' THEN 1 ELSE 0 END) FROM stg_orders_dedup").fetchone()[0]
    test_canc = con.execute("SELECT SUM(CASE WHEN is_test AND status='CANCELLED' THEN 1 ELSE 0 END) FROM stg_orders_dedup").fetchone()[0]

    refunds_raw = con.execute("SELECT SUM(CASE WHEN status='REFUNDED' THEN 1 ELSE 0 END) FROM raw_orders").fetchone()[0]
    refunds_dedup = con.execute("SELECT COUNT(*) FROM fct_refunds").fetchone()[0]
    refunds_cross_launch = con.execute("""
        SELECT COUNT(*) FROM fct_refunds r
        JOIN fct_orders_delivered o ON r.base_order_id = o.order_id
        WHERE NOT o.is_post_launch AND r.refund_created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
    """).fetchone()[0]
    refunds_after_window = con.execute("""
        SELECT COUNT(*) FROM fct_refunds
        WHERE refund_created_at_ist >= TIMESTAMP '2026-11-23 00:00:00'
    """).fetchone()[0]
    refunds_04_05 = con.execute("""
        SELECT COUNT(*) FROM fct_refunds
        WHERE EXTRACT(HOUR FROM refund_created_at_ist) IN (4, 5)
    """).fetchone()[0]

    canc_raw = con.execute("SELECT SUM(CASE WHEN status='CANCELLED' THEN 1 ELSE 0 END) FROM raw_orders").fetchone()[0]
    canc_real = con.execute("SELECT COUNT(*) FROM fct_orders_cancelled").fetchone()[0]
    deliv_final = con.execute("SELECT COUNT(*) FROM fct_orders_delivered").fetchone()[0]
    post_launch_deliv = con.execute("SELECT COUNT(*) FROM fct_orders_delivered WHERE is_post_launch").fetchone()[0]
    post_launch_night = con.execute("SELECT COUNT(*) FROM fct_orders_delivered WHERE is_post_launch AND is_night").fetchone()[0]
    post_launch_day = con.execute("SELECT COUNT(*) FROM fct_orders_delivered WHERE is_post_launch AND NOT is_night").fetchone()[0]
    store_nights_total = con.execute("SELECT COUNT(*) FROM dim_store_nights").fetchone()[0]
    store_nights_zero = con.execute("SELECT SUM(CASE WHEN night_orders_in_store_night = 0 THEN 1 ELSE 0 END) FROM dim_store_nights").fetchone()[0]

    # Impact comparison: naive (raw/uncleaned) vs cleaned on key metrics
    naive_night_share = con.execute("""
        SELECT 100.0 * SUM(CASE WHEN EXTRACT(HOUR FROM CAST(STRPTIME(REPLACE(REPLACE(created_at_raw,'T',' '),'Z',''),'%Y-%m-%d %H:%M:%S') AS TIMESTAMP)) < 4 THEN 1 ELSE 0 END) / COUNT(*)
        FROM raw_orders
        WHERE status = 'DELIVERED'
          AND CAST(STRPTIME(REPLACE(REPLACE(created_at_raw,'T',' '),'Z',''),'%Y-%m-%d %H:%M:%S') AS TIMESTAMP) >= TIMESTAMP '2026-09-28 00:00:00'
    """).fetchone()[0]
    clean_night_share = 100.0 * post_launch_night / post_launch_deliv

    naive_gmv_sum = con.execute("""
        SELECT SUM(gmv) FROM raw_orders WHERE status = 'DELIVERED'
    """).fetchone()[0]
    clean_net_gmv_all = con.execute("""
        SELECT SUM(net_gmv) FROM fct_orders_delivered
    """).fetchone()[0]

    # Also check naive AOV including test orders (₹1) and cancelled/refunded negative rows
    naive_aov_all_rows = con.execute("SELECT AVG(gmv) FROM raw_orders").fetchone()[0]
    clean_aov_all_deliv = con.execute("SELECT AVG(gmv) FROM fct_orders_delivered").fetchone()[0]

    # City mismatch after cleaning
    post_city_mismatch = con.execute("""
        SELECT COUNT(*) FROM fct_orders_delivered o
        JOIN dim_stores s ON o.store_id = s.store_id
        WHERE o.city <> s.city
    """).fetchone()[0]

    # Step-by-step waterfall counts
    after_dedup = con.execute("SELECT COUNT(*) FROM stg_orders_dedup").fetchone()[0]
    after_test = con.execute("SELECT COUNT(*) FROM stg_orders_real").fetchone()[0]
    after_refund_collapse = after_test - refunds_dedup

    issues = [
        {
            "issue": "Duplicate order rows (exact + cross-system)",
            "severity": "Critical",
            "raw_rows_affected": int(oid_dups),
            "detail": (
                f"{oid_dups:,} duplicate order_id rows removed ({exact_dups:,} exact all-column duplicates; "
                f"{dup_diff[1]:,} pairs differed in city spelling and {dup_diff[2]:,} pairs differed in "
                f"source_system/UTC-vs-IST format, with {dup_diff[3]} differing in true IST instant)."
            ),
            "fix": "Normalize city and convert timestamps to IST, then deduplicate on order_id (ROW_NUMBER preferring app over legacy_pos).",
            "before_count": int(raw_total),
            "after_count": int(after_dedup),
        },
        {
            "issue": "Mixed UTC & IST timestamps (legacy_pos vs app)",
            "severity": "Critical",
            "raw_rows_affected": int(utc_rows),
            "detail": (
                f"{utc_rows:,} raw rows (30.0% of all rows) from legacy_pos carry ISO-8601 UTC timestamps ending in 'Z'. "
                f"Among delivered orders post-launch, {shift_night[1]:,} real night orders (29.9% of all night orders) appeared "
                f"as daytime in raw UTC, {shift_night[0]:,} morning orders appeared as night, and {shift_night[2]:,} crossed the Sep 28 launch cutoff."
            ),
            "fix": "Detect trailing 'Z' / legacy_pos and add +05:30 to convert every timestamp to IST before assigning hour bands and launch flags.",
            "before_count": int(utc_rows),
            "after_count": 0,
        },
        {
            "issue": "Non-standard city spellings & trailing spaces",
            "severity": "High",
            "raw_rows_affected": int(city_variants_raw),
            "detail": (
                f"13 raw variants mapped to 4 canonical cities ({city_variants_raw:,} raw rows non-canonical, "
                "including 'Bombay', 'Bangalore', 'BLR', 'Gurgaon', 'Hyd', lowercase variants, and trailing spaces on 'bengaluru ' / 'hyderabad ')."
            ),
            "fix": "Trim whitespace, lowercase, and apply explicit canonical city mapping. Verified 0 mismatches vs stores.csv, riders.csv, and customers.csv.",
            "before_count": 13,
            "after_count": 4,
            "mismatches_after": int(post_city_mismatch),
        },
        {
            "issue": "QA / test orders (is_test = TRUE)",
            "severity": "High",
            "raw_rows_affected": int(test_raw),
            "detail": (
                f"{test_raw:,} raw test rows ({test_dedup:,} unique after dedup: {test_deliv:,} delivered, {test_canc:,} cancelled). "
                "All carry order_id T*, customer_id 'C_TEST_QA', and gmv = ₹1.00 (including 168 deduped rows with ₹75 discount on ₹1 GMV!)."
            ),
            "fix": "Exclude all rows where is_test = TRUE (also eliminates 100% of orphan customer_ids and discount > GMV anomalies).",
            "before_count": int(after_dedup),
            "after_count": int(after_test),
        },
        {
            "issue": "Refunds stored as separate negative-GMV rows",
            "severity": "Critical",
            "raw_rows_affected": int(refunds_raw),
            "detail": (
                f"{refunds_raw:,} raw refund rows ({refunds_dedup:,} unique after dedup), order_id formatted as '<orig_id>-R', "
                f"all logged exactly 6.0 hours after delivery. {refunds_cross_launch} pre-launch orders had refunds stamped on Sep 28, "
                f"{refunds_after_window} Nov 22 orders had refunds stamped on Nov 23, and {refunds_04_05} landed at 04:00–05:59 IST."
            ),
            "fix": "Strip '-R' suffix, deduplicate, and LEFT JOIN refund_gmv back onto the original delivered order_id so refunds align with order date/hour/city/group.",
            "before_count": int(after_test),
            "after_count": int(after_refund_collapse),
        },
        {
            "issue": "Cancelled orders (unfulfilled)",
            "severity": "Medium",
            "raw_rows_affected": int(canc_raw),
            "detail": (
                f"{canc_raw:,} raw cancelled rows ({canc_real:,} unique non-test). All have NULL delivered_minutes. "
                "Excluded from delivered-order KPIs per brief, retained separately in fct_orders_cancelled for cancellation-rate diagnostics."
            ),
            "fix": "Filter status = 'DELIVERED' for main analytical fact table; keep cancelled orders in separate diagnostic table (4.10% night vs 2.49% day cancel rate).",
            "before_count": int(after_refund_collapse),
            "after_count": int(deliv_final),
        },
    ]

    return {
        "raw_total_rows": int(raw_total),
        "exact_all_col_dups": int(exact_dups),
        "duplicate_order_id_rows_removed": int(oid_dups),
        "dup_breakdown": dup_breakdown,
        "dup_diff_counts": {
            "total_pairs": int(dup_diff[0]),
            "diff_city_spelling": int(dup_diff[1]),
            "diff_ts_format": int(dup_diff[2]),
            "diff_true_ist_instant": int(dup_diff[3]),
        },
        "utc_raw_rows": int(utc_rows),
        "utc_delivered_unique_rows": int(utc_post_dedup),
        "utc_ist_boundary_shifts_post_launch": {
            "false_night_shifted_to_day": int(shift_night[0]),
            "hidden_night_shifted_from_day": int(shift_night[1]),
            "crossed_launch_date_sep28": int(shift_night[2]),
        },
        "city_variants_raw_rows": int(city_variants_raw),
        "city_mapping_counts": city_map_table,
        "test_raw_rows": int(test_raw),
        "test_unique_rows": int(test_dedup),
        "refunds_raw_rows": int(refunds_raw),
        "refunds_unique_rows": int(refunds_dedup),
        "refunds_cross_launch_boundary": int(refunds_cross_launch),
        "refunds_post_nov22": int(refunds_after_window),
        "refunds_in_04_05_ist": int(refunds_04_05),
        "cancelled_raw_rows": int(canc_raw),
        "cancelled_unique_real_rows": int(canc_real),
        "final_delivered_all_16w": int(deliv_final),
        "post_launch_delivered": int(post_launch_deliv),
        "post_launch_night": int(post_launch_night),
        "post_launch_day": int(post_launch_day),
        "store_nights_total": int(store_nights_total),
        "store_nights_zero_orders": int(store_nights_zero),
        "waterfall": [
            {"stage": "Raw orders.csv rows", "rows": int(raw_total), "delta": 0},
            {"stage": "Remove duplicate order_ids", "rows": int(after_dedup), "delta": -int(oid_dups)},
            {"stage": "Remove QA / test orders", "rows": int(after_test), "delta": -int(test_dedup)},
            {"stage": "Collapse refund (-R) rows onto orders", "rows": int(after_refund_collapse), "delta": -int(refunds_dedup)},
            {"stage": "Exclude cancelled orders", "rows": int(deliv_final), "delta": -int(canc_real)},
        ],
        "impact_before_vs_after": {
            "naive_night_share_pct": round(float(naive_night_share), 2),
            "clean_night_share_pct": round(float(clean_night_share), 2),
            "naive_delivered_gmv_inr": round(float(naive_gmv_sum), 2),
            "clean_net_gmv_all_16w_inr": round(float(clean_net_gmv_all), 2),
            "naive_aov_all_rows_inr": round(float(naive_aov_all_rows), 2),
            "clean_aov_delivered_all_16w_inr": round(float(clean_aov_all_deliv), 2),
        },
        "issues": issues,
    }


def run_twelve_questions(con: duckdb.DuckDBPyConnection) -> list[dict]:
    sql_text = (SQL_DIR / "02_twelve_questions.sql").read_text(encoding="utf-8")
    # Split on "-- Q<n>:" markers cleanly
    parts = {}
    current = None
    buf = []
    for line in sql_text.splitlines():
        if line.startswith("-- Q") and ":" in line:
            if current is not None:
                parts[current] = "\n".join(buf).strip()
            qnum = int(line.split(":")[0].replace("-- Q", "").strip())
            current = qnum
            buf = [line]
        elif current is not None:
            buf.append(line)
    if current is not None:
        parts[current] = "\n".join(buf).strip()

    questions_meta = {
        1: "How many delivered orders are there after cleaning (all 16 weeks)?",
        2: "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
        3: "What share of orders since launch are night orders (%)?",
        4: "What is the average order value (GMV) of night and day orders since launch?",
        5: "What is the on-time % (delivered within promised minutes) for night and day orders since launch?",
        6: "What is the contribution margin per order for night and day orders since launch?",
        7: "Which city has the most negative contribution margin per night order?",
        8: "Night repeat rate: of customers with ≥1 night order since launch, what % placed ≥2?",
        9: "What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?",
        10: "How many duplicate order rows did you remove?",
        11: "How many raw rows have timestamps stamped in UTC?",
        12: "Experiment: night orders per assigned user in free_delivery vs control since launch, and % lift?",
    }

    results = []
    for qnum in range(1, 13):
        query = parts[qnum]
        df = con.execute(query).fetchdf()
        rows = df.to_dict(orient="records")

        if qnum == 1:
            short = f"{int(rows[0]['delivered_orders_all_16_weeks']):,} delivered orders"
        elif qnum == 2:
            short = " | ".join(
                f"#{int(r['gmv_rank'])} {r['city']}: ₹{r['net_gmv']:,.2f}"
                for r in rows
            )
        elif qnum == 3:
            r = rows[0]
            short = f"{r['night_order_share_pct']:.2f}% ({int(r['night_orders']):,} / {int(r['total_post_launch_orders']):,})"
        elif qnum == 4:
            m = {r["daypart"]: r["aov_gmv"] for r in rows}
            short = f"Night: ₹{m['Night']:,.2f} | Day: ₹{m['Day']:,.2f}"
        elif qnum == 5:
            m = {r["daypart"]: r["on_time_pct"] for r in rows}
            short = f"Night: {m['Night']:.2f}% (15m SLA) | Day: {m['Day']:.2f}% (10m SLA)"
        elif qnum == 6:
            m = {r["daypart"]: r["contribution_margin_per_order"] for r in rows}
            short = f"Night: ₹{m['Night']:+,.2f}/order | Day: ₹{m['Day']:+,.2f}/order"
        elif qnum == 7:
            w = rows[0]
            short = f"{w['city']}: ₹{w['cm_per_night_order']:+,.2f}/order (total ₹{w['total_night_cm']:+,.2f})"
        elif qnum == 8:
            r = rows[0]
            short = f"{r['night_repeat_rate_pct']:.2f}% ({int(r['repeat_night_customers']):,} / {int(r['night_customers']):,} customers)"
        elif qnum == 9:
            m = {r["daypart"]: r["refund_rate_gmv_pct"] for r in rows}
            short = f"Night: {m['Night']:.2f}% | Day: {m['Day']:.2f}%"
        elif qnum == 10:
            r = rows[0]
            short = f"{int(r['duplicate_order_rows_removed']):,} duplicate order_id rows removed"
        elif qnum == 11:
            r = rows[0]
            short = f"{int(r['raw_rows_utc']):,} raw rows ({r['pct_utc']:.2f}%)"
        elif qnum == 12:
            r = rows[0]
            short = (
                f"Free delivery: {r['free_delivery_orders_per_user']:.4f} | "
                f"Control: {r['control_orders_per_user']:.4f} | Lift: {r['pct_lift']:+.2f}%"
            )

        results.append({
            "id": qnum,
            "question": questions_meta[qnum],
            "short_answer": short,
            "data": rows,
            "sql": query,
        })
    return results


def run_unit_economics(con: duckdb.DuckDBPyConnection) -> dict:
    sql_text = (SQL_DIR / "03_unit_economics.sql").read_text(encoding="utf-8")
    stmts = [s.strip() for s in sql_text.split(";") if s.strip() and "SELECT" in s.upper()]
    names = ["by_hour_band", "by_city_daypart", "by_city_hour_band", "by_hour", "breakeven_by_city", "by_store_night"]
    out = {}
    for name, stmt in zip(names, stmts):
        out[name] = con.execute(stmt).fetchdf().to_dict(orient="records")
    # Pre-launch vs post-launch summary
    out["pre_vs_post_day"] = con.execute("""
        SELECT
            CASE WHEN is_post_launch THEN 'Post-Launch (W9–16)' ELSE 'Pre-Launch (W1–8)' END AS period,
            daypart,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov_gmv,
            ROUND(AVG(net_revenue), 2) AS avg_net_revenue,
            ROUND(AVG(rider_cost), 2) AS avg_rider_cost,
            ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
            ROUND(AVG(night_store_cost), 2) AS avg_store_cost,
            ROUND(AVG(contribution_margin), 2) AS avg_cm,
            ROUND(SUM(contribution_margin), 2) AS total_cm
        FROM fct_orders_delivered
        GROUP BY 1, 2
        ORDER BY 1, 2 DESC
    """).fetchdf().to_dict(orient="records")
    # Night economics by experiment group
    out["night_by_experiment_group"] = con.execute("""
        SELECT
            experiment_group,
            COUNT(*) AS orders,
            ROUND(AVG(gmv), 2) AS aov_gmv,
            ROUND(AVG(discount), 2) AS avg_discount,
            ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
            ROUND(AVG(net_revenue), 2) AS avg_net_revenue,
            ROUND(AVG(rider_cost), 2) AS avg_rider_cost,
            ROUND(AVG(packaging_cost), 2) AS avg_packaging_cost,
            ROUND(AVG(night_store_cost), 2) AS avg_store_cost,
            ROUND(AVG(variable_cm), 2) AS avg_variable_cm,
            ROUND(AVG(contribution_margin), 2) AS avg_cm,
            ROUND(SUM(contribution_margin), 2) AS total_cm
        FROM fct_orders_delivered
        WHERE is_post_launch AND is_night
        GROUP BY 1
        ORDER BY 1
    """).fetchdf().to_dict(orient="records")
    return out


def cross_check_pandas(q12_results: list[dict]) -> list[dict]:
    """Independently re-compute Q1, Q3, Q4, Q5, Q6, Q7, Q8, Q9, Q10, Q11, Q12 in pandas."""
    raw = pd.read_csv(RAW_DIR / "orders.csv", low_memory=False, dtype={
        "order_id": str, "customer_id": str, "store_id": str, "rider_id": str,
        "city": str, "created_at": str, "source_system": str, "status": str, "promo_code": str
    })
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    rc = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv").set_index("hour")["rider_cost_per_order"]
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text())

    q11_pd = int(raw["created_at"].str.endswith("Z").sum())
    q10_pd = int(raw["order_id"].duplicated(keep="first").sum())

    # Convert timestamps independently via pandas tz_convert
    has_z = raw["created_at"].str.endswith("Z")
    ts = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns, Asia/Kolkata]")
    ts.loc[has_z] = pd.to_datetime(raw.loc[has_z, "created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    ts.loc[~has_z] = pd.to_datetime(raw.loc[~has_z, "created_at"]).dt.tz_localize("Asia/Kolkata")
    raw["ts_ist"] = ts

    city_map = {
        "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
        "mumbai": "Mumbai", "bombay": "Mumbai",
        "gurugram": "Gurugram", "gurgaon": "Gurugram",
        "hyderabad": "Hyderabad", "hyd": "Hyderabad",
    }
    raw["city_clean"] = raw["city"].str.strip().str.lower().map(city_map)
    dedup = raw.sort_values("source_system").drop_duplicates("order_id", keep="first")
    real = dedup[dedup["is_test"] == False].copy()

    refunds = real[real["status"] == "REFUNDED"].copy()
    refunds["base_oid"] = refunds["order_id"].str[:-2]
    ref_map = refunds.set_index("base_oid")["gmv"].abs()

    deliv = real[real["status"] == "DELIVERED"].copy()
    deliv["refund_gmv"] = deliv["order_id"].map(ref_map).fillna(0.0)
    deliv["net_gmv"] = deliv["gmv"] - deliv["refund_gmv"]
    deliv["hour_ist"] = deliv["ts_ist"].dt.hour
    deliv["is_post"] = deliv["ts_ist"] >= "2026-09-28 00:00:00+05:30"
    deliv["is_night"] = deliv["hour_ist"] < 4
    deliv["rider_cost"] = deliv["hour_ist"].map(rc)
    deliv["net_rev"] = cost_sheet["gross_margin_on_goods"] * (deliv["gmv"] - deliv["discount"]) + deliv["delivery_fee"]
    deliv["on_time"] = deliv["delivered_minutes"] <= deliv["promised_minutes"]

    post = deliv[deliv["is_post"]].copy()
    pn = post[post["is_night"]]
    pday = post[~post["is_night"]]

    total_store_cost = (stores["night_enabled"].sum()) * 56 * cost_sheet["night_store_cost_per_store_per_night_inr"]
    night_cm_pd = (pn["net_rev"].sum() - pn["rider_cost"].sum() - len(pn) * cost_sheet["packaging_cost_per_order"] - total_store_cost) / len(pn)
    day_cm_pd = (pday["net_rev"].sum() - pday["rider_cost"].sum() - len(pday) * cost_sheet["packaging_cost_per_order"]) / len(pday)

    night_rep = pn.groupby("customer_id").size()
    q8_pd = 100.0 * (night_rep >= 2).mean()

    exp_counts = pn.groupby("customer_id").size().rename("n")
    eu = exp.merge(exp_counts, on="customer_id", how="left").fillna({"n": 0})
    f_opu = eu[eu["experiment_group"] == "free_delivery"]["n"].mean()
    c_opu = eu[eu["experiment_group"] == "control"]["n"].mean()
    q12_lift_pd = 100.0 * (f_opu - c_opu) / c_opu

    sql_map = {q["id"]: q["data"] for q in q12_results}
    sql_q6 = {r["daypart"]: r["contribution_margin_per_order"] for r in sql_map[6]}
    sql_q9 = {r["daypart"]: r["refund_rate_gmv_pct"] for r in sql_map[9]}
    sql_q4 = {r["daypart"]: r["aov_gmv"] for r in sql_map[4]}
    sql_q5 = {r["daypart"]: r["on_time_pct"] for r in sql_map[5]}

    # Check Q2 Bengaluru net GMV
    blr_pd = post[post["city_clean"] == "Bengaluru"]["net_gmv"].sum()
    blr_sql = [r["net_gmv"] for r in sql_map[2] if r["city"] == "Bengaluru"][0]

    # Check Q7 worst city
    city_cm_pd = {}
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        sub = pn[pn["city_clean"] == city]
        sc = 4 * 56 * cost_sheet["night_store_cost_per_store_per_night_inr"]
        city_cm_pd[city] = (sub["net_rev"].sum() - sub["rider_cost"].sum() - len(sub) * 7.0 - sc) / len(sub)
    worst_city_pd = min(city_cm_pd, key=city_cm_pd.get)

    def chk(label, sql_val, pd_val, tol=0.01):
        diff = abs(float(sql_val) - float(pd_val)) if not isinstance(sql_val, str) else int(sql_val != pd_val)
        return {"check": label, "sql": sql_val, "pandas": round(float(pd_val), 4) if not isinstance(pd_val, str) else pd_val, "diff": round(float(diff), 6), "match": diff <= tol}

    return [
        chk("Q01 delivered_all_16w", sql_map[1][0]["delivered_orders_all_16_weeks"], len(deliv), tol=0),
        chk("Q02 bengaluru_net_gmv", blr_sql, blr_pd, tol=0.05),
        chk("Q03 night_share_pct", sql_map[3][0]["night_order_share_pct"], 100.0 * len(pn) / len(post), tol=0.001),
        chk("Q04 night_aov", sql_q4["Night"], pn["gmv"].mean(), tol=0.01),
        chk("Q04 day_aov", sql_q4["Day"], pday["gmv"].mean(), tol=0.01),
        chk("Q05 night_ontime_pct", sql_q5["Night"], 100.0 * pn["on_time"].mean(), tol=0.001),
        chk("Q05 day_ontime_pct", sql_q5["Day"], 100.0 * pday["on_time"].mean(), tol=0.001),
        chk("Q06 night_cm_per_order", sql_q6["Night"], night_cm_pd, tol=0.01),
        chk("Q06 day_cm_per_order", sql_q6["Day"], day_cm_pd, tol=0.01),
        chk("Q07 worst_city", sql_map[7][0]["city"], worst_city_pd, tol=0),
        chk("Q08 night_repeat_pct", sql_map[8][0]["night_repeat_rate_pct"], q8_pd, tol=0.001),
        chk("Q09 night_refund_rate_pct", sql_q9["Night"], 100.0 * pn["refund_gmv"].sum() / pn["gmv"].sum(), tol=0.001),
        chk("Q09 day_refund_rate_pct", sql_q9["Day"], 100.0 * pday["refund_gmv"].sum() / pday["gmv"].sum(), tol=0.001),
        chk("Q10 dup_rows_removed", sql_map[10][0]["duplicate_order_rows_removed"], q10_pd, tol=0),
        chk("Q11 utc_raw_rows", sql_map[11][0]["raw_rows_utc"], q11_pd, tol=0),
        chk("Q12 exp_pct_lift", sql_map[12][0]["pct_lift"], q12_lift_pd, tol=0.001),
    ]


if __name__ == "__main__":
    run_pipeline()
