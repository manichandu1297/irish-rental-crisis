# Irish Rental Crisis — RTB/CSO rent analysis

**Question:** How have Irish rents changed since 2015, where is affordability
stress worst, and how well can cell-average rents be predicted and forecast
from official RTB/CSO data?

Seven notebooks take eight CSO PxStat tables (~1.1M raw rows) through
cleaning, EDA, feature engineering, a PostgreSQL analytical warehouse
(3 dimensions, 2 facts, 4 views, 12 queries), ML benchmarking and
Prophet/ARIMA forecasting, exporting Power BI-ready CSVs.

A 4-page Power BI dashboard built from this project's BI exports in
`data/` is published to the Power BI Service — National Overview, County
Explorer (All Ireland / Dublin / Outside Dublin slicer), Affordability &
HAP, and Forecast & Model (annual rent-growth bars, forecast and model
metrics), in a dark theme. The editable Power BI project (.pbip) source
is kept alongside this project.

## Data sources

All data are official CSO PxStat tables, downloaded manually. Download by table
code from CSO PxStat and place the raw CSVs in `data/` to rerun from
Notebook 01:

| Table | Content | Coverage |
|---|---|---|
| RIQ02 | RTB quarterly rent by location × property type × bedrooms | 2015Q1–2025Q2 (786,744 raw rows, ~73% structural nulls from RTB suppression) |
| RIA02 | RTB annual rent, same breakdown | 2008–2024 (318,444 raw rows) |
| HAP10 | HAP properties by Local Electoral Area | 2015–2022 |
| TRS17 / TRS18 | Landlord income by Local Authority / LEA | 2019 snapshot |
| TRS21 / TRS22 | Rent affordability by Local Authority / LEA | 2019 snapshot |
| FY001 | Population by county (Census) | 2011, 2016, 2022 |

Cleaned outputs: `rent_quarterly_clean.csv` (210,865 rows) and
`rent_annual_clean.csv` (109,380 rows) are not committed (size); regenerate
via Notebooks 01–02. Small context/BI/forecast CSVs are in `data/`
(see `data/README.md`).

## Pipeline / run order

```bash
pip install -r requirements.txt
# place raw CSO CSVs in data/, then run notebooks 01 -> 07 in order
export PGPASSWORD='<your local postgres password>'   # Notebook 05 only
python scripts/evaluate_ml_models.py --quarterly data/rent_quarterly_clean.csv --out results/ml_results.json
python scripts/county_mean_trend_forecast.py --quarterly data/rent_quarterly_clean.csv --out-json results/aggregation_forecast_results.json --out-forecast data/forecast_national.csv --out-trend data/bi_county_mean_trend.csv
```

1. `01_data_collection` — inspect the 8 raw tables
2. `02_Data_Cleaning_&_Combining` — clean + build county/LEA context
3. `03_eda_analysis` — trends, geography, affordability, HAP
4. `04_feature_engineering` — feature build and encoding exploration
5. `05_sql_warehouse` — SQL schema, views, 12 queries, BI exports (PostgreSQL or DuckDB, see below)
6. `06_ml_model` — model comparison and time-based evaluation
7. `07_forecasting` — Prophet/ARIMA forecasting

**Notebook 05 engine selection:** if `PGPASSWORD` is set in the
environment, it connects to a local PostgreSQL server (database
`irish_rental_db`, password from the environment — never hard-coded).
If `PGPASSWORD` is not set — the normal case in Google Colab, where no
local PostgreSQL exists — it falls back to embedded **DuckDB**
(pip-installed on demand in Colab) and runs the same SQL in-process.
The setup cell prints which engine actually ran; DuckDB output is never
labelled as PostgreSQL.

## Running the notebooks (Colab or local)

Every notebook starts with a small bootstrap cell instead of hard-coding
`../data/...`. Colab runtime uploads are per-session — they vanish when
the runtime ends, which breaks the next notebook — so the bootstrap uses
Google Drive as the persistent source:

- **Google Colab:** just **Run all**. If no CSVs are in the runtime, the
  bootstrap mounts Google Drive automatically — approve the mount **once
  per runtime** — and `data_path("file.csv")` then finds each file
  anywhere in My Drive (exact filename, preferring the
  `Irish Rental Crisis` project / `data/` folders). **No uploads needed**,
  as long as the CSVs exist somewhere in Drive. Opening notebook 02 in a
  fresh runtime works the same way.
- **Local clone:** keep the repo layout (`notebooks/` beside `data/`),
  `pip install -r requirements.txt`, run 01 → 07. No Drive code runs
  locally.

