import { Radio, WifiOff } from "lucide-react";

export function SimBanner({
  dataMode,
}: {
  dataMode: "live" | "waiting";
}) {
  if (dataMode === "waiting") {
    return (
      <div className="bg-amber-500/10 border-b border-amber-500/25 px-4 py-2 text-xs sm:text-sm text-amber-700 dark:text-amber-300 flex items-center justify-center gap-2 font-medium">
        <WifiOff className="w-4 h-4 shrink-0" />
        <span>
          WAITING FOR HARDWARE TELEMETRY — CONNECT RASPBERRY PI 5 GATEWAY / ESP32 NODES TO POST /api/v1/telemetry/ingest
        </span>
      </div>
    );
  }

  return (
    <div className="bg-emerald-500/15 border-b border-emerald-500/30 px-4 py-2 text-xs sm:text-sm text-emerald-800 dark:text-emerald-300 flex items-center justify-center gap-2 font-medium">
      <Radio className="w-4 h-4 shrink-0" />
      <span>LIVE HARDWARE TELEMETRY — REAL ESP32 &amp; RASPBERRY PI 5 GATEWAY STREAM</span>
    </div>
  );
}
