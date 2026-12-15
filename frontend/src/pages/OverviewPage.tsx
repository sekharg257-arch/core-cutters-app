import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BatteryCharging,
  ChevronDown,
  Clock,
  CloudRain,
  Gauge,
  HeartPulse,
  Radio,
  ShieldAlert,
  ShieldCheck,
  Siren,
  Wifi,
  WifiOff,
  Wrench,
} from "lucide-react";
import { api } from "../api/client";
import { AiAdvisorCard } from "../components/AiAdvisorCard";
import { ExplainabilityPanel } from "../components/ExplainabilityPanel";
import { DeviceManagementPanel } from "../components/DeviceManagementPanel";
import { HoldConfirmButton } from "../components/HoldConfirmButton";
import { LiveWaveformStrip } from "../components/LiveWaveformStrip";
import { MineMapPanel } from "../components/MineMapPanel";
import { NodeCard } from "../components/NodeCard";
import { RoyalEmptyState, RoyalSkeletonCard, ScrollReveal } from "../components/RoyalPrimitives";
import { TelemetryCharts } from "../components/TelemetryCharts";
import { useAuth } from "../context/AuthContext";
import { drainOfflineNotes, saveFleetSnapshot } from "../utils/offlineQueue";
import type {
  DeviceStatusItem,
  EnvironmentSummary,
  FleetKpis,
  HriCommandType,
  IncidentBlackBoxResponse,
  MusterBoardResponse,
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
  const { user } = useAuth();
  const canOperate = user?.role === "admin" || user?.role === "operator";
  const node1 = latestByNode["node_1"] ?? null;
  const node2 = latestByNode["node_2"] ?? null;
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const [envSummary, setEnvSummary] = useState<EnvironmentSummary | null>(null);
  const [musterBoard, setMusterBoard] = useState<MusterBoardResponse | null>(null);
  const [blackBox, setBlackBox] = useState<IncidentBlackBoxResponse | null>(null);
  const [blackBoxOpen, setBlackBoxOpen] = useState(false);
  const [hriStatusMsg, setHriStatusMsg] = useState<string | null>(null);
  const [hriError, setHriError] = useState<string | null>(null);
  const [hriBusy, setHriBusy] = useState(false);
  const [isOffline, setIsOffline] = useState(() =>
    typeof navigator !== "undefined" ? !navigator.onLine : false
  );

  useEffect(() => {
    let active = true;
    const loadEnv = () => {
      api
        .getEnvironmentSummary()
        .then((res) => {
          if (active) setEnvSummary(res);
        })
        .catch(() => {
          // Graceful offline fallback handled in backend/UI
        });
    };
    const loadOpsTelemetry = () => {
      api
        .getMusterBoard()
        .then((res) => {
          if (active) setMusterBoard(res);
        })
        .catch(() => {});
      api
        .getIncidentBlackBox(undefined, undefined, 10)
        .then((res) => {
          if (active) setBlackBox(res);
        })
        .catch(() => {});
    };
    loadEnv();
    loadOpsTelemetry();
    const timer = window.setInterval(loadEnv, 120_000);
    const opsTimer = window.setInterval(loadOpsTelemetry, 15_000);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.clearInterval(opsTimer);
    };
  }, [latestByNode]);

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

  const wearablePackets = Object.values(latestByNode).filter((pkt): pkt is TelemetryPacket => {
    if (!pkt) return false;
    const rd = pkt.readings;
    return Boolean(
      pkt.explainability.hri_worker_assessment?.available ||
        rd.worker_id ||
        rd.worker_name ||
        rd.heart_rate_bpm !== undefined ||
        rd.worker_hr_bpm !== undefined ||
        rd.spo2_pct !== undefined ||
        rd.worker_spo2_pct !== undefined ||
        rd.fall_detected ||
        rd.worker_fall_detected ||
        rd.sos_pressed ||
        rd.worker_sos_active
    );
  });

  const handleDispatchHri = async (targetNodeId: string, command: HriCommandType) => {
    setHriBusy(true);
    setHriError(null);
    setHriStatusMsg(null);
    try {
      const res = await api.dispatchHriCommand(targetNodeId, command, {
        source: "hri_operator_cockpit",
      });
      setHriStatusMsg(
        `Dispatched ${res.command} (#${res.id}) to ${res.node_id} via Raspberry Pi 5 LoRa gateway (${res.status}).`
      );
    } catch (err) {
      setHriError(err instanceof Error ? err.message : "Failed to dispatch HRI command");
    } finally {
      setHriBusy(false);
    }
  };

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
            <div className="text-xs font-semibold text-[#334155] dark:text-[#E2E8F0]">Registered Sites</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 text-[#090D16] dark:text-white`}>
              {kpis.total_sites}
            </div>
            <div className="text-[11px] font-normal text-[#334155] dark:text-[#CBD5E1] mt-0.5">Organization Scope</div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-[#334155] dark:text-[#E2E8F0]">Provisioned Fleet</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 text-[#090D16] dark:text-white`}>
              {kpis.reporting_nodes} / {kpis.total_nodes}
            </div>
            <div className="text-[11px] font-normal text-[#334155] dark:text-[#CBD5E1] mt-0.5">Active Reporting Nodes</div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-[#334155] dark:text-[#E2E8F0]">Peak Anomaly Index</div>
            <div
              className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 ${
                kpis.peak_anomaly_score >= 80
                  ? "text-rose-700 dark:text-[#FECDD3]"
                  : kpis.peak_anomaly_score >= 60
                  ? "text-amber-800 dark:text-[#FEF08A]"
                  : "text-emerald-800 dark:text-[#6EE7B7]"
              }`}
            >
              {kpis.peak_anomaly_score.toFixed(1)}
            </div>
            <div className="text-[11px] font-normal text-[#334155] dark:text-[#CBD5E1] mt-0.5">Scale 0–100 (Ensemble)</div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-[#334155] dark:text-[#E2E8F0]">Open Alerts</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 text-rose-700 dark:text-[#FECDD3]`}>
              {kpis.open_alerts}
            </div>
            <div className="text-[11px] font-normal text-[#334155] dark:text-[#CBD5E1] mt-0.5">Unacknowledged Warnings</div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-[#334155] dark:text-[#E2E8F0]">Live Hardware Packets</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 text-[#090D16] dark:text-white`}>
              {kpis.live_packets}
            </div>
            <div className="text-[11px] font-normal text-[#334155] dark:text-[#CBD5E1] mt-0.5 tabular-nums">
              {kpis.live_packets > 0 ? "Verified ESP32 / RPi 5 Stream" : "Awaiting Hardware Upload"}
            </div>
          </div>
          <div className="royal-card-interactive p-4">
            <div className="text-xs font-semibold text-[#334155] dark:text-[#E2E8F0]">Active AI Model</div>
            <div className={`${focusMode ? "text-3xl" : "text-2xl"} font-bold font-mono tabular-nums mt-1 text-amber-800 dark:text-[#FBBF24]`}>
              {Math.max(node1?.explainability.confidence ?? 0, node2?.explainability.confidence ?? 0).toFixed(1)}%
            </div>
            <div className="text-[11px] font-normal text-[#334155] dark:text-[#CBD5E1] mt-0.5 truncate">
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
                ? "bg-emerald-50 text-emerald-950 border-emerald-600 dark:bg-[#064E3B]/90 dark:text-[#A7F3D0] dark:border-[#10B981]"
                : "bg-amber-50 text-amber-950 border-amber-600 dark:bg-[#78350F]/90 dark:text-[#FEF08A] dark:border-[#F59E0B]"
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
          <span className="inline-flex items-center gap-1.5 font-mono text-[#334155] dark:text-[#CBD5E1] tabular-nums">
            <Clock className="w-3.5 h-3.5 text-amber-600 dark:text-amber-300" />
            Last Packet:{" "}
            <strong className="text-[#090D16] dark:text-white">
              {latestTimestampMs > 0 ? new Date(latestTimestampMs).toLocaleTimeString() : "None yet"}
            </strong>
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono text-[#334155] dark:text-[#CBD5E1]">
            <Wifi className={`w-3.5 h-3.5 ${gatewayOnline ? "text-emerald-600 dark:text-[#6EE7B7]" : "text-[#334155] dark:text-[#94A3B8]"}`} />
            Gateway Heartbeat:{" "}
            <strong className={gatewayOnline ? "text-emerald-800 dark:text-[#6EE7B7]" : "text-amber-900 dark:text-[#FEF08A]"}>
              {gatewayOnline ? "ONLINE" : "NO HEARTBEAT"}
            </strong>
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono text-[#334155] dark:text-[#CBD5E1]">
            <Radio className="w-3.5 h-3.5 text-violet-700 dark:text-[#C4B5FD]" />
            RF / Link: <strong className="text-violet-900 dark:text-[#C4B5FD]">{loraSignalText}</strong>
          </span>
        </div>
      </div>

      {!hasLivePackets && (
        <div className="royal-card p-4 border-amber-600 dark:border-[#F59E0B] bg-amber-50 dark:bg-[#78350F]/35 space-y-2 text-xs">
          <div className="font-bold text-amber-950 dark:text-[#FEF08A] flex items-center gap-2">
            <Radio className="w-4 h-4" />
            Waiting for Raspberry Pi 5 Gateway / ESP32 Node 1 &amp; Node 2 telemetry on POST /api/v1/telemetry/ingest
          </div>
          <p className="text-[#1E293B] dark:text-[#E2E8F0] leading-relaxed">
            This console runs strictly on live hardware telemetry with zero simulated packets. Open{" "}
            <strong className="text-[#090D16] dark:text-white">Hardware &amp; Nodes</strong> to generate a real <code className="font-mono font-semibold text-amber-900 dark:text-[#FDE68A]">X-Device-Key</code>,
            flash <code className="font-mono font-semibold text-[#090D16] dark:text-white">firmware/node1_esp32/node1_esp32.ino</code> &amp;{" "}
            <code className="font-mono font-semibold text-[#090D16] dark:text-white">node2_esp32.ino</code>, and start{" "}
            <code className="font-mono font-semibold text-[#090D16] dark:text-white">gateway/rpi5_serial_bridge.py</code> or{" "}
            <code className="font-mono font-semibold text-[#090D16] dark:text-white">RASPBERRY_PI_GATEWAY/gateway_service.py</code>.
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

      {/* Smart Miner HRI & Wearable Vitals Panel (Smart Helmet ESP32-S3 + Smart Vest) */}
      <div className="royal-card p-5 space-y-4 stagger-3 border-violet-500/35">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <HeartPulse
              className={`w-4 h-4 ${
                wearablePackets.some(
                  (p) =>
                    p.readings.sos_pressed ||
                    p.readings.worker_sos_active ||
                    p.readings.fall_detected ||
                    p.readings.worker_fall_detected
                )
                  ? "text-rose-500 animate-pulse"
                  : wearablePackets.length > 0
                    ? "text-emerald-500"
                    : "text-amber-400"
              }`}
            />
            <h3 className="text-sm font-bold">
              Smart Miner HRI &amp; Wearable Vitals — Smart Helmet ESP32-S3 + Smart Vest
            </h3>
          </div>
          <span
            className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase border ${
              wearablePackets.length > 0
                ? "bg-emerald-50 text-emerald-950 border-emerald-600 dark:bg-[#064E3B]/90 dark:text-[#A7F3D0] dark:border-[#10B981]"
                : "bg-slate-100 text-slate-900 border-slate-400 dark:bg-[#162033] dark:text-[#E2E8F0] dark:border-slate-500"
            }`}
          >
            {wearablePackets.length > 0
              ? `${wearablePackets.length} ACTIVE WEARABLE${wearablePackets.length > 1 ? "S" : ""}`
              : "WAITING FOR WEARABLE TELEMETRY"}
          </span>
        </div>

        {hriStatusMsg && (
          <div className="animate-safe-pulse px-3 py-2 rounded-lg border border-emerald-500/35 bg-emerald-500/10 text-xs text-emerald-400 font-medium">
            {hriStatusMsg}
          </div>
        )}
        {hriError && (
          <div className="animate-error-shake px-3 py-2 rounded-lg border border-rose-500/40 bg-rose-500/10 text-xs text-rose-400 font-medium">
            {hriError}
          </div>
        )}

        {/* Digital Tag-Board Underground Headcount & Muster Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
          <div className="px-3 py-2 rounded-lg royal-surface-elevated">
            <div className="text-[11px] font-semibold text-[#334155] dark:text-[#CBD5E1]">Active Underground</div>
            <div className="font-mono font-bold text-base tabular-nums text-emerald-800 dark:text-[#6EE7B7]">
              {musterBoard?.active_underground_count ?? wearablePackets.length}
            </div>
          </div>
          <div className="px-3 py-2 rounded-lg royal-surface-elevated">
            <div className="text-[11px] font-semibold text-[#334155] dark:text-[#CBD5E1]">Surface Mustered</div>
            <div className="font-mono font-bold text-base tabular-nums text-sky-800 dark:text-sky-300">
              {musterBoard?.surface_mustered_count ?? 0}
            </div>
          </div>
          <div className="px-3 py-2 rounded-lg royal-surface-elevated">
            <div className="text-[11px] font-semibold text-[#334155] dark:text-[#CBD5E1]">Unaccounted Crew</div>
            <div
              className={`font-mono font-bold text-base tabular-nums ${
                (musterBoard?.unaccounted_count ?? 0) > 0 ? "text-rose-700 dark:text-[#FECDD3] animate-pulse" : "text-[#090D16] dark:text-white"
              }`}
            >
              {musterBoard?.unaccounted_count ?? 0}
            </div>
          </div>
          <div className="px-3 py-2 rounded-lg royal-surface-elevated flex flex-col justify-between">
            <div className="text-[11px] font-semibold text-[#334155] dark:text-[#CBD5E1]">Tag-Board Evac State</div>
            <div
              className={`font-mono font-bold text-xs uppercase ${
                musterBoard?.evacuation_active ? "text-rose-700 dark:text-[#FECDD3]" : "text-emerald-800 dark:text-[#6EE7B7]"
              }`}
            >
              {musterBoard?.evacuation_active ? "EVACUATION MUSTER" : "NORMAL SHIFT"}
            </div>
          </div>
        </div>

        {blackBox?.available && (
          <div className="p-3 rounded-xl border border-rose-600 dark:border-[#F43F5E] bg-rose-50 dark:bg-[#881337]/45 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2">
                <ShieldAlert className="w-4 h-4 text-rose-700 dark:text-[#FECDD3]" />
                <span className="font-bold text-rose-950 dark:text-white">
                  Incident Black-Box Ready ({blackBox.node_id} • {blackBox.sample_count} packets in last{" "}
                  {blackBox.window_minutes}m)
                </span>
              </div>
              <button
                type="button"
                onClick={() => setBlackBoxOpen((o) => !o)}
                className="royal-btn px-2.5 py-1 rounded-lg border border-rose-600 dark:border-[#F43F5E] bg-white dark:bg-[#881337] text-rose-950 dark:text-white font-semibold text-[11px]"
              >
                {blackBoxOpen ? "Hide Black-Box Timeline" : "Inspect 10m Pre-Incident Black-Box"}
              </button>
            </div>
            {blackBoxOpen && (
              <div className="space-y-2 pt-2 border-t border-rose-300 dark:border-rose-500/40 text-[11px]">
                <div className="text-[#090D16] dark:text-white">
                  <strong>Event:</strong> {blackBox.title} •{" "}
                  <strong>Zone:</strong> {blackBox.localized_zone ?? "N/A"} •{" "}
                  <strong>Peak Score:</strong>{" "}
                  <span className="font-mono tabular-nums">{blackBox.peak_anomaly_score ?? "--"}</span>
                </div>
                <div className="max-h-44 overflow-y-auto space-y-1 pr-1 font-mono">
                  {blackBox.timeline.slice(-10).map((pt) => (
                    <div
                      key={pt.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-2 py-1 rounded bg-white dark:bg-[#0F172A] border border-[#CBD5E1] dark:border-slate-700"
                    >
                      <span className="text-[#334155] dark:text-[#CBD5E1]">{new Date(pt.timestamp).toLocaleTimeString()}</span>
                      <span
                        className={
                          pt.risk_level === "CRITICAL"
                            ? "text-rose-800 dark:text-[#FECDD3] font-bold"
                            : pt.risk_level === "WARNING"
                              ? "text-amber-800 dark:text-[#FEF08A] font-bold"
                              : "text-emerald-800 dark:text-[#6EE7B7] font-bold"
                        }
                      >
                        {pt.risk_level} ({pt.anomaly_score ?? "--"})
                      </span>
                      <span className="text-[#090D16] dark:text-[#E2E8F0] truncate max-w-md">
                        {pt.top_contributors?.[0]?.summary ?? pt.localized_zone ?? "Telemetry sample"}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {wearablePackets.length === 0 ? (
          <div className="p-4 rounded-xl border border-dashed border-[#94A3B8] dark:border-slate-500 royal-surface-elevated text-xs text-[#1E293B] dark:text-[#E2E8F0] flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong className="text-[#090D16] dark:text-white">WAITING FOR HARDWARE / WEARABLE TELEMETRY</strong> — Connect Smart Helmet ESP32-S3
              (MAX30102 HR/SpO2, MLX90614 Temp, MPU6050 Fall, GPIO0 SOS, Wired I2C / BLE Vest) to{" "}
              <code className="font-mono font-semibold text-amber-900 dark:text-[#FEF08A]">POST /api/v1/telemetry/ingest</code>.
            </span>
            {canOperate && nodes[0] && (
              <HoldConfirmButton
                disabled={hriBusy}
                holdDurationMs={1500}
                onConfirm={() => handleDispatchHri(nodes[0].node_id, "EVACUATE_BUZZER")}
                label="Hold 1.5s: Test Sector Evac Buzzer"
                holdLabel="Hold to confirm..."
                icon={<Siren className="w-3.5 h-3.5" />}
                className="px-3 py-1.5 rounded-lg border border-amber-600 dark:border-[#F59E0B] bg-[#FBBF24] text-[#090D16] font-bold text-xs"
              />
            )}
          </div>
        ) : (
          <div className="space-y-4">
            {wearablePackets.map((wp) => {
              const r = wp.readings;
              const hri = wp.explainability.hri_worker_assessment;
              const hr =
                typeof r.heart_rate_bpm === "number"
                  ? r.heart_rate_bpm
                  : typeof r.worker_hr_bpm === "number"
                    ? r.worker_hr_bpm
                    : null;
              const spo2 =
                typeof r.spo2_pct === "number"
                  ? r.spo2_pct
                  : typeof r.worker_spo2_pct === "number"
                    ? r.worker_spo2_pct
                    : null;
              const btemp =
                typeof r.body_temp_c === "number"
                  ? r.body_temp_c
                  : typeof r.worker_body_temp_c === "number"
                    ? r.worker_body_temp_c
                    : null;
              const isSos = Boolean(r.sos_pressed || r.worker_sos_active || hri?.sos_pressed);
              const isFall = Boolean(r.fall_detected || r.worker_fall_detected || hri?.fall_detected);
              const alarmActive = Boolean(r.local_alarm_active || r.buzzer_state || hri?.local_alarm_active);
              const batt =
                typeof r.helmet_battery_pct === "number"
                  ? r.helmet_battery_pct
                  : typeof r.battery_pct === "number"
                    ? r.battery_pct
                    : null;
              const linkMode =
                typeof r.vest_link_mode === "string" ? r.vest_link_mode : "wired_i2c";
              const workerTitle =
                (typeof r.worker_name === "string" && r.worker_name) ||
                (typeof r.worker_id === "string" && r.worker_id) ||
                wp.node_id.toUpperCase();

              return (
                <div
                  key={wp.node_id}
                  className={`p-4 rounded-xl border space-y-3 ${
                    isSos || isFall || hri?.status === "CRITICAL"
                      ? "border-rose-500/70 bg-rose-950/20 animate-hazard-alert"
                      : hri?.status === "WARNING"
                        ? "border-amber-500/50 bg-amber-950/15"
                        : "border-slate-700/70 royal-surface-elevated"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-sm text-white">{workerTitle}</span>
                      <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-violet-500/15 text-violet-300 border border-violet-500/30">
                        {wp.node_id}
                      </span>
                      <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                        Link: {linkMode === "ble_wireless" ? "BLE Wireless" : "Wired I2C"}
                      </span>
                      <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                        Zone: {hri?.localized_zone ?? "Unlocalized"}
                      </span>
                      {batt !== null && (
                        <span className="inline-flex items-center gap-1 font-mono text-[11px] text-emerald-400 tabular-nums">
                          <BatteryCharging className="w-3.5 h-3.5" /> {batt.toFixed(0)}%
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase border ${
                          alarmActive
                            ? "bg-rose-500/20 text-rose-300 border-rose-500/40"
                            : "bg-slate-800 text-slate-300 border-slate-700"
                        }`}
                      >
                        90dB Buzzer/LED: {alarmActive ? "ACTIVE" : "STANDBY"}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase border ${
                          isSos
                            ? "bg-rose-500/25 text-rose-300 border-rose-500/50 animate-critical-glow"
                            : isFall
                              ? "bg-rose-500/20 text-rose-300 border-rose-500/40"
                              : hri?.status === "WARNING"
                                ? "bg-amber-500/20 text-amber-300 border-amber-500/40"
                                : "bg-emerald-500/15 text-emerald-400 border-emerald-500/30"
                        }`}
                      >
                        {isSos
                          ? "GPIO0 SOS PRESSED"
                          : isFall
                            ? "MPU6050 FALL DETECTED"
                            : hri?.status === "WARNING"
                              ? "VITALS WARNING"
                              : "CREW VITALS NOMINAL"}
                      </span>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 text-xs">
                    <div className="p-2.5 rounded-lg royal-surface-elevated">
                      <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">Heart Rate</div>
                      <div className="font-mono font-bold text-base tabular-nums text-[#090D16] dark:text-white">
                        {hr !== null ? `${hr.toFixed(0)} BPM` : "--"}
                      </div>
                    </div>
                    <div className="p-2.5 rounded-lg royal-surface-elevated">
                      <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">SpO2 (MAX30102)</div>
                      <div className="font-mono font-bold text-base tabular-nums text-[#090D16] dark:text-white">
                        {spo2 !== null ? `${spo2.toFixed(1)}%` : "--"}
                      </div>
                    </div>
                    <div className="p-2.5 rounded-lg royal-surface-elevated">
                      <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">Body Temp</div>
                      <div className="font-mono font-bold text-base tabular-nums text-[#090D16] dark:text-white">
                        {btemp !== null ? `${btemp.toFixed(1)}°C` : "--"}
                      </div>
                    </div>
                    <div className="p-2.5 rounded-lg royal-surface-elevated">
                      <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">Helmet CH4 / CO / H2S</div>
                      <div className="font-mono font-bold text-xs tabular-nums mt-0.5 text-[#090D16] dark:text-white">
                        {r.ch4_ppm ?? "--"} / {r.co_ppm ?? "--"} / {r.h2s_ppm ?? "--"} ppm
                      </div>
                    </div>
                    <div className="p-2.5 rounded-lg royal-surface-elevated">
                      <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">15m STEL / 8h TWA</div>
                      <div className="font-mono font-bold text-xs tabular-nums mt-0.5 text-amber-800 dark:text-[#FEF08A]">
                        {wp.explainability.exposure_and_fatigue?.stel_15m_pct !== null &&
                        wp.explainability.exposure_and_fatigue?.stel_15m_pct !== undefined
                          ? `${wp.explainability.exposure_and_fatigue.stel_15m_pct.toFixed(1)}%`
                          : hri?.stel_15m_pct !== undefined && hri?.stel_15m_pct !== null
                            ? `${hri.stel_15m_pct.toFixed(1)}%`
                            : "-- (Cal. ppm req.)"}{" "}
                        /{" "}
                        {wp.explainability.exposure_and_fatigue?.twa_8h_pct !== null &&
                        wp.explainability.exposure_and_fatigue?.twa_8h_pct !== undefined
                          ? `${wp.explainability.exposure_and_fatigue.twa_8h_pct.toFixed(1)}%`
                          : hri?.twa_8h_pct !== undefined && hri?.twa_8h_pct !== null
                            ? `${hri.twa_8h_pct.toFixed(1)}%`
                            : "--"}
                      </div>
                    </div>
                    <div className="p-2.5 rounded-lg royal-surface-elevated">
                      <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">Heat-Fatigue Index</div>
                      <div className="font-mono font-bold text-xs tabular-nums mt-0.5 text-violet-900 dark:text-[#C4B5FD]">
                        {(wp.explainability.exposure_and_fatigue?.heat_fatigue_score ?? hri?.heat_fatigue_score ?? 0).toFixed(1)} / 100
                      </div>
                    </div>
                    <div className="p-2.5 rounded-lg royal-surface-elevated">
                      <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">IMU Fall Guard</div>
                      <div className={`font-mono font-bold text-xs mt-1 ${isFall ? "text-rose-700 dark:text-[#FECDD3]" : "text-emerald-800 dark:text-[#6EE7B7]"}`}>
                        {isFall ? "FALL ALERT" : "UPRIGHT"}
                      </div>
                    </div>
                    <div className="p-2.5 rounded-lg royal-surface-elevated">
                      <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">Emergency SOS</div>
                      <div className={`font-mono font-bold text-xs mt-1 ${isSos ? "text-rose-700 dark:text-[#FECDD3]" : "text-emerald-800 dark:text-[#6EE7B7]"}`}>
                        {isSos ? "SOS ACTIVE" : "CLEAR"}
                      </div>
                    </div>
                  </div>

                  {hri && hri.compound_hazards.length > 0 && (
                    <div className="px-3 py-2 rounded-lg bg-rose-500/15 border border-rose-500/35 text-xs text-rose-200 flex items-center gap-2">
                      <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0" />
                      <span>
                        <strong>Cross-Domain HRI Compound Risk:</strong>{" "}
                        {hri.compound_hazards.join(" • ")}
                      </span>
                    </div>
                  )}

                  {canOperate && (
                    <div className="pt-2 border-t border-[#CBD5E1] dark:border-slate-700 flex flex-wrap items-center gap-2">
                      <span className="text-[11px] text-[#334155] dark:text-[#E2E8F0] font-semibold mr-1">
                        Poka-Yoke HRI Downlink (Hold 1.5s):
                      </span>
                      <HoldConfirmButton
                        disabled={hriBusy}
                        holdDurationMs={1500}
                        onConfirm={() => handleDispatchHri(wp.node_id, "EVACUATE_BUZZER")}
                        label="Trigger Helmet Evac Alarm"
                        holdLabel="Sending EVAC..."
                        icon={<Siren className="w-3.5 h-3.5" />}
                        className="px-2.5 py-1 rounded-lg bg-rose-600/90 hover:bg-rose-500 text-white text-xs font-semibold"
                      />
                      <HoldConfirmButton
                        disabled={hriBusy}
                        holdDurationMs={1500}
                        onConfirm={() => handleDispatchHri(wp.node_id, "LED_STROBE_WARN")}
                        label="LED Strobe Warn"
                        holdLabel="Sending LED..."
                        icon={<AlertTriangle className="w-3.5 h-3.5" />}
                        className="px-2.5 py-1 rounded-lg border border-amber-500/45 bg-amber-500/15 text-amber-300 text-xs font-semibold"
                      />
                      <HoldConfirmButton
                        disabled={hriBusy}
                        holdDurationMs={1500}
                        onConfirm={() => handleDispatchHri(wp.node_id, "ACK_SOS_RESCUE_DISPATCHED")}
                        label="Ack SOS & Dispatch Rescue"
                        holdLabel="Dispatching..."
                        icon={<ShieldCheck className="w-3.5 h-3.5" />}
                        className="px-2.5 py-1 rounded-lg bg-violet-600 hover:bg-violet-500 text-white text-xs font-semibold"
                      />
                      <HoldConfirmButton
                        disabled={hriBusy}
                        holdDurationMs={1500}
                        onConfirm={() => handleDispatchHri(wp.node_id, "SAFE_ALL_CLEAR")}
                        label="All Clear"
                        holdLabel="Clearing..."
                        icon={<ShieldCheck className="w-3.5 h-3.5" />}
                        className="px-2.5 py-1 rounded-lg border border-emerald-500/40 bg-emerald-500/10 text-emerald-300 text-xs font-semibold"
                      />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Zero-Key Surface Barometric (Open-Meteo) & Regional Seismic (USGS) Context Card */}
      <div className="royal-card p-5 space-y-3 stagger-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Gauge className="w-4 h-4 text-amber-600 dark:text-[#FBBF24]" />
            <h3 className="text-sm font-bold text-[#090D16] dark:text-white">
              Surface Barometric Pressure, Air Quality &amp; USGS Regional Seismic Context
            </h3>
          </div>
          <span
            className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase border ${
              envSummary?.live
                ? "bg-emerald-50 text-emerald-950 border-emerald-600 dark:bg-[#064E3B]/90 dark:text-[#A7F3D0] dark:border-[#10B981]"
                : "bg-slate-100 text-slate-900 border-slate-400 dark:bg-[#162033] dark:text-[#E2E8F0] dark:border-slate-500"
            }`}
          >
            {envSummary?.live ? "LIVE OPEN-METEO + USGS" : "OFFLINE BASELINE"}
          </span>
        </div>

        {!envSummary ? (
          <div className="text-xs text-[#334155] dark:text-[#CBD5E1]">Loading regional barometric &amp; seismic context...</div>
        ) : (
          <div className="space-y-2.5">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
              <div className="p-3 rounded-lg royal-surface-elevated">
                <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">Surface Pressure</div>
                <div className="font-mono font-bold text-base tabular-nums text-[#090D16] dark:text-white">
                  {envSummary.surface_conditions.surface_pressure_hpa.toFixed(1)} hPa
                </div>
                <div className="text-[11px] font-semibold text-amber-800 dark:text-[#FEF08A] mt-0.5">
                  CH4 Outgas Risk: {envSummary.surface_conditions.methane_outgassing_risk}
                </div>
              </div>
              <div className="p-3 rounded-lg royal-surface-elevated">
                <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px] flex items-center gap-1">
                  <CloudRain className="w-3 h-3" /> Surface Rain / Seepage
                </div>
                <div className="font-mono font-bold text-base tabular-nums text-[#090D16] dark:text-white">
                  {envSummary.surface_conditions.rainfall_mm.toFixed(1)} mm
                </div>
                <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1] mt-0.5">
                  Seepage Risk: {envSummary.surface_conditions.rainfall_seepage_risk}
                </div>
              </div>
              <div className="p-3 rounded-lg royal-surface-elevated">
                <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px]">Surface CO / PM2.5</div>
                <div className="font-mono font-bold text-sm tabular-nums mt-0.5 text-[#090D16] dark:text-white">
                  {envSummary.surface_conditions.air_quality.co_ug_m3 ?? "--"} /{" "}
                  {envSummary.surface_conditions.air_quality.pm2_5_ug_m3 ?? "--"} µg/m³
                </div>
                <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1] mt-0.5">
                  PM10: {envSummary.surface_conditions.air_quality.pm10_ug_m3 ?? "--"} µg/m³
                </div>
              </div>
              <div className="p-3 rounded-lg royal-surface-elevated">
                <div className="text-[#334155] dark:text-[#CBD5E1] text-[11px] flex items-center gap-1">
                  <Activity className="w-3 h-3 text-violet-700 dark:text-[#C4B5FD]" /> USGS Tremors (300 km / 7d)
                </div>
                <div className="font-mono font-bold text-sm tabular-nums mt-0.5 text-[#090D16] dark:text-white">
                  {envSummary.regional_seismic.nearest_event
                    ? `M${envSummary.regional_seismic.nearest_event.magnitude ?? "?"} @ ${envSummary.regional_seismic.nearest_event.distance_km} km`
                    : `${envSummary.regional_seismic.event_count} Events`}
                </div>
                <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1] truncate mt-0.5">
                  {envSummary.regional_seismic.nearest_event?.place ?? "No nearby tremors"}
                </div>
              </div>
            </div>
            <p className="text-[11px] text-[#334155] dark:text-[#CBD5E1]">
              {envSummary.surface_conditions.advisory} • {envSummary.regional_seismic.tectonic_advisory}
            </p>
          </div>
        )}
      </div>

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
                  className={`w-4 h-4 text-[#334155] dark:text-[#CBD5E1] transition-transform duration-300 ${
                    diagnosticsOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {diagnosticsOpen && (
                <div className="p-4 border-t border-[#CBD5E1] dark:border-slate-700 space-y-4 animate-panel-enter">
                  <DeviceManagementPanel />
                  <div className="p-3 rounded-lg royal-surface-elevated">
                    <h4 className="text-xs font-semibold mb-2 text-[#1E293B] dark:text-[#E2E8F0]">
                      Raw Node JSON Snapshot (Unaltered Sensor Payloads)
                    </h4>
                    <pre className="text-[11px] font-mono overflow-x-auto max-h-56 text-[#090D16] dark:text-[#F8FAFC]">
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
