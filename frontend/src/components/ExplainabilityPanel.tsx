import { Brain, GitCompareArrows, Info, TrendingUp } from "lucide-react";
import type { TelemetryPacket } from "../types";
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
        <div className={`h-full rounded-full ${barColor}`} style={{ width: `${clamped}%` }} />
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
  const primary =
    node1 && node2
      ? (node1.anomaly_score ?? -1) >= (node2.anomaly_score ?? -1)
        ? node1
        : node2
      : node1 ?? node2;

  if (!primary) return null;

  const exp = primary.explainability;
  const breakdown = exp.detector_breakdown;
  const domainRisk = exp.domain_risk_index;
  const modelName = exp.model_name ?? exp.model;
  const modelVersion = exp.model_version ?? "3.0.0";
  const confidence = exp.confidence;
  const rfProb = exp.rf_probability;
  const rfClass = exp.rf_predicted_class ?? primary.risk_level;
  const unsupScore = exp.anomaly_score ?? primary.anomaly_score ?? 0;
  const fusedScore = exp.fused_risk_score ?? primary.anomaly_score ?? 0;

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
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
              {exp.training_accuracy !== undefined && exp.training_accuracy !== null && (
                <span className="px-2 py-0.5 rounded bg-sky-500/15 text-sky-400 border border-sky-500/30 font-mono text-[11px] font-semibold">
                  RF Train Acc: {(exp.training_accuracy * 100).toFixed(1)}%
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {modelName} • Primary Focus: {primary.node_id.toUpperCase()}
              {exp.calibration_applied ? " • Baseline Calibrated" : ""}
              {exp.noise_filtered_channels && exp.noise_filtered_channels.length > 0
                ? ` • Denoised: ${exp.noise_filtered_channels.join(", ")}`
                : ""}
            </p>
          </div>
        </div>
        <RiskBadge level={primary.risk_level} />
      </div>

      <p className="text-sm font-medium mb-4">{exp.summary}</p>

      {rfProb !== undefined && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-4 text-xs">
          <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] uppercase text-slate-500">Supervised RF Hazard Prob</div>
            <div className="text-base font-bold font-mono mt-0.5">
              {(rfProb * 100).toFixed(1)}%{" "}
              <span className="text-xs font-semibold text-indigo-500">({rfClass})</span>
            </div>
          </div>
          <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] uppercase text-slate-500">Unsupervised Anomaly Score</div>
            <div className="text-base font-bold font-mono mt-0.5">{unsupScore.toFixed(1)} / 100</div>
          </div>
          <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] uppercase text-slate-500">Fused Hybrid Risk Score</div>
            <div className="text-base font-bold font-mono mt-0.5">{fusedScore.toFixed(1)} / 100</div>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="space-y-2.5">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Top Contributing Channels
          </h4>
          {exp.top_contributors.length === 0 ? (
            <p className="text-xs text-slate-500">
              No deviant features yet (collecting or nominal baseline).
            </p>
          ) : (
            exp.top_contributors.map((c) => (
              <div
                key={c.feature}
                className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800 text-xs"
              >
                <div className="flex items-center justify-between font-semibold mb-0.5">
                  <span>{c.label}</span>
                  <span className="font-mono text-indigo-500">{c.abs_z.toFixed(1)}σ</span>
                </div>
                <p className="text-slate-600 dark:text-slate-400">{c.summary}</p>
              </div>
            ))
          )}

          {exp.feature_attributions && exp.feature_attributions.length > 0 && (
            <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800 space-y-2">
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
                  : "bg-slate-50 dark:bg-slate-950/60 border-slate-200 dark:border-slate-800 text-slate-500"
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
            <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800 space-y-2">
              <h4 className="text-xs font-semibold">Hybrid Detector Breakdown (0–100)</h4>
              {exp.rf_hazard_score !== undefined && (
                <MeterBar label="Random Forest (Supervised Hazard)" value={exp.rf_hazard_score} />
              )}
              <MeterBar label="Isolation Forest (Path Anomaly)" value={breakdown.isolation_forest} />
              <MeterBar label="PCA Correlation Residual" value={breakdown.pca_residual} />
              <MeterBar label="Temporal Rate-of-Change" value={breakdown.temporal_roc} />
            </div>
          )}

          <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800">
            <div className="flex items-center gap-2 text-xs font-semibold mb-1">
              <GitCompareArrows className="w-4 h-4 text-indigo-500" />
              <span>Cross-Node Fusion</span>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-400">{exp.cross_node.summary}</p>
          </div>

          <div className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950/60 border border-slate-200 dark:border-slate-800">
            <h4 className="text-xs font-semibold mb-2">Domain Deviation (σ) & Risk Index</h4>
            <div className="grid grid-cols-3 gap-2 text-center">
              {Object.entries(exp.domain_scores).map(([domain, val]) => (
                <div
                  key={domain}
                  className="p-2 rounded bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800"
                >
                  <div className="text-[11px] uppercase text-slate-500">{domain}</div>
                  <div className="text-sm font-bold font-mono">{Number(val).toFixed(1)}σ</div>
                  {domainRisk && (
                    <div className="text-[10px] text-slate-500">
                      Risk {domainRisk[domain] ?? 0}/100
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="flex items-start gap-2 text-[11px] text-slate-500 dark:text-slate-400">
            <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>{exp.disclaimer}</span>
          </div>
        </div>
      </div>
    </div>
  );
}
