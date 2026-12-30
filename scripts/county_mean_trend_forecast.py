"""County-mean rent series and forecast.

The cleaned data contains no RTB 'National' aggregate row, so the headline
series is the county-mean rent: the unweighted mean across the 26
county-level RTB aggregates (Bedrooms='All bedrooms',
PropertyType='All property types', Location in the 26 counties; all 26
present in every quarter 2015Q1-2025Q2). The slice is composition-stable.
This is a county mean, not a population-weighted national average rent:
Dublin counts once, like Leitrim, so it understates what the average
renter pays. Dublin's own RTB aggregate row is reported alongside.

Forecast: ARIMA(2,1,2) and damped-trend ETS on the county-mean series,
holdout = last 8 quarters, then ARIMA refit on all 42 quarters and
forecast 12 quarters: 2025Q3-2028Q2. County-level Prophet forecasts in
Notebook 07 are directional only (no county holdout).
"""
import argparse, json
import numpy as np
import pandas as pd
from statsmodels.tsa.arima.model import ARIMA
from statsmodels.tsa.holtwinters import ExponentialSmoothing

COUNTIES = ['Carlow','Cavan','Clare','Cork','Donegal','Dublin','Galway',
            'Kerry','Kildare','Kilkenny','Laois','Leitrim','Limerick',
            'Longford','Louth','Mayo','Meath','Monaghan','Offaly',
            'Roscommon','Sligo','Tipperary','Waterford','Westmeath',
            'Wexford','Wicklow']


def county_series(q):
    s = q[(q.Bedrooms == "All bedrooms")
           & (q.PropertyType == "All property types")
           & (q.Location.isin(COUNTIES))]
    g = s.groupby(["Year", "Q_Num", "Quarter"]).Value.agg(
        county_mean="mean", county_median="median", n_counties="count")
    g = g.reset_index().sort_values(["Year", "Q_Num"]).reset_index(drop=True)
    assert (g.n_counties == 26).all(), "county slice not composition-stable"
    g["Date"] = pd.to_datetime(g.Year.astype(str) + "-"
                               + ((g.Q_Num - 1) * 3 + 1).astype(str).str.zfill(2)
                               + "-01")
    return g


def mae_rmse(actual, pred):
    actual, pred = np.asarray(actual, float), np.asarray(pred, float)
    return (round(float(np.mean(np.abs(actual - pred))), 2),
            round(float(np.sqrt(np.mean((actual - pred) ** 2))), 2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quarterly", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-forecast", required=True)
    ap.add_argument("--out-trend", required=True)
    args = ap.parse_args()
    q = pd.read_csv(args.quarterly)
    g = county_series(q)
    y = g.set_index("Date")["county_mean"].asfreq("QS")

    dub = q[(q.Location == "Dublin") & (q.Bedrooms == "All bedrooms")
            & (q.PropertyType == "All property types")].sort_values(
                ["Year", "Q_Num"])

    # Holdout: last 8 quarters, refit on first 34.
    train, test = y.iloc[:-8], y.iloc[-8:]
    arima_h = ARIMA(train, order=(2, 1, 2)).fit().forecast(8)
    ets_h = ExponentialSmoothing(train, trend="add", damped_trend=True,
                                 seasonal=None).fit().forecast(8)
    naive_h = pd.Series(train.iloc[-1], index=test.index)
    holdout = {}
    for name, pred in [("ARIMA(2,1,2)", arima_h), ("ETS damped trend", ets_h),
                       ("Naive last value", naive_h)]:
        mae, rmse = mae_rmse(test.values, np.asarray(pred, float))
        holdout[name] = {"MAE_eur": mae, "RMSE_eur": rmse}

    # Refit ARIMA on all data; forecast 12 quarters (2025Q3-2028Q2).
    fit = ARIMA(y, order=(2, 1, 2)).fit()
    fc = fit.get_forecast(12)
    ci = fc.conf_int(alpha=0.05)
    hist = pd.DataFrame({
        "Date": g.Date.dt.strftime("%Y-%m-%d"), "Quarter": g.Quarter,
        "Actual_county_mean_rent_eur": g.county_mean.round(2),
        "Forecast_eur": np.nan, "Lower_95": np.nan, "Upper_95": np.nan,
        "Is_Forecast": 0})
    fut_dates = pd.date_range(y.index[-1], periods=13, freq="QS")[1:]
    fut = pd.DataFrame({
        "Date": fut_dates.strftime("%Y-%m-%d"),
        "Quarter": [f"{d.year}Q{(d.month - 1) // 3 + 1}" for d in fut_dates],
        "Actual_county_mean_rent_eur": np.nan,
        "Forecast_eur": np.asarray(fc.predicted_mean, float).round(2),
        "Lower_95": ci.iloc[:, 0].values.round(2),
        "Upper_95": ci.iloc[:, 1].values.round(2),
        "Is_Forecast": 1})
    pd.concat([hist, fut]).to_csv(args.out_forecast, index=False)

    trend = g[["Year", "Q_Num", "Quarter", "county_mean", "county_median",
               "n_counties"]].copy()
    trend.columns = ["year", "q_num", "quarter",
                     "county_mean_rent_eur", "county_median_rent_eur",
                     "n_counties"]
    trend["qoq_pct_change"] = trend.county_mean_rent_eur.pct_change().mul(100).round(2)
    trend.round(2).to_csv(args.out_trend, index=False)

    result = {
        "county_mean": {
            "definition": "unweighted mean of 26 county RTB aggregates, "
                          "All bedrooms, All property types; not population-weighted",
            "2015Q1_eur": round(float(g.county_mean.iloc[0]), 2),
            "2025Q2_eur": round(float(g.county_mean.iloc[-1]), 2),
            "growth_pct_2015Q1_to_2025Q2": round(
                float((g.county_mean.iloc[-1] / g.county_mean.iloc[0] - 1) * 100), 1),
            "county_median_2025Q2_eur": round(float(g.county_median.iloc[-1]), 2),
            "quarters": int(len(g))},
        "dublin_rtb_aggregate": {
            "2015Q1_eur": float(dub.Value.iloc[0]),
            "2025Q2_eur": float(dub.Value.iloc[-1]),
            "growth_pct": round(float((dub.Value.iloc[-1] / dub.Value.iloc[0] - 1) * 100), 1),
            "premium_vs_county_mean_2025Q2_pct": round(
                float((dub.Value.iloc[-1] / g.county_mean.iloc[-1] - 1) * 100), 1)},
        "forecast_holdout_last_8_quarters": holdout,
        "forecast": {
            "model": "ARIMA(2,1,2) refit on all 42 quarters",
            "horizon": "12 quarters: 2025Q3 to 2028Q2",
            "2028Q2_forecast_eur": round(float(fut.Forecast_eur.iloc[-1]), 2),
            "2028Q2_95ci_eur": [float(fut.Lower_95.iloc[-1]),
                                float(fut.Upper_95.iloc[-1])]},
    }
    with open(args.out_json, "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
