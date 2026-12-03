import { useEffect, useState } from "react";
import { Flame, Pause, Play, WifiOff, Zap } from "lucide-react";
import { api } from "../api/client";
import { AiAdvisorCard } from "../components/AiAdvisorCard";
import { ExplainabilityPanel } from "../components/ExplainabilityPanel";
import { DeviceManagementPanel } from "../components/DeviceManagementPanel";
import { MineMapPanel } from "../components/MineMapPanel";
import { NodeCard } from "../components/NodeCard";
import { TelemetryCharts } from "../components/TelemetryCharts";
import { useAuth } from "../context/AuthContext";
import { drainOfflineNotes, saveFleetSnapshot } from "../utils/offlineQueue";
import type {
  FleetKpis,
  NodeConfigItem,
  ScenarioType,
  SimulatorStatus,
  TelemetryPacket,
} from "../types";

interface OverviewPageProps {
  nodes: NodeConfigItem[];
  latestByNode: Record<string, TelemetryPacket | null>;
  kpis: FleetKpis | null;
  history: TelemetryPacket[];
  simStatus: SimulatorStatus | null;
  onSimControl: (running: boolean, scenario: ScenarioType, interval: number) => Promise<void>;
  onSimPulse: () => Promise<void>;
}

export function OverviewPage({
  nodes,
  latestByNode,
  kpis,
  history,
  simStatus,
  onSimControl,
  onSimPulse,
}: OverviewPageProps) {
  const { user } = useAuth();
  const canControl = user?.role === "admin" || user?.role === "operator";
  const node1 = latestByNode["node_1"] ?? null;
  const node2 = latestByNode["node_2"] ?? null;
  const [stressBusy, setStressBusy] = useState(false);
  const [stressMsg, setStressMsg] = useState<string | null>(null);
  const [isOffline, setIsOffline] = useState(() =>
    typeof navigator !== "undefined" ? !navigator.onLine : false
  );

  useEffect(() => {
    if (Object.keys(latestByNode).length > 0) {
      void saveFleetSnapshot({ kpis, latestByNode });
    }
  }, [kpis, latestByNode]);

  useEffect(() => {
    const onOffline = () => setIsOffline(true);
    const onOnline = () => {
      setIsOffline(false);
      void drainOfflineNotes(async (note) => {
        await api.chatWithCopilot(`Field inspection note: ${note.text}`, note.nodeId);
      });
    };
    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    return () => {
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
    };
  }, []);

  const triggerStressTest = async (
    scenario: "VENTILATION_FAILURE" | "METHANE_SURGE" | "ROOF_SAG_CASCADE"
  ) => {
    setStressBusy(true);
    setStressMsg(null);
    try {
      const res = await api.runStressTest(scenario);
      setStressMsg(
        `[SIMULATED] Executed ${res.scenario} stress scenario (${res.generated.length} synthetic packets). Live hardware untouched.`
      );
    } catch (err) {
      setStressMsg(err instanceof Error ? err.message : "Stress test failed");
    } finally {
      setStressBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {isOffline && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 flex items-center gap-2 text-xs text-amber-600 dark:text-amber-300 font-semibold">
          <WifiOff className="w-4 h-4" />
          Offline Mode Active — Showing last cached fleet snapshot from IndexedDB.Queued notes will auto-sync when online.
        </div>
      )}
      {kpis && (
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm">
            <div className="text-xs text-slate-500">Registered Sites</div>
            <div className="text-2xl font-bold font-mono mt-1">{kpis.total_sites}</div>
            <div className="text-[11px] text-slate-500 mt-0.5">Organization Scope</div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm">
            <div className="text-xs text-slate-500">Provisioned Fleet</div>
            <div className="text-2xl font-bold font-mono mt-1">
              {kpis.reporting_nodes} / {kpis.total_nodes}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">Active Reporting Nodes</div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm">
            <div className="text-xs text-slate-500">Peak Anomaly Index</div>
            <div
              className={`text-2xl font-bold font-mono mt-1 ${
                kpis.peak_anomaly_score >= 80
                  ? "text-rose-500"
                  : kpis.peak_anomaly_score >= 60
                  ? "text-amber-500"
                  : "text-emerald-500"
              }`}
            >
              {kpis.peak_anomaly_score.toFixed(1)}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">Scale 0–100 (Ensemble)</div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm">
            <div className="text-xs text-slate-500">Open Alerts</div>
            <div className="text-2xl font-bold font-mono mt-1 text-rose-500">
              {kpis.open_alerts}
            </div>
            <div className="text-[11px] text-slate-500 mt-0.5">Unacknowledged Warnings</div>
          </div>
          <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm">
            <div className="text-xs text-slate-500">Telemetry Packets</div>
            <div className="text-2xl font-bold font-mono mt-1">{kpis.total_packets}</div>
            <div className="text-[11px] text-slate-500 mt-0.5">
              Live: {kpis.live_packets} • Sim: {kpis.sim_packets}
            </div>
          </div>
        </div>
      )}

      {simStatus && canControl && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="text-sm font-bold">Simulation Scenario Controller</div>
            <div className="text-xs text-slate-500 dark:text-slate-400">
              {simStatus.scenarios[simStatus.scenario] ?? simStatus.scenario}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              disabled={!canControl}
              value={simStatus.scenario}
              onChange={(e) =>
                onSimControl(
                  simStatus.running,
                  e.target.value as ScenarioType,
                  simStatus.interval_seconds
                )
              }
              className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs font-medium disabled:opacity-60"
            >
              <option value="normal">Normal Baseline</option>
              <option value="gas_spike">Simulated Gas Spike (Cross-Node)</option>
              <option value="structural_vibration">Simulated Structural Vibration & Tilt</option>
              <option value="sensor_fault">Simulated Sensor Fault (4095 / Invalid)</option>
              <option value="critical_combined">Simulated Critical Combined</option>
            </select>

            {canControl && (
              <>
                <button
                  onClick={() =>
                    onSimControl(
                      !simStatus.running,
                      simStatus.scenario,
                      simStatus.interval_seconds
                    )
                  }
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-white ${
                    simStatus.running
                      ? "bg-amber-600 hover:bg-amber-500"
                      : "bg-emerald-600 hover:bg-emerald-500"
                  }`}
                >
                  {simStatus.running ? (
                    <>
                      <Pause className="w-3.5 h-3.5" /> Pause Stream
                    </>
                  ) : (
                    <>
                      <Play className="w-3.5 h-3.5" /> Resume Stream
                    </>
                  )}
                </button>

                <button
                  onClick={onSimPulse}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
                >
                  <Zap className="w-3.5 h-3.5 text-indigo-500" />
                  Single Pulse
                </button>
              </>
            )}
          </div>

          <div className="w-full pt-2 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="flex items-center gap-1.5 font-semibold text-slate-600 dark:text-slate-300">
              <Flame className="w-3.5 h-3.5 text-rose-500" /> What-If Disaster Stress Simulator [SIMULATED]:
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={stressBusy}
                onClick={() => void triggerStressTest("VENTILATION_FAILURE")}
                className="px-2.5 py-1 rounded border border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-300 font-semibold disabled:opacity-50"
              >
                Ventilation Failure
              </button>
              <button
                type="button"
                disabled={stressBusy}
                onClick={() => void triggerStressTest("METHANE_SURGE")}
                className="px-2.5 py-1 rounded border border-rose-500/40 bg-rose-500/10 text-rose-600 dark:text-rose-300 font-semibold disabled:opacity-50"
              >
                Methane Surge
              </button>
              <button
                type="button"
                disabled={stressBusy}
                onClick={() => void triggerStressTest("ROOF_SAG_CASCADE")}
                className="px-2.5 py-1 rounded border border-purple-500/40 bg-purple-500/10 text-purple-600 dark:text-purple-300 font-semibold disabled:opacity-50"
              >
                Roof Sag Cascade
              </button>
            </div>
            {stressMsg && (
              <div className="w-full text-[11px] font-mono text-indigo-400">{stressMsg}</div>
            )}
          </div>
        </div>
      )}

      {simStatus && !canControl && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 py-3 text-xs text-slate-500 flex flex-wrap items-center justify-between gap-2">
          <span>
            <strong>Viewer Read-Only Stream:</strong> Active Scenario ={" "}
            <code className="font-mono text-indigo-500">{simStatus.scenario}</code>
          </span>
          <span>Ask an Operator or Admin to switch simulation scenarios or acknowledge alerts.</span>
        </div>
      )}

      <MineMapPanel node1={node1} node2={node2} />

      <DeviceManagementPanel />

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        {nodes.map((cfg) => (
          <NodeCard key={cfg.node_id} config={cfg} packet={latestByNode[cfg.node_id] ?? null} />
        ))}
      </div>

      <ExplainabilityPanel node1={node1} node2={node2} />

      <AiAdvisorCard />

      <TelemetryCharts history={history} />
    </div>
  );
}
