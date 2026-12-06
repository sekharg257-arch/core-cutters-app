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
    cls: "bg-emerald-50 text-emerald-950 border-emerald-600 dark:bg-[#064E3B]/90 dark:text-[#A7F3D0] dark:border-[#10B981]",
    icon: <ShieldCheck className="w-3.5 h-3.5 shrink-0" />,
  },
  WARNING: {
    cls: "bg-amber-50 text-amber-950 border-amber-600 dark:bg-[#78350F]/90 dark:text-[#FEF08A] dark:border-[#F59E0B]",
    icon: <AlertTriangle className="w-3.5 h-3.5 shrink-0" />,
  },
  CRITICAL: {
    cls: "bg-rose-50 text-rose-950 border-rose-600 dark:bg-[#881337]/95 dark:text-white dark:border-[#F43F5E] animate-pulse",
    icon: <ShieldAlert className="w-3.5 h-3.5 shrink-0" />,
  },
  INSUFFICIENT_DATA: {
    cls: "bg-slate-100 text-slate-900 border-slate-400 dark:bg-[#162033] dark:text-[#E2E8F0] dark:border-slate-500",
    icon: <Clock className="w-3.5 h-3.5 shrink-0" />,
  },
};

const HEALTH_META: Record<SensorHealthStatus, { cls: string; icon: ReactNode; label?: string }> = {
  GOOD: {
    cls: "bg-emerald-50 text-emerald-950 border-emerald-600 dark:bg-[#064E3B]/85 dark:text-[#6EE7B7] dark:border-[#10B981]",
    icon: <CheckCircle2 className="w-3 h-3 shrink-0" />,
    label: "ONLINE",
  },
  ONLINE: {
    cls: "bg-emerald-50 text-emerald-950 border-emerald-600 dark:bg-[#064E3B]/85 dark:text-[#6EE7B7] dark:border-[#10B981]",
    icon: <CheckCircle2 className="w-3 h-3 shrink-0" />,
    label: "ONLINE",
  },
  DEGRADED: {
    cls: "bg-amber-50 text-amber-950 border-amber-600 dark:bg-[#78350F]/85 dark:text-[#FDE68A] dark:border-[#F59E0B]",
    icon: <AlertTriangle className="w-3 h-3 shrink-0" />,
  },
  STALE: {
    cls: "bg-orange-50 text-orange-950 border-orange-600 dark:bg-orange-950/90 dark:text-orange-200 dark:border-orange-500",
    icon: <Clock className="w-3 h-3 shrink-0" />,
    label: "STALE",
  },
  FAULT: {
    cls: "bg-rose-50 text-rose-950 border-rose-600 dark:bg-[#881337]/90 dark:text-[#FECDD3] dark:border-[#F43F5E]",
    icon: <XCircle className="w-3 h-3 shrink-0" />,
    label: "INVALID_DATA",
  },
  INVALID_DATA: {
    cls: "bg-rose-50 text-rose-950 border-rose-600 dark:bg-[#881337]/90 dark:text-[#FECDD3] dark:border-[#F43F5E]",
    icon: <XCircle className="w-3 h-3 shrink-0" />,
    label: "INVALID_DATA",
  },
  PIEZO_DISCONNECTED: {
    cls: "bg-rose-50 text-rose-950 border-rose-600 dark:bg-[#881337]/90 dark:text-[#FECDD3] dark:border-[#F43F5E]",
    icon: <WifiOff className="w-3 h-3 shrink-0" />,
    label: "PIEZO_DISCONNECTED",
  },
  SENSOR_OFFLINE: {
    cls: "bg-slate-100 text-slate-900 border-slate-400 dark:bg-[#162033] dark:text-[#E2E8F0] dark:border-slate-500",
    icon: <WifiOff className="w-3 h-3 shrink-0" />,
    label: "SENSOR_OFFLINE",
  },
  OFFLINE: {
    cls: "bg-slate-100 text-slate-900 border-slate-400 dark:bg-[#162033] dark:text-[#E2E8F0] dark:border-slate-500",
    icon: <WifiOff className="w-3 h-3 shrink-0" />,
    label: "SENSOR_OFFLINE",
  },
  NOT_INSTALLED: {
    cls: "bg-slate-100 text-slate-900 border-slate-400 dark:bg-[#162033] dark:text-[#E2E8F0] dark:border-slate-500",
    icon: <WifiOff className="w-3 h-3 shrink-0" />,
    label: "SENSOR_OFFLINE",
  },
  NOT_CALIBRATED: {
    cls: "bg-amber-50 text-amber-950 border-amber-600 dark:bg-[#78350F]/85 dark:text-[#FDE68A] dark:border-[#F59E0B]",
    icon: <Wrench className="w-3 h-3 shrink-0" />,
    label: "CALIBRATION_REQUIRED",
  },
  CALIBRATION_REQUIRED: {
    cls: "bg-amber-50 text-amber-950 border-amber-600 dark:bg-[#78350F]/85 dark:text-[#FDE68A] dark:border-[#F59E0B]",
    icon: <Wrench className="w-3 h-3 shrink-0" />,
    label: "CALIBRATION_REQUIRED",
  },
  RECALIBRATION_DUE: {
    cls: "bg-amber-50 text-amber-950 border-amber-600 dark:bg-[#78350F]/85 dark:text-[#FDE68A] dark:border-[#F59E0B]",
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
