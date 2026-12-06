# CORE CUTTERS — Machine Learning Training, Real-Dataset Benchmarks & Early-Warning Technical Report

**Institution:** Amrita Vishwa Vidyapeetham, Nagercoil Campus (CORE CUTTERS — Low-Cost AI-Enabled Mine Subsidence Monitoring, Prediction, and Wearable HRI Early-Warning System)  
**Generated:** `2026-12-06`  
**Engine Version:** `Hybrid RF + IsolationForest v3.0.0` (`backend/app/ml_engine.py`, `backend/app/forecaster.py`, `backend/app/sensor_health.py`)  
**9-Step Edge-to-Cloud Pipeline:** `1. Initialization` → `2. Multimodal Sensor Acquisition (Node 1..N + Smart Helmet/Vest)` → `3. LoRa RA-02/SX1262 TDMA Transmission` → `4. Raspberry Pi 5 Gateway Reception & Null-Safe Preprocessing` → `5. Multi-Horizon + Cross-Domain HRI Sensor Fusion` → `6. Hybrid RF + Isolation Forest + PCA Prediction` → `7. Three-Tier Risk Classification (SAFE / WARNING / CRITICAL)` → `8. Early Warning & Bidirectional HRI Downlink Dispatch` → `9. Continuous SQLite-WAL Monitoring & Incident Black-Box Logging`  
**Data Policy:** Strict separation between real public/archive offline benchmarks and live hardware ingestion (`SIM_ENABLED_ON_START=false`). No silent missing-sensor zero coercion (`Node 2 DHT11` remains `SENSOR_OFFLINE` / `NOT_INSTALLED` when absent).

---

## 1. System & Hybrid ML Architecture

CORE CUTTERS combines multi-stage signal conditioning, physics-informed precursor kinematics, supervised tree ensembles, unsupervised multivariate detectors, and causal forecasting:

1. **Sensor Integrity & Null-Safe Signal Conditioning (`app/sensor_health.py`, `app/ml_engine.py`)**
   - Physical bounds enforcement rejects out-of-range, `NULL`, `NaN`/`Inf`, stuck (`stuck_window=6`), and rail-saturated (`0`, `4095`, `-1`) readings as `FAULT` / `DEGRADED`, plus cross-sensor physics verification (`PIEZO_DISCONNECTED` when IMU acceleration deviates `>= 0.25 g` while `piezo_adc == 0`).
   - `_denoise_features(...)` applies a 3-frame rolling median + Exponential Moving Average (`EMA`) that suppresses isolated single-frame single-channel ADC glitches while preserving sustained `>= 2`-frame hazards and SW-520D tilt events.

2. **Multi-Horizon Precursor Dynamics (`_extract_precursor_dynamics` in `app/ml_engine.py`)**
   - Computes **5-minute** (`slope_5m`, `accel_5m`) and **15-minute** (`slope_15m`, `accel_15m`) first derivatives (units/min via OLS linear regression) and second derivatives (units/min² via split-window velocity delta) across gas (`mq4_adc`, `mq2_adc`, `mq135_adc`), ultrasonic roof clearance (`distance_cm`), load-cell strain (`hx711_raw`), microseismic vibration (`piezo_adc`), and IMU (`accel_mag`, `gyro_mag`).
   - Uses actual packet timestamps when available (`real_timestamps`) and safely falls back to a uniform `2.5s` sample cadence (`sample_window_fallback`) when timestamps are missing or uniform.
   - Surfaces `explainability["precursor_dynamics"]` (`overall_urgency`, `precursor_active`, `pre_threshold_lead`, `accelerating_channels`, `leading_driver`) to capture accelerating pre-accident trajectories while raw channels remain below hard `CRITICAL` cutoffs.

3. **Rolling Temporal & Cross-Sensor Interaction Features (`app/ml_engine.py`)**
   - `_extract_rolling_temporal_features`: null-safe 3-frame short deltas (`short_delta_3`), 10-frame medium deltas (`medium_delta_10`), and robust `max_mad_z`.
   - `_extract_cross_sensor_features`: `gas_composite_ratio`, `structural_energy_index`, `seismic_imu_coherence`, `displacement_velocity_cm_s`, and `piezo_rms_energy`.

