import { useEffect, useState } from "react";
import { ChevronDown, Clock, HeartPulse, Radio, ShieldCheck, Wifi, WifiOff, Wrench } from "lucide-react";
import { api } from "../api/client";
import { AiAdvisorCard } from "../components/AiAdvisorCard";
import { ExplainabilityPanel } from "../components/ExplainabilityPanel";
import { DeviceManagementPanel } from "../components/DeviceManagementPanel";
import { LiveWaveformStrip } from "../components/LiveWaveformStrip";
import { MineMapPanel } from "../components/MineMapPanel";
import { NodeCard } from "../components/NodeCard";
import { RoyalEmptyState, RoyalSkeletonCard, ScrollReveal } from "../components/RoyalPrimitives";
import { TelemetryCharts } from "../components/TelemetryCharts";
import { drainOfflineNotes, saveFleetSnapshot } from "../utils/offlineQueue";
import type {
  DeviceStatusItem,
  FleetKpis,
  NodeConfigItem,
  TelemetryPacket,
} from "../types";

interface OverviewPageProps {
  nodes: NodeConfigItem[];
  devices?: DeviceStatusItem[];
  latestByNode: Record<string, TelemetryPacket | null>;
  kpis: FleetKpis | null;
  history: TelemetryPacket[];
  focusMode?: boolean;
}

