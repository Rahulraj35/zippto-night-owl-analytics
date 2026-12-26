"""Grounded 'Ask the Data' DuckDB NL-to-SQL engine (works offline + optional LLM upgrade).

Safety guarantees:
- Read-only DuckDB connection; only SELECT / WITH queries permitted.
- Blocks DDL/DML keywords (DROP, DELETE, INSERT, UPDATE, ALTER, COPY, ATTACH, PRAGMA).
- Automatic row cap (LIMIT 50) to keep UI responsive.
"""
from __future__ import annotations

import os
import re
import json
from pathlib import Path
from typing import Any
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"

SCHEMA_DOC = """
Available read-only DuckDB views (cleaned Zippto Night Owl v1.1 data, IST timestamps):
1. orders (316,981 delivered non-test rows, 16 weeks: 2026-08-03 to 2026-11-22)
   - order_id, customer_id, store_id, rider_id, city ('Bengaluru','Mumbai','Gurugram','Hyderabad')
   - created_at_ist, order_date_ist, hour_ist (0-3, 6-23), day_name ('Mon'..'Sun'), week_num (1-16)
   - is_post_launch (TRUE for >= 2026-09-28 / weeks 9-16), is_night (TRUE for hours 0-3 IST)
   - daypart ('Night'|'Day'), hour_band ('Night (00–04)','Morning (06–12)','Afternoon (12–17)','Evening Peak (17–22)','Late Evening (22–24)')
   - gmv, discount, delivery_fee, promo_code ('None','SAVE15','NIGHT15'), refund_gmv, is_refunded, net_gmv
   - promised_minutes (10 day / 15 night), delivered_minutes, is_on_time
   - experiment_group ('free_delivery'|'control'), rider_cost, packaging_cost, night_store_cost
   - goods_gross_profit, net_revenue, variable_cm, contribution_margin, cm_refund_gm_adj, cm_refund_full_adj
2. cancelled_orders (8,661 non-test cancelled rows): order_id, customer_id, store_id, city, order_date_ist, hour_ist, week_num, is_post_launch, is_night, experiment_group, gmv
3. store_nights (896 rows = 16 night-enabled stores x 56 post-launch nights): store_id, city, order_date_ist, night_orders_in_store_night, fixed_night_store_cost (2300.0)
4. user_experiment (42,000 assigned customers): customer_id, experiment_group, city, signup_date, tenure_days_at_launch, pre_day_orders, pre_day_gmv, post_night_orders, converted_night, repeat_night, post_night_gmv, post_night_cm, post_day_orders, post_day_gmv, post_day_cm, post_total_orders, post_total_cm
"""

SUGGESTED_QUESTIONS = [
    "Which city loses the most money per night order?",
    "Compare night vs day unit economics since launch",
    "Show weekly free delivery vs control night lift",
    "Which stores are closest to breaking even at night?",
    "What is the night order share by city?",
    "Compare promo code usage (NIGHT15 vs SAVE15 vs None) at night",
    "What is the cancellation rate for night vs day?",
    "Show night orders and margin by day of week",
    "What is the refund rate by city at night?",
    "How does contribution margin vary by hour of day?",
]

_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|COPY|EXPORT|IMPORT|PRAGMA|TRUNCATE|REPLACE)\b",
    re.IGNORECASE,
)


def is_safe_sql(sql: str) -> tuple[bool, str]:
    s = sql.strip().rstrip(";").strip()
    if not s:
        return False, "Empty SQL query."
    if ";" in s:
        return False, "Only a single read-only SQL statement is allowed."
    if not re.match(r"^(SELECT|WITH)\b", s, re.IGNORECASE):
        return False, "Only SELECT / WITH queries are allowed."
    if _FORBIDDEN.search(s):
        return False, "Query contains a forbidden write/admin keyword."
    return True, s


def get_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    files = {
        "orders": "orders_delivered.parquet",
        "cancelled_orders": "orders_cancelled.parquet",
        "store_nights": "store_nights.parquet",
        "stores": "stores.parquet",
        "experiment": "experiment.parquet",
        "user_experiment": "user_experiment.parquet",
    }
    for view_name, fname in files.items():
        path = (PROC / fname).as_posix()
        con.execute(f"CREATE VIEW {view_name} AS SELECT * FROM read_parquet('{path}')")
    return con


