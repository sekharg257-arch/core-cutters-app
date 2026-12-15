import { useEffect, useState } from "react";
import { Brain, Database, GitCompareArrows, Info, TrendingUp } from "lucide-react";
import { api } from "../api/client";
import type { TelemetryPacket } from "../types";
import { RoyalSkeletonCard } from "./RoyalPrimitives";
import { RiskBadge } from "./StatusBadge";

function MeterBar({ label, value }: { label: string; value: number }) {
  const clamped = Math.max(0, Math.min(100, value));
  const barColor =
    clamped >= 80 ? "bg-rose-500" : clamped >= 55 ? "bg-amber-500" : "bg-emerald-500";
  return (
    <div>
      <div className="flex justify-between text-[11px] mb-1">
        <span className="text-slate-600 dark:text-slate-300">{label}</span>
        <span className="font-mono font-semibold">{clamped.toFixed(1)}</span>
      </div>
      <div className="h-1.5 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
        <div
          className={`h-full rounded-full transition-[width] duration-500 ease-out ${barColor}`}
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  );
}

export function ExplainabilityPanel({
  node1,
  node2,
}: {
  node1: TelemetryPacket | null;
  node2: TelemetryPacket | null;
}) {
  const [realBenchmarks, setRealBenchmarks] = useState<{
    datasets?: Record<
      string,
      {
        name: string;
        sample_count: number;
        accuracy: number;
        f1_macro: number;
        roc_auc: number;
        isolation_forest_roc_auc?: number;
        optimal_threshold?: number;
        calibrated_f1_macro?: number;
      }
    >;
    summary?: {
      avg_accuracy: number;
      avg_f1_macro: number;
      avg_roc_auc: number;
    };
    disclaimer?: string;
  } | null>(null);
  const [benchStatus, setBenchStatus] = useState<"loading" | "ready" | "error">("loading");

  useEffect(() => {
    let active = true;
    api
      .getMlMetrics()
      .then((res) => {
        if (!active) return;
        setRealBenchmarks(res.real_dataset_metrics ?? null);
        setBenchStatus("ready");
      })
      .catch(() => {
        if (active) setBenchStatus("error");
      });
    return () => {
      active = false;
    };
  }, []);

  const primary =
    node1 && node2
      ? (node1.anomaly_score ?? -1) >= (node2.anomaly_score ?? -1)
        ? node1
        : node2
      : node1 ?? node2;

  const exp = primary?.explainability;
  const breakdown = exp?.detector_breakdown;
  const domainRisk = exp?.domain_risk_index;
  const modelName = exp?.model_name ?? exp?.model ?? "Hybrid RF + Isolation Forest";
  const modelVersion = exp?.model_version ?? "3.0.0";
  const confidence = exp?.confidence;
  const rfProb = exp?.rf_probability;
  const rfClass = exp?.rf_predicted_class ?? primary?.risk_level ?? "INSUFFICIENT_DATA";
  const unsupScore = exp?.anomaly_score ?? primary?.anomaly_score ?? 0;
  const fusedScore = exp?.fused_risk_score ?? primary?.anomaly_score ?? 0;

  return (
    <div className="royal-card p-5 animate-panel-enter">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-indigo-500/15 text-indigo-500">
            <Brain className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-bold">ML Anomaly Ensemble & Explainability</h3>
              <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-400 border border-indigo-500/30 font-mono text-[11px] font-semibold">
                v{modelVersion}
              </span>
              {confidence !== undefined && (
                <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 font-mono text-[11px] font-semibold">
                  Confidence: {confidence.toFixed(1)}%
                </span>
              )}
              {exp?.training_accuracy !== undefined && exp?.training_accuracy !== null ? (
                <span
                  title={
                    exp.training_accuracy_note ??
                    "Synthetic 10-channel UCI-calibrated fit only (not field-validated accuracy)."
                  }
                  className="px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/35 font-mono text-[11px] font-semibold"
                >
                  Synthetic Fit: {(exp.training_accuracy * 100).toFixed(1)}% (Not Field-Validated)
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded bg-amber-50 text-amber-950 border border-amber-600 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/35 font-mono text-[11px] font-semibold">
                  10-Ch RF: Synthetic Pre-Calibration Fit (Not Field-Validated)
                </span>
              )}
            </div>
            <p className="text-xs text-[#334155] dark:text-[#E2E8F0]">
              {primary
                ? `${modelName} • Primary Focus: ${primary.node_id.toUpperCase()}${
                    exp?.calibration_applied ? " • Baseline Calibrated" : ""
                  }${
                    exp?.noise_filtered_channels && exp.noise_filtered_channels.length > 0
                      ? ` • Denoised: ${exp.noise_filtered_channels.join(", ")}`
                      : ""
                  }`
                : "Awaiting live ESP32/RPi5 telemetry for per-node attribution. Offline real-dataset benchmarks remain visible below."}
            </p>
          </div>
        </div>
        <RiskBadge level={primary?.risk_level ?? "INSUFFICIENT_DATA"} />
      </div>

      {primary && exp && (
      <>
      <p className="text-sm font-medium mb-4">{exp.summary}</p>

      {rfProb !== undefined && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-4 text-xs">
          <div className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] uppercase text-[#334155] dark:text-[#CBD5E1]">Supervised RF Hazard Prob</div>
            <div className="text-base font-bold font-mono mt-0.5">
              {(rfProb * 100).toFixed(1)}%{" "}
              <span className="text-xs font-semibold text-indigo-500">({rfClass})</span>
            </div>
          </div>
          <div className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] uppercase text-[#334155] dark:text-[#CBD5E1]">Unsupervised Anomaly Score</div>
            <div className="text-base font-bold font-mono mt-0.5">{unsupScore.toFixed(1)} / 100</div>
          </div>
          <div className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] uppercase text-[#334155] dark:text-[#CBD5E1]">Fused Hybrid Risk Score</div>
            <div className="text-base font-bold font-mono mt-0.5">{fusedScore.toFixed(1)} / 100</div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="space-y-2.5">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-[#334155] dark:text-[#CBD5E1]">
            Top Contributing Channels
          </h4>
          {exp.top_contributors.length === 0 ? (
            <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
              No deviant features yet (collecting or nominal baseline).
            </p>
          ) : (
            exp.top_contributors.map((c) => (
              <div
                key={c.feature}
                className="p-2.5 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800 text-xs"
              >
                <div className="flex items-center justify-between font-semibold mb-0.5">
                  <span>{c.label}</span>
                  <span className="font-mono text-indigo-500">{c.abs_z.toFixed(1)}σ</span>
                </div>
                <p className="text-[#334155] dark:text-[#CBD5E1]">{c.summary}</p>
              </div>
            ))
          )}

          {exp.feature_attributions && exp.feature_attributions.length > 0 && (
            <div className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800 space-y-2">
              <h4 className="text-xs font-semibold">Tree Feature Attribution (Signed Impact %)</h4>
              {exp.feature_attributions.map((attr) => {
                const pos = attr.impact_pct >= 0;
                const widthPct = Math.min(100, Math.abs(attr.impact_pct));
                return (
                  <div key={attr.feature}>
                    <div className="flex justify-between text-[11px] mb-0.5">
                      <span className="text-slate-600 dark:text-slate-300 font-mono">{attr.feature}</span>
                      <span className={`font-mono font-semibold ${pos ? "text-rose-500" : "text-emerald-500"}`}>
                        {pos ? "+" : ""}
                        {attr.impact_pct.toFixed(1)}%
                      </span>
                    </div>
                    <div className="h-1.5 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${pos ? "bg-rose-500" : "bg-emerald-500"}`}
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {exp.microseismic_fft?.available && (
            <div
              className={`p-2.5 rounded-lg border text-xs ${
                exp.microseismic_fft.microfracture_flag
                  ? "bg-rose-500/10 border-rose-500/30 text-rose-400"
                  : "bg-white dark:bg-[#1E293B]/60 border-slate-200 dark:border-slate-800 text-[#334155] dark:text-[#CBD5E1]"
              }`}
            >
              <span className="font-semibold">Piezo FFT Spectrum:</span>{" "}
              {exp.microseismic_fft.summary}
            </div>
          )}

          {exp.temporal_alerts && exp.temporal_alerts.length > 0 && (
            <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs space-y-1">
              <div className="flex items-center gap-1.5 font-semibold text-amber-500">
                <TrendingUp className="w-3.5 h-3.5" />
                <span>Rapid Rate-of-Change Detected</span>
              </div>
              {exp.temporal_alerts.map((note, idx) => (
                <p key={idx} className="text-slate-600 dark:text-slate-300">
                  • {note}
                </p>
              ))}
            </div>
          )}
        </div>

        <div className="space-y-3">
          {breakdown && (
            <div className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800 space-y-2">
              <h4 className="text-xs font-semibold">Hybrid Detector Breakdown (0–100)</h4>
              {exp.rf_hazard_score !== undefined && (
                <MeterBar label="Random Forest (Supervised Hazard)" value={exp.rf_hazard_score} />
              )}
              <MeterBar label="Isolation Forest (Path Anomaly)" value={breakdown.isolation_forest} />
              <MeterBar label="PCA Correlation Residual" value={breakdown.pca_residual} />
              <MeterBar label="Temporal Rate-of-Change" value={breakdown.temporal_roc} />
              {exp.cross_sensor_features && (
                <div className="pt-2 border-t border-slate-200 dark:border-slate-800 grid grid-cols-3 gap-2 text-[11px] font-mono tabular-nums">
                  <div>
                    <span className="text-[#334155] dark:text-[#CBD5E1]">Gas Ratio:</span>{" "}
                    <strong>{exp.cross_sensor_features.gas_composite_ratio.toFixed(2)}x</strong>
                  </div>
                  <div>
                    <span className="text-[#334155] dark:text-[#CBD5E1]">Struct Index:</span>{" "}
                    <strong>{exp.cross_sensor_features.structural_energy_index.toFixed(2)}</strong>
                  </div>
                  <div>
                    <span className="text-[#334155] dark:text-[#CBD5E1]">Seismic-IMU:</span>{" "}
                    <strong>{exp.cross_sensor_features.seismic_imu_coherence.toFixed(2)}</strong>
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800">
            <div className="flex items-center gap-2 text-xs font-semibold mb-1">
              <GitCompareArrows className="w-4 h-4 text-indigo-500" />
              <span>Cross-Node Fusion</span>
            </div>
            <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">{exp.cross_node.summary}</p>
          </div>

          <div className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800">
            <h4 className="text-xs font-semibold mb-2">Domain Deviation (σ) & Risk Index</h4>
            <div className="grid grid-cols-3 gap-2 text-center">
              {Object.entries(exp.domain_scores).map(([domain, val]) => (
                <div
                  key={domain}
                  className="p-2 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800"
                >
                  <div className="text-[11px] uppercase text-[#334155] dark:text-[#CBD5E1]">{domain}</div>
                  <div className="text-sm font-bold font-mono">{Number(val).toFixed(1)}σ</div>
                  {domainRisk && (
                    <div className="text-[10px] text-[#334155] dark:text-[#CBD5E1]">
                      Risk {domainRisk[domain] ?? 0}/100
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="flex items-start gap-2 text-[11px] text-[#334155] dark:text-[#E2E8F0]">
            <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>{exp.disclaimer}</span>
          </div>
        </div>
      </div>
      </>
      )}

      {/* Compact Real Public Dataset Validation (Offline Benchmark — Separate from Live ESP32 Score) */}
      <div className="mt-4 pt-4 border-t border-slate-200 dark:border-slate-800">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
          <div className="flex items-center gap-2">
            <Database className="w-4 h-4 text-sky-500" />
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600 dark:text-slate-300">
              Real Dataset Validation (Offline UCI Benchmark — Separate from Live ESP32 Score)
            </h4>
          </div>
          {realBenchmarks?.summary && (
            <span
              title="On heavily imbalanced datasets (up to 44:1), raw accuracy is skewed by the majority class; evaluate Macro-F1 and ROC-AUC / PR-AUC."
              className="px-2 py-0.5 rounded bg-sky-500/10 border border-sky-500/30 font-mono text-[11px] text-sky-600 dark:text-sky-400 font-semibold"
            >
              Avg Macro-F1: {(realBenchmarks.summary.avg_f1_macro * 100).toFixed(1)}% • Avg ROC-AUC:{" "}
              {(realBenchmarks.summary.avg_roc_auc * 100).toFixed(1)}% (Raw Acc:{" "}
              {(realBenchmarks.summary.avg_accuracy * 100).toFixed(1)}%)
            </span>
          )}
        </div>

        {benchStatus === "loading" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <RoyalSkeletonCard rows={2} />
            <RoyalSkeletonCard rows={2} />
          </div>
        )}
        {benchStatus === "error" && (
          <p className="animate-error-shake text-xs text-rose-500">
            Could not load real dataset validation metrics.
          </p>
        )}
        {benchStatus === "ready" &&
          (!realBenchmarks?.datasets || Object.keys(realBenchmarks.datasets).length === 0) && (
            <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
              No offline UCI benchmark metrics found yet. Run backend/scripts/train_real_datasets.py.
            </p>
          )}
        {benchStatus === "ready" &&
          realBenchmarks?.datasets &&
          Object.keys(realBenchmarks.datasets).length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              {Object.entries(realBenchmarks.datasets).map(([key, ds]) => (
                <div
                  key={key}
                  className="p-3 rounded-lg bg-white dark:bg-[#1E293B]/60 border border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2"
                >
                  <div>
                    <div className="font-semibold text-slate-800 dark:text-slate-100">{ds.name}</div>
                    <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1]">
                      80/20 Stratified Split • n={ds.sample_count.toLocaleString()}
                    </div>
                  </div>
                  <div className="text-right font-mono">
                    <div className="font-bold text-indigo-500">
                      F1 {(ds.f1_macro * 100).toFixed(1)}% • Acc {(ds.accuracy * 100).toFixed(1)}%
                    </div>
                    <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1]">
                      RF AUC {ds.roc_auc.toFixed(3)}
                      {ds.isolation_forest_roc_auc !== undefined
                        ? ` • IsoForest AUC ${ds.isolation_forest_roc_auc.toFixed(3)}`
                        : ""}
                      {ds.calibrated_f1_macro !== undefined && ds.optimal_threshold !== undefined
                        ? ` • Cal F1 ${(ds.calibrated_f1_macro * 100).toFixed(1)}% @ θ=${ds.optimal_threshold.toFixed(2)}`
                        : ""}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
      </div>
    </div>
  );
}
