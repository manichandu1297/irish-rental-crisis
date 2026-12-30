"""ML evaluation for the Irish rental crisis project.

Method:
- Target: RTB cell-average monthly rent (one row = location x bedrooms x
  property type x quarter average published by RTB/CSO), not a listing price.
- Rows: 'All property types' aggregate rows excluded; 'All bedrooms' cells
  retained.
- Headline evaluation is a time-based split: train on the earliest 34
  quarters, test on the latest 8 quarters (2023Q3-2025Q2), so the test set
  is future quarters the model has not seen. A random 80/20 split is run
  only for comparison.
- To avoid leakage, location target encoding is fitted on the training
  period only, with smoothing (prior weight m=20 toward the train global
  mean); unseen locations get the train global mean. The outlier cap (IQR)
  and scaling are also fitted on train only (scaling inside a sklearn
  Pipeline for Linear Regression; trees use unscaled features).
- Naive baseline: train location mean rent (fallback: train global mean).
- Models train on log1p(capped train rent); predictions are converted back
  to euros. MAE/RMSE are in euros; R2 is reported on both euro and log scale.

Usage:
  python scripts/evaluate_ml_models.py --quarterly data/rent_quarterly_clean.csv \
      --out results/ml_results.json
"""
import argparse, json
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

BEDROOM_ORDER = {"All bedrooms": 0, "One bed": 1, "1 to 2 bed": 1.5,
                 "Two bed": 2, "1 to 3 bed": 2, "Three bed": 3,
                 "Four plus bed": 4}
TYPES = ["Apartment", "Detached house", "Other flats",
         "Semi detached house", "Terrace house"]
SMOOTHING_M = 20


def build_frame(q: pd.DataFrame) -> pd.DataFrame:
    df = q[q["PropertyType"] != "All property types"].copy()
    df["Bedrooms_Encoded"] = df["Bedrooms"].map(BEDROOM_ORDER).fillna(0)
    df["Is_Dublin"] = df["Location"].str.contains("Dublin", case=False).astype(int)
    for t in TYPES:
        df[f"Type_{t}"] = (df["PropertyType"] == t).astype(int)
    df["t"] = df["Year"] * 4 + df["Q_Num"]
    return df


def features(train: pd.DataFrame, test: pd.DataFrame):
    """Fit encoding/cap on train only; return X_train, y_train_log, X_test."""
    global_mean = train["Value"].mean()
    stats = train.groupby("Location")["Value"].agg(["mean", "count"])
    smoothed = ((stats["mean"] * stats["count"] + global_mean * SMOOTHING_M)
                / (stats["count"] + SMOOTHING_M))
    q1, q3 = train["Value"].quantile([0.25, 0.75])
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    cols = (["Year", "Q_Num", "Location_Encoded", "Bedrooms_Encoded",
             "Is_Dublin"] + [f"Type_{t}" for t in TYPES])

    def make(d):
        x = d.copy()
        x["Location_Encoded"] = x["Location"].map(smoothed).fillna(global_mean)
        return x[cols].astype(float)

    y_train_log = np.log1p(train["Value"].clip(lo, hi))
    return make(train), y_train_log, make(test), smoothed, global_mean, (lo, hi)


def metrics(y_true_eur, pred_eur):
    pred_eur = np.clip(np.asarray(pred_eur, dtype=float), 1, None)
    return {
        "MAE_eur": round(float(mean_absolute_error(y_true_eur, pred_eur)), 2),
        "RMSE_eur": round(float(np.sqrt(mean_squared_error(y_true_eur, pred_eur))), 2),
        "R2_euro_scale": round(float(r2_score(y_true_eur, pred_eur)), 4),
        "R2_log_scale": round(float(r2_score(np.log1p(y_true_eur),
                                              np.log1p(pred_eur))), 4),
    }


def run_split(name, train, test):
    Xtr, ytr, Xte, smoothed, global_mean, cap = features(train, test)
    yte = test["Value"].values
    out = {"split": name, "n_train": int(len(train)), "n_test": int(len(test)),
           "train_quarters": [train["Quarter"].min(), train["Quarter"].max()],
           "test_quarters": [test["Quarter"].min(), test["Quarter"].max()],
           "outlier_cap_eur_train_only": [round(float(cap[0]), 2),
                                          round(float(cap[1]), 2)],
           "models": {}}
    # Naive baseline: train location mean (unsmoothed), global fallback.
    loc_mean = train.groupby("Location")["Value"].mean()
    naive = test["Location"].map(loc_mean).fillna(global_mean).values
    out["models"]["Naive location-mean baseline"] = metrics(yte, naive)
    models = {
        "Linear Regression": make_pipeline(StandardScaler(), LinearRegression()),
        "Random Forest": RandomForestRegressor(
            n_estimators=150, max_depth=15, n_jobs=-1, random_state=42),
        "XGBoost": XGBRegressor(
            n_estimators=300, learning_rate=0.05, max_depth=6,
            subsample=0.9, colsample_bytree=0.9, n_jobs=-1, random_state=42),
    }
    for label, model in models.items():
        model.fit(Xtr, ytr)
        pred_eur = np.expm1(model.predict(Xte))
        out["models"][label] = metrics(yte, pred_eur)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quarterly", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    q = pd.read_csv(args.quarterly)
    df = build_frame(q)
    quarters = sorted(df["Quarter"].unique(),
                        key=lambda s: (int(s[:4]), int(s[-1])))
    test_q = quarters[-8:]  # latest 8 of 42 quarters (~19%)
    time_res = run_split("time (latest 8 quarters as test)",
                         df[~df["Quarter"].isin(test_q)],
                         df[df["Quarter"].isin(test_q)])
    tr, te = train_test_split(df, test_size=0.2, random_state=42)
    rand_res = run_split("random 80/20 (comparison only)", tr, te)
    result = {
        "target": "RTB cell-average monthly rent (EUR), not a listing price",
        "rows_modelled": int(len(df)),
        "quarters_total": len(quarters),
        "features": 10,
        "location_encoding": f"target encoding fitted on train only, smoothing m={SMOOTHING_M}",
        "note": "Headline metrics are the time-based split; encoding, cap and "
                "scaling are fitted on the training period only.",
        "splits": [time_res, rand_res],
    }
    with open(args.out, "w") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
