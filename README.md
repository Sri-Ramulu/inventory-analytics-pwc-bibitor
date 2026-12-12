<p align="center"><img src="docs/banner.png" alt="Olive Grove Markets · Store Inventory Planning" width="100%"></p>

# Olive Grove Markets · Store Inventory Planning

**Stop what won't sell. Rescue what will run out.**  
One rule tells buyers which orders to stop and which item-store pairs to rescue each week, without losing sales.

![Python](https://img.shields.io/badge/Python-notebooks-3776AB?style=flat-square) ![DuckDB](https://img.shields.io/badge/DuckDB-SQL-FFF000?style=flat-square) ![Apache Iceberg](https://img.shields.io/badge/Apache%20Iceberg-lakehouse-4E8EE9?style=flat-square) ![Trino](https://img.shields.io/badge/Trino-query-DD00A1?style=flat-square) ![SeaweedFS](https://img.shields.io/badge/SeaweedFS-k3s-2D9C9C?style=flat-square) ![LightGBM](https://img.shields.io/badge/LightGBM-forecast-2E7D32?style=flat-square) ![Excel](https://img.shields.io/badge/Excel-scorecard-217346?style=flat-square) ![Power BI](https://img.shields.io/badge/Power%20BI-issue%20tree-F2C811?style=flat-square) ![Tableau](https://img.shields.io/badge/Tableau-closed%20loop-E97627?style=flat-square)

**SCOR P3 Plan Source** · *How much of each item should each store hold, and when should it reorder?*

Project ② of three connected supply chain projects: ① Walmart M5 (forecast and range) → ② PwC Bibitor (stock rule) → ③ AdventureWorks (dated make and buy plan).

> Built on the PwC Bibitor case-study data (80 stores, 15.6M rows), presented as Olive Grove Markets. The case files have no open license, so they stay out of this repository.

## The result

| July–December, replayed day by day | What the stores did | With the rule |
|---|---|---|
| Stock turns (a year, at cost) | 6.73 | **7.20** |
| Average stock at cost | $51.0M | **$47.9M** |
| Empty-shelf pair-days | 7.28M | **1.27M** (−82.6%) |
| Demand served | 98.07% | **98.35%** |

Replayed against the stores' own orders; with no change the replay reproduces the stock ledger exactly. A replay, not a live trial.

## See it

| Scorecard · Excel | Issue tree · Power BI |
|---|---|
| ![Scorecard](docs/screenshots/scorecard.png) | ![Issue tree](docs/screenshots/issue_tree.png) |
| **What happened?** The North Star and a balanced scorecard, every figure a formula. | **Why did it happen?** The change split into its drivers, down to the root cause. |

**Closed loop · Tableau.** Prediction against outcome, action against outcome, and drift, rescored every cycle.

![Closed loop](docs/screenshots/closed_loop.png)

Architecture and schema: [`reports/01_architecture.png`](reports/01_architecture.png) · [`reports/02_schema.png`](reports/02_schema.png). All dashboards as PDFs in [`dashboards/`](dashboards/).

## Contents

[The problem](#the-problem) · [How it works](#how-it-works) · [What's in it](#whats-in-it) · [What is checked, and what isn't](#what-is-checked-and-what-isnt) · [Seven stages in detail](#seven-stages-seven-files) · [How to run](#how-to-run) · [Built with](#built-with)

## The problem

Olive Grove Markets runs 80 stores and 271,660 item-store pairs. At year end 28.9% of stock is excess, yet 22.5% of pairs ran out during the year: too much of the wrong stock, too little of the right. Buyers need a rule that fixes both at once.

## How it works

1. **Land.** PwC's six case files sit in SeaweedFS object storage on k3s.
2. **Build.** The notebooks build a lakehouse in DuckDB (Bronze → Silver → Gold, a galaxy schema) and keep every layer as Iceberg tables, loaded and counted back by Trino.
3. **Explain.** A balanced scorecard (Excel) and an issue tree (Power BI): faster selling lifted turns by 1.87, extra stock took back 0.80.
4. **Predict.** LightGBM forecasts demand and scores which pairs will run out, 28 days ahead.
5. **Decide.** Stop any order that would take a pair above 90 days of cover; rescue pairs at their reorder point every week.
6. **Close the loop.** A Tableau dashboard tracks the rule month by month and flags forecast drift.

## What's in it

| | |
|---|---|
| Lakehouse | SeaweedFS → DuckDB → Iceberg on Trino · galaxy schema: 4 shared dimensions, 5 facts, 9 of 9 tests, rows, units and dollars reconciled to the cent |
| Notebooks | `03_foundation` · `04_descriptive` · `05_diagnostic` · `08_predictive` · `09_prescriptive` |
| Dashboards | `06_scorecard.xlsx` (Excel) · `07_issue_tree.pbip` (Power BI) · `10_closed_loop.twb` (Tableau), each also as a PDF |
| Reports | Architecture and schema diagrams, a 24 × 36 in poster, a business deck and a 14-slide technical deck |

## What is checked, and what isn't

**Checked:**

- 9 of 9 data tests pass; rows, units and dollars reconcile to the cent.
- The replay with no change gives back the stock ledger exactly before any rule is tested.
- 14 versions of the rule replayed day by day; the chosen one beats what the stores did on turns, stock and empty shelves.
- Dashboards opened and refreshed in Excel, Power BI Desktop and Tableau Public.

**Not checked, or limits of the solution:**

- The stop rule alone loses sales: 96.41% served against 98.07%. It needs the weekly rescue.
- December runs 15.9% low, so the rule cannot plan the holiday build.
- Gross margin fell 1.7 points; this project does not address it.
- No live trial yet: next is sending the stop list and rescue orders to buyers monthly and comparing stores that follow them with stores that don't.

## Seven stages, seven files

| Stage | File | Tool | Status |
|---|---|---|---|
| 1 · Foundational | `notebooks/03_foundation.ipynb` · Catalog + First Look, `notebooks/04_descriptive.ipynb` · Descriptive, and section 1 of `notebooks/05_diagnostic.ipynb` · Prepare | Notebook (SQL on DuckDB) | ✅ Built |
| 2 · Descriptive | Section 2 of `notebooks/05_diagnostic.ipynb` · North Star + Scorecard, and `dashboards/06_scorecard.xlsx` · Dashboard 1 · Scorecard | Notebook (SQL on DuckDB) · Excel | ✅ Built |
| 3 · Diagnostic | Section 3 of `notebooks/05_diagnostic.ipynb` · Drivers + Root Cause, and `dashboards/07_issue_tree.pbip` · Dashboard 2 · Issue Tree | Notebook (SQL on DuckDB) · Power BI (PBIP project) | ✅ Built |
| 4 · Predictive | `notebooks/08_predictive.ipynb` · Prediction | Notebook (SQL + LightGBM) | ✅ Built |
| 5 · Prescriptive | `notebooks/09_prescriptive.ipynb` · Decision | Notebook (SQL + replay) | ✅ Built |
| 6 · Cognitive | `dashboards/10_closed_loop.twb` · Dashboard 3 · Closed Loop | Tableau (4 extracts) | ✅ Built |
| 7 · Fully Mature | `reports/11_poster.pdf` · Poster | PDF, 24 × 36 in | ✅ Built |

## Stage 1 in one look

| | |
|---|---|
| Design | Lakehouse · galaxy schema |
| Stack | SeaweedFS on k3s keeps PwC's six files → the notebooks bring them and build every layer in DuckDB → Iceberg tables keep every layer, loaded and counted back by Trino (`platform/README.md`) |
| Layers | Bronze (the 6 files as delivered, names left out) · Silver (5 typed tables) · Gold (the galaxy and 5 KPI tables) |
| Source | 6 PwC case-study files · 15,646,659 rows · no open license, so the files are not in this repository |
| Model | 4 shared dimensions · 5 facts · 9 of 9 tests pass · rows, units and dollars reconcile to the cent |
| Rebuilt | Stock on hand for every item in every store: opening + received − sold = closing on 274,649 of 274,649 pairs |
| Catalog | `data/exports/03_foundation/`: data needs, architecture, source files and columns, collection log with control totals, PII tags, rule checks, model tests, registry |
| Gaps found | 1,336 invoices that do not match their order · 1,740 item-store pairs with two key spellings · 208 lines with a zero price |

## Stage 2 in one look

| | |
|---|---|
| North Star | Stock turns: 6.01 times a year at cost (5.44 in Jan–Jun, 6.51 in Jul–Dec) |
| Scorecard | Financial · Customer · Process · Growth, two KPIs each; every figure is a formula over Notebook 05's export |
| Situation | 28.9% of year-end stock is excess while 22.5% of item-store pairs ran out at least once |
| Source | `data/exports/06_scorecard/` (monthly.csv, year.csv), written by Notebook 05 |
| Checks | 8 of 8 control totals tie to Notebook 05 (Guide sheet) · no earlier year exists, so the two halves of 2016 are compared |

## Stage 3 in one look

| | |
|---|---|
| Issue tree | Stock turns 6.01 = $313.4M sales at cost ÷ $52.2M average stock · year-end stock = 66.3% working + 28.9% excess + 4.8% not judged |
| Insight | The stock is not too large, it is in the wrong pairs: 28.9% of year-end stock is excess while 22.5% of item-store pairs ran out |
| Root cause | Buying follows habit, not cover: $32.7M of purchases went to pairs already over 90 days of stock, and run-outs with nothing on order last 54.5 days (83.3% of empty-shelf days) |
| Question for Stage 4 | Which item-store pairs will run out or build excess next, and how much money is at risk? |
| Source | `data/exports/07_issue_tree/` (stock.csv, run_outs.csv, monthly.csv, stores.csv), written by Notebook 05; no row is finer than a store and a class |
| Checks | 7 of 7 figures equal Dashboard 1 (Guide page) · files pass Microsoft's report schemas and model reader · opened and refreshed in Power BI Desktop on 5 December 2026 |

## Stage 4 in one look

| | |
|---|---|
| Question | Which item-store pairs will run out or build excess next, and how much money is at risk? |
| Models | Two LightGBM models, 28-day demand and run-out, trained on February–June month starts and tested on July–December |
| Demand | Error (WAPE at cost) 0.4799 against 0.5557 for repeating the last 28 days: −13.6%, with almost no bias (0.0110) |
| Run-outs | AUC 0.8321 against 0.7112 for the buyer's rule "cover under 28 days" |
| At risk on 1 January 2017 | 13,069 predicted run-outs · $336,481 of margin · $12,404,303 of stock beyond 90 days of forecast |
| Source | `data/exports/08_predictive/` (monthly_by_class.csv, model_scores.csv, live_by_store.csv) |

## Stage 5 in one look

| | |
|---|---|
| Decision | Keep Bibitor's own orders, but stop any order into a pair already holding over 90 days of forecast cover, and place a weekly rescue order for pairs at their reorder point |
| Test | July–December 2016 replayed day by day; with no change the replay gives back the stock ledger exactly |
| Outcome | Stock turns 6.73 → 7.20 · average stock $51.0M → $47.9M · sales served 98.07% → 98.35% · empty-shelf days −82.6% |
| Action on 1 January 2017 | Stop list: 89,163 pairs holding $25.0M · rescue orders: 52,196 pairs, $1.12M at cost |
| Out-of-sample check | Picked on July–September alone, the rule is a 60-day stop that fails service in October–December (96.57% against 98.25%); the 90-day rule lifts October–December turns 6.62 → 7.30 at 0.27 points less service, lost in the holiday build: the cap is a seasonal setting |
| Source | `data/exports/09_prescriptive/` (policy_grid.csv, daily_stock.csv, action_by_store.csv) |

## Stage 6 in one look

| | |
|---|---|
| North Star | Stock turns 6.73 → 7.20 with the stop-and-rescue rule, while empty-shelf days fall from 7.28M to 1.27M |
| Prediction against outcome | Item-store pairs that ran out within 28 days, predicted against actual, month by month |
| Action against outcome | Stock at cost each day, what Bibitor held against the rule: $51.0M → $47.9M on average |
| Model drift | Demand forecast against units sold: +17.8% in October, −15.9% in December, when holiday sales arrive that the training months never saw |
| Checks | Opened in Tableau Public 2026.3 on 5 December 2026: all four tiles draw from the extracts |
| Source | `data/exports/10_closed_loop/` (four Tableau extracts, each with a CSV twin), written by Notebook 09 |

## Stage 7 in one look

| | |
|---|---|
| The answer | Stop buying into pairs that already hold over 90 days of stock and rescue the ones about to run dry: turns rise from 6.73 to 7.20 with 82.6% fewer empty-shelf days. |
| Story | Answer first, then Situation · Complication · Question, then the three key lines: predict, decide, close the loop |
| Maturity | Level 6 of 7: every stage is built and the loop runs on history. Next: send the stop list and rescue orders to buyers on the first of each month, and compare stores that follow them with stores that do not. |
| Source | Every figure comes from the notebooks' exports in `data/exports/` |

## How to run

1. Download the six zip files from PwC's page and put them in `data/raw/`:
   https://www.pwc.com/us/en/careers/university-relations/data-and-analytics-case-studies-files.html
2. Once per computer, start the stack inside Docker Desktop: the five steps in `platform/README.md`. `python platform/up.py` unzips the files and copies them into the object store.
3. Open `notebooks/03_foundation.ipynb` and run all cells. It brings the six files from the object store (a file already intact in `data/raw/` is kept), catalogs them and puts the bronze layer and the catalog back as Iceberg tables, which Trino counts back.
4. Open `notebooks/04_descriptive.ipynb` and run all cells: it runs the rule checks and puts the catalog back. Then open `notebooks/05_diagnostic.ipynb` and run all cells: it builds `data/lakehouse/` (Parquet files + `bibitor.duckdb`), writes the KPI tables and the files in `data/exports/06_scorecard/` and `07_issue_tree/`, and puts the silver and gold layers and the catalog back as Iceberg tables.
5. Open `dashboards/06_scorecard.xlsx` in Excel. To refresh it after a new notebook run, follow the four steps on its Guide sheet.
6. Open `dashboards/07_issue_tree.pbip` in Power BI Desktop (Windows) and click Refresh (if the first refresh reports an error, click it once more). Keep the `.pbip` file next to its two `07_issue_tree.*` folders in `dashboards/`.
7. Open `notebooks/08_predictive.ipynb` and run all cells after Notebook 05 (about 4 minutes). It fetches `gold` from the Iceberg tables when the local lakehouse lacks it, adds the schema `forecast`, puts it back as Iceberg tables and writes `data/exports/08_predictive/`.
8. Open `notebooks/09_prescriptive.ipynb` and run all cells after Notebook 08 (under a minute). It puts its two `forecast` tables back as Iceberg tables and writes `data/exports/09_prescriptive/`.
9. Open `dashboards/10_closed_loop.twb` in Tableau Public or Tableau Desktop. It reads the four extracts Notebook 09 writes to `data/exports/10_closed_loop/` by their full path on this Mac; if the folder moves, point Tableau to the new place when it asks.

Item descriptions and vendor names are never loaded: items and vendors appear by number.

## Built with

Python · DuckDB (SQL) · SeaweedFS on k3s · Apache Iceberg · Trino · LightGBM · Excel · Power BI · Tableau Public
