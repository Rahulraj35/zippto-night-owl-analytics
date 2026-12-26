# Zippto Night Owl: Are Late-Night Orders Making or Losing Money?

**India AI Open · Round 2 · Data Analyst (Gen AI) Build**  
By **Rahul Raj** ([`Rahulraj35`](https://github.com/Rahulraj35)) · Data period: **3 Aug – 22 Nov 2026** (Night launch: **28 Sep 2026, 00:00 IST**)

> **TL;DR:** **Fix Night Owl — don't kill it, don't subsidize it.**  
> Headline night contribution margin is **−₹21.52/order** (**−₹6.32 L** over 8 weeks), yet orders earn **+₹48.71 variable CM (+₹61.99 at ₹25 fee)** before fixed store overhead. Two things cause the loss: **(1)** free delivery wastes **₹193 per incremental order** while its lift decays from **+36.6% (W9) to −0.03% (W16, p = 0.994)**, and **(2)** **84% of losses** come from running 4 half-full stores each in Gurugram & Hyderabad (~23 orders/store-night vs 37.1 breakeven at ₹25 fee).  
> Ending free delivery and consolidating Gurugram & Hyderabad from **4 → 2** night stores swings 8-week CM from **−₹6.32 L → +₹1.39 L (+₹50.1 L/yr turnaround)**.

---

## Quick Links

| Deliverable | Link |
|---|---|
| **Full Analytical Report (PDF)** | [`reports/zippto_night_owl_report.pdf`](reports/zippto_night_owl_report.pdf) |
| **1-Page CFO Decision Memo (PDF / MD)** | [`reports/zippto_cfo_memo.pdf`](reports/zippto_cfo_memo.pdf) · [`reports/cfo_memo.md`](reports/cfo_memo.md) |
| **Executed Jupyter Notebook** | [`notebooks/zippto_night_owl_analysis.ipynb`](notebooks/zippto_night_owl_analysis.ipynb) |
| **DuckDB SQL Pipeline & Queries** | [`sql/01_clean_and_model.sql`](sql/01_clean_and_model.sql) · [`sql/02_twelve_questions.sql`](sql/02_twelve_questions.sql) · [`sql/03_unit_economics.sql`](sql/03_unit_economics.sql) · [`sql/04_experiment_and_bonus.sql`](sql/04_experiment_and_bonus.sql) |
| **Live Streamlit Dashboard** | [**zippto-night-owl-analytics.streamlit.app**](https://zippto-night-owl-analytics-9hxfwyqvanajo2qjnr6pns.streamlit.app/) *(public, live)* |

---

## The 12 Business Questions (Verified: 16/16 SQL ↔ Pandas Checks Pass)

| # | Question | Answer |
|---|---|---|
| Q01 | Delivered orders after cleaning (all 16 weeks) | **316,981** delivered orders |
| Q02 | Net GMV (GMV − refunds) by city since launch, ranked | **#1 Bengaluru:** ₹3,21,23,771.74 · **#2 Mumbai:** ₹2,91,64,027.49 · **#3 Gurugram:** ₹1,70,17,372.66 · **#4 Hyderabad:** ₹1,68,15,852.52 |
| Q03 | Share of orders since launch that are night orders | **16.89%** (`29,343 / 173,726`) |
| Q04 | Average order value (GMV), night vs day since launch | **Night:** ₹475.08 · **Day:** ₹575.30 |
| Q05 | On-time % (delivered ≤ promised minutes) since launch | **Night:** 80.31% *(15-min SLA)* · **Day:** 66.58% *(10-min SLA)* |
| Q06 | Contribution margin per order since launch | **Night:** **−₹21.52/order** · **Day:** **+₹97.17/order** |
| Q07 | City with most negative CM per night order | **Hyderabad:** **−₹52.14/order** (total night CM: −₹2,63,896.17) |
| Q08 | Night repeat rate (≥2 night orders among night users) | **85.72%** (`7,687 / 8,968` customers) |
| Q09 | Refund rate (refunded GMV / GMV) since launch | **Night:** 2.72% · **Day:** 1.81% |
| Q10 | Duplicate order rows removed | **3,702** duplicate `order_id` rows (`1,133` exact + `2,569` cross-system/spelling pairs) |
| Q11 | Raw rows with timestamps stamped in UTC | **102,224** raw rows (`30.04%`, 100% of `legacy_pos`) |
| Q12 | Experiment: night orders/assigned user & % lift | **Free delivery:** 0.7467 · **Control:** 0.6501 · **Lift:** **+14.86%** *(pooled; W16 = −0.03%, p = 0.994)* |

---

## Key Visual Findings

![Margin Waterfall](reports/figures/02_margin_waterfall.png)
![City CM and Breakeven](reports/figures/03_city_cm_breakeven.png)
![Novelty Decay](reports/figures/04_novelty_decay.png)
![Forecast and Scenarios](reports/figures/06_forecast_scenarios.png)

---

## Checklist Coverage (Mandatory M1–M7 + All 3 Bonuses)

- **M1 Data Quality:** Full ledger (`outputs/data_quality_ledger.json`), waterfall chart, cross-system duplicate diagnosis (`1,133` exact vs `3,702` `order_id`), `UTC → IST` shift (`8,769` hidden night orders = 29.9% of night volume after app-preferred dedup), 13 → 4 city spelling cleanup, 917 raw test rows removed, 10,005 unique `-R` refund rows joined by base `order_id`.
- **M2 Unit Economics:** Full build-up (`GMV → discount → 22% goods GP + fee → −rider −packaging −store overhead`) by hour band, hour, city, experiment group, and all 16 night-enabled stores, using an explicit `16 × 56 = 896` store-night SQL spine plus refund-adjusted sensitivities (`−22% GM` and `−100% GMV`).
- **M3 The 12 Questions:** Answer table + exact DuckDB SQL in `sql/02_twelve_questions.sql`, PDF report, notebook, and Streamlit tab.
- **M4 Experiment Readout:** SRM (`χ² = 0.915, p = 0.339`), city independence (`p = 0.493`), pre-launch balance + tenure-adjusted OLS check, ITT & conditional metrics with 95% CIs (Welch t + bootstrap), CUPED (`var reduction 0.01%`), 80%-power MDE (`±6.5%`), city HTE, and clustered OLS novelty decay (`treat × week = −0.00338`, `p = 5.4×10⁻¹⁴`).
- **M5 Dashboard (`app.py`):** Warm Cream editorial theme (`#F7F3EA`, `#39372F`, `#777064`, `#625F55`, `#FFFDF8`, `#D5C5B5` with earthy terracotta/sage/ochre accents), filtered by city, hour band, week, experiment group, and margin basis, with full drill-down tables.
- **M6 CFO Memo (1 Page):** Crisp single-page PDF (`reports/zippto_cfo_memo.pdf`) + Markdown copy (`reports/cfo_memo.md`).
- **M7 AI Judgment:** Documented honestly in the report PDF (p.11), Streamlit tab, and below — including real bugs caught during verification (`discount > gmv` accidentally counting 10,005 negative refund rows; pre- vs post-app-dedup UTC share `30.1%` → `29.9%`; zero-lift `control × 2` volume check exposing Mumbai at `−₹1.41/order`).
- **Bonus 1 (Day Halo):** Parallel-trends DiD (`−0.053`, `p = 0.087`) + randomized RCT check (`+0.039`, `p = 0.125`) — no daytime habit halo found.
- **Bonus 2 (4-Week Forecast):** 14-day out-of-sample backtest across 4 models; damped weekly **Holt-Winters** won (`MAE = 15.49 ord/day`, `MAPE = 3.12%`). W17–W20 forecast: **14,157 orders** (`95% PI: 12,681–15,633`).
- **Bonus 3 (Ask the Data Chat):** Built into Tab 7 of `app.py` — safe read-only DuckDB NL-to-SQL engine (works offline with zero API keys; optional Gemini Flash upgrade via `GEMINI_API_KEY` secret).

---

## Repository Structure

```text
zippto-night-owl-analytics/
├── app.py                              # Interactive Streamlit dashboard + Ask-the-Data chat
├── .streamlit/config.toml              # Warm Cream theme config
├── requirements.txt                    # Lean Streamlit Cloud dependencies
├── requirements-dev.txt                # Dev deps (matplotlib, reportlab, nbclient)
├── data/
│   ├── raw/zippto_night_owl_v1.1.zip   # Original dataset archive (v1.1)
│   └── processed/*.parquet             # Clean ZSTD Parquet tables for fast app startup
├── sql/
│   ├── 01_clean_and_model.sql          # Raw CSV -> clean orders + 896 store-night spine
│   ├── 02_twelve_questions.sql         # Q01–Q12 exact DuckDB queries
│   ├── 03_unit_economics.sql           # Hour bands, city/store economics, breakeven
│   └── 04_experiment_and_bonus.sql     # User-level panel, weekly lift, day-halo base
├── src/
│   ├── theme.py                        # Shared Warm Cream editorial palette & INR helpers
│   ├── pipeline.py                     # Executes SQL, writes Parquet + pandas cross-check
│   ├── analysis.py                     # M4 stats, Bonus 1 DiD/RCT, Bonus 2 forecast
│   ├── scenarios.py                    # Counterfactual profitability simulations
│   ├── ask_data.py                     # Safe read-only NL-to-DuckDB SQL engine
│   ├── generate_charts.py              # 8 Matplotlib editorial print figures
│   ├── generate_reports.py             # Builds 1-page CFO memo + 11-page PDF report
│   └── build_notebook.py               # Generates & executes Jupyter notebook
├── notebooks/
│   └── zippto_night_owl_analysis.ipynb # Executed 21-cell walkthrough notebook
├── outputs/*.json                      # Verified JSON summaries for reproducibility
└── reports/
    ├── zippto_cfo_memo.pdf             # Standalone 1-page CFO memo
    ├── zippto_night_owl_report.pdf     # Full 11-page analytical report
    ├── cfo_memo.md                     # Markdown CFO memo
    └── figures/*.png                   # Embedded editorial charts
```

## Run Locally

```bash
pip install -r requirements-dev.txt
# Extract data/raw/zippto_night_owl_v1.1.zip into data/raw/extracted/ to re-run from raw CSV:
python src/pipeline.py
python src/analysis.py
python src/scenarios.py
python src/generate_charts.py
python src/generate_reports.py
python src/build_notebook.py

# Launch the dashboard (uses pre-built Parquet files immediately):
streamlit run app.py
```

## Visual Identity

Designed around a warm editorial print palette rather than default dark/blue templates:

| Element | Colour | Hex |
|---|---|---|
| Main background | Warm Cream | `#F7F3EA` |
| Primary text | Dark Charcoal Brown | `#39372F` |
| Secondary text | Muted Taupe | `#777064` |
| Card text | Warm Grey | `#625F55` |
| Input / card background | Off White | `#FFFDF8` |
| Borders & rules | Soft Beige | `#D5C5B5` |
| Accents | Burnt Terracotta · Forest Sage · Brick Crimson · Ochre | `#B85A2B` · `#3E6B5C` · `#9E3A33` · `#B88A32` |
