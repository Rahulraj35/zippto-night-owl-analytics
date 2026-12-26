"""Comprehensive raw data quality audit for Zippto Night Owl v1.1."""
from pathlib import Path
import json
import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "extracted"

pd.set_option("display.max_columns", 50)
pd.set_option("display.max_rows", 200)
pd.set_option("display.width", 200)

con = duckdb.connect()

print("=== COST SHEET ===")
print(json.dumps(json.loads((RAW / "cost_sheet.json").read_text()), indent=2))
print("\n=== RIDER COST BY HOUR ===")
print(pd.read_csv(RAW / "cost_rider_by_hour.csv").to_string(index=False))

print("\n=== TABLE SHAPES & NULLS ===")
for name in ["orders.csv", "customers.csv", "stores.csv", "riders.csv", "experiment_assignment.csv"]:
    df = pd.read_csv(RAW / name, low_memory=False)
    print(f"\n--- {name}: shape={df.shape} ---")
    print("dtypes:\n", df.dtypes.to_string())
    print("nulls:\n", df.isna().sum().to_string())
    print("exact duplicate rows:", int(df.duplicated().sum()))

orders = pd.read_csv(RAW / "orders.csv", low_memory=False, dtype={"order_id": str, "customer_id": str, "store_id": str, "rider_id": str, "city": str, "created_at": str, "source_system": str, "status": str, "promo_code": str})
customers = pd.read_csv(RAW / "customers.csv")
stores = pd.read_csv(RAW / "stores.csv")
riders = pd.read_csv(RAW / "riders.csv")
exp = pd.read_csv(RAW / "experiment_assignment.csv")

print("\n=== ORDERS DEEP AUDIT ===")
print("\n1. status value counts:")
print(orders["status"].value_counts(dropna=False))

print("\n2. is_test value counts:")
print(orders["is_test"].value_counts(dropna=False))

print("\n3. source_system value counts:")
print(orders["source_system"].value_counts(dropna=False))

print("\n4. created_at format patterns:")
orders["has_T"] = orders["created_at"].str.contains("T", na=False)
orders["has_Z"] = orders["created_at"].str.contains("Z", na=False)
orders["has_plus"] = orders["created_at"].str.contains(r"\+", na=False)
orders["has_offset"] = orders["created_at"].str.contains(r"\+\d\d:\d\d|-\d\d:\d\d", na=False)
orders["ts_len"] = orders["created_at"].str.len()
print(orders.groupby(["source_system", "has_T", "has_Z", "has_offset", "ts_len"], dropna=False).size().reset_index(name="n"))

print("\n5. sample created_at per (source_system, has_Z):")
for (ss, hz), grp in orders.groupby(["source_system", "has_Z"], dropna=False):
    print(f"  ({ss}, has_Z={hz}): {grp['created_at'].head(5).tolist()}")

print("\n6. city raw value counts (with repr):")
vc_city = orders["city"].value_counts(dropna=False)
for k, v in vc_city.items():
    print(f"  {repr(k)}: {v}")

print("\n7. promo_code value counts:")
print(orders["promo_code"].value_counts(dropna=False))

print("\n8. order_id duplicates & patterns:")
print("total rows:", len(orders))
print("unique order_id:", orders["order_id"].nunique(dropna=False))
print("duplicated(keep='first') on order_id:", int(orders["order_id"].duplicated(keep="first").sum()))
print("duplicated(keep='first') on all cols:", int(orders.duplicated(keep="first").sum()))
dup_oid_mask = orders["order_id"].duplicated(keep=False)
dup_oid_df = orders[dup_oid_mask].sort_values("order_id")
print("rows participating in duplicate order_id:", len(dup_oid_df))
# Check if duplicate order_ids ever differ in any column
diff_cols = []
grp_nunq = dup_oid_df.groupby("order_id").nunique(dropna=False)
for col in orders.columns:
    if col in ("order_id", "has_T", "has_Z", "has_plus", "has_offset", "ts_len"):
        continue
    cnt_diff = int((grp_nunq[col] > 1).sum())
    if cnt_diff > 0:
        diff_cols.append((col, cnt_diff))
