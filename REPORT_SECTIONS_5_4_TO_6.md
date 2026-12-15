# CORE CUTTERS — Project Report Draft (Sections 5.4 to Chapter 6)

> **Scope & Safety Statement:** CORE CUTTERS is a research and engineering monitoring prototype. Raw MQ-series and piezoelectric channels report uncalibrated ADC counts (`0–4095`), HX711 reports uncalibrated raw strain counts, and ultrasonic distance readings require controlled site calibration before physical subsidence claims are inferred. Synthetic scenarios remain strictly segregated under `is_simulated=true` and labeled `SIMULATED`.

---

## 5.4 Prediction & Early Warning Mechanism

The CORE CUTTERS predictive intelligence stack combines **causal edge denoising**, a **hybrid supervised + unsupervised ML ensemble**, **non-stationary drift detection**, and **kinematic time-to-critical forecasting** to provide multi-stage early warning without relying on a single failure mode.

1. **Two-Stage Signal Denoising:**
   - **ESP32 Edge EMA:** Both Node 1 (Surface/Face) and Node 2 (Underground Roof Support) apply an Exponential Moving Average (`alpha = 0.25`) prior to transmission while forwarding rail faults (`0`, `4095`, `-1`) unaltered so pin disconnections remain observable.
   - **Backend Rolling Median + EMA Guard (`backend/app/ml_engine.py`):** Incoming packets pass through a per-node rolling median window (`[t-2, t-1, t]`) paired with EMA smoothing whenever an isolated single-frame spike appears on a single channel while peer channels remain nominal. Sustained multi-channel excursions bypass dampening immediately.

2. **Hybrid Ensemble Risk Scoring (`v3.0.0`):**
   - **Supervised Classifiers (`rf_forest.py` & `rf_subsidence_model.pkl`):** Class-balanced Random Forest (`NumpyRandomForestClassifier` / `scikit-learn` export), Extra Trees (`NumpyExtraTreesClassifier`), and weighted Gradient Boosted Trees (`NumpyGradientBoostingClassifier`) classify `SAFE`, `WARNING`, and `CRITICAL` operating states across 10 telemetry channels (`mq4_adc`, `mq135_adc`, `mq2_adc`, `temp_c`, `humidity_pct`, `piezo_adc`, `hx711_raw`, `distance_cm`, `accel_mag`, `gyro_mag`). Temperature-calibrated posteriors prevent hard `0/1` overconfidence.
   - **Unsupervised Novelty & Multivariate Detectors:** A NumPy **Isolation Forest** (`_IsolationTree`), **PCA reconstruction residual** detector, **modified MAD Z-score** tracker, and **rate-of-change tracker** score unseen fault modes not present in historical hazard training sets.
   - **Multi-Sensor Kinematic & Cross-Domain Features:** Explainability metadata computes `displacement_velocity_cm_s` ($\Delta d / \Delta t$), rolling `piezo_rms_energy`, `gas_composite_ratio`, `structural_energy_index`, `seismic_imu_coherence`, and rolling 3-frame / 10-frame temporal deltas.

3. **Drift Detection, Hysteresis & Fukuzono Early Warning:**
   - **Page-Hinkley Sequential Change-Point Test (`spatial_engine.py`):** Tracks upward baseline shift across roof convergence and gas series to detect slow monotonic degradation ahead of fixed-threshold breaches.
   - **Hysteresis & Cross-Node Spatial Fusion:** Alerts escalate only after consecutive confirmation frames (`ALERT_HYSTERESIS_FRAMES`, default `2`) within configurable per-metric cooldowns, cross-correlating Node 1 and Node 2 within a `60 s` spatial window.
   - **Inverse-Velocity Subsidence Forecasting (`forecaster.py`):** Implements Fukuzono's $1/v \to 0$ method alongside linear displacement velocity regression over a 15-minute horizon, plus Dijkstra safest-egress routing around compromised tunnel segments.

---

## 5.5 Overall System Performance

### 5.5.1 Leak-Free Multi-Dataset Offline Validation

