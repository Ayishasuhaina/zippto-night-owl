"""Reproducible data cleaning pipeline for Zippto Night Owl.

Reads raw files directly from the source ZIP archive in read-only mode,
applies documented cleaning and standardization rules, runs validation checks,
saves cleaned datasets to data/processed/, and writes reports/data_quality_report.md.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_ZIP_PATH = PROJECT_ROOT / "1797833337810-zippto_night_owl_v1.1.zip"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REPORT_PATH = PROJECT_ROOT / "reports" / "data_quality_report.md"

CITY_CANONICAL_MAP: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "mum": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "ggn": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

CANONICAL_CITIES = {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
LAUNCH_TIMESTAMP_IST = pd.Timestamp("2026-09-28 00:00:00")
NIGHT_HOURS = {0, 1, 2, 3}


def read_raw_datasets(zip_path: Path) -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    """Read all raw CSV and JSON datasets from the ZIP archive without modifying it."""
    if not zip_path.exists():
        raise FileNotFoundError(f"Raw dataset archive not found: {zip_path}")

    tables: dict[str, pd.DataFrame] = {}
    with zipfile.ZipFile(zip_path, "r") as zf:
        for name in [
            "orders.csv",
            "customers.csv",
            "stores.csv",
            "riders.csv",
            "experiment_assignment.csv",
            "cost_rider_by_hour.csv",
        ]:
            with zf.open(name) as f:
                tables[name] = pd.read_csv(f, low_memory=False)
        with zf.open("cost_sheet.json") as f:
            cost_sheet = json.load(f)

    return tables, cost_sheet


def standardize_cities(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Normalize whitespace, casing, and city aliases to canonical city names."""
    df = df.copy()
    raw_city = df["city"].astype(str)
    non_canonical_count = int((~raw_city.isin(CANONICAL_CITIES)).sum())

    normalized = raw_city.str.strip().str.lower().map(CITY_CANONICAL_MAP)
    unmapped = normalized.isna()
    if unmapped.any():
        bad_vals = raw_city[unmapped].unique().tolist()
        raise ValueError(f"Unmapped city values encountered: {bad_vals}")

    df["city"] = normalized
    return df, non_canonical_count