print("duplicate order_ids differing by column:", diff_cols)
if diff_cols:
    sample_oids = grp_nunq[grp_nunq[diff_cols[0][0]] > 1].index[:5].tolist()
    print("sample differing duplicate order_ids:")
    print(dup_oid_df[dup_oid_df["order_id"].isin(sample_oids)][["order_id","customer_id","store_id","city","created_at","source_system","status","gmv","discount","delivery_fee","is_test"]])

# Check order_id with trailing -R or unusual patterns
orders["oid_suffix"] = orders["order_id"].str.extract(r"(-[A-Za-z0-9]+)$")
print("\norder_id suffixes:")
print(orders["oid_suffix"].value_counts(dropna=False))
print("order_ids matching ^O\\d{7}$:", int(orders["order_id"].str.match(r"^O\d{7}$", na=False).sum()))
non_std = orders[~orders["order_id"].str.match(r"^O\d{7}(-R)?$", na=False)]
print("non-standard order_ids count:", len(non_std))
if len(non_std) > 0:
    print(non_std.head(20))

print("\n9. Refund rows inspection:")
ref = orders[orders["status"] == "REFUNDED"]
print("status==REFUNDED rows:", len(ref))
print("gmv < 0 rows:", int((orders["gmv"] < 0).sum()))
print("status!=REFUNDED & gmv<=0:", len(orders[(orders["status"] != "REFUNDED") & (orders["gmv"] <= 0)]))
print("status==REFUNDED & gmv>=0:", len(orders[(orders["status"] == "REFUNDED") & (orders["gmv"] >= 0)]))
print("refund rows exact dupes on all cols:", int(ref.duplicated().sum()))
print("refund rows dupes on order_id:", int(ref["order_id"].duplicated().sum()))
print("refund base_oid extraction check:")
ref_base = ref["order_id"].str.replace(r"-R$", "", regex=True)
orig_oids = set(orders[orders["status"] != "REFUNDED"]["order_id"])
print("refund base_oid in non-refunded orders:", int(ref_base.isin(orig_oids).sum()), "/", len(ref))
# Check refund amount vs original gmv
orig_map = orders[orders["status"] == "DELIVERED"].drop_duplicates("order_id").set_index("order_id")
ref_check = ref.copy()
ref_check["base_oid"] = ref_base
ref_check = ref_check.merge(orig_map[["gmv", "discount", "delivery_fee", "city", "store_id", "customer_id", "created_at", "source_system", "is_test"]], left_on="base_oid", right_index=True, how="left", suffixes=("_ref", "_orig"))
ref_check["diff_abs"] = ref_check["gmv_ref"].abs() - ref_check["gmv_orig"]
print("refund |gmv| vs orig gmv summary:")
print(ref_check["diff_abs"].describe())
print("partial refunds (|gmv_ref| < gmv_orig - 0.01):", int((ref_check["diff_abs"] < -0.01).sum()))
print("exact full refunds (|diff| <= 0.01):", int((ref_check["diff_abs"].abs() <= 0.01).sum()))
print("over-refunds (|gmv_ref| > gmv_orig + 0.01):", int((ref_check["diff_abs"] > 0.01).sum()))
print("refunds with missing orig:", int(ref_check["gmv_orig"].isna().sum()))
if ref_check["gmv_orig"].isna().sum() > 0:
    print("sample missing orig refunds:")
    print(ref_check[ref_check["gmv_orig"].isna()][["order_id", "base_oid", "gmv_ref", "customer_id_ref"]].head(10))
    # check status of those base_oids in all orders
    all_oid_status = orders.drop_duplicates("order_id").set_index("order_id")["status"]
    print("status of base_oid for missing-DELIVERED refunds:")
    print(ref_check[ref_check["gmv_orig"].isna()]["base_oid"].map(all_oid_status).value_counts(dropna=False))
print("duplicate base_oids among refunds:", int(ref_base.duplicated().sum()))
print("refund discount/delivery_fee summary:")
print(ref[["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes", "is_test"]].describe(include="all"))
print("refund source_system counts:", ref["source_system"].value_counts(dropna=False).to_dict())
print("refund is_test counts:", ref["is_test"].value_counts(dropna=False).to_dict())