All offline public and archival evaluations enforce strict anti-leakage boundaries: training-fold-only median imputation with binary missingness flags (`fit_fold_imputer` / `transform_with_imputer`), chronological `60/20/20` splits for continuous time-series, and strict panel-grouped holdouts across rock-mechanics workbooks (`B_Panel_1, B_Panel_2, C_Panel_1, Solid_Panel_4` train vs. `B_Panel_3` val vs. `C_Panel_2` test). Non-telemetry macro tables (`per-capita-carbon-monoxide-emissions-from-industry.csv`, `download_cmm_emissions.xlsx`) and non-data documents are excluded in `dataset_audit_report.json`. Probability thresholds ($\theta$) are tuned solely on the validation fold.

| Dataset | Split Strategy | Selected Best Model | Accuracy | Macro F1 | Calibrated F1 | ROC-AUC | IsoForest AUC |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **UCI Seismic Bumps** (`n=2,584`, `14.2:1` skew) | Stratified 60/20/20 | Gradient Boosting | 0.7853 | 0.5599 | 0.6373 | 0.7496 | 0.7538 |
| **UCI Gas Sensor Array Drift** (`n=3,275`, MOX 128-feat) | Stratified 60/20/20 | Extra Trees | 0.9924 | 0.9922 | 0.9953 | 1.0000 | 0.9328 |
| **Polish Coal Mine Methane** (`n=18,400`, `MM263/264/256 >= 1.0%`) | Chronological 60/20/20 | Gradient Boosting | 0.8345 | 0.5020 | 0.4886 | 0.5966 | 0.7053 |
| **Longwall & Solid Structural Panels** (`n=6,826`, 6 `.xlsx` panels) | Panel-Grouped Holdout | Extra Trees | 0.5400 | 0.5388 | 0.5388 | 0.8247 | 0.5440 |
| **Environmental Drift** (`n=23,105`, `DATA-large.CSV`) | Chronological Next-Step | Gradient Boosting | 0.9864 | 0.5875 | 0.4992 | 0.9065 | 0.8697 |
| **Structural Vibration Windows** (`n=305`, `vibrations.csv`) | Segmented Window Forecast | Extra Trees | 0.8167 | 0.7372 | 0.7608 | 0.8560 | 0.6661 |

*Note:* The Polish coal-mine methane (`roc_auc=0.5966`) and cross-panel holdout (`acc=0.5400`, `roc_auc=0.8247`) splits intentionally retain real-world chronological seasonal shift and cross-panel calibration variance without look-ahead leakage.

### 5.5.2 Hardware, Gateway & Software Verification Metrics

- **RF Anti-Collision (Gateway-Synced TDMA):** Dual LoRa RA-02 / SX1262 (`433 MHz`, `3.3 V`, SPI NSS on `GPIO 5`) nodes align transmit windows (`[0..450 ms]` Node 1, `[500..950 ms]` Node 2) to the Raspberry Pi 5 Gateway `SYNC_BEACON` superframe (falling back to randomized CSMA jitter if unsynced for `> 30 s`), replacing unsynchronized free-running `millis()`.
- **Electrical Safety & GPIO Alignment:** Ultrasonic `TRIG` moved off strapping pin `GPIO 12` to non-strapping **`GPIO 27`**, `ECHO` moved to **`GPIO 13`** behind a `1 kOhm / 2 kOhm` `5V -> 3.3V` divider, `SW-520D` reassigned to **`GPIO 25`**, Smart Helmet LiPo regulation upgraded to **`TPS63020` buck-boost** (`3.0–4.2V`), and `100 uF + 0.1 uF` supply decoupling capacitors added across rails. Missing Node 2 DHT11 channels transmit explicit JSON `null` (`SENSOR_OFFLINE` / `NOT_INSTALLED`) rather than `0`.
- **Edge Store-and-Forward Durability:** Both the FastAPI backend (`database.py`) and Raspberry Pi 5 gateway (`gateway_service.py`) configure SQLite `PRAGMA journal_mode=WAL`, monotonically deduplicating buffered packets on reconnect and dispatching optional Telegram Bot / webhook notifications.
- **Automated Regression Verification:** `68 passed` across unit, integration, RBAC security, SHA-256 audit hash-chain verification, multi-dataset ML validation, and gateway outbox tests; frontend production bundle compiles with zero TypeScript or Vite errors.