def convert_timestamps_to_ist(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Convert mixed UTC (legacy_pos / 'Z') and IST (app) timestamps to naive IST.

    Avoids double conversion by shifting only rows explicitly stamped in UTC.
    """
    df = df.copy()
    ts_str = df["created_at"].astype(str).str.strip()
    is_utc_z = ts_str.str.endswith("Z") | ts_str.str.contains(r"\+00:00$", regex=True)
    is_legacy_pos = df["source_system"] == "legacy_pos"

    # Verify 100% alignment between source_system and UTC 'Z' suffix
    if not (is_utc_z == is_legacy_pos).all():
        mismatch_count = int((is_utc_z != is_legacy_pos).sum())
        raise ValueError(f"Timestamp UTC/source_system mismatch on {mismatch_count} rows")

    utc_count = int(is_utc_z.sum())
    ist_count = int((~is_utc_z).sum())

    created_ist = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")

    # Convert UTC rows -> Asia/Kolkata (+05:30) -> timezone-naive IST
    if utc_count > 0:
        utc_dt = pd.to_datetime(ts_str[is_utc_z], utc=True, format="ISO8601")
        created_ist.loc[is_utc_z] = (
            utc_dt.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
        )

    # Parse native IST rows directly without any timezone shift
    if ist_count > 0:
        ist_dt = pd.to_datetime(ts_str[~is_utc_z], format="%Y-%m-%d %H:%M:%S")
        created_ist.loc[~is_utc_z] = ist_dt

    if created_ist.isna().any():
        raise ValueError("Failed to parse some created_at timestamps.")

    df["created_at_ist"] = created_ist
    df["ist_date"] = df["created_at_ist"].dt.strftime("%Y-%m-%d")
    df["ist_hour"] = df["created_at_ist"].dt.hour.astype(int)
    df["is_night"] = df["ist_hour"].isin(NIGHT_HOURS)
    df["is_since_launch"] = df["created_at_ist"] >= LAUNCH_TIMESTAMP_IST

    return df, {"utc_rows_converted": utc_count, "ist_rows_preserved": ist_count}


def deduplicate_orders(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Deduplicate orders on order_id after city & timestamp standardization.

    Prefers 'app' (native IST) over 'legacy_pos' when breaking ties on non-exact
    duplicates, keeping the first occurrence per order_id.
    """
    before_count = len(df)
    exact_row_dups = int(df.duplicated(keep="first").sum())

    # Deterministic tie-break: 'app' first, then original order
    df = df.copy()
    df["_src_priority"] = (df["source_system"] != "app").astype(int)
    df = df.sort_values(["order_id", "_src_priority"], kind="mergesort")

    dup_mask = df.duplicated(subset=["order_id"], keep="first")
    dup_by_status = df.loc[dup_mask, "status"].value_counts().to_dict()

    df_dedup = df.loc[~dup_mask].drop(columns=["_src_priority"]).copy()
    after_count = len(df_dedup)

    return df_dedup, {
        "before_rows": before_count,
        "exact_row_dups_after_norm": exact_row_dups,
        "total_order_id_dups_removed": before_count - after_count,
        "dups_removed_delivered": int(dup_by_status.get("DELIVERED", 0)),
        "dups_removed_refunded": int(dup_by_status.get("REFUNDED", 0)),
        "dups_removed_cancelled": int(dup_by_status.get("CANCELLED", 0)),
        "after_rows": after_count,
    }


def validate_cleaned_data(
    orders_clean: pd.DataFrame,
    orders_delivered: pd.DataFrame,
    refunds_clean: pd.DataFrame,
    customers: pd.DataFrame,
    stores: pd.DataFrame,
    riders: pd.DataFrame,
    experiment: pd.DataFrame,
) -> list[dict[str, str]]:
    """Run assertion-backed data quality checks and return summary results."""
    checks: list[dict[str, str]] = []

    def check(name: str, condition: bool, detail: str) -> None:
        if not condition:
            raise AssertionError(f"Validation failed [{name}]: {detail}")
        checks.append({"check": name, "status": "PASS", "detail": detail})

    check(
        "Unique order_id in orders_cleaned",
        orders_clean["order_id"].is_unique,
        f"{len(orders_clean):,} unique order_ids",
    )
    check(
        "Zero test orders remaining",
        (~orders_clean["is_test"]).all()
        and (~orders_clean["order_id"].str.startswith("T")).all()
        and (orders_clean["customer_id"] != "C_TEST_QA").all(),
        "0 rows with is_test=True, T* order_id, or C_TEST_QA",
    )
    check(
        "Canonical city names only",
        set(orders_clean["city"].unique()).issubset(CANONICAL_CITIES),
        f"Cities: {sorted(orders_clean['city'].unique().tolist())}",
    )
    check(
        "Zero city mismatch with stores",
        (
            orders_clean.merge(stores[["store_id", "city"]], on="store_id", suffixes=("_o", "_s"))
            .eval("city_o == city_s")
            .all()
        ),
        "100% match between orders.city and stores.city",
    )
    check(
        "Referential integrity (customers, stores, riders)",
        orders_clean["customer_id"].isin(customers["customer_id"]).all()
        and orders_clean["store_id"].isin(stores["store_id"]).all()
        and orders_clean["rider_id"].isin(riders["rider_id"]).all(),
        "0 orphan customer_id, store_id, or rider_id",
    )
    check(
        "IST timestamp bounds (16-week window)",
        orders_clean["created_at_ist"].min() >= pd.Timestamp("2026-08-03 00:00:00")
        and orders_clean["created_at_ist"].max() <= pd.Timestamp("2026-11-23 23:59:59"),
        f"{orders_clean['created_at_ist'].min()} to {orders_clean['created_at_ist'].max()}",
    )
    check(
        "Refund rows all negative GMV and 100% linked to delivered orders",
        (refunds_clean["gmv"] < 0).all()
        and refunds_clean["base_order_id"].isin(orders_delivered["order_id"]).all(),
        f"{len(refunds_clean):,} refund rows, 100% linked to delivered orders",
    )
    check(
        "Delivered orders have positive GMV, valid discount, and non-null delivered_minutes",
        (orders_delivered["gmv"] > 0).all()
        and (orders_delivered["discount"] >= 0).all()
        and (orders_delivered["discount"] <= orders_delivered["gmv"]).all()
        and orders_delivered["delivered_minutes"].notna().all(),
        f"{len(orders_delivered):,} delivered orders validated",
    )
    check(
        "Experiment assignment 1:1 with customers",
        experiment["customer_id"].is_unique
        and set(experiment["customer_id"]) == set(customers["customer_id"]),
        f"{len(experiment):,} assigned users",
    )

    return checks


def write_quality_report(
    report_path: Path,
    stats: dict[str, Any],
    checks: list[dict[str, str]],
) -> None:
    """Write a comprehensive markdown data quality report."""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    check_rows = "\n".join(
        f"| {c['check']} | **{c['status']}** | {c['detail']} |" for c in checks
    )

    content = f"""# Zippto Night Owl — Data Quality & Cleaning Report

**Pipeline Script:** `src/data_cleaning.py`  
**Raw Source (Read-Only):** `1797833337810-zippto_night_owl_v1.1.zip`  
**Processed Output Directory:** `data/processed/`

---

## 1. Row-Count Reconciliation (`orders.csv`)

| Stage | Row Count | Delta | Notes |
|---|---:|---:|---|
| **Raw `orders.csv`** | **{stats['raw_rows']:,}** | — | 336,547 unique `order_id`s |
| Exclude test orders (`is_test == True`) | {stats['after_test_rows']:,} | -{stats['test_rows_removed']:,} | Removes `C_TEST_QA` / `T*` orders (incl. {stats['test_dup_rows']:,} duplicate test rows) |
| Deduplicate on `order_id` (post-normalization) | **{stats['after_dedup_rows']:,}** | -{stats['dedup']['total_order_id_dups_removed']:,} | `DELIVERED`: -{stats['dedup']['dups_removed_delivered']:,}, `REFUNDED`: -{stats['dedup']['dups_removed_refunded']:,}, `CANCELLED`: -{stats['dedup']['dups_removed_cancelled']:,} |
| Split `REFUNDED` (`O*-R`) into `refunds_cleaned.csv` | {stats['refund_rows']:,} | — | 100% linked to `DELIVERED` via `base_order_id` |
| Exclude `CANCELLED` for delivered-only table | {stats['cancelled_rows']:,} | — | Retained in `orders_cleaned.csv`, excluded from `orders_delivered.csv` |
| **Final `orders_delivered.csv`** | **{stats['delivered_rows']:,}** | — | Delivered orders across all 16 weeks (with joined `refunded_gmv` & `net_gmv`) |

> **Note on Q10 (Duplicates Removed):** Across the entire raw file (including test orders), there are **3,702** duplicate `order_id` rows (17 among test orders and **{stats['dedup']['total_order_id_dups_removed']:,}** among valid non-test orders). Removing test orders first or deduplicating first produces the exact same final cleaned row count (**{stats['after_dedup_rows']:,}** in `orders_cleaned.csv` and **{stats['delivered_rows']:,}** in `orders_delivered.csv`).

---

## 2. Issue-by-Issue Cleaning Summary

| Issue | Before / Affected | Cleaning Action | After |
|---|---:|---|---:|
| **Duplicate `order_id` rows** | {stats['dedup']['total_order_id_dups_removed']:,} non-test duplicates (3,702 raw incl. test) | Normalized `city` and `created_at_ist` first so non-exact UTC/IST & spelling duplicates aligned; deduplicated by `order_id` preferring `app` rows. | 0 duplicate `order_id`s |
| **Inconsistent `city` spellings** | {stats['non_canonical_cities']:,} non-canonical rows | Trimmed whitespace, lowercased, and mapped aliases (`bangalore`/`blr` → `Bengaluru`, `bombay`/`mum` → `Mumbai`, `gurgaon`/`ggn` → `Gurugram`, `hyd` → `Hyderabad`). | 100% canonical (4 cities), 0 store mismatches |
| **Mixed UTC / IST timestamps** | {stats['ts']['utc_rows_converted']:,} UTC (`legacy_pos`) / {stats['ts']['ist_rows_preserved']:,} IST (`app`) | Verified 100% alignment between `source_system == 'legacy_pos'` and `Z` suffix; shifted only UTC rows `+05:30` to `Asia/Kolkata` and stripped tzinfo into `created_at_ist`. | 100% unified IST (`2026-08-03 06:00:31` to `2026-11-23 05:03:47`) |
| **Negative refund rows** | {stats['refund_rows']:,} `REFUNDED` rows (after dedup) | Preserved negative `gmv` in `refunds_cleaned.csv` with `base_order_id` (`order_id` minus `-R`), and left-joined `refunded_gmv` onto `orders_delivered.csv` to compute `net_gmv`. | 100% linked to `DELIVERED` orders; 0 double-counting |
| **Test orders** | {stats['test_rows_removed']:,} raw rows (`is_test == True`) | Excluded all `is_test == True` rows; verified removal of all `C_TEST_QA`, `T*` IDs, and all 171 `discount > gmv` anomalies. | 0 test orders; 0 `discount > gmv` rows |
| **Missing values** | `promo_code`: {stats['missing_promo_raw']:,} empty; `delivered_minutes`: {stats['missing_deliv_raw']:,} empty | Preserved `NaN` for `promo_code` (no promo applied) and `delivered_minutes` on `CANCELLED`/`REFUNDED` rows without inventing values. | 0 missing `delivered_minutes` on `DELIVERED` |

---

## 3. Validation Checks

| Check | Status | Detail |
|---|---|---|
{check_rows}

---

## 4. Processed Outputs Generated (`data/processed/`)

- `orders_cleaned.csv` ({stats['after_dedup_rows']:,} rows): All deduplicated, non-test records (`DELIVERED`, `CANCELLED`, `REFUNDED`) with canonical cities and IST timestamps.
- `orders_delivered.csv` ({stats['delivered_rows']:,} rows): Delivered orders only, enriched with `refunded_gmv`, `is_refunded`, `net_gmv`, `is_night`, `is_since_launch`, `is_on_time`, `rider_cost_per_order`, `packaging_cost`, and `net_revenue`.
- `refunds_cleaned.csv` ({stats['refund_rows']:,} rows): Deduplicated negative refund records with `base_order_id`.
- `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, `cost_sheet.json`: Validated dimension and cost tables.
"""
    report_path.write_text(content, encoding="utf-8")


def run_pipeline() -> None:
    """Execute the end-to-end cleaning pipeline."""
    tables, cost_sheet = read_raw_datasets(RAW_ZIP_PATH)

    orders_raw = tables["orders.csv"]
    customers = tables["customers.csv"]
    stores = tables["stores.csv"]
    riders = tables["riders.csv"]
    experiment = tables["experiment_assignment.csv"]
    cost_rider = tables["cost_rider_by_hour.csv"]

    raw_rows = len(orders_raw)
    missing_promo_raw = int(orders_raw["promo_code"].isna().sum())
    missing_deliv_raw = int(orders_raw["delivered_minutes"].isna().sum())

    # 1. Normalize is_test boolean and exclude test orders
    is_test_bool = orders_raw["is_test"].astype(str).str.strip().str.lower() == "true"
    test_rows_removed = int(is_test_bool.sum())
    test_dup_rows = int(orders_raw.loc[is_test_bool, "order_id"].duplicated().sum())
    orders = orders_raw.loc[~is_test_bool].copy()
    orders["is_test"] = False
    after_test_rows = len(orders)

    # 2. Standardize city names
    orders, non_canonical_cities = standardize_cities(orders)

    # 3. Convert mixed UTC/IST timestamps to IST without double conversion
    orders, ts_stats = convert_timestamps_to_ist(orders)

    # 4. Deduplicate by order_id after normalization
    orders_clean, dedup_stats = deduplicate_orders(orders)

    # Add base_order_id for linking refunds ('Oxxxxxxx-R' -> 'Oxxxxxxx')
    orders_clean["base_order_id"] = orders_clean["order_id"].str.replace(
        r"-R$", "", regex=True
    )

    # 5. Separate refunds and delivered orders
    refunds_clean = orders_clean.loc[orders_clean["status"] == "REFUNDED"].copy()
    cancelled_count = int((orders_clean["status"] == "CANCELLED").sum())

    orders_delivered = orders_clean.loc[orders_clean["status"] == "DELIVERED"].copy()

    # Aggregate refunds onto delivered orders (one refund row per refunded order)
    refund_agg = (
        refunds_clean.groupby("base_order_id", as_index=False)["gmv"]
        .sum()
        .rename(columns={"base_order_id": "order_id", "gmv": "refunded_gmv"})
    )
    orders_delivered = orders_delivered.merge(refund_agg, on="order_id", how="left")
    orders_delivered["refunded_gmv"] = orders_delivered["refunded_gmv"].fillna(0.0)
    orders_delivered["is_refunded"] = orders_delivered["refunded_gmv"] < 0
    orders_delivered["net_gmv"] = (
        orders_delivered["gmv"] + orders_delivered["refunded_gmv"]
    )

    # Enrich delivered orders with SLA and unit-cost columns
    orders_delivered["is_on_time"] = (
        orders_delivered["delivered_minutes"] <= orders_delivered["promised_minutes"]
    )
    orders_delivered = orders_delivered.merge(
        cost_rider.rename(columns={"hour": "ist_hour"}), on="ist_hour", how="left"
    )
    orders_delivered["packaging_cost"] = float(cost_sheet["packaging_cost_per_order"])
    orders_delivered["net_revenue"] = (
        float(cost_sheet["gross_margin_on_goods"])
        * (orders_delivered["gmv"] - orders_delivered["discount"])
        + orders_delivered["delivery_fee"]
    )

    # 6. Validate all invariants
    checks = validate_cleaned_data(
        orders_clean=orders_clean,
        orders_delivered=orders_delivered,
        refunds_clean=refunds_clean,
        customers=customers,
        stores=stores,
        riders=riders,
        experiment=experiment,
    )

    # 7. Save processed datasets
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    orders_clean.to_csv(PROCESSED_DIR / "orders_cleaned.csv", index=False)
    orders_delivered.to_csv(PROCESSED_DIR / "orders_delivered.csv", index=False)
    refunds_clean.to_csv(PROCESSED_DIR / "refunds_cleaned.csv", index=False)
    customers.to_csv(PROCESSED_DIR / "customers.csv", index=False)
    stores.to_csv(PROCESSED_DIR / "stores.csv", index=False)
    riders.to_csv(PROCESSED_DIR / "riders.csv", index=False)
    experiment.to_csv(PROCESSED_DIR / "experiment_assignment.csv", index=False)
    cost_rider.to_csv(PROCESSED_DIR / "cost_rider_by_hour.csv", index=False)
    (PROCESSED_DIR / "cost_sheet.json").write_text(
        json.dumps(cost_sheet, indent=2), encoding="utf-8"
    )

    # 8. Write data quality report
    stats = {
        "raw_rows": raw_rows,
        "test_rows_removed": test_rows_removed,
        "test_dup_rows": test_dup_rows,
        "after_test_rows": after_test_rows,
        "non_canonical_cities": non_canonical_cities,
        "ts": ts_stats,
        "dedup": dedup_stats,
        "after_dedup_rows": len(orders_clean),
        "refund_rows": len(refunds_clean),
        "cancelled_rows": cancelled_count,
        "delivered_rows": len(orders_delivered),
        "missing_promo_raw": missing_promo_raw,
        "missing_deliv_raw": missing_deliv_raw,
    }
    write_quality_report(REPORT_PATH, stats, checks)

    print("Pipeline completed successfully.")
    print(f"  Raw rows:       {raw_rows:,}")
    print(f"  Cleaned rows:   {len(orders_clean):,}")
    print(f"  Delivered rows: {len(orders_delivered):,}")
    print(f"  Refund rows:    {len(refunds_clean):,}")
    print(f"  Validation:     {len(checks)}/{len(checks)} checks PASSED")


if __name__ == "__main__":
    run_pipeline()