print("\n10. Numeric ranges on non-refund rows:")
non_ref = orders[orders["status"] != "REFUNDED"]
print(non_ref[["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]].describe(percentiles=[0.001, 0.01, 0.05, 0.5, 0.95, 0.99, 0.999]))
print("delivery_fee unique values:", sorted(non_ref["delivery_fee"].dropna().unique().tolist()))
print("promised_minutes unique values:", sorted(non_ref["promised_minutes"].dropna().unique().tolist()))
print("discount > gmv:", int((non_ref["discount"] > non_ref["gmv"]).sum()))
print("discount < 0:", int((non_ref["discount"] < 0).sum()))
print("delivery_fee < 0:", int((non_ref["delivery_fee"] < 0).sum()))
print("delivered_minutes <= 0:", int((non_ref["delivered_minutes"] <= 0).sum()))
print("delivered_minutes > 100:", int((non_ref["delivered_minutes"] > 100).sum()))
print("DELIVERED with null delivered_minutes:", int(((orders["status"] == "DELIVERED") & orders["delivered_minutes"].isna()).sum()))
print("CANCELLED with non-null delivered_minutes:", int(((orders["status"] == "CANCELLED") & orders["delivered_minutes"].notna()).sum()))
print("Extreme GMV (>5000 or <50):")
print("  gmv < 50:", int((non_ref["gmv"] < 50).sum()))
print("  gmv > 5000:", int((non_ref["gmv"] > 5000).sum()))
print(non_ref[non_ref["gmv"] > 5000].head(10)[["order_id","customer_id","city","status","gmv","discount","delivery_fee","is_test","created_at"]])

print("\n11. Referential integrity & customer/store/rider checks:")
print("orders customer_id not in customers:", int((~orders["customer_id"].isin(customers["customer_id"])).sum()))
print("  unique unknown customer_ids:", orders.loc[~orders["customer_id"].isin(customers["customer_id"]), "customer_id"].unique()[:20])
print("orders store_id not in stores:", int((~orders["store_id"].isin(stores["store_id"])).sum()))
print("orders rider_id not in riders:", int((~orders["rider_id"].isin(riders["rider_id"])).sum()))
print("customers unique city:", customers["city"].unique().tolist())
print("customers signup_date range:", customers["signup_date"].min(), "to", customers["signup_date"].max())
print("customers duplicate customer_id:", int(customers["customer_id"].duplicated().sum()))
print("stores duplicate store_id:", int(stores["store_id"].duplicated().sum()))
print("riders duplicate rider_id:", int(riders["rider_id"].duplicated().sum()))
print("exp duplicate customer_id:", int(exp["customer_id"].duplicated().sum()))
print("exp group counts:\n", exp["experiment_group"].value_counts(dropna=False))
print("exp assigned_at counts:\n", exp["assigned_at"].value_counts(dropna=False))
print("customers not in exp:", int((~customers["customer_id"].isin(exp["customer_id"])).sum()))
print("exp not in customers:", int((~exp["customer_id"].isin(customers["customer_id"])).sum()))

print("\n12. Test orders deep dive:")
tests = orders[orders["is_test"] == True]
print("is_test==True count:", len(tests))
print("  by status:", tests["status"].value_counts(dropna=False).to_dict())
print("  by source_system:", tests["source_system"].value_counts(dropna=False).to_dict())
print("  duplicate order_ids among is_test==True:", int(tests["order_id"].duplicated().sum()))
print("  duplicate order_ids overlapping test & non-test:", len(set(tests["order_id"]) & set(orders[orders["is_test"] != True]["order_id"])))
print("  sample test rows:")
print(tests.head(10)[["order_id","customer_id","store_id","city","created_at","source_system","status","gmv","discount","delivery_fee","is_test"]])
# Any suspicious test-like customer_id or promo_code?
print("  customer_ids starting with TEST or not matching ^C\\d{6}$:", orders.loc[~orders["customer_id"].str.match(r"^C\d{6}$", na=False), "customer_id"].value_counts().head(20).to_dict())

print("\n13. Overlap of issues (duplicates vs test vs refund vs UTC vs city vs cancelled):")
print("orders exact duplicates breakdown:")
dup_first = orders.duplicated(keep="first")
print(orders[dup_first].groupby(["status", "is_test", "source_system"], dropna=False).size().reset_index(name="n"))
print("source_system vs has_Z mismatch:")
print(orders.groupby(["source_system", "has_Z"], dropna=False).size().reset_index(name="n"))

print("\n14. Timestamp parsing & range in IST:")
ts_utc = pd.to_datetime(orders.loc[orders["has_Z"], "created_at"], utc=True)
ts_ist = pd.to_datetime(orders.loc[~orders["has_Z"], "created_at"]).dt.tz_localize("Asia/Kolkata")
ts_all_ist = pd.concat([ts_utc.dt.tz_convert("Asia/Kolkata"), ts_ist]).sort_index()
print("IST min:", ts_all_ist.min(), "IST max:", ts_all_ist.max())
# Check if any legacy_pos without Z or app with Z
print("app with hour distribution (raw):")
app_hours = ts_ist.dt.hour.value_counts().sort_index()
leg_utc_hours = ts_utc.dt.hour.value_counts().sort_index()
leg_ist_hours = ts_utc.dt.tz_convert("Asia/Kolkata").dt.hour.value_counts().sort_index()
hour_df = pd.DataFrame({"app_IST": app_hours, "legacy_raw_UTC_hr": leg_utc_hours, "legacy_converted_IST_hr": leg_ist_hours}).fillna(0).astype(int)
print(hour_df)

print("\n15. Store city vs order city consistency:")
def norm_city(c):
    if pd.isna(c):
        return None
    s = str(c).strip().lower()
    mapping = {"bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru", "bengalore": "Bengaluru",
               "mumbai": "Mumbai", "bombay": "Mumbai", "bom": "Mumbai",
               "gurugram": "Gurugram", "gurgaon": "Gurugram", "ggn": "Gurugram",
               "hyderabad": "Hyderabad", "hyd": "Hyderabad"}
    return mapping.get(s, f"UNMAPPED:{repr(c)}")

orders["city_norm"] = orders["city"].map(norm_city)
print("unmapped cities:", orders[orders["city_norm"].str.startswith("UNMAPPED", na=False)]["city"].value_counts().to_dict())
o_st = orders.merge(stores, on="store_id", suffixes=("_ord", "_store"))
print("order city_norm != store city:", int((o_st["city_norm"] != o_st["city_store"]).sum()))
o_ri = orders.merge(riders, on="rider_id", suffixes=("_ord", "_rider"))
print("order city_norm != rider city:", int((o_ri["city_norm"] != o_ri["city_rider"]).sum()))
o_cu = orders.merge(customers, on="customer_id", suffixes=("_ord", "_cust"))
print("order city_norm != customer city:", int((o_cu["city_norm"] != o_cu["city_cust"]).sum()))

print("\n16. Non-night-enabled stores placing night orders (after IST conversion)?")
orders["ts_ist"] = ts_all_ist.reindex(orders.index)
orders["hour_ist"] = orders["ts_ist"].dt.hour
o_st2 = orders.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
o_st2 = o_st2[(o_st2["status"] == "DELIVERED") & (o_st2["is_test"] == False) & (~o_st2["order_id"].duplicated())]
print("Night orders (00-04 IST) by night_enabled:")
print(o_st2[o_st2["hour_ist"] < 4].groupby(["night_enabled", o_st2["ts_ist"] >= "2026-09-28 00:00:00+05:30"]).size())
print("Pre-launch orders (before 2026-09-28 IST) hour distribution:")
print(o_st2[o_st2["ts_ist"] < "2026-09-28 00:00:00+05:30"]["hour_ist"].value_counts().sort_index().to_dict())
print("Post-launch orders (>= 2026-09-28 IST) hour distribution:")
print(o_st2[o_st2["ts_ist"] >= "2026-09-28 00:00:00+05:30"]["hour_ist"].value_counts().sort_index().to_dict())
print("\nUnique dates in dataset (IST):")
dates = o_st2["ts_ist"].dt.date.sort_values().unique()
print(f"count={len(dates)}, min={dates[0]}, max={dates[-1]}")
print("Expected 16 weeks = 112 days:", len(dates) == 112)
post_dates = o_st2[o_st2["ts_ist"] >= "2026-09-28 00:00:00+05:30"]["ts_ist"].dt.date.sort_values().unique()
print(f"Post-launch dates: count={len(post_dates)}, min={post_dates[0]}, max={post_dates[-1]}")
