# Zippto Night Owl — Late-Night Order Profitability & Experiment Analysis

An end-to-end data engineering, SQL analytics, statistical experimentation, and interactive Streamlit dashboard project evaluating the profitability and causal impact of **Zippto Night Owl** (00:00–04:00 IST delivery, launched Week 9 on 28 September 2026).

---

## Key Findings

- **316,981** validated delivered orders across 16 weeks (3 Aug – 22 Nov 2026 IST) after removing **917** test rows and **3,685** non-test duplicate `order_id` rows (3,702 raw duplicates total).
- **Night Profitability:** Night orders represent **16.89%** of volume since launch (29,343 orders), with **80.31%** on-time delivery (vs. 66.58% Day), but generate **-₹21.52** contribution margin per order (vs. **+₹97.17** Day) due to ₹58/order rider cost and ₹2,300/store/night fixed operating cost across 16 night-enabled stores.
- **City Economics:** **Hyderabad** (-₹52.14/night order) and **Gurugram** (-₹50.65/night order) drive the largest losses; **Bengaluru** (-₹1.77/night order) is near breakeven.
- **Free-Delivery Experiment:** Randomisation is balanced (SRM $p = 0.341$, city $\chi^2\ p = 0.493$). The treatment lifted night orders/user by **+14.85%** (95% CI `[+10.30%, +19.41%]`, $p = 1.66 \times 10^{-10}$), but **decayed from +36.57% in Week 9 to -0.03% in Week 16** (novelty effect), did not improve unique buyer conversion ($p = 0.377$), and reduced variable contribution margin per user by **-30.96%** (-₹12.48/user, $p = 5.50 \times 10^{-48}$).

---

## Features

- **Reproducible Cleaning Pipeline** (`src/data_cleaning.py`): Reads raw ZIP archive in read-only mode, standardizes city names, converts mixed UTC (`legacy_pos`) and IST (`app`) timestamps without double conversion, deduplicates by `order_id`, links negative refund rows (`O*-R`), excludes test orders, and runs 9 assertion-backed validation checks.
- **Audited SQL Analytics** (`sql/analysis_queries.sql`): Production SQL queries answering all 12 official business questions, cross-validated against Pandas.
- **Interactive Streamlit Dashboard** (`app.py`):
  - Dynamic KPI cards (Delivered Orders, Net GMV, AOV, Contribution Margin/Order, Repeat Rate)
  - Sidebar filters: City, Hour Band, Week Range, Experiment Group
  - 4 tabs: Profitability & City Economics, Trends/SLA/Refunds, Free-Delivery Experiment (with 95% CIs, p-values, and weekly novelty decay), and Drill-Down Tables

---

## Technology Stack

- **Language:** Python 3.11+
- **Data & Statistics:** Pandas, NumPy, SciPy, SQLite
- **Visualization & App:** Streamlit, Plotly
- **Reporting:** Markdown, HTML/CSS → PDF

---

## Repository Structure

```text
zippto/
├── 1797833337810-zippto_night_owl_v1.1.zip   # Raw dataset archive (read-only)
├── app.py                                    # Streamlit interactive dashboard
├── requirements.txt                          # Python dependencies
├── .streamlit/
│   └── config.toml                           # Streamlit browser config
├── src/
│   └── data_cleaning.py                      # Reproducible cleaning & validation pipeline
├── sql/
│   └── analysis_queries.sql                  # SQL queries for all 12 business questions
├── data/
│   └── processed/                            # Validated cleaned CSV/JSON outputs
└── reports/
    ├── data_quality_report.md                # Cleaning reconciliation & validation log
    ├── business_answers.md                   # Complete 12-question answer table
    ├── CFO_Memo.md                           # One-page executive CFO memo
    └── Zippto_Night_Owl_Final_Report.pdf     # Comprehensive PDF report
```

---

## Local Setup Instructions

1. **Clone the repository and install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Run the data cleaning pipeline (optional — `data/processed/` is already generated):**
   ```bash
   python src/data_cleaning.py
   ```
3. **Launch the Streamlit dashboard:**
   ```bash
   streamlit run app.py
   ```

---

## Streamlit Community Cloud Deployment

1. Push this repository to a public (or connected private) GitHub repository.
2. Go to [share.streamlit.io](https://share.streamlit.io) and click **New app**.
3. Select the repository, branch (`main`), and set **Main file path** to `app.py`.
4. Ensure `requirements.txt`, `.streamlit/config.toml`, and `data/processed/` are committed in the repository (note: `orders_delivered.csv` is ~65 MB and `orders_cleaned.csv` is ~55 MB, both under GitHub's 100 MB file limit).
5. Click **Deploy**. No secrets or API keys are required, and the app opens publicly without login.
