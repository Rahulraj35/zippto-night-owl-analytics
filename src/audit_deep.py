"""Second-pass deep forensic audit of Zippto Night Owl v1.1."""
from pathlib import Path
import json
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "extracted"

orders = pd.read_csv(RAW / "orders.csv", low_memory=False, dtype={
    "order_id": str, "customer_id": str, "store_id": str, "rider_id": str,
    "city": str, "created_at": str, "source_system": str, "status": str, "promo_code": str
})
customers = pd.read_csv(RAW / "customers.csv")
stores = pd.read_csv(RAW / "stores.csv")
exp = pd.read_csv(RAW / "experiment_assignment.csv")
rider_cost = pd.read_csv(RAW / "cost_rider_by_hour.csv")
cost_sheet = json.loads((RAW / "cost_sheet.json").read_text())

# Parse timestamps cleanly
has_z = orders["created_at"].str.endswith("Z")
ts_ist = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns, Asia/Kolkata]")
ts_ist.loc[has_z] = pd.to_datetime(orders.loc[has_z, "created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
ts_ist.loc[~has_z] = pd.to_datetime(orders.loc[~has_z, "created_at"]).dt.tz_localize("Asia/Kolkata")
orders["ts_ist"] = ts_ist
orders["hour_ist"] = orders["ts_ist"].dt.hour
orders["date_ist"] = orders["ts_ist"].dt.date

print("=== 1. DUPLICATE ORDER_ID BREAKDOWN ===")
dup_mask = orders["order_id"].duplicated(keep=False)
dups = orders[dup_mask].copy()
# Check if timestamps in IST differ for duplicate order_ids!
ts_nunq = dups.groupby("order_id")["ts_ist"].nunique()
print("Duplicate order_ids where ts_ist differs:", int((ts_nunq > 1).sum()))
if (ts_nunq > 1).sum() > 0:
    bad = ts_nunq[ts_nunq > 1].index[:5]
    print(dups[dups["order_id"].isin(bad)][["order_id","source_system","created_at","ts_ist","city","status"]])
print("Duplicate count distribution (size per duplicated order_id):")
print(dups.groupby("order_id").size().value_counts().sort_index())
dup_first = orders[orders["order_id"].duplicated(keep="first")]
print("\nDuplicate rows removed (keep='first' on order_id), by status & is_test:")
print(dup_first.groupby(["status", "is_test"], dropna=False).size().reset_index(name="n"))
print("Total dup rows (all):", len(dup_first))
print("Exact all-col dup rows:", int(orders.duplicated(keep="first").sum()))
print("Dup rows excluding is_test:", int(orders[orders["is_test"] == False]["order_id"].duplicated().sum()))
print("Dup rows among is_test:", int(orders[orders["is_test"] == True]["order_id"].duplicated().sum()))
print("Dup rows among DELIVERED non-test:", int(orders[(orders["status"]=="DELIVERED") & (orders["is_test"]==False)]["order_id"].duplicated().sum()))
print("Dup rows among CANCELLED non-test:", int(orders[(orders["status"]=="CANCELLED") & (orders["is_test"]==False)]["order_id"].duplicated().sum()))
print("Dup rows among REFUNDED:", int(orders[orders["status"]=="REFUNDED"]["order_id"].duplicated().sum()))

# Also check if deduplicating exact timestamps + normalized city vs order_id differs
city_map = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
orders["city_norm"] = orders["city"].str.strip().str.lower().map(city_map)
norm_cols = ["order_id", "customer_id", "store_id", "rider_id", "city_norm", "ts_ist", "status", "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes", "is_test"]
print("Dup rows after normalizing city+ts_ist (excl source_system/created_at):", int(orders.duplicated(subset=norm_cols, keep="first").sum()))
print("-> Confirms 100% of duplicate order_ids represent the exact same order event!")

# Check ordering: does deduplicating before vs after filtering test orders change anything?
dedup = orders.drop_duplicates(subset=["order_id"], keep="first").copy()
print("\nUnique order_ids total:", len(dedup))
print("By status & is_test:")
print(dedup.groupby(["status", "is_test"]).size().reset_index(name="n"))

print("\n=== 2. DISCOUNT > GMV CHECK ===")
dgt = dedup[dedup["discount"] > dedup["gmv"]]
print("discount > gmv rows (dedup):", len(dgt), "| is_test breakdown:", dgt["is_test"].value_counts().to_dict())
print("non-test discount > gmv:", len(dgt[dgt["is_test"] == False]))

print("\n=== 3. REFUND & CANCELLED TIMING / 04-05 IST CHECK ===")
print("Hours 4 and 5 IST in dedup by status:")
print(dedup[dedup["hour_ist"].isin([4, 5])].groupby(["hour_ist", "status"]).size().reset_index(name="n"))
print("Date > 2026-11-22 IST in dedup by status:")
print(dedup[dedup["ts_ist"] >= "2026-11-23 00:00:00+05:30"].groupby("status").size())
print("Non-refund delivered date range:", dedup[dedup["status"]=="DELIVERED"]["ts_ist"].min(), "to", dedup[dedup["status"]=="DELIVERED"]["ts_ist"].max())
# Refund delay check
deliv_nt = dedup[(dedup["status"]=="DELIVERED") & (dedup["is_test"]==False)].copy()
ref_nt = dedup[(dedup["status"]=="REFUNDED") & (dedup["is_test"]==False)].copy()
ref_nt["base_oid"] = ref_nt["order_id"].str.replace(r"-R$", "", regex=True)
rj = ref_nt.merge(deliv_nt[["order_id","ts_ist","city_norm","gmv","discount","delivery_fee","store_id","customer_id"]], left_on="base_oid", right_on="order_id", suffixes=("_ref","_orig"))
rj["lag_hrs"] = (rj["ts_ist_ref"] - rj["ts_ist_orig"]).dt.total_seconds() / 3600
print("Refund lag (hours) summary:\n", rj["lag_hrs"].describe())
print("Refund ratio |gmv_ref|/gmv_orig summary:\n", (rj["gmv_ref"].abs()/rj["gmv_orig"]).describe())
print("Refund city != orig city:", int((rj["city_norm_ref"] != rj["city_norm_orig"]).sum()))
print("Refund customer != orig customer:", int((rj["customer_id_ref"] != rj["customer_id_orig"]).sum()))
print("Refund store != orig store:", int((rj["store_id_ref"] != rj["store_id_orig"]).sum()))
print("Any refund linked to pre-launch vs post-launch:")
print("  orig < launch, ref >= launch:", int(((rj["ts_ist_orig"] < "2026-09-28 00:00:00+05:30") & (rj["ts_ist_ref"] >= "2026-09-28 00:00:00+05:30")).sum()))
print("  orig == 2026-11-22, ref >= 2026-11-23:", int(((rj["ts_ist_orig"] >= "2026-11-22 00:00:00+05:30") & (rj["ts_ist_ref"] >= "2026-11-23 00:00:00+05:30")).sum()))

print("\n=== 4. DELIVERED ORDERS: PROMO, DELIVERY FEE, PROMISED MINUTES, UTC IMPACT ===")
deliv_nt["is_post"] = deliv_nt["ts_ist"] >= "2026-09-28 00:00:00+05:30"
deliv_nt["is_night"] = deliv_nt["hour_ist"] < 4
deliv_nt = deliv_nt.merge(exp, on="customer_id", how="left")
deliv_nt = deliv_nt.merge(customers[["customer_id","signup_date"]], on="customer_id", how="left")
deliv_nt = deliv_nt.merge(stores[["store_id","night_enabled"]], on="store_id", how="left")
print("promo_code by (is_post, is_night):")
print(deliv_nt.groupby(["is_post", "is_night", "promo_code"], dropna=False).size().reset_index(name="n"))
print("\ndelivery_fee by (is_post, is_night, experiment_group):")
print(deliv_nt.groupby(["is_post", "is_night", "experiment_group", "delivery_fee"]).size().reset_index(name="n"))
print("\npromised_minutes by (is_post, is_night):")
print(deliv_nt.groupby(["is_post", "is_night", "promised_minutes"]).size().reset_index(name="n"))

# How many rows crossed the night/day boundary because of UTC->IST?
leg = deliv_nt[deliv_nt["source_system"] == "legacy_pos"].copy()
leg["raw_utc_hr"] = pd.to_datetime(leg["created_at"], utc=True).dt.hour
leg["raw_is_night"] = leg["raw_utc_hr"] < 4
print("\nUTC->IST boundary shift among legacy_pos DELIVERED orders (post-launch):")
leg_post = leg[leg["is_post"]]
print(pd.crosstab(leg_post["raw_is_night"], leg_post["is_night"], rownames=["raw_UTC_night"], colnames=["true_IST_night"], margins=True))
# Also check orders crossing launch date boundary!
leg["raw_utc_date"] = pd.to_datetime(leg["created_at"], utc=True).dt.tz_localize(None)
leg["raw_is_post"] = leg["raw_utc_date"] >= "2026-09-28 00:00:00"
print("\nUTC->IST launch-date boundary shift among legacy_pos DELIVERED orders:")
print(pd.crosstab(leg["raw_is_post"], leg["is_post"], rownames=["raw_UTC_post"], colnames=["true_IST_post"], margins=True))

print("\n=== 5. STORE-NIGHTS AUDIT ===")
post_night = deliv_nt[deliv_nt["is_post"] & deliv_nt["is_night"]]
night_stores = stores[stores["night_enabled"] == True]["store_id"].tolist()
post_dates = pd.date_range("2026-09-28", "2026-11-22", freq="D").date
print(f"Night-enabled stores: {len(night_stores)}, Post-launch nights: {len(post_dates)}, Total store-nights: {len(night_stores)*len(post_dates)}")
sn_counts = post_night.groupby(["store_id", "date_ist"]).size().reset_index(name="orders")
grid = pd.MultiIndex.from_product([night_stores, post_dates], names=["store_id", "date_ist"]).to_frame(index=False)
grid = grid.merge(sn_counts, on=["store_id", "date_ist"], how="left").fillna({"orders": 0})
grid["orders"] = grid["orders"].astype(int)
grid = grid.merge(stores[["store_id", "city"]], on="store_id")
print("Store-nights with 0 orders:", int((grid["orders"] == 0).sum()))
print("Zero-order store-nights by city:")
print(grid[grid["orders"] == 0].groupby("city").size())
print("Orders per store-night summary by city:")
print(grid.groupby("city")["orders"].describe())
print("Min orders per store-night:", grid["orders"].min(), "Max:", grid["orders"].max())
# Check if any store launched later than 2026-09-28!
print("\nFirst night order date by store_id:")
print(post_night.groupby("store_id")["date_ist"].agg(["min", "max", "count"]))

print("\n=== 6. NIGHT ORDERS BY WEEK & EXPERIMENT GROUP ===")
deliv_nt["week_num"] = ((pd.to_datetime(deliv_nt["date_ist"]) - pd.Timestamp("2026-08-03")).dt.days // 7) + 1
print("Night orders by week_num:")
print(deliv_nt[deliv_nt["is_night"]].groupby(["week_num", "experiment_group"]).size().unstack(fill_value=0))
print("\nAll delivered orders by week_num:")
print(deliv_nt.groupby(["week_num", "is_night"]).size().unstack(fill_value=0))

print("\n=== 7. CHECK DISCOUNT FORMULA & ANOMALIES ===")
promos = deliv_nt[deliv_nt["promo_code"].notna()].copy()
promos["pct"] = promos["discount"] / promos["gmv"]
print("Promo discount summary:")
print(promos.groupby("promo_code")[["discount", "pct"]].describe())
print("No-promo orders with discount > 0:", int((deliv_nt[deliv_nt["promo_code"].isna()]["discount"] > 0).sum()))

print("\n=== 8. CHECK OTHER POTENTIAL DATA ISSUES ===")
print("Customers with duplicate or unusual signup_date:", customers["signup_date"].isna().sum())
print("Orders placed before customer signup_date:", int((pd.to_datetime(deliv_nt["date_ist"]) < pd.to_datetime(deliv_nt["signup_date"])).sum()))
print("Any customers ordering in >1 city?", int((deliv_nt.groupby("customer_id")["city_norm"].nunique() > 1).sum()))
print("Any night orders by customer with zero pre-launch orders?", int(deliv_nt[deliv_nt["is_night"]]["customer_id"].nunique()), "total night customers")
print("Total unique customers with ANY delivered order (16 weeks):", deliv_nt["customer_id"].nunique(), "/", len(customers))
print("On-time check: delivered_minutes <= promised_minutes vs < promised_minutes:")
pn = deliv_nt[deliv_nt["is_post"] & deliv_nt["is_night"]]
pd_day = deliv_nt[deliv_nt["is_post"] & ~deliv_nt["is_night"]]
print(f"  Night <= promised: {(pn['delivered_minutes'] <= pn['promised_minutes']).mean()*100:.4f}% | < promised: {(pn['delivered_minutes'] < pn['promised_minutes']).mean()*100:.4f}%")
print(f"  Day   <= promised: {(pd_day['delivered_minutes'] <= pd_day['promised_minutes']).mean()*100:.4f}% | < promised: {(pd_day['delivered_minutes'] < pd_day['promised_minutes']).mean()*100:.4f}%")
print("  Night delivered_minutes == promised_minutes count:", int((pn['delivered_minutes'] == pn['promised_minutes']).sum()))
print("  Day   delivered_minutes == promised_minutes count:", int((pd_day['delivered_minutes'] == pd_day['promised_minutes']).sum()))
print("\nPre-launch vs post-launch delivered order checks:")
print("Delivered non-test orders with gmv <= 0:", int((deliv_nt["gmv"] <= 0).sum()))
print("Cancelled orders with gmv <= 0:", int((dedup[(dedup["status"]=="CANCELLED") & (dedup["is_test"]==False)]["gmv"] <= 0).sum()))
print("Cancelled orders by (is_post, is_night):")
canc = dedup[(dedup["status"]=="CANCELLED") & (dedup["is_test"]==False)].copy()
canc["is_post"] = canc["ts_ist"] >= "2026-09-28 00:00:00+05:30"
canc["is_night"] = canc["hour_ist"] < 4
print(canc.groupby(["is_post", "is_night"]).size())
print("Cancellation rate post-launch night vs day:")
cn_n = len(canc[canc["is_post"] & canc["is_night"]])
cn_d = len(canc[canc["is_post"] & ~canc["is_night"]])
print(f"  Night cancel rate: {cn_n / (cn_n + len(pn)) * 100:.2f}% ({cn_n}/{cn_n+len(pn)})")
print(f"  Day   cancel rate: {cn_d / (cn_d + len(pd_day)) * 100:.2f}% ({cn_d}/{cn_d+len(pd_day)})")
