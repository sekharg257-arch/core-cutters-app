"""Portable panel leakage audit and temporal series evaluation helper for offline ML research."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from pandas.api.types import is_numeric_dtype
from sklearn.ensemble import HistGradientBoostingRegressor, IsolationForest
from sklearn.metrics import mean_squared_error, r2_score
from sklearn.preprocessing import StandardScaler

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.dataset_audit import KEE_DATA_DIR  # noqa: E402


def _default_data_dir() -> Path:
    env_dir = os.getenv("CORE_CUTTERS_DATA_DIR", "").strip()
    return Path(env_dir) if env_dir else KEE_DATA_DIR


def load_panel(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path)
    drop_cols = [c for c in df.columns if str(c).startswith("Unnamed:")]
    if drop_cols:
        df = df.drop(columns=drop_cols)
    num_cols = [c for c in df.columns if is_numeric_dtype(df[c].dtype)]
    return df[num_cols].apply(pd.to_numeric, errors="coerce")


def check_panel_leakage(path: Path) -> dict:
    df = load_panel(path)
    if "Live Reaction" not in df.columns:
        return {"file": path.name, "status": "no_Live_Reaction"}

    y = df["Live Reaction"]
    leaks = []
    for c in df.columns:
        if c == "Live Reaction":
            continue
        s = df[c]
        if s.nunique(dropna=True) <= 1 or y.nunique(dropna=True) <= 1:
            continue
        corr = s.corr(y)
        if pd.notna(corr) and abs(corr) > 0.99:
            leaks.append({"column": str(c), "abs_corr": round(abs(float(corr)), 6)})

    safe_cols = [c for c in df.columns if c != "Live Reaction" and str(c) not in {x["column"] for x in leaks}]
    r2_all = None
    r2_safe = None
    all_feat_cols = [c for c in df.columns if c != "Live Reaction"]

    if len(all_feat_cols) >= 1 and len(df) >= 20:
        split = int(len(df) * 0.8)
        X_all = df[all_feat_cols].fillna(0.0).to_numpy(dtype=np.float64)
        y_arr = y.fillna(0.0).to_numpy(dtype=np.float64)
        m_all = HistGradientBoostingRegressor(max_iter=100, random_state=42).fit(X_all[:split], y_arr[:split])
        r2_all = round(float(r2_score(y_arr[split:], m_all.predict(X_all[split:]))), 4)

    if len(safe_cols) >= 1 and len(df) >= 20:
        split = int(len(df) * 0.8)
        X_safe = df[safe_cols].fillna(0.0).to_numpy(dtype=np.float64)
        y_arr = y.fillna(0.0).to_numpy(dtype=np.float64)
        m_safe = HistGradientBoostingRegressor(max_iter=100, random_state=42).fit(X_safe[:split], y_arr[:split])
        r2_safe = round(float(r2_score(y_arr[split:], m_safe.predict(X_safe[split:]))), 4)

    return {
        "file": path.name,
        "rows": int(len(df)),
        "leaks_gt_0.99": leaks,
        "temporal_r2_all_features": r2_all,
        "temporal_r2_without_gt_0.99": r2_safe,
    }


def eval_temporal_series(path: Path, is_1d_vibration: bool = False, window: int = 16) -> dict:
    if is_1d_vibration:
        df = pd.read_csv(path, low_memory=False)
        s = pd.to_numeric(df.iloc[:, 0], errors="coerce").ffill().bfill().fillna(0.0)
        feat = pd.DataFrame({
            "lag_1": s.shift(1),
            "lag_2": s.shift(2),
            "roll_mean": s.rolling(window, min_periods=1).mean(),
            "roll_std": s.rolling(window, min_periods=1).std().fillna(0.0),
            "roll_min": s.rolling(window, min_periods=1).min(),
            "roll_max": s.rolling(window, min_periods=1).max(),
            "diff_1": s.diff(1).fillna(0.0),
            "target_next": s.shift(-1),
        }).dropna()
        X = feat.iloc[:, :-1].to_numpy(dtype=np.float64)
        y = feat.iloc[:, -1].to_numpy(dtype=np.float64)
    else:
        df = pd.read_csv(path, nrows=250_000, low_memory=False)
        num_cols = [c for c in df.columns if is_numeric_dtype(df[c].dtype)]
        clean = df[num_cols].apply(pd.to_numeric, errors="coerce").ffill().bfill().fillna(0.0)
        X = clean.iloc[:, :-1].to_numpy(dtype=np.float64)
        y = clean.iloc[:, -1].to_numpy(dtype=np.float64)

    split = int(len(y) * 0.8)
    scaler = StandardScaler()
    X_tr = scaler.fit_transform(X[:split])
    X_te = scaler.transform(X[split:])
    y_tr, y_te = y[:split], y[split:]

    model = HistGradientBoostingRegressor(max_iter=100, random_state=42)
    model.fit(X_tr, y_tr)
    preds = model.predict(X_te)

    iso = IsolationForest(n_estimators=100, contamination=0.05, random_state=42, n_jobs=-1)
    iso.fit(X_tr)
    anom_rate = float((iso.predict(X_te) == -1).mean())

    return {
        "file": path.name,
        "rows_used": int(len(y)),
        "temporal_rmse": round(float(np.sqrt(mean_squared_error(y_te, preds))), 4),
        "temporal_r2": round(float(r2_score(y_te, preds)), 4),
        "test_anomaly_rate": round(anom_rate, 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate panel splits for feature leakage.")
    parser.add_argument("--data-dir", type=Path, default=_default_data_dir(), help="Dataset directory path.")
    parser.add_argument(
        "--report",
        type=Path,
        default=BACKEND_ROOT / "validation_report.json",
        help="Output JSON report path.",
    )
    args = parser.parse_args()

    data_dir = args.data_dir
    panel_files = [
        data_dir / name
        for name in ["B_Panel_1.xlsx", "B_Panel_2.xlsx", "B_Panel_3.xlsx", "C_Panel_1.xlsx", "C_Panel_2.xlsx", "Solid_Panel_4.xlsx"]
        if (data_dir / name).exists()
    ]

    panel_results = [check_panel_leakage(p) for p in panel_files]
    series_results = []
    if (data_dir / "methane_data.csv").exists():
        series_results.append(eval_temporal_series(data_dir / "methane_data.csv", is_1d_vibration=False))
    if (data_dir / "vibrations.csv").exists():
        series_results.append(eval_temporal_series(data_dir / "vibrations.csv", is_1d_vibration=True))

    report = {
        "data_dir": str(data_dir),
        "panel_leakage_and_temporal_r2": panel_results,
        "temporal_series_eval": series_results,
    }
    args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