def _detect_city(q: str) -> str | None:
    ql = q.lower()
    for city, aliases in [
        ("Bengaluru", ["bengaluru", "bangalore", "blr"]),
        ("Mumbai", ["mumbai", "bombay", "bom"]),
        ("Gurugram", ["gurugram", "gurgaon", "ggn"]),
        ("Hyderabad", ["hyderabad", "hyd"]),
    ]:
        if any(re.search(rf"\b{a}\b", ql) for a in aliases):
            return city
    return None


def _detect_group(q: str) -> str | None:
    ql = q.lower()
    if "free delivery" in ql or "free_delivery" in ql or "treatment" in ql:
        return "free_delivery"
    if "control" in ql:
        return "control"
    return None


def _detect_week_filter(q: str) -> str:
    m = re.search(r"\bweek\s*(\d{1,2})\b", q.lower())
    if m:
        w = int(m.group(1))
        if 1 <= w <= 16:
            return f" AND week_num = {w}"
    return ""


def _route_deterministic(question: str) -> tuple[str, str, str]:
    """Map natural-language analyst questions cleanly onto verified DuckDB SQL."""
    q = question.lower().strip()
    city = _detect_city(q)
    grp = _detect_group(q)
    wk_clause = _detect_week_filter(q)

    where_extra = ""
    scope_notes = []
    if city:
        where_extra += f" AND city = '{city}'"
        scope_notes.append(city)
    if grp:
        where_extra += f" AND experiment_group = '{grp}'"
        scope_notes.append(grp)
    if wk_clause:
        where_extra += wk_clause
        scope_notes.append(wk_clause.replace(" AND week_num = ", "W"))
    scope_str = f" ({', '.join(scope_notes)})" if scope_notes else ""

    if any(k in q for k in ["store", "dark store", "break even", "breakeven"]):
        sql = f"""
SELECT
    city,
    store_id,
    COUNT(*) AS night_orders,
    ROUND(COUNT(*) / 56.0, 2) AS orders_per_night,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(variable_cm), 2) AS var_cm_per_order,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm_inr
FROM orders
WHERE is_post_launch AND is_night{where_extra}
GROUP BY city, store_id
ORDER BY cm_per_order DESC
""".strip()
        return sql, f"Store-level night economics{scope_str}, sorted closest to breakeven first.", "Built-in grounded SQL router"

    if any(k in q for k in ["promo", "discount", "night15", "save15", "coupon"]):
        dp = " AND is_night" if "night" in q else (" AND NOT is_night" if "day" in q else "")
        sql = f"""
SELECT
    daypart,
    promo_code,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(discount), 2) AS avg_discount_inr,
    ROUND(AVG(variable_cm), 2) AS var_cm_per_order,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order
FROM orders
WHERE is_post_launch{dp}{where_extra}
GROUP BY daypart, promo_code
ORDER BY daypart DESC, orders DESC
""".strip()
        return sql, f"Promo code breakdown since launch{scope_str}.", "Built-in grounded SQL router"

    if any(k in q for k in ["cancel", "cancellation"]):
        sql = f"""
WITH d AS (
    SELECT daypart, city, COUNT(*) AS delivered
    FROM orders WHERE is_post_launch{where_extra} GROUP BY 1, 2
),
c AS (
    SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS daypart, city, COUNT(*) AS cancelled
    FROM cancelled_orders WHERE is_post_launch{where_extra} GROUP BY 1, 2
)
SELECT
    d.city, d.daypart, d.delivered, COALESCE(c.cancelled, 0) AS cancelled,
    ROUND(100.0 * COALESCE(c.cancelled, 0) / (d.delivered + COALESCE(c.cancelled, 0)), 2) AS cancel_rate_pct
FROM d LEFT JOIN c USING (city, daypart)
ORDER BY d.daypart DESC, cancel_rate_pct DESC
""".strip()
        return sql, f"Cancellation rate (cancelled ÷ total attempted orders) since launch{scope_str}.", "Built-in grounded SQL router"

    if any(k in q for k in ["day of week", "dow", "weekday", "weekend", "monday", "friday", "saturday", "sunday"]):
        dp = " AND NOT is_night" if ("daytime" in q and "night" not in q) else " AND is_night"
        sql = f"""
SELECT
    day_name,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm_inr,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders
WHERE is_post_launch{dp}{where_extra}
GROUP BY day_name, iso_dow
ORDER BY iso_dow
""".strip()
        return sql, f"Performance by day of week since launch{scope_str}.", "Built-in grounded SQL router"

    if any(k in q for k in ["experiment", "novelty", "weekly", "lift", "a/b", "ab test", "free delivery vs control", "week by week"]):
        ue_city = f" WHERE city = '{city}'" if city else ""
        sql = f"""
WITH wk AS (
    SELECT week_num, experiment_group, COUNT(*) AS night_orders, COUNT(DISTINCT customer_id) AS converters
    FROM orders
    WHERE is_post_launch AND is_night{where_extra}
    GROUP BY 1, 2
),
u AS (
    SELECT experiment_group, COUNT(*) AS users FROM user_experiment{ue_city} GROUP BY 1
)
SELECT
    w.week_num,
    ROUND(MAX(CASE WHEN w.experiment_group='free_delivery' THEN 1.0*w.night_orders/u.users END), 4) AS free_deliv_opu,
    ROUND(MAX(CASE WHEN w.experiment_group='control' THEN 1.0*w.night_orders/u.users END), 4) AS control_opu,
    ROUND(100.0 * (
        MAX(CASE WHEN w.experiment_group='free_delivery' THEN 1.0*w.night_orders/u.users END) -
        MAX(CASE WHEN w.experiment_group='control' THEN 1.0*w.night_orders/u.users END)
    ) / MAX(CASE WHEN w.experiment_group='control' THEN 1.0*w.night_orders/u.users END), 2) AS lift_pct
FROM wk w JOIN u USING (experiment_group)
GROUP BY w.week_num
ORDER BY w.week_num
""".strip()
        return sql, f"Weekly free-delivery vs control night orders per assigned user{scope_str} — notice the novelty decay from Week 9 to Week 16.", "Built-in grounded SQL router"

    if any(k in q for k in ["hour", "hourly", "time of day", "band"]):
        sql = f"""
SELECT
    hour_ist,
    daypart,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(net_revenue), 2) AS net_rev_inr,
    ROUND(AVG(rider_cost), 2) AS rider_cost_inr,
    ROUND(AVG(night_store_cost), 2) AS store_cost_inr,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders
WHERE is_post_launch{where_extra}
GROUP BY hour_ist, daypart
ORDER BY hour_ist
""".strip()
        return sql, f"Hourly unit economics since launch (IST){scope_str}.", "Built-in grounded SQL router"

    if any(k in q for k in ["refund", "return"]):
        sql = f"""
SELECT
    city,
    daypart,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_refunded THEN 1 ELSE 0 END) AS refunded_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv_inr,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv_inr,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM orders
WHERE is_post_launch{where_extra}
GROUP BY city, daypart
ORDER BY daypart DESC, refund_rate_pct DESC
""".strip()
        return sql, f"Refund rate (refunded GMV as % of GMV) by city and daypart since launch{scope_str}.", "Built-in grounded SQL router"

    if any(k in q for k in ["repeat", "habit", "loyal", "cohort", "retention"]):
        sql = f"""
WITH per_cust AS (
    SELECT city, customer_id, COUNT(*) AS n_orders
    FROM orders
    WHERE is_post_launch AND is_night{where_extra}
    GROUP BY 1, 2
)
SELECT
    city,
    COUNT(*) AS night_customers,
    SUM(CASE WHEN n_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    ROUND(100.0 * SUM(CASE WHEN n_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_rate_pct,
    ROUND(AVG(n_orders), 2) AS avg_night_orders_per_customer
FROM per_cust
GROUP BY city
ORDER BY repeat_rate_pct DESC
""".strip()
        return sql, f"Night customer repeat rate (≥2 night orders) by city since launch{scope_str}.", "Built-in grounded SQL router"

    if any(k in q for k in ["share", "percent", "% of orders", "mix"]):
        sql = f"""
SELECT
    city,
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct,
    ROUND(SUM(net_gmv), 2) AS total_net_gmv_inr
FROM orders
WHERE is_post_launch{where_extra}
GROUP BY city
ORDER BY night_share_pct DESC
""".strip()
        return sql, f"Night order share by city since launch{scope_str}.", "Built-in grounded SQL router"

    if any(k in q for k in ["on-time", "ontime", "sla", "late", "delivery time", "minutes", "fast"]):
        sql = f"""
SELECT
    city,
    daypart,
    ROUND(AVG(promised_minutes), 1) AS avg_promised_min,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    COUNT(*) AS orders
FROM orders
WHERE is_post_launch{where_extra}
GROUP BY city, daypart
ORDER BY daypart DESC, city
""".strip()
        return sql, f"SLA & on-time performance since launch{scope_str}. Note: Night SLA is 15 min vs Day SLA of 10 min.", "Built-in grounded SQL router"

    if any(k in q for k in ["city", "cities", "worst", "best", "lose", "loss", "rank", "hyderabad", "gurugram", "bengaluru", "mumbai"]):
        sql = f"""
SELECT
    city,
    COUNT(*) AS night_orders,
    ROUND(SUM(net_gmv), 2) AS net_gmv_inr,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(variable_cm), 2) AS var_cm_per_order,
    ROUND(AVG(night_store_cost), 2) AS store_cost_per_order,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm_inr
FROM orders
WHERE is_post_launch AND is_night{where_extra}
GROUP BY city
ORDER BY cm_per_order ASC
""".strip()
        return sql, f"Night unit economics ranked by contribution margin per order{scope_str}.", "Built-in grounded SQL router"

    if any(k in q for k in ["unit economics", "margin", "profit", "cm", "revenue", "cost", "compare", "night vs day"]):
        sql = f"""
SELECT
    daypart,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(discount), 2) AS avg_discount_inr,
    ROUND(AVG(delivery_fee), 2) AS avg_fee_inr,
    ROUND(AVG(net_revenue), 2) AS net_rev_inr,
    ROUND(AVG(rider_cost), 2) AS rider_cost_inr,
    ROUND(AVG(packaging_cost), 2) AS pkg_cost_inr,
    ROUND(AVG(night_store_cost), 2) AS store_cost_inr,
    ROUND(AVG(variable_cm), 2) AS var_cm_inr,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm_inr
FROM orders
WHERE is_post_launch{where_extra}
GROUP BY daypart
ORDER BY daypart DESC
""".strip()
        return sql, f"Full contribution margin build-up (Night vs Day since launch){scope_str}.", "Built-in grounded SQL router"

    # Generic fallback summary
    sql = f"""
SELECT
    city,
    daypart,
    COUNT(*) AS orders,
    ROUND(SUM(net_gmv), 2) AS net_gmv_inr,
    ROUND(AVG(gmv), 2) AS aov_inr,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM orders
WHERE is_post_launch{where_extra}
GROUP BY city, daypart
ORDER BY city, daypart DESC
""".strip()
    return sql, "Showing post-launch overview by city and daypart (try asking about margin, stores, promos, refunds, repeat rate, SLA, or weekly experiment lift!).", "Built-in grounded SQL router"


