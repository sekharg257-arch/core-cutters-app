import type { RiskLevel, SensorHealthStatus } from "../types";

const RISK_STYLES: Record<RiskLevel, string> = {
  SAFE: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
  WARNING: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30",
  CRITICAL: "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30 animate-pulse",
  INSUFFICIENT_DATA: "bg-slate-500/15 text-slate-600 dark:text-slate-300 border-slate-500/30",
};

const HEALTH_STYLES: Record<SensorHealthStatus, string> = {
  GOOD: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
  DEGRADED: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30",
  STALE: "bg-orange-500/15 text-orange-600 dark:text-orange-400 border-orange-500/30",
  FAULT: "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30",
  SENSOR_OFFLINE: "bg-slate-500/20 text-slate-600 dark:text-slate-400 border-slate-500/30",
  OFFLINE: "bg-slate-500/20 text-slate-600 dark:text-slate-400 border-slate-500/30",
  NOT_INSTALLED: "bg-slate-500/15 text-slate-600 dark:text-slate-400 border-slate-500/30",
  NOT_CALIBRATED: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30",
};

export function RiskBadge({ level }: { level: RiskLevel }) {
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${RISK_STYLES[level]}`}
    >
      {level.replace("_", " ")}
    </span>
  );
}

export function HealthBadge({ status }: { status: SensorHealthStatus }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-medium border ${HEALTH_STYLES[status]}`}
    >
      {status}
    </span>
  );
}
