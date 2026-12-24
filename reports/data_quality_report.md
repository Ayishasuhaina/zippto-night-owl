# Zippto Night Owl — Data Quality & Cleaning Report

**Pipeline Script:** `src/data_cleaning.py`  
**Raw Source (Read-Only):** `1797833337810-zippto_night_owl_v1.1.zip`  
**Processed Output Directory:** `data/processed/`

---

## 1. Row-Count Reconciliation (`orders.csv`)

| Stage | Row Count | Delta | Notes |
|---|---:|---:|---|
| **Raw `orders.csv`** | **340,249** | — | 336,547 unique `order_id`s |
| Exclude test orders (`is_test == True`) | 339,332 | -917 | Removes `C_TEST_QA` / `T*` orders (incl. 17 duplicate test rows) |
| Deduplicate on `order_id` (post-normalization) | **335,647** | -3,685 | `DELIVERED`: -3,461, `REFUNDED`: -123, `CANCELLED`: -101 |
| Split `REFUNDED` (`O*-R`) into `refunds_cleaned.csv` | 10,005 | — | 100% linked to `DELIVERED` via `base_order_id` |
| Exclude `CANCELLED` for delivered-only table | 8,661 | — | Retained in `orders_cleaned.csv`, excluded from `orders_delivered.csv` |
| **Final `orders_delivered.csv`** | **316,981** | — | Delivered orders across all 16 weeks (with joined `refunded_gmv` & `net_gmv`) |

> **Note on Q10 (Duplicates Removed):** Across the entire raw file (including test orders), there are **3,702** duplicate `order_id` rows (17 among test orders and **3,685** among valid non-test orders). Removing test orders first or deduplicating first produces the exact same final cleaned row count (**335,647** in `orders_cleaned.csv` and **316,981** in `orders_delivered.csv`).

---

## 2. Issue-by-Issue Cleaning Summary

| Issue | Before / Affected | Cleaning Action | After |
|---|---:|---|---:|
| **Duplicate `order_id` rows** | 3,685 non-test duplicates (3,702 raw incl. test) | Normalized `city` and `created_at_ist` first so non-exact UTC/IST & spelling duplicates aligned; deduplicated by `order_id` preferring `app` rows. | 0 duplicate `order_id`s |
| **Inconsistent `city` spellings** | 102,084 non-canonical rows | Trimmed whitespace, lowercased, and mapped aliases (`bangalore`/`blr` → `Bengaluru`, `bombay`/`mum` → `Mumbai`, `gurgaon`/`ggn` → `Gurugram`, `hyd` → `Hyderabad`). | 100% canonical (4 cities), 0 store mismatches |
| **Mixed UTC / IST timestamps** | 101,970 UTC (`legacy_pos`) / 237,362 IST (`app`) | Verified 100% alignment between `source_system == 'legacy_pos'` and `Z` suffix; shifted only UTC rows `+05:30` to `Asia/Kolkata` and stripped tzinfo into `created_at_ist`. | 100% unified IST (`2026-08-03 06:00:31` to `2026-11-23 05:03:47`) |
| **Negative refund rows** | 10,005 `REFUNDED` rows (after dedup) | Preserved negative `gmv` in `refunds_cleaned.csv` with `base_order_id` (`order_id` minus `-R`), and left-joined `refunded_gmv` onto `orders_delivered.csv` to compute `net_gmv`. | 100% linked to `DELIVERED` orders; 0 double-counting |
| **Test orders** | 917 raw rows (`is_test == True`) | Excluded all `is_test == True` rows; verified removal of all `C_TEST_QA`, `T*` IDs, and all 171 `discount > gmv` anomalies. | 0 test orders; 0 `discount > gmv` rows |
| **Missing values** | `promo_code`: 280,899 empty; `delivered_minutes`: 18,921 empty | Preserved `NaN` for `promo_code` (no promo applied) and `delivered_minutes` on `CANCELLED`/`REFUNDED` rows without inventing values. | 0 missing `delivered_minutes` on `DELIVERED` |

---

## 3. Validation Checks

| Check | Status | Detail |
|---|---|---|
| Unique order_id in orders_cleaned | **PASS** | 335,647 unique order_ids |
| Zero test orders remaining | **PASS** | 0 rows with is_test=True, T* order_id, or C_TEST_QA |
| Canonical city names only | **PASS** | Cities: ['Bengaluru', 'Gurugram', 'Hyderabad', 'Mumbai'] |
| Zero city mismatch with stores | **PASS** | 100% match between orders.city and stores.city |
| Referential integrity (customers, stores, riders) | **PASS** | 0 orphan customer_id, store_id, or rider_id |
| IST timestamp bounds (16-week window) | **PASS** | 2026-08-03 06:00:31 to 2026-11-23 05:03:47 |
| Refund rows all negative GMV and 100% linked to delivered orders | **PASS** | 10,005 refund rows, 100% linked to delivered orders |
| Delivered orders have positive GMV, valid discount, and non-null delivered_minutes | **PASS** | 316,981 delivered orders validated |
| Experiment assignment 1:1 with customers | **PASS** | 42,000 assigned users |

---

## 4. Processed Outputs Generated (`data/processed/`)

- `orders_cleaned.csv` (335,647 rows): All deduplicated, non-test records (`DELIVERED`, `CANCELLED`, `REFUNDED`) with canonical cities and IST timestamps.
- `orders_delivered.csv` (316,981 rows): Delivered orders only, enriched with `refunded_gmv`, `is_refunded`, `net_gmv`, `is_night`, `is_since_launch`, `is_on_time`, `rider_cost_per_order`, `packaging_cost`, and `net_revenue`.
- `refunds_cleaned.csv` (10,005 rows): Deduplicated negative refund records with `base_order_id`.
- `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, `cost_sheet.json`: Validated dimension and cost tables.
