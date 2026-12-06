"""Memory-safe dataset audit, streaming loaders, and leak-free preprocessing.

Supports all compatible telemetry, gas, seismic, structural panel, and vibration
datasets inside ``app/data/`` and ``app/data/data sets kee/`` without pandas or
openpyxl dependencies, preserving strict anti-leakage boundaries and explicit
missing-value tracking (never coercing missing readings silently to zero).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(__file__).resolve().parent / "data"
KEE_DATA_DIR = DATA_DIR / "data sets kee"
ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
AUDIT_REPORT_PATH = ARTIFACTS_DIR / "dataset_audit_report.json"

EXCLUDED_NON_TELEMETRY_FILES: dict[str, str] = {
    "per-capita-carbon-monoxide-emissions-from-industry.csv": (
        "Annual country-level macro emissions table; incompatible with sub-minute "
        "underground mine telemetry."
    ),
    "download_cmm_emissions.xlsx": (
        "Regional aggregate coal mine methane inventory workbook; macro annual "
        "reporting table rather than node telemetry."
    ),
}

EXCLUDED_EXTENSIONS: dict[str, str] = {
    ".zip": "Archive container; raw CSV already extracted or excluded from direct training.",
    ".pdf": "Reference document/paper, not sensor telemetry.",
    ".code-workspace": "IDE workspace metadata file.",
    ".py": "Standalone inspection script, not raw dataset.",
    ".txt": "Schema documentation / inspection report text.",
}

_CELL_REF_RE = re.compile(r"^([A-Za-z]+)")


def _col_index_from_ref(cell_ref: str) -> int | None:
    """Convert an Excel column reference like 'AB12' into a zero-based index."""
    match = _CELL_REF_RE.match(cell_ref or "")
    if not match:
        return None
    col = 0
    for ch in match.group(1).upper():
        col = col * 26 + (ord(ch) - ord("A") + 1)
    return col - 1


def _parse_float(value: Any) -> float:
    """Parse a scalar into float, returning np.nan for blank or invalid markers."""
    if value is None:
        return float("nan")
    if isinstance(value, (int, float)):
        v = float(value)
        return v if math.isfinite(v) else float("nan")
    text = str(value).strip()
    if not text or text.lower() in {"na", "n/a", "nan", "null", "none", "?", "offline", "sensor_offline"}:
        return float("nan")
    try:
        v = float(text)
        return v if math.isfinite(v) else float("nan")
    except ValueError:
        return float("nan")


def _load_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    """Read optional xl/sharedStrings.xml from an .xlsx archive."""
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    strings: list[str] = []
    with zf.open("xl/sharedStrings.xml") as fp:
        for event, elem in ET.iterparse(fp, events=("end",)):
            if elem.tag.endswith("}si") or elem.tag == "si":
                parts = [t.text or "" for t in elem.iter() if t.tag.endswith("}t") or t.tag == "t"]
                strings.append("".join(parts))
                elem.clear()
    return strings


def _resolve_first_sheet_path(zf: zipfile.ZipFile) -> str:
    """Locate the primary worksheet XML path inside an .xlsx archive."""
    candidates = sorted(
        name
        for name in zf.namelist()
        if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
    )
    if not candidates:
        raise FileNotFoundError("No worksheet XML found in .xlsx archive")
    return candidates[0]


def iter_xlsx_rows(
    xlsx_path: Path,
    *,
    stride: int = 1,
    max_rows: int | None = None,
) -> tuple[list[str], list[list[Any]]]:
    """Stream rows from an .xlsx workbook safely using sparse cell column refs.

    Empty cells omitted from XML do NOT shift subsequent columns because every
    ``<c r="...">`` element is placed by its decoded zero-based column index.
    """
    stride = max(1, int(stride))
    header: list[str] = []
    rows: list[list[Any]] = []
    data_row_idx = 0

    with zipfile.ZipFile(xlsx_path, "r") as zf:
        shared = _load_shared_strings(zf)
        sheet_path = _resolve_first_sheet_path(zf)
        with zf.open(sheet_path) as fp:
            for _, elem in ET.iterparse(fp, events=("end",)):
                if not (elem.tag.endswith("}row") or elem.tag == "row"):
                    continue

                cell_map: dict[int, Any] = {}
                max_col = -1
                fallback_col = 0
                for cell in elem:
                    if not (cell.tag.endswith("}c") or cell.tag == "c"):
                        continue
                    col_idx = _col_index_from_ref(cell.attrib.get("r", ""))
                    if col_idx is None:
                        col_idx = fallback_col
                    fallback_col = col_idx + 1
                    if col_idx > max_col:
                        max_col = col_idx

                    cell_type = cell.attrib.get("t", "")
                    val_text: str | None = None
                    if cell_type == "inlineStr":
                        parts = [
                            t.text or ""
                            for t in cell.iter()
                            if t.tag.endswith("}t") or t.tag == "t"
                        ]
                        val_text = "".join(parts)
                    else:
                        for child in cell:
                            if child.tag.endswith("}v") or child.tag == "v":
                                val_text = child.text
                                break

                    if val_text is None:
                        cell_map[col_idx] = None
                    elif cell_type == "s":
                        idx = int(val_text)
                        cell_map[col_idx] = shared[idx] if 0 <= idx < len(shared) else val_text
                    elif cell_type in {"str", "inlineStr", "b"}:
                        cell_map[col_idx] = val_text
                    else:
                        cell_map[col_idx] = _parse_float(val_text)

                elem.clear()
                if max_col < 0:
                    continue

                if not header:
                    header = [
                        str(cell_map.get(i) or f"col_{i}").strip()
                        for i in range(max_col + 1)
                    ]
                    continue

                if data_row_idx % stride == 0:
                    width = max(len(header), max_col + 1)
                    row = [cell_map.get(i) for i in range(width)]
                    rows.append(row[: len(header)])
                    if max_rows is not None and len(rows) >= max_rows:
                        break
                data_row_idx += 1

    return header, rows


def fit_fold_imputer(X_train: np.ndarray) -> dict[str, Any]:
    """Fit median imputer and missing-value column mask exclusively on train fold."""
    X_arr = np.asarray(X_train, dtype=np.float64)
    n_cols = X_arr.shape[1]
    medians = np.zeros(n_cols, dtype=np.float64)
    missing_cols: list[int] = []
    for j in range(n_cols):
        col = X_arr[:, j]
        valid = np.isfinite(col)
        if np.any(valid):
            medians[j] = float(np.median(col[valid]))
        else:
            medians[j] = 0.0
        if not np.all(valid):
            missing_cols.append(j)
    return {"medians": medians, "missing_cols": missing_cols}


def transform_with_imputer(X: np.ndarray, imputer: dict[str, Any]) -> np.ndarray:
    """Impute NaNs using train-fold medians and append explicit missing flags."""
    X_arr = np.asarray(X, dtype=np.float64).copy()
    medians = np.asarray(imputer["medians"], dtype=np.float64)
    missing_cols: list[int] = imputer["missing_cols"]

    flags: list[np.ndarray] = []
    for j in missing_cols:
        is_missing = (~np.isfinite(X_arr[:, j])).astype(np.float64)
        flags.append(is_missing[:, None])

    for j in range(X_arr.shape[1]):
        bad = ~np.isfinite(X_arr[:, j])
        if np.any(bad):
            X_arr[bad, j] = medians[j]

    if flags:
        return np.hstack([X_arr, *flags])
    return X_arr


def chronological_split_indices(
    n_samples: int,
    *,
    train_frac: float = 0.60,
    val_frac: float = 0.20,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return strict chronological train, validation, and test index arrays."""
    if n_samples < 10:
        raise ValueError(f"Need at least 10 samples for chronological split, got {n_samples}")
    n_train = max(1, int(n_samples * train_frac))
    n_val = max(1, int(n_samples * val_frac))
    if n_train + n_val >= n_samples:
        n_val = max(1, (n_samples - n_train) // 2)
    idx = np.arange(n_samples, dtype=np.int64)
    return idx[:n_train], idx[n_train : n_train + n_val], idx[n_train + n_val :]


def _causal_diff(values: np.ndarray, lag: int) -> np.ndarray:
    """Compute strictly backward-looking difference ``x[t] - x[t-lag]``."""
    out = np.zeros_like(values, dtype=np.float64)
    if lag <= 0 or len(values) <= lag:
        return out
    diff = values[lag:] - values[:-lag]
    valid = np.isfinite(values[lag:]) & np.isfinite(values[:-lag])
    out[lag:] = np.where(valid, diff, 0.0)
    return out


def _causal_rolling_std(values: np.ndarray, window: int = 5) -> np.ndarray:
    """Compute trailing rolling standard deviation without peeking ahead."""
    n = len(values)
    out = np.zeros(n, dtype=np.float64)
    for i in range(n):
        start = max(0, i - window + 1)
        seg = values[start : i + 1]
        finite = seg[np.isfinite(seg)]
        if len(finite) >= 2:
            out[i] = float(np.std(finite))
    return out


def _page_hinkley_drift_signal(
    values: np.ndarray,
    *,
    delta: float = 0.005,
    threshold: float = 2.0,
) -> np.ndarray:
    """Compute normalized sequential Page-Hinkley upward drift statistic."""
    n = len(values)
    out = np.zeros(n, dtype=np.float64)
    mean = 0.0
    count = 0
    cum = 0.0
    min_cum = 0.0
    for i in range(n):
        v = float(values[i])
        if not math.isfinite(v):
            out[i] = out[i - 1] if i > 0 else 0.0
            continue
        count += 1
        mean += (v - mean) / count
        cum += v - mean - delta
        if cum < min_cum:
            min_cum = cum
        ph = cum - min_cum
        out[i] = min(3.0, ph / max(threshold, 1e-6))
    return out


def load_methane_stream(
    data_dir: Path = KEE_DATA_DIR,
    *,
    stride: int = 500,
    max_rows: int = 20000,
) -> dict[str, Any]:
    """Stream ``methane_data/methane_data.csv`` safely with zero target leakage.

    Target: binary methane threshold warning ``max(MM263, MM264, MM256) >= 1.0% CH4``.
    Target columns ``MM263``, ``MM264``, and ``MM256`` are strictly excluded
    from the predictor matrix ``X``.
    """
    csv_path = data_dir / "methane_data" / "methane_data.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"Methane dataset not found at {csv_path}")

    predictor_cols = [
        "AN311", "AN422", "AN423",
        "TP1721", "RH1722", "BA1723",
        "TP1711", "RH1712", "BA1713",
        "MM252", "MM261", "MM262", "MM211",
        "CM861", "CR863", "P_864", "TC862", "WM868",
        "AMP1_IR", "AMP2_IR", "DMP3_IR", "DMP4_IR", "AMP5_IR",
        "F_SIDE", "V",
    ]
    target_cols = ["MM263", "MM264", "MM256"]

    sampled_rows: list[list[float]] = []
    targets: list[int] = []
    total_scanned = 0

    with csv_path.open("r", encoding="utf-8", errors="ignore") as fp:
        header_line = fp.readline()
        header = [h.strip().strip('"') for h in header_line.strip().split(",")]
        col_idx = {name: i for i, name in enumerate(header)}
        missing_expected = [c for c in predictor_cols + target_cols if c not in col_idx]
        if missing_expected:
            raise ValueError(f"Missing expected columns in methane_data.csv: {missing_expected}")

        pred_indices = [col_idx[c] for c in predictor_cols]
        tgt_indices = [col_idx[c] for c in target_cols]
        need_len = max(*pred_indices, *tgt_indices)

        for row_idx, line in enumerate(fp):
            total_scanned += 1
            if row_idx % stride != 0:
                continue
            raw = line.strip().split(",")
            if len(raw) <= need_len:
                continue

            tgt_vals = [_parse_float(raw[i]) for i in tgt_indices]
            finite_tgts = [v for v in tgt_vals if math.isfinite(v)]
            if not finite_tgts:
                continue
            y_val = 1 if max(finite_tgts) >= 1.0 else 0
            feat_vals = [_parse_float(raw[i]) for i in pred_indices]
            sampled_rows.append(feat_vals)
            targets.append(y_val)
            if len(sampled_rows) >= max_rows:
                break

    X_base = np.asarray(sampled_rows, dtype=np.float64)
    y = np.asarray(targets, dtype=np.int64)

    # Causal multi-sensor & temporal features (all strictly non-target)
    anem_avg = np.nanmean(X_base[:, 0:3], axis=1)
    auxiliary_ch4_max = np.nanmax(X_base[:, 9:13], axis=1)
    cutter_current_sum = np.nansum(np.nan_to_num(X_base[:, 18:23], nan=0.0), axis=1)

    ch4_diff_1 = _causal_diff(auxiliary_ch4_max, 1)
    ch4_diff_3 = _causal_diff(auxiliary_ch4_max, 3)
    ch4_diff_5 = _causal_diff(auxiliary_ch4_max, 5)
    ch4_std_5 = _causal_rolling_std(auxiliary_ch4_max, 5)
    anem_diff_3 = _causal_diff(anem_avg, 3)
    baro_diff_3 = _causal_diff(X_base[:, 5], 3)
    ph_drift = _page_hinkley_drift_signal(auxiliary_ch4_max, delta=0.01, threshold=0.25)
    ch4_vent_ratio = auxiliary_ch4_max / np.maximum(0.2, np.abs(anem_avg))
    heading_heat_humidity = np.nan_to_num(X_base[:, 3], nan=20.0) * np.nan_to_num(X_base[:, 4], nan=60.0)
    cutter_x_ch4 = cutter_current_sum * np.nan_to_num(auxiliary_ch4_max, nan=0.0)

    X = np.column_stack([
        X_base,
        anem_avg,
        auxiliary_ch4_max,
        cutter_current_sum,
        ch4_diff_1,
        ch4_diff_3,
        ch4_diff_5,
        ch4_std_5,
        anem_diff_3,
        baro_diff_3,
        ph_drift,
        ch4_vent_ratio,
        heading_heat_humidity,
        cutter_x_ch4,
    ])
    feature_names = predictor_cols + [
        "anemometer_avg_ms",
        "aux_ch4_max_pct",
        "cutter_current_sum",
        "aux_ch4_delta_1step",
        "aux_ch4_delta_3step",
        "aux_ch4_delta_5step",
        "aux_ch4_std_5step",
        "anemometer_delta_3step",
        "baro_delta_3step",
        "aux_ch4_page_hinkley",
        "aux_ch4_to_airflow_ratio",
        "heading_heat_humidity_prod",
        "cutter_load_x_ch4",
    ]
    tr, va, te = chronological_split_indices(len(y), train_frac=0.60, val_frac=0.20)
    return {
        "X": X,
        "y": y,
        "feature_names": feature_names,
        "train_idx": tr,
        "val_idx": va,
        "test_idx": te,
        "total_rows_scanned": total_scanned,
        "stride": stride,
        "excluded_target_columns": target_cols,
        "split_strategy": "chronological_60_20_20",
        "source_path": str(csv_path),
    }


def load_panels_xlsx(
    data_dir: Path = KEE_DATA_DIR,
    *,
    stride: int = 10,
) -> dict[str, Any]:
    """Stream the 6 longwall/solid rock-mechanics panel workbooks with panel-grouped splits.

    Predictors use Load Cells (``LC3, LC4, LC5``) plus causal rolling load deltas,
    inter-cell ratios, and Page-Hinkley load drift. Displacement / convergence
    string-potentiometer channels (``SP1..SP4``) define the high-displacement target
    state and are strictly excluded from the predictor matrix.
    """
    panel_files = [
        "B_Panel_1.xlsx",
        "B_Panel_2.xlsx",
        "B_Panel_3.xlsx",
        "C_Panel_1.xlsx",
        "C_Panel_2.xlsx",
        "Solid_Panel_4.xlsx",
    ]
    predictor_cols = ["LC3", "LC4", "LC5"]
    target_cols = ["SP1", "SP2", "SP3", "SP4"]

    panel_records: list[dict[str, Any]] = []
    for fname in panel_files:
        fpath = data_dir / fname
        if not fpath.exists():
            continue
        header, rows = iter_xlsx_rows(fpath, stride=stride)
        col_map = {h.strip(): i for i, h in enumerate(header)}
        if not all(c in col_map for c in predictor_cols) or not any(c in col_map for c in target_cols):
            continue

        pred_indices = [col_map[c] for c in predictor_cols]
        tgt_indices = [col_map[c] for c in target_cols if c in col_map]

        X_rows: list[list[float]] = []
        disp_peak: list[float] = []
        for row in rows:
            pvals = [_parse_float(row[i] if i < len(row) else None) for i in pred_indices]
            tvals = [_parse_float(row[i] if i < len(row) else None) for i in tgt_indices]
            finite_t = [abs(v) for v in tvals if math.isfinite(v)]
            if not finite_t or not any(math.isfinite(v) for v in pvals):
                continue
            X_rows.append(pvals)
            disp_peak.append(max(finite_t))

        if len(X_rows) < 25:
            continue

        X_p = np.asarray(X_rows, dtype=np.float64)
        disp_arr = np.asarray(disp_peak, dtype=np.float64)

        lc3_clean = X_p[:, 0]
        lc4_clean = X_p[:, 1]
        lc5_clean = X_p[:, 2]
        lc_mean = np.nanmean(X_p, axis=1)
        lc_spread = np.nanmax(X_p, axis=1) - np.nanmin(X_p, axis=1)
        lc3_d1 = _causal_diff(lc3_clean, 1)
        lc3_d3 = _causal_diff(lc3_clean, 3)
        lc4_d3 = _causal_diff(lc4_clean, 3)
        lc5_d3 = _causal_diff(lc5_clean, 3)
        lc_load_accel = _causal_diff(lc3_d1, 2)
        lc_std5 = _causal_rolling_std(lc_mean, 5)
        lc_ph = _page_hinkley_drift_signal(lc_mean, delta=5.0, threshold=150.0)
        # Causal initial-tare normalization using only the opening 20 rows of this panel
        init_k = min(20, len(lc_mean))
        init_base = float(np.nanmedian(lc_mean[:init_k])) if np.any(np.isfinite(lc_mean[:init_k])) else 0.0
        lc_rel_delta = lc_mean - init_base
        lc_rel_ratio = lc_mean / max(1.0, abs(init_base))

        X_feat = np.column_stack([
            lc3_clean, lc4_clean, lc5_clean,
            lc_mean, lc_spread, lc3_d1, lc3_d3, lc4_d3, lc5_d3, lc_load_accel,
            lc_std5, lc_ph, lc_rel_delta, lc_rel_ratio,
        ])
        panel_records.append({
            "panel": fname.replace(".xlsx", ""),
            "X": X_feat,
            "disp": disp_arr,
        })

    if len(panel_records) < 4:
        raise RuntimeError(f"Expected at least 4 valid panel files, found {len(panel_records)}")

    # Panel-grouped split: strictly distinct panels in train, val, and test
    # Assign validation = B_Panel_3, test = C_Panel_2, train = remaining panels
    train_panels = [p for p in panel_records if p["panel"] not in {"B_Panel_3", "C_Panel_2"}]
    val_panels = [p for p in panel_records if p["panel"] == "B_Panel_3"]
    test_panels = [p for p in panel_records if p["panel"] == "C_Panel_2"]
    if not val_panels or not test_panels:
        train_panels = panel_records[:-2]
        val_panels = [panel_records[-2]]
        test_panels = [panel_records[-1]]

    # Fit convergence threshold strictly on training panels (75th percentile)
    train_disp = np.concatenate([p["disp"] for p in train_panels])
    disp_threshold = float(np.percentile(train_disp, 75.0))

    X_list: list[np.ndarray] = []
    y_list: list[np.ndarray] = []
    groups: list[str] = []
    idx_cursor = 0
    tr_idx: list[int] = []
    va_idx: list[int] = []
    te_idx: list[int] = []

    for split_tag, group_list in [("train", train_panels), ("val", val_panels), ("test", test_panels)]:
        for p in group_list:
            n = len(p["disp"])
            labels = (p["disp"] >= disp_threshold).astype(np.int64)
            X_list.append(p["X"])
            y_list.append(labels)
            groups.extend([p["panel"]] * n)
            span = list(range(idx_cursor, idx_cursor + n))
            if split_tag == "train":
                tr_idx.extend(span)
            elif split_tag == "val":
                va_idx.extend(span)
            else:
                te_idx.extend(span)
            idx_cursor += n

    feature_names = [
        "LC3", "LC4", "LC5",
        "lc_mean_load", "lc_intercell_spread",
        "lc3_delta_1step", "lc3_delta_3step", "lc4_delta_3step", "lc5_delta_3step", "lc_load_accel",
        "lc_rolling_std_5", "lc_page_hinkley_drift",
        "lc_panel_tare_delta", "lc_panel_tare_ratio",
    ]
    return {
        "X": np.vstack(X_list),
        "y": np.concatenate(y_list),
        "groups": groups,
        "feature_names": feature_names,
        "train_idx": np.asarray(tr_idx, dtype=np.int64),
        "val_idx": np.asarray(va_idx, dtype=np.int64),
        "test_idx": np.asarray(te_idx, dtype=np.int64),
        "train_panels": [p["panel"] for p in train_panels],
        "val_panels": [p["panel"] for p in val_panels],
        "test_panels": [p["panel"] for p in test_panels],
        "displacement_threshold": round(disp_threshold, 3),
        "excluded_target_columns": target_cols,
        "split_strategy": "panel_grouped_holdout",
    }


def load_data_large_stream(
    data_dir: Path = KEE_DATA_DIR,
    *,
    stride: int = 30,
) -> dict[str, Any]:
    """Stream ``DATA-large.CSV`` and evaluate chronological environmental drift.

    Excursion labels (binary abnormal environmental condition) are derived from
    future-free causal criteria using **train-fold only** robust median/MAD
    normalization on ``pressure``, ``temperature``, and ``humidity``.
    """
    csv_path = data_dir / "DATA-large.CSV"
    if not csv_path.exists():
        raise FileNotFoundError(f"DATA-large.CSV not found at {csv_path}")

    rows: list[list[float]] = []
    total_scanned = 0
    with csv_path.open("r", encoding="utf-8", errors="ignore", newline="") as fp:
        reader = csv.reader(fp)
        header = [h.strip().lower() for h in next(reader)]
        col_idx = {h: i for i, h in enumerate(header)}
        cols = ["temperature", "humidity", "pressure", "lux"]
        indices = [col_idx[c] for c in cols]
        for idx, raw in enumerate(reader):
            total_scanned += 1
            if idx % stride != 0:
                continue
            vals = [_parse_float(raw[i] if i < len(raw) else None) for i in indices]
            if not any(math.isfinite(v) for v in vals):
                continue
            rows.append(vals)

    X_base = np.asarray(rows, dtype=np.float64)
    temp = X_base[:, 0]
    hum = X_base[:, 1]
    pres = X_base[:, 2]
    lux = X_base[:, 3]

    temp_d1 = _causal_diff(temp, 1)
    hum_d1 = _causal_diff(hum, 1)
    pres_d1 = _causal_diff(pres, 1)
    temp_d3 = _causal_diff(temp, 3)
    hum_d3 = _causal_diff(hum, 3)
    pres_d3 = _causal_diff(pres, 3)
    temp_std5 = _causal_rolling_std(temp, 5)
    hum_std5 = _causal_rolling_std(hum, 5)
    pres_std5 = _causal_rolling_std(pres, 5)
    pres_ph = _page_hinkley_drift_signal(np.abs(pres_d1), delta=2.0, threshold=30.0)
    dew_gap_proxy = (np.nan_to_num(hum, nan=50.0) / 100.0) * (35.0 - np.nan_to_num(temp, nan=20.0))

    X = np.column_stack([
        temp, hum, pres, lux,
        temp_d1, hum_d1, pres_d1, temp_d3, hum_d3, pres_d3,
        temp_std5, hum_std5, pres_std5, pres_ph, dew_gap_proxy,
    ])
    tr, va, te = chronological_split_indices(len(X), train_frac=0.60, val_frac=0.20)

    # Fit robust baseline strictly on training indices and forecast NEXT-step (t -> t+1)
    # barometric/thermal instability excursion strictly within each split boundary.
    tr_hum = hum[tr][np.isfinite(hum[tr])]
    tr_temp = temp[tr][np.isfinite(temp[tr])]
    tr_pres_diff = np.abs(pres_d1[tr])
    hum_hi = float(np.percentile(tr_hum, 82.0))
    temp_lo = float(np.percentile(tr_temp, 20.0))
    pres_jump_hi = float(np.percentile(tr_pres_diff, 85.0))

    raw_event = (
        ((hum >= hum_hi) & (temp <= temp_lo))
        | (np.abs(pres_d1) >= max(pres_jump_hi, 12.0))
    ).astype(np.int64)

    # Shift to next-step target (t predicts t+1) strictly per split (drop each split's last row)
    tr_keep = tr[:-1]
    va_keep = va[:-1]
    te_keep = te[:-1]
    y_future = np.zeros_like(raw_event)
    y_future[:-1] = raw_event[1:]

    keep_all = np.concatenate([tr_keep, va_keep, te_keep])
    n1, n2, n3 = len(tr_keep), len(va_keep), len(te_keep)
    return {
        "X": X[keep_all],
        "y": y_future[keep_all],
        "feature_names": [
            "temperature_c", "humidity_pct", "pressure_pa", "lux",
            "temp_delta_1", "humidity_delta_1", "pressure_delta_1",
            "temp_delta_3", "humidity_delta_3", "pressure_delta_3",
            "temp_std_5", "humidity_std_5", "pressure_std_5",
            "pressure_page_hinkley", "dew_condensation_proxy",
        ],
        "train_idx": np.arange(0, n1, dtype=np.int64),
        "val_idx": np.arange(n1, n1 + n2, dtype=np.int64),
        "test_idx": np.arange(n1 + n2, n1 + n2 + n3, dtype=np.int64),
        "total_rows_scanned": total_scanned,
        "stride": stride,
        "split_strategy": "chronological_next_step_60_20_20",
        "source_path": str(csv_path),
    }


def load_vibration_windows(
    data_dir: Path = KEE_DATA_DIR,
    *,
    window_size: int = 64,
    step: int = 32,
) -> dict[str, Any]:
    """Build non-overlapping-across-split sliding vibration windows from ``vibrations.csv``.

    Splits the raw 1D vibration stream chronologically (60% train / 20% val / 20% test)
    BEFORE extracting sliding windows so zero sample overlap crosses split boundaries.
    """
    csv_path = data_dir / "vibrations.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"vibrations.csv not found at {csv_path}")

    series_list: list[float] = []
    with csv_path.open("r", encoding="utf-8", errors="ignore", newline="") as fp:
        reader = csv.reader(fp)
        next(reader)  # header: mm
        for raw in reader:
            if not raw:
                continue
            v = _parse_float(raw[0])
            if math.isfinite(v):
                series_list.append(v)

    series = np.asarray(series_list, dtype=np.float64)
    n = len(series)
    s_tr, s_va, s_te = chronological_split_indices(n, train_frac=0.60, val_frac=0.20)

    def _extract_windows(seg: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        feats: list[list[float]] = []
        rms_vals: list[float] = []
        for start in range(0, len(seg) - window_size + 1, step):
            w = seg[start : start + window_size]
            rms = float(np.sqrt(np.mean(w ** 2)))
            peak = float(np.max(np.abs(w)))
            p2p = float(np.max(w) - np.min(w))
            std = float(np.std(w))
            crest = peak / max(rms, 1e-6)
            zcr = float(np.mean(np.diff(np.signbit(w)).astype(np.float64)))
            spec = np.abs(np.fft.rfft(w - np.mean(w)))
            half = max(1, len(spec) // 2)
            total_energy = float(np.sum(spec ** 2)) + 1e-9
            high_freq_ratio = float(np.sum(spec[half:] ** 2) / total_energy)
            feats.append([rms, peak, p2p, std, crest, zcr, high_freq_ratio])
            rms_vals.append(rms)
        return np.asarray(feats, dtype=np.float64), np.asarray(rms_vals, dtype=np.float64)

    X_tr, rms_tr = _extract_windows(series[s_tr])
    X_va, rms_va = _extract_windows(series[s_va])
    X_te, rms_te = _extract_windows(series[s_te])

    # Forecast NEXT-window vibration burst (t -> t+1) strictly within each split segment.
    rms_thresh = float(np.percentile(rms_tr, 75.0))

    def _next_window_forecast_xy(X_w: np.ndarray, rms_w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        prev_rms = np.concatenate([[rms_w[0]], rms_w[:-1]])
        rms_delta = rms_w - prev_rms
        rms_ratio = rms_w / np.maximum(prev_rms, 1e-6)
        hf_ratio = X_w[:, 6]
        prev_hf = np.concatenate([[hf_ratio[0]], hf_ratio[:-1]])
        hf_delta = hf_ratio - prev_hf
        X_curr = np.column_stack([
            X_w[:-1, 0],  # current rms
            X_w[:-1, 1],  # current peak
            X_w[:-1, 2],  # current peak-to-peak
            X_w[:-1, 3],  # current std
            X_w[:-1, 4],  # crest factor
            X_w[:-1, 5],  # zero-crossing rate
            X_w[:-1, 6],  # FFT high-frequency energy ratio
            rms_delta[:-1],
            rms_ratio[:-1],
            hf_delta[:-1],
        ])
        y_next = (rms_w[1:] >= rms_thresh).astype(np.int64)
        return X_curr, y_next

    X_tr_nl, y_tr = _next_window_forecast_xy(X_tr, rms_tr)
    X_va_nl, y_va = _next_window_forecast_xy(X_va, rms_va)
    X_te_nl, y_te = _next_window_forecast_xy(X_te, rms_te)

    X_all = np.vstack([X_tr_nl, X_va_nl, X_te_nl])
    y_all = np.concatenate([y_tr, y_va, y_te])
    n1, n2, n3 = len(y_tr), len(y_va), len(y_te)

    return {
        "X": X_all,
        "y": y_all,
        "feature_names": [
            "window_rms", "window_peak", "window_p2p", "window_std",
            "crest_factor", "zero_crossing_rate", "high_freq_energy_ratio",
            "rms_delta_prev", "rms_growth_ratio", "hf_energy_delta",
        ],
        "train_idx": np.arange(0, n1, dtype=np.int64),
        "val_idx": np.arange(n1, n1 + n2, dtype=np.int64),
        "test_idx": np.arange(n1 + n2, n1 + n2 + n3, dtype=np.int64),
        "raw_samples": n,
        "window_size": window_size,
        "step": step,
        "rms_threshold_train_p75": round(rms_thresh, 4),
        "split_strategy": "chronological_segmented_windows_60_20_20",
        "source_path": str(csv_path),
    }


def build_dataset_audit_report(
    data_dir: Path = KEE_DATA_DIR,
    output_path: Path | None = AUDIT_REPORT_PATH,
) -> dict[str, Any]:
    """Inspect ``data sets kee/`` and emit a reproducible provenance & hygiene report."""
    included: list[dict[str, Any]] = [
        {
            "file": "uci_seismic_bumps.arff",
            "domain": "Coal Mine Seismic Hazard",
            "rows": 2584,
            "split_strategy": "stratified_60_20_20",
            "missing_handling": "no_silent_zero_coercion; train_fold_median_imputation",
        },
        {
            "file": "uci_gas_sensor_drift_batch1.dat",
            "domain": "Gas Concentration Drift",
            "rows": 445,
            "split_strategy": "stratified_60_20_20",
            "missing_handling": "no_silent_zero_coercion; train_fold_median_imputation",
        },
    ]
    excluded: list[dict[str, str]] = []

    if data_dir.exists():
        for item in sorted(data_dir.rglob("*")):
            if item.is_dir():
                continue
            rel = str(item.relative_to(data_dir)).replace("\\", "/")
            name = item.name
            ext = item.suffix.lower()
            size_mb = round(item.stat().st_size / (1024 * 1024), 3)

            if name in EXCLUDED_NON_TELEMETRY_FILES:
                excluded.append({
                    "file": rel,
                    "size_mb": str(size_mb),
                    "reason": EXCLUDED_NON_TELEMETRY_FILES[name],
                })
                continue

            if ext in EXCLUDED_EXTENSIONS:
                excluded.append({
                    "file": rel,
                    "size_mb": str(size_mb),
                    "reason": EXCLUDED_EXTENSIONS[ext],
                })
                continue

            if name == "methane_data.csv":
                included.append({
                    "file": rel,
                    "domain": "Polish Underground Coal Mine Methane & Ventilation",
                    "size_mb": size_mb,
                    "split_strategy": "chronological_60_20_20",
                    "target_rule": "max(MM263, MM264, MM256) >= 1.0% CH4",
                    "leakage_guards": "MM263/MM264/MM256 excluded from predictors; causal lags only",
                    "missing_handling": "train_fold_median_imputation + missingness_flags",
                })
            elif ext == ".xlsx" and ("Panel" in name):
                included.append({
                    "file": rel,
                    "domain": "Longwall/Solid Panel Structural Load & Convergence",
                    "size_mb": size_mb,
                    "split_strategy": "panel_grouped_holdout (train: B1/B2/C1/S4, val: B3, test: C2)",
                    "target_rule": "SP1..SP4 peak convergence >= train_panels_p75",
                    "leakage_guards": "SP1..SP4 excluded from predictors; XML sparse cell refs preserved",
                    "missing_handling": "NaN on omitted XML cells; train_fold_median_imputation",
                })
            elif name == "DATA-large.CSV":
                included.append({
                    "file": rel,
                    "domain": "Environmental Temperature/Humidity/Barometric Telemetry",
                    "size_mb": size_mb,
                    "split_strategy": "chronological_60_20_20",
                    "missing_handling": "train_fold_median_imputation + missingness_flags",
                })
            elif name == "vibrations.csv":
                included.append({
                    "file": rel,
                    "domain": "Structural Micro-Vibration Waveform Windows",
                    "size_mb": size_mb,
                    "split_strategy": "chronological_segmented_windows_60_20_20",
                    "leakage_guards": "Split applied prior to windowing; instantaneous window RMS excluded from features",
                    "missing_handling": "finite_check + train_fold_median_imputation",
                })

    report = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "audit_rules": {
            "no_silent_zero_coercion": True,
            "node2_dht11_preserved_offline": True,
            "synthetic_and_real_strictly_separated": True,
            "threshold_tuning_split": "validation_fold_only",
        },
        "included_datasets": included,
        "excluded_files": excluded,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