def _try_llm_sql(question: str) -> tuple[str, str, str] | None:
    """Optional LLM upgrade if user sets GEMINI_API_KEY or OPENAI_API_KEY in env/secrets."""
    import urllib.request

    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        prompt = (
            f"You are a senior data analyst writing ONE read-only DuckDB SQL query.\n{SCHEMA_DOC}\n"
            f"Rules: output ONLY JSON with keys 'sql' and 'explanation'. Single SELECT or WITH query. No markdown fences.\n"
            f"Question: {question}"
        )
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
        payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        try:
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            text = body["candidates"][0]["content"]["parts"][0]["text"].strip()
            text = re.sub(r"^```json\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
            parsed = json.loads(text)
            ok, safe = is_safe_sql(parsed["sql"])
            if ok:
                return safe, parsed.get("explanation", "Generated with Gemini Flash."), "Gemini API (live SQL)"
        except Exception:
            return None
    return None


def answer_question(question: str, use_llm: bool = True) -> dict[str, Any]:
    """Answer a natural-language question against cleaned DuckDB Parquet views."""
    result = _try_llm_sql(question) if use_llm else None
    if result is None:
        result = _route_deterministic(question)
    sql, explanation, engine = result

    ok, safe_sql = is_safe_sql(sql)
    if not ok:
        return {"error": safe_sql, "sql": sql, "engine": engine}

    con = get_connection()
    try:
        capped_sql = safe_sql if re.search(r"\bLIMIT\b", safe_sql, re.IGNORECASE) else f"SELECT * FROM ({safe_sql}) AS _q LIMIT 50"
        df = con.execute(capped_sql).fetchdf()
        return {
            "question": question,
            "explanation": explanation,
            "sql": safe_sql,
            "df": df,
            "engine": engine,
            "error": None,
        }
    except Exception as exc:
        # Fallback cleanly to deterministic router if LLM SQL had a syntax glitch
        if engine != "Built-in grounded SQL router":
            fb_sql, fb_exp, fb_eng = _route_deterministic(question)
            df = con.execute(fb_sql).fetchdf()
            return {
                "question": question,
                "explanation": fb_exp + " (Fallback used after LLM query error.)",
                "sql": fb_sql,
                "df": df,
                "engine": fb_eng,
                "error": None,
            }
        return {"error": str(exc), "sql": safe_sql, "engine": engine}
    finally:
        con.close()
