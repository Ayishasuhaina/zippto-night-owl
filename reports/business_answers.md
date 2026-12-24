# Zippto Night Owl — Official Business Analysis Answers (12 Questions)

**SQL Script:** `sql/analysis_queries.sql`  
**Validated Source:** `data/processed/` (derived read-only from `1797833337810-zippto_night_owl_v1.1.zip`)  
**Scope Definitions:**
- **Night:** `00:00–03:59:59 IST` (`ist_hour IN (0, 1, 2, 3)`). Zero orders occurred at exact `04:00:00 IST`.
- **Day:** All other hours (`ist_hour >= 4`).
- **Since Launch:** `created_at_ist >= '2026-09-28 00:00:00'` (Weeks 9–16, covering **56** days: `2026-09-28` to `2026-11-22`).

---

## 1. Master Answer Table

| Q# | Question | Metric | Result | Methodology | SQL Query |
|---:|---|---|---|---|---|
| **1** | Total delivered orders after cleaning (all 16 weeks) | Delivered Order Count | **316,981** | `COUNT(DISTINCT order_id)` on `orders_cleaned` where `status = 'DELIVERED'` and `is_test = 0`. | `q1_total_delivered_orders` |
| **2** | Net GMV by city since launch, ranked | Net GMV (INR) & Rank | **1. Bengaluru:** ₹32,123,771.74<br>**2. Mumbai:** ₹29,164,027.49<br>**3. Gurugram:** ₹17,017,372.66<br>**4. Hyderabad:** ₹16,815,852.52 | Left-join `refunds_cleaned` (`base_order_id = order_id`) onto delivered orders since launch; sum `gmv + refunded_gmv` per canonical `city` and rank descending. | `q2_net_gmv_by_city_since_launch` |
| **3** | Night order share since launch | Night Share (%) | **16.89%** (29,343 / 173,726) | `100.0 * night_delivered_orders / total_delivered_orders` since launch. | `q3_night_order_share` |
| **4** | Night and day average order value (GMV) since launch | AOV (INR) | **Night:** ₹475.08<br>**Day:** ₹575.30 | `AVG(gmv)` on delivered orders since launch, grouped by `is_night`. | `q4_aov_night_vs_day` |
| **5** | Night and day on-time delivery % since launch | On-Time % (`delivered_minutes <= promised_minutes`) | **Night:** 80.31% (23,566 / 29,343)<br>**Day:** 66.58% (96,136 / 144,383) | `100.0 * AVG(delivered_minutes <= promised_minutes)` on delivered orders since launch. | `q5_ontime_pct_night_vs_day` |
| **6** | Night and day contribution margin per order since launch | Contribution Margin / Order (INR) | **Night:** **-₹21.52**<br>**Day:** **₹97.17** | `0.22 * (gmv - discount) + delivery_fee - rider_cost - 7.0`, minus `2,300 * 16 night stores * 56 nights` (`₹2,060,800`) for Night, divided by delivered orders. | `q6_contribution_margin_night_vs_day` |
| **7** | City with most negative night contribution margin per order | Worst City & CM / Night Order (INR) | **Hyderabad (-₹52.14 / order)**<br>*(Gurugram: -₹50.65, Mumbai: -₹9.41, Bengaluru: -₹1.77)* | Same unit-economics formula per city, allocating `2,300 * 4 night stores * 56 nights` (`₹515,200`) to each city's night orders. | `q7_city_night_contribution_margin` |
| **8** | Night repeat customer rate since launch | Repeat Rate (%) | **85.72%** (7,687 / 8,968) | Among customers with `>= 1` delivered night order since launch, `%` with `>= 2` distinct night `order_id`s. | `q8_night_repeat_rate` |
| **9** | Night and day refund rates since launch | Refunded GMV as % of Gross GMV | **Night:** 2.72% (₹378,998.28 / ₹13,940,154.26)<br>**Day:** 1.81% (₹1,503,782.75 / ₹83,063,651.18) | Link `refunds_cleaned` to delivered orders via `base_order_id = order_id`; `100.0 * SUM(ABS(refunded_gmv)) / SUM(delivered_gmv)`. | `q9_refund_rate_night_vs_day` |
| **10** | Duplicate order rows removed | Duplicate Rows Removed | **3,685** non-test duplicates<br>*(**3,702** total raw incl. 17 test duplicates)* | `COUNT(*) - COUNT(DISTINCT order_id)` after normalizing `city` and `created_at_ist`. | `q10_duplicates_removed` |
| **11** | Raw rows with timestamps stamped in UTC | Raw UTC Row Count | **102,224** (30.04% of 340,249 raw rows) | Count of raw rows where `source_system = 'legacy_pos'` (100% aligned with `Z`-suffixed UTC strings). | `q11_raw_utc_rows` |
| **12** | Experiment: night orders per assigned user & % lift | Orders / User & Lift (%) | **free_delivery:** 0.746706 (15,754 / 21,098)<br>**control:** 0.650129 (13,589 / 20,902)<br>**Lift:** **+14.85%** | `LEFT JOIN` `experiment_assignment` to delivered night orders since launch; compute `orders / assigned_users` and `% lift vs control`. | `q12_experiment_night_orders_lift` |