---

## 5.6 Monitoring Dashboard Design

The human-machine interface (`frontend/`) implements an **ISA-101 high-contrast Luminous Royal HMI** (Deep Royal Navy `#070B19` / `#0F172A` & sunlit ivory `#FAF8F2` themes paired with Imperial Gold `#F59E0B`/`#FBBF24`, Royal Amethyst `#8B5CF6`, Emerald `#10B981`, and Crimson `#F43F5E`):

1. **Pre-Login & Authenticated Ergonomics:** Landing and auth screens feature the animated Royal Shield emblem, responsive dark/light toggle, role-filtered navigation (`Overview`, `Telemetry`, `AI & ML`, `Alerts`, `Hardware & Nodes`, `Administration`), steady monospaced digits (`font-variant-numeric: tabular-nums`) that prevent layout jitter, and Royal shimmer skeletons during asynchronous data loading.
2. **Spatial & Waveform Awareness:**
   - **Interactive 2D SVG Mine Gallery Cross-Section & 3D Digital Twin (`MineMapPanel.tsx`):** Displays Node 1 (Surface Shaft) and Node 2 (Underground Roof Support) glowing Emerald/Amber/Crimson in real time alongside Dijkstra safest-egress routing.
   - **60-FPS Canvas Microseismic Strip (`LiveWaveformStrip.tsx`):** Streams multi-channel telemetry traces on hardware-accelerated Canvas respecting `prefers-reduced-motion`.
3. **Mistake-Proof (Poka-Yoke) Controls & Acoustic Alarming:**
   - **1.5s Press-and-Hold Safety Buttons (`HoldConfirmButton.tsx`):** High-consequence operations (critical alarm mute/ack, `POWER_CUTOFF_RELAY` downlink) require holding a circular Gold SVG progress ring for `1,500 ms`.
   - **Two-Tone Web Audio Siren + Voice Guidance:** Triggers `880 Hz -> 660 Hz` alarm tones plus multi-language speech alerts (`EN`, `HI`, `TE`, `TA`), recording explicit operator Mute/Acknowledge timestamps and firing a calm Emerald *Safety Restored* confirmation upon recovery.
   - **Diagnostics & Offline PWA Support:** Detects stale packets beyond `3 s`, flags rail/wiring faults (`0`, `4095`, `-1`) with `CHECK PIN` badges + shake feedback, and caches latest fleet state in IndexedDB via Service Worker (`sw.js`).

---

## Chapter 6 — Conclusion & Future Scope

### 6.1 Conclusion

CORE CUTTERS demonstrates that a low-cost multi-node architecture—combining ESP32 microcontrollers, LoRa RA-02 TDMA wireless links, a SQLite-WAL Raspberry Pi 5 edge gateway, hybrid supervised/unsupervised machine learning, and an ISA-101 Poka-Yoke web HMI—can deliver transparent real-time structural, atmospheric, and microseismic situational awareness across underground galleries. Strict separation between simulated training scenarios and live hardware feeds, explicit handling of missing sensors (`SENSOR_OFFLINE`), leak-free cross-dataset benchmarking, and tamper-evident SHA-256 audit logging establish a reliable engineering foundation.

### 6.2 Future Scope

1. **Field Calibration & Intrinsically Safe Enclosure Certification:** Perform laboratory gas-chamber calibration for MQ-4/MQ-135/MQ-2 curves (converting raw `ADC` to `ppm` / `%LEL`), static dead-weight calibration for HX711 load cells, and ATEX/MSHA-compliant intrinsically safe barrier design prior to active underground deployment.
2. **Continuous On-Site Transfer Learning:** Export recorded mine telemetry via `--csv` into `scripts/train_real_datasets.py` and `scripts/train_rf_model.py`, paired with operator active-learning labels (`CONFIRMED_HAZARD` / `FALSE_ALARM`) to refine site-specific decision boundaries.
3. **Mesh Multi-Hop LoRa Expansion:** Extend TDMA time-slotting beyond Node 1 and Node 2 to deeper working faces via solar/battery repeater gateways and automated ventilation-fan interlock relays.