4. **Supervised & Unsupervised Hybrid Scoring Ensemble (`app/ml_engine.py`, `app/rf_forest.py`)**
   - **Supervised Model Comparison & Calibration**: Evaluates `NumpyRandomForestClassifier` (with `scikit-learn` `RandomForestClassifier` export support when native extensions are allowed), `NumpyExtraTreesClassifier`, and `NumpyGradientBoostingClassifier`, with temperature smoothing (`T = 1.15`) on the 10-channel live RF posteriors (`rf_hazard_score = 100 * (0.55 * P(WARNING) + 1.0 * P(CRITICAL))`).
   - **Unsupervised Detectors**: 80-tree NumPy Isolation Forest (`_isolation_forest_score`), SVD/PCA correlation residual breakdown (`_pca_correlation_residual_score`), step-to-step temporal rate-of-change (`_temporal_rate_score`), and robust MAD Z-scores (`_robust_z_score`).
   - **Fusion & Early-Recall Calibration**: Combines `0.42 * rf_hazard_score + 0.58 * unsupervised_score`, modulated by `EARLY_RECALL_CONFIG` (`sensitivity_multiplier=1.0`, `warning_score_boost_max=28.0`, `precursor_warning_urgency=0.58`, `precursor_critical_urgency=0.92`, `multi_domain_drift_z=2.4`, `warning_threshold_scale=0.90`).

5. **Drift Detection & 15-Minute Predictive Forecasting (`app/sensor_health.py`, `app/forecaster.py`)**
   - **Page-Hinkley Drift Guard** (`_page_hinkley_drift`, `delta=10.0`, `threshold=180.0`): flags gradual monotonic MQ baseline creep as `RECALIBRATION_DUE` without false-triggering fast gas bursts.
   - **Fukuzono Inverse-Velocity ($1/v$) & Conformal Bounds** (`generate_node_forecast`): projects 3, 6, 9, 12, and 15-minute trajectories with 95% empirical conformal bands (`alpha=0.05`) and estimates `estimated_time_to_critical_min` from inverse-velocity regression on roof convergence (`distance_cm` decreasing) and support load (`hx711_raw` increasing), paired with `analyze_piezo_fft` for high-frequency microfracture ratios.

---

## 2. Dataset Audit & Anti-Leakage Methodology

All local archives (`backend/app/data/data sets kee/`) and public UCI benchmarks were audited in `backend/app/artifacts/dataset_audit_report.json` (`no_silent_zero_coercion: true`, `threshold_tuning_split: "validation_fold_only"`).

### 2.1 Evaluated Datasets & Split Strategies

