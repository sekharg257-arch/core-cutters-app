import { AlertTriangle, Radio } from "lucide-react";

export function SimBanner({
  dataMode,
}: {
  dataMode: "simulated" | "live" | "mixed" | "waiting";
}) {
  if (dataMode === "simulated") {
    return (
      <div className="bg-amber-500/15 border-b border-amber-500/30 px-4 py-2 text-xs sm:text-sm text-amber-800 dark:text-amber-300 flex items-center justify-center gap-2 font-medium">
        <AlertTriangle className="w-4 h-4 shrink-0" />
        <span>
          SIMULATED DATA MODE — FOR DEMONSTRATION ONLY (NOT FOR REAL SAFETY DECISIONS)
        </span>
      </div>
    );
  }

  if (dataMode === "mixed") {
    return (
      <div className="bg-amber-500/15 border-b border-amber-500/30 px-4 py-2 text-xs sm:text-sm text-amber-800 dark:text-amber-300 flex items-center justify-center gap-2 font-medium">
        <AlertTriangle className="w-4 h-4 shrink-0" />
        <span>MIXED LIVE AND SIMULATED DATA — VERIFY THE SOURCE SHOWN FOR EACH NODE</span>
      </div>
    );
  }

  if (dataMode === "waiting") {
    return (
      <div className="bg-slate-500/10 border-b border-slate-500/20 px-4 py-2 text-xs sm:text-sm text-slate-600 dark:text-slate-300 flex items-center justify-center gap-2 font-medium">
        <Radio className="w-4 h-4 shrink-0" />
        <span>WAITING FOR TELEMETRY — NO SENSOR PACKETS RECEIVED</span>
      </div>
    );
  }

  return (
    <div className="bg-emerald-500/15 border-b border-emerald-500/30 px-4 py-2 text-xs sm:text-sm text-emerald-800 dark:text-emerald-300 flex items-center justify-center gap-2 font-medium">
      <Radio className="w-4 h-4 shrink-0" />
      <span>LIVE HARDWARE DATA — NOT A CERTIFIED SAFETY SYSTEM</span>
    </div>
  );
}