export function OverviewPage({
  nodes,
  devices = [],
  latestByNode,
  kpis,
  history,
  focusMode = false,
}: OverviewPageProps) {
  const node1 = latestByNode["node_1"] ?? null;
  const node2 = latestByNode["node_2"] ?? null;
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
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

  const deviceByNode = Object.fromEntries(devices.map((d) => [d.node_id, d])) as Record<
    string,
    DeviceStatusItem
  >;
  const latestTimestampMs = Math.max(
    node1?.timestamp ? new Date(node1.timestamp).getTime() : 0,
    node2?.timestamp ? new Date(node2.timestamp).getTime() : 0
  );
  const hasLivePackets = Boolean(node1 || node2 || (kpis?.live_packets ?? 0) > 0);
  const gatewayOnline = devices.some((d) => d.gateway_status === "ONLINE");
  const rssiCandidate =
    node1?.readings.lora_rssi ??
    node1?.readings.rssi_dbm ??
    node2?.readings.lora_rssi ??
    node2?.readings.rssi_dbm;
  const loraSignalText =
    typeof rssiCandidate === "number" && Number.isFinite(rssiCandidate)
      ? `${rssiCandidate} dBm`
      : hasLivePackets
        ? "HTTP / Serial Link Active"
        : "No RF Signal Yet";

  return (
    <div className="space-y-4">
      {isOffline && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 flex items-center gap-2 text-xs text-amber-600 dark:text-amber-300 font-semibold">
          <WifiOff className="w-4 h-4" />
          Offline Mode Active — Showing last cached fleet snapshot from IndexedDB. Queued notes will auto-sync when online.
        </div>
      )}
      {!kpis ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
          {[0, 1, 2, 3, 4, 5].map((idx) => (
            <RoyalSkeletonCard key={idx} rows={1} />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
          <div className="royal-card-interactive royal-glass-sweep p-4">
            <div className="text-xs font-semibold text-slate-500">Registered Sites</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1`}>
              {kpis.total_sites}
            </div>
            <div className="text-[11px] font-normal text-slate-500 mt-0.5">Organization Scope</div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-slate-500">Provisioned Fleet</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1`}>
              {kpis.reporting_nodes} / {kpis.total_nodes}
            </div>
            <div className="text-[11px] font-normal text-slate-500 mt-0.5">Active Reporting Nodes</div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-slate-500">Peak Anomaly Index</div>
            <div
              className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 ${
                kpis.peak_anomaly_score >= 80
                  ? "text-rose-500"
                  : kpis.peak_anomaly_score >= 60
                  ? "text-amber-500"
                  : "text-emerald-500"
              }`}
            >
              {kpis.peak_anomaly_score.toFixed(1)}
            </div>
            <div className="text-[11px] font-normal text-slate-500 mt-0.5">Scale 0–100 (Ensemble)</div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-slate-500">Open Alerts</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 text-rose-500`}>
              {kpis.open_alerts}
            </div>
            <div className="text-[11px] font-normal text-slate-500 mt-0.5">Unacknowledged Warnings</div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-slate-500">Live Hardware Packets</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1`}>
              {kpis.live_packets}
            </div>
            <div className="text-[11px] font-normal text-slate-500 mt-0.5 tabular-nums">
              {kpis.live_packets > 0 ? "Verified ESP32 / RPi 5 Stream" : "Awaiting Hardware Upload"}
            </div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-slate-500">Active AI Model</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 text-amber-500 dark:text-amber-400`}>
              {Math.max(node1?.explainability.confidence ?? 0, node2?.explainability.confidence ?? 0).toFixed(1)}%
            </div>
            <div className="text-[11px] font-normal text-slate-500 mt-0.5 truncate">
              Hybrid RF v3.0 Confidence
            </div>
          </div>
        </div>
      )}

      {/* Real Hardware Operational Telemetry & Gateway Heartbeat Bar */}
      <div className="royal-card px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-semibold border ${
              hasLivePackets
                ? "bg-emerald-500/15 text-emerald-500 border-emerald-500/35"
                : "bg-amber-500/15 text-amber-500 dark:text-amber-300 border-amber-500/35"
            }`}
          >
            {hasLivePackets ? (
              <ShieldCheck className="w-3.5 h-3.5" />
            ) : (
              <WifiOff className="w-3.5 h-3.5" />
            )}
            {hasLivePackets
              ? "LIVE HARDWARE STREAM ACTIVE"
              : "OFFLINE — WAITING FOR HARDWARE TELEMETRY"}
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono text-slate-500 dark:text-slate-400 tabular-nums">
            <Clock className="w-3.5 h-3.5 text-amber-400" />
            Last Packet:{" "}
            <strong className="text-slate-800 dark:text-slate-200">
              {latestTimestampMs > 0 ? new Date(latestTimestampMs).toLocaleTimeString() : "None yet"}
            </strong>
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono text-slate-500 dark:text-slate-400">
            <Wifi className={`w-3.5 h-3.5 ${gatewayOnline ? "text-emerald-400" : "text-slate-400"}`} />
            Gateway Heartbeat:{" "}
            <strong className={gatewayOnline ? "text-emerald-400" : "text-amber-400"}>
              {gatewayOnline ? "ONLINE" : "NO HEARTBEAT"}
            </strong>
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono text-slate-500 dark:text-slate-400">
            <Radio className="w-3.5 h-3.5 text-violet-400" />
            RF / Link: <strong className="text-violet-300">{loraSignalText}</strong>
          </span>
        </div>
      </div>

      {!hasLivePackets && (
        <div className="royal-card p-4 border-amber-500/35 bg-amber-500/5 space-y-2 text-xs">
          <div className="font-bold text-amber-400 flex items-center gap-2">
            <Radio className="w-4 h-4" />
            Waiting for Raspberry Pi 5 Gateway / ESP32 Node 1 &amp; Node 2 telemetry on POST /api/v1/telemetry/ingest
          </div>
          <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
            This console runs strictly on live hardware telemetry with zero simulated packets. Open{" "}
            <strong>Hardware &amp; Nodes</strong> to generate a real <code className="font-mono text-amber-300">X-Device-Key</code>,
            flash <code className="font-mono">firmware/node1_esp32/node1_esp32.ino</code> &amp;{" "}
            <code className="font-mono">node2_esp32.ino</code>, and start{" "}
            <code className="font-mono">gateway/rpi5_serial_bridge.py</code> or{" "}
            <code className="font-mono">RASPBERRY_PI_GATEWAY/gateway_service.py</code>.
          </p>
        </div>
      )}

      <div className="stagger-1">
        <MineMapPanel node1={node1} node2={node2} />
      </div>

      <div className="stagger-2">
        <LiveWaveformStrip node1={node1} node2={node2} />
      </div>

      {nodes.length === 0 ? (
        <RoyalEmptyState
          title="Awaiting Node Registration"
          subtitle="Provision Node 1 (Surface) or Node 2 (Underground) from Hardware & Nodes and connect your Raspberry Pi 5 / ESP32 devices."
        />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 stagger-3">
          {nodes.map((cfg) => (
            <NodeCard
              key={cfg.node_id}
              config={cfg}
              packet={latestByNode[cfg.node_id] ?? null}
              deviceStatus={deviceByNode[cfg.node_id]}
              focusMode={focusMode}
            />
          ))}
        </div>
      )}

      {/* Smart Miner Wearables (Helmet & Vest Vitals) + Before vs After Quick Highlights */}
      {(node2?.readings.worker_hr_bpm !== undefined || node2?.readings.worker_spo2_pct !== undefined) && (
        <div className="royal-card p-5 space-y-3 stagger-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <HeartPulse
                className={`w-4 h-4 ${
                  node2?.readings.worker_sos_active || node2?.readings.worker_fall_detected
                    ? "text-rose-500 animate-pulse"
                    : "text-emerald-500"
                }`}
              />
              <h3 className="text-sm font-bold">
                Smart Miner Wearables — Underground Crew (Helmet &amp; Safety Vest)
              </h3>
            </div>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase border ${
                node2?.readings.worker_sos_active || node2?.readings.worker_fall_detected
                  ? "bg-rose-500/20 text-rose-400 border-rose-500/40 animate-critical-glow"
                  : "bg-emerald-500/15 text-emerald-500 border-emerald-500/30"
              }`}
            >
                {node2?.readings.worker_sos_active
                ? "SOS EMERGENCY TRIGGERED"
                : node2?.readings.worker_fall_detected
                  ? "FALL / IMPACT DETECTED"
                  : "CREW VITALS NOMINAL"}
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div className="p-3 rounded-lg royal-surface-elevated">
              <div className="text-slate-500">Heart Rate</div>
              <div className="font-mono font-bold text-lg tabular-nums">
                {String(node2?.readings.worker_hr_bpm ?? "--")} BPM
              </div>
            </div>
            <div className="p-3 rounded-lg royal-surface-elevated">
              <div className="text-slate-500">Blood Oxygen (SpO2)</div>
              <div className="font-mono font-bold text-lg tabular-nums">
                {typeof node2?.readings.worker_spo2_pct === "number"
                  ? `${node2.readings.worker_spo2_pct.toFixed(1)}%`
                  : "--"}
              </div>
            </div>
            <div className="p-3 rounded-lg royal-surface-elevated">
              <div className="text-slate-500">Skin / Helmet Temp</div>
              <div className="font-mono font-bold text-lg tabular-nums">
                {typeof node2?.readings.worker_body_temp_c === "number"
                  ? `${node2.readings.worker_body_temp_c.toFixed(1)}°C`
                  : "--"}
              </div>
            </div>
            <div className="p-3 rounded-lg royal-surface-elevated">
              <div className="text-slate-500">Fall &amp; SOS Guard</div>
              <div
                className={`font-mono font-bold text-sm mt-1 ${
                  node2?.readings.worker_fall_detected || node2?.readings.worker_sos_active
                    ? "text-rose-500"
                    : "text-emerald-500"
                }`}
              >
                {node2?.readings.worker_sos_active
                  ? "SOS ACTIVE"
                  : node2?.readings.worker_fall_detected
                    ? "FALL ALERT"
                    : "UPRIGHT / CLEAR"}
              </div>
            </div>
          </div>
        </div>
      )}

      {!focusMode && (
        <>
          <ScrollReveal delayMs={40}>
            <TelemetryCharts history={history} />
          </ScrollReveal>

          <ScrollReveal delayMs={80}>
            <ExplainabilityPanel node1={node1} node2={node2} />
          </ScrollReveal>

          <ScrollReveal delayMs={100}>
            <AiAdvisorCard />
          </ScrollReveal>

          {/* Progressive Disclosure: Diagnostics, Calibration & Hardware Drawer */}
          <ScrollReveal delayMs={120}>
            <div className="royal-card overflow-hidden">
              <button
                type="button"
                onClick={() => setDiagnosticsOpen((o) => !o)}
                className="royal-btn w-full px-5 py-3.5 flex items-center justify-between text-left hover:bg-slate-50 dark:hover:bg-[#1E293B]/60"
              >
                <span className="inline-flex items-center gap-2 text-sm font-semibold">
                  <Wrench className="w-4 h-4 text-amber-400" />
                  Diagnostics, Calibration, Actuation & Raw Telemetry JSON
                </span>
                <ChevronDown
                  className={`w-4 h-4 text-slate-400 transition-transform duration-300 ${
                    diagnosticsOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {diagnosticsOpen && (
                <div className="p-4 border-t border-slate-200 dark:border-slate-800 space-y-4 animate-panel-enter">
                  <DeviceManagementPanel />
                  <div className="p-3 rounded-lg royal-surface-elevated">
                    <h4 className="text-xs font-semibold mb-2 text-slate-500">
                      Raw Node JSON Snapshot (Unaltered Sensor Payloads)
                    </h4>
                    <pre className="text-[11px] font-mono overflow-x-auto max-h-56 text-slate-700 dark:text-slate-300">
                      {JSON.stringify({ node_1: node1?.readings ?? null, node_2: node2?.readings ?? null }, null, 2)}
                    </pre>
                  </div>
                </div>
              )}
            </div>
          </ScrollReveal>
        </>
      )}
    </div>
  );
}