Reads go through `data_path("file.csv")` (searched and cached); writes go
to `DATA_DIR / "file.csv"`. If a file is genuinely missing, the error
says where it searched.

## Headline findings

- **County-mean rent** (unweighted mean of the 26 county RTB aggregates,
  All bedrooms/All property types; *not* population-weighted — the cleaned
  data has no RTB national row): **€620 in 2015Q1 →
  €1,291 in 2025Q2 (+108.3%)**;
  median county €1,188 in 2025Q2.
- **Dublin** (RTB aggregate row): €1,218 → **€2,142**
  (+75.9%), 66.0% above the county mean in 2025Q2.
- **Affordability (2019):** no county averages above the 30%-of-disposable-
  income stress line; Dublin is highest at 29.3%, yet 48.1% of Dublin
  tenants individually pay over 30% — the county average hides the tail.
- **Forecast:** ARIMA(2,1,2) on the county-mean series, holdout (last 8
  quarters) MAE €77.23 / RMSE €85.59
  (damped ETS €84.07; naive €137.38).
  Refit on all 42 quarters, it forecasts **€1,601 by 2028Q2**
  (95% CI €1,445–€1,756) — directional, trend-only.
  County-level Prophet forecasts are directional only (no county holdout).

## ML results (time-based evaluation)

Target: RTB **cell-average rent** (location × bedrooms × property type ×
quarter), not a listing price. To avoid leakage, location target encoding,
the outlier cap and scaling are fitted on the training period only and
applied to the test period.

**Time split** — train 2015Q1–2023Q2 (n=115,491), test 2023Q3–2025Q2 (n=15,646):

| Model | MAE | RMSE | R² (euro) | R² (log) |
|---|---:|---:|---:|---:|
| Naive location-mean baseline | €378.04 | €444.13 | 0.2027 | -0.1440 |
| Linear Regression | €183.13 | €278.45 | 0.6866 | 0.7829 |
| Random Forest | €157.87 | €204.99 | 0.8302 | 0.8220 |
| XGBoost | €152.07 | €200.54 | 0.8374 | 0.8256 |

**Random 80/20 split** (comparison only — interpolates known locations/periods):

| Model | MAE | RMSE | R² (euro) | R² (log) |
|---|---:|---:|---:|---:|
| Naive location-mean baseline | €211.15 | €289.64 | 0.6824 | 0.6981 |
| Linear Regression | €137.39 | €211.77 | 0.8302 | 0.8851 |
| Random Forest | €57.65 | €103.61 | 0.9594 | 0.9770 |
| XGBoost | €65.01 | €109.68 | 0.9545 | 0.9711 |

On future quarters the models beat the naive location-mean baseline by a
wide margin (it cannot follow market-wide growth), but errors are roughly
2.5–3× the random-split errors, which interpolate within known periods. HAP/population/affordability context was **not** used
as model features (10 features: year, quarter, encoded location, bedrooms,
Is_Dublin, 5 property-type dummies).

## Limitations

- Cell-average target: errors are not comparable to listing-price models.
- No population/tenancy weights in the cleaned data, so no true national
  average can be computed; county-mean understates the average renter's rent.
- Structural nulls (~73% of RIQ02) are RTB suppression of thin cells;
  dropping them biases coverage toward larger locations, and location
  coverage shrinks in later quarters.
- Context data: 2019 income/affordability snapshots joined to 2022
  population; LEA context repeats snapshot values across years. County
  definitions vary (26 counties vs 29 context rows incl. Dublin
  sub-councils vs 291 locations in the BI location summary).
- Forecasts are trend-only (no supply, income or policy variables), and
  county-level Prophet forecasts have no holdout validation.
- SQL warehouse has no PK/FK constraints; tables are rebuilt from staging
  on each run.

## Roadmap

Planned enhancements, not yet built:

- **Azure data pipeline** — Azure Data Factory ingesting RTB/CSO releases
  into ADLS Gen2 (bronze/silver/gold), modelled into a SQL warehouse
  feeding the Power BI dashboard.
- **Automated quarterly refresh** — scheduled pipeline runs with
  data-quality checks as new RTB quarters are published.
- **RAG chatbot** — question answering over Irish housing policy
  documents (RTB reports, HAP rules, rent pressure zone legislation),
  with answers grounded in retrieved passages and cited sources.
- **ML prediction API** — the rent model served behind a FastAPI
  endpoint, containerised with Docker.
- **Streamlit app** — interactive explorer for county/location rents,
  affordability and forecasts.
- **Additional dashboard pages** — population context, landlord income
  and LEA-level affordability.
