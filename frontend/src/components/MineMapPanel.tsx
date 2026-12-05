import { useEffect, useState } from "react";
import { Box, Network, Route as RouteIcon } from "lucide-react";
import { api } from "../api/client";
import type { RiskLevel, TelemetryPacket } from "../types";
import { MineTunnel3D, type SpatialGraphEdge, type SpatialGraphNode } from "./MineTunnel3D";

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
  const [viewMode, setViewMode] = useState<"2d" | "3d">("2d");
  const [focusedNode, setFocusedNode] = useState<"node_1" | "node_2">("node_1");
  const [routeInfo, setRouteInfo] = useState<{
    path: string[];
    total_distance_m: number;
    guidance: string;
    blocked_nodes: string[];
    spatial_correlation?: { correlated: boolean; event_type: string | null; summary: string };
    graph?: { nodes: SpatialGraphNode[]; edges: SpatialGraphEdge[] };
  } | null>(null);

  const r1: RiskLevel = node1?.risk_level ?? "INSUFFICIENT_DATA";
  const r2: RiskLevel = node2?.risk_level ?? "INSUFFICIENT_DATA";
  const c1 = COLOR_FOR_RISK[r1];
  const c2 = COLOR_FOR_RISK[r2];
  const cross =
    Boolean(node1?.explainability.cross_node.correlated) ||
    Boolean(node2?.explainability.cross_node.correlated) ||
    Boolean(routeInfo?.spatial_correlation?.correlated);

  useEffect(() => {
    let active = true;
    api
      .getEvacuationRoute("node_1")
      .then((res) => {
        if (active) setRouteInfo(res);
      })
      .catch(() => {
        // Ignore transient route fetch errors
      });
    return () => {
      active = false;
    };
  }, [r1, r2]);

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <Network className="w-4 h-4 text-indigo-500" />
          <h3 className="text-sm font-bold">Live Underground Mine Topology & Spatial Link</h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {cross && (
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-500/15 text-rose-500 border border-rose-500/30">
              MINE-WIDE CORRELATED EVENT ACTIVE
            </span>
          )}
          <div className="inline-flex rounded-lg border border-slate-300 dark:border-slate-700 overflow-hidden text-xs">
            <button
              type="button"
              onClick={() => setViewMode("2d")}
              className={`royal-btn px-2.5 py-1 font-semibold ${
                viewMode === "2d"
                  ? "bg-gradient-to-r from-violet-600 to-amber-500 text-white"
                  : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-[#1E293B]"
              }`}
            >
              2D Cross-Section
            </button>
            <button
              type="button"
              onClick={() => setViewMode("3d")}
              className={`royal-btn flex items-center gap-1 px-2.5 py-1 font-semibold ${
                viewMode === "3d"
                  ? "bg-gradient-to-r from-violet-600 to-amber-500 text-white"
                  : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-[#1E293B]"
              }`}
            >
              <Box className="w-3 h-3" /> 3D Digital Twin
            </button>
          </div>
        </div>
      </div>

      {routeInfo && (
        <div className="mb-3 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <RouteIcon className="w-4 h-4 text-emerald-500 shrink-0" />
            <span className="font-semibold text-emerald-700 dark:text-emerald-300">
              Safest Egress Route ({routeInfo.total_distance_m}m):
            </span>
            <span className="font-mono text-slate-700 dark:text-slate-200">
              {routeInfo.path.join(" -> ")}
            </span>
          </div>
          <span className="text-[11px] text-slate-600 dark:text-slate-300">
            {routeInfo.guidance}
          </span>
        </div>
      )}

      {viewMode === "3d" && routeInfo?.graph ? (
        <MineTunnel3D
          nodes={routeInfo.graph.nodes}
          edges={routeInfo.graph.edges}
          evacPath={routeInfo.path}
          node1DistanceCm={
            typeof node1?.readings.distance_cm === "number" ? node1.readings.distance_cm : null
          }
        />
      ) : (
        <div className="w-full overflow-x-auto space-y-2">
        <svg viewBox="0 0 760 205" className="w-full min-w-[540px] h-48">
          {/* Mine Gallery Cross-Section Strata */}
          <rect
            x="16"
            y="16"
            width="728"
            height="172"
            rx="14"
            fill="currentColor"
            className="text-slate-100 dark:text-[#070B19]"
            stroke="#334155"
            strokeWidth="1.5"
          />
          <line x1="16" y1="62" x2="744" y2="62" stroke="#475569" strokeWidth="1" strokeDasharray="4 4" />
          <text x="30" y="34" className="fill-amber-500 text-[9px] font-bold uppercase tracking-wider">
            Surface Shaft Horizon (Elev. 0m)
          </text>
          <text x="30" y="78" className="fill-violet-400 text-[9px] font-bold uppercase tracking-wider">
            Underground Roof Support Gallery (-120m)
          </text>

          {/* Link lines */}
          <line
            x1="175"
            y1="108"
            x2="380"
            y2="108"
            stroke={c1}
            strokeWidth="3"
            strokeDasharray="6 4"
          />
          <line
            x1="380"
            y1="108"
            x2="585"
            y2="108"
            stroke={c2}
            strokeWidth="3"
            strokeDasharray="6 4"
          />
          {cross && (
            <path
              d="M 175 148 Q 380 180 585 148"
              fill="none"
              stroke="#ef4444"
              strokeWidth="2.5"
              strokeDasharray="5 3"
            />
          )}

          {/* Node 1 (Surface Shaft) */}
          <g
            transform="translate(120, 108)"
            className="cursor-pointer"
            onClick={() => setFocusedNode("node_1")}
          >
            <circle r="38" fill={c1} fillOpacity="0.12" className="animate-pulse" />
            <circle
              r="32"
              fill={c1}
              fillOpacity="0.18"
              stroke={focusedNode === "node_1" ? "#FBBF24" : c1}
              strokeWidth={focusedNode === "node_1" ? "3" : "2"}
            />
            <text textAnchor="middle" y="-6" className="fill-slate-900 dark:fill-slate-100 text-[11px] font-bold">
              NODE 1
            </text>
            <text textAnchor="middle" y="8" fill={c1} className="text-[10px] font-bold">
              {r1}
            </text>
            <text textAnchor="middle" y="50" className="fill-slate-500 dark:fill-slate-400 text-[10px] font-medium">
              Surface Shaft (9 Sensors)
            </text>
          </g>

          {/* Central Raspberry Pi 5 */}
          <g transform="translate(380, 108)">
            <rect
              x="-78"
              y="-32"
              width="156"
              height="64"
              rx="10"
              fill="#8B5CF6"
              fillOpacity="0.14"
              stroke="#F59E0B"
              strokeWidth="1.75"
            />
            <text textAnchor="middle" y="-6" className="fill-slate-900 dark:fill-slate-100 text-[11px] font-bold">
              RASPBERRY PI 5 GATEWAY
            </text>
            <text textAnchor="middle" y="10" className="fill-amber-400 text-[10px] font-semibold">
              LoRa TDMA + WAL + Hybrid ML
            </text>
            <text textAnchor="middle" y="50" className="fill-slate-500 dark:fill-slate-400 text-[10px]">
              Central Gateway &amp; WebSocket
            </text>
          </g>

          {/* Node 2 (Underground Roof Support) */}
          <g
            transform="translate(640, 108)"
            className="cursor-pointer"
            onClick={() => setFocusedNode("node_2")}
          >
            <circle r="38" fill={c2} fillOpacity="0.12" className="animate-pulse" />
            <circle
              r="32"
              fill={c2}
              fillOpacity="0.18"
              stroke={focusedNode === "node_2" ? "#FBBF24" : c2}
              strokeWidth={focusedNode === "node_2" ? "3" : "2"}
            />
            <text textAnchor="middle" y="-6" className="fill-slate-900 dark:fill-slate-100 text-[11px] font-bold">
              NODE 2
            </text>
            <text textAnchor="middle" y="8" fill={c2} className="text-[10px] font-bold">
              {r2}
            </text>
            <text textAnchor="middle" y="50" className="fill-slate-500 dark:fill-slate-400 text-[10px] font-medium">
              Underground Roof (DHT11 OFFLINE)
            </text>
          </g>
        </svg>
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg royal-surface-elevated text-xs">
          <span className="font-semibold text-amber-500 dark:text-amber-300">
            Selected Cross-Section Node:{" "}
            {focusedNode === "node_1" ? "Node 1 — Surface Shaft" : "Node 2 — Underground Roof Support"}
          </span>
          <span className="font-mono text-slate-600 dark:text-slate-300 tabular-nums">
            {focusedNode === "node_1"
              ? `MQ-4: ${node1?.readings.mq4_adc ?? "—"} ADC • Dist: ${node1?.readings.distance_cm ?? "—"} cm • Score: ${node1?.anomaly_score?.toFixed(1) ?? "—"}`
              : `MQ-2: ${node2?.readings.mq2_adc ?? "—"} ADC • DHT11: SENSOR_OFFLINE • Score: ${node2?.anomaly_score?.toFixed(1) ?? "—"}`}
          </span>
        </div>
        </div>
      )}
    </div>
  );
}