---

## 2. Unit Economics Breakdown (Q6 & Q7)

### Night vs. Day Contribution Margin Since Launch (Q6)

| Component | Night (29,343 orders) | Day (144,383 orders) |
|---|---:|---:|
| Net Revenue (`0.22 * (GMV - Discount) + Delivery Fee`) | ₹3,336,581.57 | ₹20,067,264.76 |
| Rider Cost (`cost_rider_by_hour.csv`) | -₹1,701,894.00 | -₹5,026,270.00 |
| Packaging Cost (`₹7.00 / order`) | -₹205,401.00 | -₹1,010,681.00 |
| Night Store Operating Cost (`16 stores × 56 nights × ₹2,300`) | -₹2,060,800.00 | ₹0.00 |
| **Total Contribution Margin** | **-₹631,513.43** | **₹14,030,313.76** |
| **Contribution Margin / Order** | **-₹21.52** | **₹97.17** |

### Night Contribution Margin by City Since Launch (Q7)

| City | Night Orders | Net Revenue | Rider Cost | Packaging Cost | Night Store Cost (4 stores × 56 nights) | CM / Night Order |
|---|---:|---:|---:|---:|---:|---:|
| **Hyderabad** | 5,061 | ₹580,268.83 | ₹293,538.00 | ₹35,427.00 | ₹515,200.00 | **-₹52.14** |
| **Gurugram** | 5,239 | ₹590,355.05 | ₹303,862.00 | ₹36,673.00 | ₹515,200.00 | **-₹50.65** |
| **Mumbai** | 8,973 | ₹1,014,023.42 | ₹520,434.00 | ₹62,811.00 | ₹515,200.00 | **-₹9.41** |
| **Bengaluru** | 10,070 | ₹1,151,934.28 | ₹584,060.00 | ₹70,490.00 | ₹515,200.00 | **-₹1.77** |

---

## 3. Assumptions & Unresolved Data Limitations

1. **Refund Attribution by Original Order Timestamp:** Refund rows (`Oxxxxxxx-R`) carry their own refund-processing timestamp (`created_at_ist`), which differs from the original order's timestamp on all 10,005 refunds (causing 4,303 night/day mismatches and 33 pre/post-launch mismatches if evaluated on the refund row's timestamp). Per `questions.md`, refunds are linked via `base_order_id = order_id` and attributed to the original delivered order's night/day and launch window.
2. **Net Revenue Definition in Contribution Margin (Q6 & Q7):** `cost_sheet.json` specifies `Net revenue = 22% of (GMV - discount) + delivery fee`. Contribution margin is calculated on gross delivered `gmv` per this exact specification; refunded GMV is not deducted from `Net revenue` in Q6/Q7 (if 22% of refunded GMV were also clawed back, Night CM/order would be further negative by ~₹2.84/order).
3. **56-Night Launch Window:** Delivered orders since launch span **56** distinct dates (`2026-09-28` through `2026-11-22`). A small number of post-window refund/cancelled timestamps appear in early hours of `2026-11-23` in `orders_cleaned`, so `launch_days` is anchored to `DELIVERED` order dates (56 nights).
4. **Night Orders at Non-Night-Enabled Stores:** `640` raw rows (`is_night = 1`, since launch) are associated with `night_enabled = False` stores. Night store fixed costs (`₹2,300/store/night`) are strictly applied only to the `16` `night_enabled = True` stores per `cost_sheet.json`.
5. **Duplicate Count Scope (Q10):** `3,702` total duplicate `order_id` rows exist in raw `orders.csv`; `17` of those belong to `is_test = True` rows, leaving **3,685** non-test duplicate rows removed during deduplication. Both figures are reported for completeness.
