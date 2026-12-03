import type { ReactNode } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ShieldAlert,
  ShieldCheck,
  WifiOff,
  Wrench,
  XCircle,
} from "lucide-react";
import type { RiskLevel, SensorHealthStatus } from "../types";

const RISK_META: Record<RiskLevel, { cls: string; icon: ReactNode }> = {
  SAFE: {
    cls: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
    icon: <ShieldCheck className="w-3.5 h-3.5 shrink-0" />,
  },
  WARNING: {
    cls: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30",
    icon: <AlertTriangle className="w-3.5 h-3.5 shrink-0" />,
  },
  CRITICAL: {
    cls: "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30 animate-pulse",
    icon: <ShieldAlert className="w-3.5 h-3.5 shrink-0" />,
  },
  INSUFFICIENT_DATA: {
    cls: "bg-slate-500/15 text-slate-600 dark:text-slate-300 border-slate-500/30",
    icon: <Clock className="w-3.5 h-3.5 shrink-0" />,
  },
};

const HEALTH_META: Record<SensorHealthStatus, { cls: string; icon: ReactNode; label?: string }> = {
  GOOD: {
    cls: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
    icon: <CheckCircle2 className="w-3 h-3 shrink-0" />,
    label: "ONLINE",
  },
  ONLINE: {
    cls: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30",
    icon: <CheckCircle2 className="w-3 h-3 shrink-0" />,
    label: "ONLINE",
  },
  DEGRADED: {
    cls: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30",
    icon: <AlertTriangle className="w-3 h-3 shrink-0" />,
  },
  STALE: {
    cls: "bg-orange-500/15 text-orange-600 dark:text-orange-400 border-orange-500/30",
    icon: <Clock className="w-3 h-3 shrink-0" />,
    label: "STALE",
  },
  FAULT: {
    cls: "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30",
    icon: <XCircle className="w-3 h-3 shrink-0" />,
    label: "INVALID_DATA",
  },
  INVALID_DATA: {
    cls: "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30",
    icon: <XCircle className="w-3 h-3 shrink-0" />,
    label: "INVALID_DATA",
  },
  PIEZO_DISCONNECTED: {
    cls: "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30",
    icon: <WifiOff className="w-3 h-3 shrink-0" />,
    label: "PIEZO_DISCONNECTED",
  },
  SENSOR_OFFLINE: {
    cls: "bg-slate-500/20 text-slate-600 dark:text-slate-400 border-slate-500/30",
    icon: <WifiOff className="w-3 h-3 shrink-0" />,
    label: "SENSOR_OFFLINE",
  },
  OFFLINE: {
    cls: "bg-slate-500/20 text-slate-600 dark:text-slate-400 border-slate-500/30",
    icon: <WifiOff className="w-3 h-3 shrink-0" />,
    label: "SENSOR_OFFLINE",
  },
  NOT_INSTALLED: {
    cls: "bg-slate-500/15 text-slate-600 dark:text-slate-400 border-slate-500/30",
    icon: <WifiOff className="w-3 h-3 shrink-0" />,
    label: "SENSOR_OFFLINE",
  },
  NOT_CALIBRATED: {
    cls: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30",
    icon: <Wrench className="w-3 h-3 shrink-0" />,
    label: "CALIBRATION_REQUIRED",
  },
  CALIBRATION_REQUIRED: {
    cls: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30",
    icon: <Wrench className="w-3 h-3 shrink-0" />,
    label: "CALIBRATION_REQUIRED",
  },
  RECALIBRATION_DUE: {
    cls: "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30",
    icon: <Wrench className="w-3 h-3 shrink-0" />,
    label: "CALIBRATION_REQUIRED",
  },
};

export function RiskBadge({ level }: { level: RiskLevel }) {
  const meta = RISK_META[level] ?? RISK_META.INSUFFICIENT_DATA;
  return (
    <span
      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${meta.cls}`}
    >
      {meta.icon}
      {level.replace("_", " ")}
    </span>
  );
}

export function HealthBadge({ status }: { status: SensorHealthStatus }) {
  const meta = HEALTH_META[status] ?? {
    cls: "bg-slate-500/15 text-slate-500 border-slate-500/30",
    icon: <AlertTriangle className="w-3 h-3 shrink-0" />,
    label: status,
  };
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium border ${meta.cls}`}
    >
      {meta.icon}
      {meta.label ?? status}
    </span>
  );
}
