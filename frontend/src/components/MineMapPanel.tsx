import { Network } from "lucide-react";
import type { RiskLevel, TelemetryPacket } from "../types";

const COLOR_FOR_RISK: Record<RiskLevel, string> = {
  SAFE: "#10b981",
  WARNING: "#f59e0b",
  CRITICAL: "#ef4444",
  INSUFFICIENT_DATA: "#64748b",
};

export function MineMapPanel({
  node1,
  node2,
}: {
  node1: TelemetryPacket | null;
  node2: TelemetryPacket | null;
}) {
  const r1: RiskLevel = node1?.risk_level ?? "INSUFFICIENT_DATA";
  const r2: RiskLevel = node2?.risk_level ?? "INSUFFICIENT_DATA";
  const c1 = COLOR_FOR_RISK[r1];
  const c2 = COLOR_FOR_RISK[r2];
  const cross =
    Boolean(node1?.explainability.cross_node.correlated) ||
    Boolean(node2?.explainability.cross_node.correlated);

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <Network className="w-4 h-4 text-indigo-500" />
          <h3 className="text-sm font-bold">Live Underground Mine Topology & Spatial Link</h3>
        </div>
        {cross && (
          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-500/15 text-rose-500 border border-rose-500/30">
            CROSS-NODE CORRELATION ACTIVE
          </span>
        )}
      </div>

      <div className="w-full overflow-x-auto">
        <svg viewBox="0 0 760 175" className="w-full min-w-[540px] h-44">
          {/* Tunnel background corridor */}
          <rect
            x="16"
            y="20"
            width="728"
            height="135"
            rx="14"
            fill="currentColor"
            className="text-slate-100 dark:text-slate-950"
            stroke="#334155"
            strokeWidth="1.5"
          />

          {/* Link lines */}
          <line
            x1="175"
            y1="88"
            x2="380"
            y2="88"
            stroke={c1}
            strokeWidth="3"
            strokeDasharray="6 4"
          />
          <line
            x1="380"
            y1="88"
            x2="585"
            y2="88"
            stroke={c2}
            strokeWidth="3"
            strokeDasharray="6 4"
          />
          {cross && (
            <path
              d="M 175 128 Q 380 162 585 128"
              fill="none"
              stroke="#ef4444"
              strokeWidth="2.5"
              strokeDasharray="5 3"
            />
          )}

          {/* Node 1 */}
          <g transform="translate(120, 88)">
            <circle r="34" fill={c1} fillOpacity="0.16" stroke={c1} strokeWidth="2.5" />
            <text textAnchor="middle" y="-4" className="fill-slate-900 dark:fill-slate-100 text-[12px] font-bold">
              NODE 1
            </text>
            <text textAnchor="middle" y="12" fill={c1} className="text-[10px] font-bold">
              {r1}
            </text>
            <text textAnchor="middle" y="52" className="fill-slate-500 text-[10px]">
              Tunnel Face (9 Sensors)
            </text>
          </g>

          {/* Central Raspberry Pi 5 */}
          <g transform="translate(380, 88)">
            <rect
              x="-72"
              y="-32"
              width="144"
              height="64"
              rx="10"
              fill="#4f46e5"
              fillOpacity="0.14"
              stroke="#6366f1"
              strokeWidth="2"
            />
            <text textAnchor="middle" y="-6" className="fill-slate-900 dark:fill-slate-100 text-[12px] font-bold">
              RASPBERRY PI 5
            </text>
            <text textAnchor="middle" y="10" className="fill-indigo-400 text-[10px] font-semibold">
              Edge ML & Risk Engine
            </text>
            <text textAnchor="middle" y="52" className="fill-slate-500 text-[10px]">
              Central Gateway + WebSocket
            </text>
          </g>

          {/* Node 2 */}
          <g transform="translate(640, 88)">
            <circle r="34" fill={c2} fillOpacity="0.16" stroke={c2} strokeWidth="2.5" />
            <text textAnchor="middle" y="-4" className="fill-slate-900 dark:fill-slate-100 text-[12px] font-bold">
              NODE 2
            </text>
            <text textAnchor="middle" y="12" fill={c2} className="text-[10px] font-bold">
              {r2}
            </text>
            <text textAnchor="middle" y="52" className="fill-slate-500 text-[10px]">
              Vent Drift (DHT11 OFFLINE)
            </text>
          </g>
        </svg>
      </div>
    </div>
  );
}