| Dataset Key | Source File(s) | Samples (Train / Val / Test) | Features | Split Strategy & Target Rule |
|---|---|---:|---:|---|
| `uci_seismic_bumps` | `uci_seismic_bumps.arff` (UCI #266) | 2,584 (1,550 / 517 / 517) | 18 | Stratified `60/20/20`; `class` (`HAZARD` = 170, `NON_HAZARD` = 2,414; `14.2:1` skew) |
| `uci_gas_sensor_drift` | `uci_gas_sensor_drift_batch1..10.dat` (UCI #224) | 3,275 (1,965 / 655 / 655) | 32 | Stratified `60/20/20`; MOX hazardous vs nominal states (`HAZARD_GAS` = 1,400, `NOMINAL_GAS` = 1,875) |
| `polish_coal_mine_methane` | `methane_data/methane_data.csv` (1,049.913 MB, 9,199,930 raw rows, stride 500) | 18,400 (11,040 / 3,680 / 3,680) | 34 | Chronological `60/20/20`; `max(MM263, MM264, MM256) >= 1.0% CH4` (`MM263/MM264/MM256` excluded from predictors; `43.88:1` skew) |
| `panel_structural_loading` | `B_Panel_1..3.xlsx`, `C_Panel_1..2.xlsx`, `Solid_Panel_4.xlsx` | 6,826 (5,002 / 824 / 1,000) | 9 | Panel-grouped holdout (Train: `B1, B2, C1, Solid4`; Val: `B3`; Test: `C2`); `SP1..SP4` convergence `>=` train `p75` (`SP1..SP4` excluded from predictors) |
| `environmental_telemetry_drift` | `DATA-large.CSV` (30.136 MB, 693,220 raw rows, stride 30) | 23,105 (13,863 / 4,620 / 4,622) | 10 | Chronological next-step `60/20/20`; `ENV_EXCURSION` = 534 vs `STABLE_ENV` = 22,571 (`42.27:1` skew) |
| `structural_vibration_windows` | `vibrations.csv` (0.186 MB, 10,000 raw samples, window 64) | 305 (185 / 60 / 60) | 6 | Split applied prior to windowing (`60/20/20`); next-window excitation (`HIGH_EXCITATION` = 77 vs `NOMINAL_VIB` = 228; instantaneous RMS excluded) |

### 2.2 Strict Anti-Leakage & Exclusion Controls
- **Zero-Leakage Imputation**: `fit_fold_imputer` computes feature medians strictly on the training fold and appends explicit binary missingness indicator columns via `transform_with_imputer` without leaking validation/test distributions. Sparse omitted XML cells in `.xlsx` panel workbooks remain `NaN`.
- **Validation-Only Threshold Selection**: Classification thresholds ($\theta$) are tuned strictly on the validation fold and applied untouched to the held-out test fold (`real_dataset_metrics.json`).
- **Excluded Non-Telemetry Files (9 items)**:
  - Macro / incompatible tables: `per-capita-carbon-monoxide-emissions-from-industry.csv` (0.031 MB, annual country-level inventory), `download_cmm_emissions.xlsx` (0.152 MB, aggregate annual inventory).
  - Schema docs / scripts / archives / non-data artifacts: `attribute_information.txt`, `environment_dataset_inspection_report.txt`, `environment_dataset_inspection.py`, `plots.pdf`, `dataset-1.zip`, `methane_data.zip`, `Coal_Mine_ML.code-workspacenew.code-workspace`.

---

## 3. Benchmark Evaluation Results

Executed via `backend/scripts/train_real_datasets.py` (`numpy_rf`, `numpy_extra_trees`, `numpy_gbdt` backends because OS Application Control blocked sklearn's native `_ball_tree` extension DLL).

### 3.1 Held-Out Test Metrics Across All 6 Real Datasets (`app/artifacts/real_dataset_metrics.json`)

| Dataset | Selected Model | Accuracy | Macro-F1 | Optimal $\theta$ | Calibrated F1 ($\theta$) | ROC-AUC | PR-AUC | Isolation Forest AUC |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **UCI Seismic Bumps** | `gradient_boosting` | `0.7853` | `0.5599` | `0.600` | `0.6373` | `0.7496` | `0.3448` | `0.7538` |
| **UCI Gas Sensor Array Drift** | `extra_trees` | `0.9924` | `0.9922` | `0.675` | `0.9953` | `1.0000` | `0.9999` | `0.9328` |
| **Polish Coal Mine Methane** | `gradient_boosting` | `0.8345` | `0.5020` | `0.650` | `0.4886` | `0.5966` | `0.0382` | `0.7053` |
| **Panel Structural Loading** | `extra_trees` | `0.5400` | `0.5388` | `0.500` | `0.5388` | `0.8247` | `0.9144` | `0.5440` |
| **Environmental Telemetry Drift** | `gradient_boosting` | `0.9864` | `0.5875` | `0.650` | `0.4992` | `0.9065` | `0.0630` | `0.8697` |
| **Structural Vibration Windows** | `extra_trees` | `0.8167` | `0.7372` | `0.375` | `0.7608` | `0.8560` | `0.7403` | `0.6661` |
| **6-Dataset Mean Summary** | — | **`0.8259`** | **`0.6529`** | — | — | **`0.8222`** | — | — |

- Derived calibration priors exported to `summary`: `seismic_imbalance_ratio = 14.2`, `learned_noise_scale = 1.4306`.
- Note on cross-panel generalization (`panel_structural_loading`): unseen test panel `C_Panel_2` achieves strong ranking separation (`ROC-AUC = 0.8247`, `PR-AUC = 0.9144`) even under cross-mine threshold shift (`accuracy = 0.5400`).

### 3.2 Live 10-Channel Calibrated Artifact (`app/artifacts/model_metrics.json`)

Trained via `backend/scripts/train_rf_model.py` (`numpy_cart_fallback`, exported to `rf_mine_model.joblib` and `rf_subsidence_model.pkl`):
- **Data Source & Provenance**: `synthetic_10ch_uci_calibrated_v3` calibrated strictly to UCI empirical imbalance (`14.2:1`) and noise (`1.4306`) priors (`strict_simulation_separation: true`).
- **Dataset Split**: `1,435` total (`SAFE`: `1,080`, `WARNING`: `217`, `CRITICAL`: `138`), `1,148` train / `287` stratified test.
- **Test Metrics**: `accuracy = 1.0000`, `precision_macro = 1.0000`, `recall_macro = 1.0000`, `f1_macro = 1.0000` (confusion matrix zero off-diagonals across `216 SAFE / 43 WARNING / 28 CRITICAL`).
- **Top Feature Importances**: `mq2_adc` (`0.2604`), `mq4_adc` (`0.1298`), `mq135_adc` (`0.1163`), `piezo_adc` (`0.1158`), `hx711_raw` (`0.1093`), `gyro_mag` (`0.0903`), `accel_mag` (`0.0875`), `temp_c` (`0.0517`), `distance_cm` (`0.0356`), `humidity_pct` (`0.0033`).

### 3.3 Poster 2 Multi-Classifier Comparison & Mine-Ground / Temporal Roadmap

Full held-out test comparison across `Random Forest`, `Extra Trees`, `Gradient Boosting`, and unsupervised `Isolation Forest` (`app/artifacts/real_dataset_metrics.json`):

| Dataset | Random Forest (`Cal-F1 / AUC`) | Extra Trees (`Cal-F1 / AUC`) | Gradient Boosting (`Cal-F1 / AUC`) | Isolation Forest (`ROC-AUC`) |
|---|---|---|---|---|
| **UCI Seismic Bumps** | `0.6136 / 0.7415` | `0.5653 / 0.6963` | **`0.6373 / 0.7496`** | `0.7538` |
| **UCI Gas Sensor Array Drift** | `0.9922 / 0.9999` | **`0.9953 / 1.0000`** | `0.9782 / 0.9977` | `0.9328` |
| **Polish Coal Mine Methane** | `0.4922 / 0.6247` | **`0.5163 / 0.7176`** | `0.4886 / 0.5966` | `0.7053` |
| **Panel Structural Loading** | `0.3447 / 0.8748` | `0.5388 / 0.8247` | **`0.5852 / 0.6327`** | `0.5440` |
| **Environmental Telemetry Drift** | `0.4995 / 0.8172` | `0.4990 / 0.8935` | **`0.4992 / 0.9065`** | `0.8697` |
| **Structural Vibration Windows** | `0.7017 / 0.8380` | **`0.7608 / 0.8560`** | `0.7545 / 0.8813` | `0.6661` |

- **Poster 2 Mine-Ground & Temporal ML Roadmap**:
  1. **Phase A (Completed in Engine)**: Null-safe 5-minute & 15-minute kinematic precursor extraction (`slope_5m`, `accel_5m`, `slope_15m`, `accel_15m`), cross-panel grouped validation (`B_Panel`/`C_Panel`/`Solid_Panel_4`), Fukuzono $1/v$ inverse-velocity forecasting, Page-Hinkley baseline drift monitoring, and cross-domain wearable HRI risk fusion.
  2. **Phase B (Field Calibration)**: Multi-point zero/span calibration on field-deployed `TGS2610-E00`, `ZE16B-CO`, electrochemical `O2`, `HX711`, and roof convergence transducers using recorded site exports (`--csv`).
  3. **Phase C (Temporal Deep / Borehole Extension)**: Sequence modeling (1D-TCN / GRU over sliding multi-hour panel windows) paired with borehole inclinometer / multi-anchor extensometer channels and domain-adaptive transfer calibration across differing underground strata panels.

---

## 4. Pre-Accident Early Warning Mechanism & Cross-Domain HRI Fusion

### 4.1 Lead-Time Mechanism Before Hard Thresholds Trigger
- **5-Minute & 15-Minute Acceleration Lead**: Rather than waiting for gas concentration (`mq4_adc >= 2400` or `ch4_ppm >= 5000`) or roof convergence (`distance_cm <= 155 cm`) to breach static alarm limits, `_extract_precursor_dynamics` detects concurrent hazard-aligned velocity (`slope_5m`, `slope_15m`) and positive acceleration (`accel_5m`, `accel_15m`) exceeding empirical MAD noise + channel minimum shift floors (`_PRECURSOR_CHANNEL_SPECS`). When `overall_urgency >= 0.58` while raw levels remain sub-critical (`pre_threshold_lead = true`), `EARLY_RECALL_CONFIG` adds a bounded score boost and escalates to `WARNING` early.
- **Cross-Domain HRI Risk Fusion (`_evaluate_hri_worker_assessment`)**: Fuses underground tunnel telemetry with Smart Helmet (`ESP32-S3`) and Smart Vest (`MAX30102`, `MLX90614`, `MPU6050`, `GPIO0 SOS`) metrics, **RSSI-based Underground Zone Localization** (`estimate_rssi_tunnel_zone` via `anchor_rssi_map` / `lora_rssi`), **15-min STEL / 8-hr TWA cumulative gas dose & Physiological Heat-Fatigue scoring** (`_compute_exposure_and_fatigue`), **Digital Tag-Board Underground Muster** (`GET /api/v1/ops/muster`), and **10-min Pre-Incident Black-Box Timelines** (`GET /api/v1/ops/incident-blackbox`) while immediately escalating `sos_pressed` / `fall_detected` / hypoxia (`SpO2 < 90%`) to `CRITICAL` and dispatching bidirectional HRI commands (`EVACUATE_BUZZER`, `LED_STROBE_WARN`, `ACK_SOS_RESCUE_DISPATCHED`, `SAFE_ALL_CLEAR`) over `POST /api/v1/commands/dispatch`.
- **Zero-Key Surface Environmental Context (`/api/v1/environment/summary`)**: Integrates Open-Meteo barometric pressure (`surface_pressure_hpa`), rainfall seepage, surface air quality (`CO`, `PM2.5`, `PM10`), and USGS regional earthquake GeoJSON telemetry (`300 km` / 7-day lookback) with TTL caching (`420 s`) and offline fallback to correlate barometric drops against $\text{CH}_4$ outgassing and distinguish regional tremors from local strata cracks.
- **Inverse-Velocity (Fukuzono $1/v$) Time-to-Critical**: Once roof sag or support strain accelerates monotonically, sliding-window $1/v$ linear extrapolation (`estimate_fukuzono_time_to_critical`) projects minutes remaining to critical inflection alongside 15-minute conformal uncertainty bounds.
- **False-Positive Rejection**: Symmetric baseline jitter is suppressed by empirical sigma + minimum shift gating (`min_shift`), and single-frame electrical ADC glitches are attenuated by 3-frame rolling-median denoising (`noise_filtered_channels`).

### 4.2 Real-World Limitations & Field Calibration Workflow
- **Raw Analog Units**: ESP32 MQ gas sensors and piezoelectric channels transmit uncalibrated 12-bit ADC counts (`0..4095`), not certified ppm or mm/s units; environmental cross-sensitivity requires periodic clean-air zeroing (`RECALIBRATION_DUE`).
- **Prototype Boundary**: Risk scores and forecasts are operational early-warning decision support tools, not certified mine safety instruments.
- **Site-Specific Field Retraining (`--csv`)**: Export labeled hardware telemetry from the dashboard (`GET /api/v1/telemetry/export?format=csv`) and retrain offline on recorded mine data:
  ```powershell
  .\.venv\Scripts\python.exe .\scripts\train_real_datasets.py --csv path\to\field_export.csv
  .\.venv\Scripts\python.exe .\scripts\train_rf_model.py --csv path\to\field_export.csv
  ```
