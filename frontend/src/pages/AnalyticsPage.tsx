import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { api } from "../api/client";
import { TelemetryCharts } from "../components/TelemetryCharts";
import { RiskBadge } from "../components/StatusBadge";
import type { TelemetryPacket } from "../types";

type RangePreset = "live_buffer" | "6h" | "24h" | "168h";

const RANGE_OPTIONS: Record<
  RangePreset,
  { label: string; hours?: number; bucket: "auto" | "1m" | "5m" | "1h"; limit: number }
> = {
  live_buffer: { label: "Live Buffer (Raw)", bucket: "auto", limit: 120 },
  "6h": { label: "Last 6 Hours (1m Avg)", hours: 6, bucket: "1m", limit: 1000 },
  "24h": { label: "Last 24 Hours (5m Avg)", hours: 24, bucket: "5m", limit: 2000 },
  "168h": { label: "Last 7 Days (1h Avg)", hours: 168, bucket: "1h", limit: 3000 },
};

export function AnalyticsPage({ history }: { history: TelemetryPacket[] }) {
  const [nodeFilter, setNodeFilter] = useState<"all" | "node_1" | "node_2">("all");
  const [modeFilter, setModeFilter] = useState<"all" | "simulated" | "live">("all");
  const [rangePreset, setRangePreset] = useState<RangePreset>("live_buffer");
  const [serverHistory, setServerHistory] = useState<TelemetryPacket[] | null>(null);
  const [loadingRange, setLoadingRange] = useState(false);

  useEffect(() => {
    if (rangePreset === "live_buffer") {
      setServerHistory(null);
      return;
    }
    const cfg = RANGE_OPTIONS[rangePreset];
    let cancelled = false;
    setLoadingRange(true);
    api
      .getTelemetryHistory(nodeFilter, modeFilter, cfg.limit, cfg.hours, cfg.bucket)
      .then((rows) => {
        if (!cancelled) setServerHistory(rows);
      })
      .catch(() => {
        if (!cancelled) setServerHistory([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingRange(false);
      });
    return () => {
      cancelled = true;
    };
  }, [rangePreset, nodeFilter, modeFilter]);

  const sourceHistory = rangePreset === "live_buffer" ? history : serverHistory ?? [];
  const filtered = sourceHistory.filter((p) => {
    if (nodeFilter !== "all" && p.node_id !== nodeFilter) return false;
    if (modeFilter === "simulated" && !p.is_simulated) return false;
    if (modeFilter === "live" && p.is_simulated) return false;
    return true;
  });

  const recentRows = [...filtered].reverse().slice(0, 25);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
        <div>
          <h2 className="text-base font-bold">Time-Series Telemetry & Packet Inspector</h2>
          <p className="text-xs text-slate-500">
            Live hardware packets and simulated scenarios are strictly tracked and labeled separately.
            {loadingRange ? " Loading downsampled history..." : ""}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Timeframe and downsampling"
            value={rangePreset}
            onChange={(e) => setRangePreset(e.target.value as RangePreset)}
            className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
          >
            {Object.entries(RANGE_OPTIONS).map(([key, opt]) => (
              <option key={key} value={key}>
                {opt.label}
              </option>
            ))}
          </select>
          <select
            value={nodeFilter}
            onChange={(e) => setNodeFilter(e.target.value as "all" | "node_1" | "node_2")}
            className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
          >
            <option value="all">All Nodes</option>
            <option value="node_1">Node 1 Only</option>
            <option value="node_2">Node 2 Only</option>
          </select>
          <select
            value={modeFilter}
            onChange={(e) => setModeFilter(e.target.value as "all" | "simulated" | "live")}
            className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
          >
            <option value="all">All Sources</option>
            <option value="simulated">Simulated Only</option>
            <option value="live">Live Hardware Only</option>
          </select>
          <button
            onClick={() => api.downloadTelemetryCsv(nodeFilter, modeFilter)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
          >
            <Download className="w-3.5 h-3.5" />
            Export CSV
          </button>
          <button
            onClick={() => api.downloadShiftReportPdf()}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-xs font-semibold"
          >
            <Download className="w-3.5 h-3.5 text-rose-500" />
            PDF Shift Report
          </button>
        </div>
      </div>

      <TelemetryCharts history={filtered} />

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-sm">
        <div className="px-5 py-3 border-b border-slate-200 dark:border-slate-800 text-sm font-bold">
          Recent Telemetry Packets ({recentRows.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-100 dark:bg-slate-950 text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-2.5">Time</th>
                <th className="px-4 py-2.5">Node</th>
                <th className="px-4 py-2.5">Source</th>
                <th className="px-4 py-2.5">Risk</th>
                <th className="px-4 py-2.5">Score</th>
                <th className="px-4 py-2.5">Summary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {recentRows.map((row) => (
                <tr key={row.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="px-4 py-2.5 font-mono whitespace-nowrap">
                    {new Date(row.timestamp).toLocaleTimeString()}
                  </td>
                  <td className="px-4 py-2.5 font-semibold">{row.node_id}</td>
                  <td className="px-4 py-2.5">
                    {row.is_simulated ? (
                      <span className="text-amber-500 font-medium">
                        SIM ({row.scenario ?? "normal"})
                      </span>
                    ) : (
                      <span className="text-emerald-500 font-medium">LIVE</span>
                    )}
                  </td>
                  <td className="px-4 py-2.5">
                    <RiskBadge level={row.risk_level} />
                  </td>
                  <td className="px-4 py-2.5 font-mono">
                    {row.anomaly_score !== null ? row.anomaly_score.toFixed(1) : "N/A"}
                  </td>
                  <td className="px-4 py-2.5 text-slate-600 dark:text-slate-300">
                    {row.explainability.summary}
                  </td>
                </tr>
              ))}
              {recentRows.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                    No packets match the selected filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
