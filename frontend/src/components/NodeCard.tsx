import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  Lightbulb,
  Radio,
  Volume2,
  WifiOff,
  Wrench,
} from "lucide-react";
import type {
  DeviceStatusItem,
  NodeConfigItem,
  SensorHealthStatus,
  TelemetryPacket,
} from "../types";
import { HealthBadge, RiskBadge } from "./StatusBadge";
import { PulseBeacon } from "./RoyalPrimitives";

interface RangeSpec {
  min: number;
  warn: number;
  crit: number;
  max: number;
  invert?: boolean; // e.g., distance_cm drops on roof sag
}

function RangeGaugeBar({ value, spec }: { value: unknown; spec: RangeSpec }) {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  const span = Math.max(1e-6, spec.max - spec.min);
  const clamped = Math.max(spec.min, Math.min(spec.max, value));
  const markerPct = ((clamped - spec.min) / span) * 100;

  const warnPct = ((spec.warn - spec.min) / span) * 100;
  const critPct = ((spec.crit - spec.min) / span) * 100;

  return (
    <div className="mt-2">
      <div className="relative h-1.5 w-full rounded-full overflow-hidden flex bg-slate-200 dark:bg-slate-800">
        {spec.invert ? (
          <>
            <div className="h-full bg-rose-500/80" style={{ width: `${Math.max(0, critPct)}%` }} />
            <div
              className="h-full bg-amber-400/80"
              style={{ width: `${Math.max(0, warnPct - critPct)}%` }}
            />
            <div
              className="h-full bg-emerald-500/80"
              style={{ width: `${Math.max(0, 100 - warnPct)}%` }}
            />
          </>
        ) : (
          <>
            <div className="h-full bg-emerald-500/80" style={{ width: `${Math.max(0, warnPct)}%` }} />
            <div
              className="h-full bg-amber-400/80"
              style={{ width: `${Math.max(0, critPct - warnPct)}%` }}
            />
            <div
              className="h-full bg-rose-500/80"
              style={{ width: `${Math.max(0, 100 - critPct)}%` }}
            />
          </>
        )}
        <span
          aria-hidden="true"
          className="absolute top-[-2px] w-2 h-2.5 -ml-1 rounded-sm bg-white border border-slate-900 shadow transition-[left] duration-500 ease-out"
          style={{ left: `${markerPct}%` }}
        />
      </div>
      <div className="flex justify-between text-[9px] uppercase tracking-wider text-[#334155] dark:text-[#CBD5E1] mt-0.5 font-semibold">
        <span>{spec.invert ? "Crit" : "Safe"}</span>
        <span>Warn</span>
        <span>{spec.invert ? "Safe" : "Crit"}</span>
      </div>
    </div>
  );
}

interface SensorTileProps {
  label: string;
  value: string;
  rawValue?: unknown;
  health?: SensorHealthStatus;
  hint?: string;
  wiringWarning?: string;
  rangeSpec?: RangeSpec;
  focusMode?: boolean;
}

function SensorTile({
  label,
  value,
  rawValue,
  health = "GOOD",
  hint,
  wiringWarning,
  rangeSpec,
  focusMode = false,
}: SensorTileProps) {
  const unavailable = health === "NOT_INSTALLED" || health === "SENSOR_OFFLINE";
  const concealed = health === "STALE" || health === "OFFLINE";
  const isCheckPin =
    typeof rawValue === "number" &&
    (Number.isNaN(rawValue) || rawValue === 0 || rawValue === 4095 || rawValue === -1);
  const hasFault =
    isCheckPin ||
    Boolean(wiringWarning) ||
    health === "FAULT" ||
    health === "PIEZO_DISCONNECTED" ||
    health === "DEGRADED";

  return (
    <div
      key={isCheckPin && !unavailable ? `pin-fault-${label}-${String(rawValue)}` : label}
      className={`p-3 rounded-lg border transition-[border-color,background-color,box-shadow] duration-200 ${
        unavailable
          ? "border-dashed border-[#94A3B8] dark:border-slate-500 bg-[#F1F5F9] dark:bg-[#162033]"
          : hasFault
            ? "animate-error-shake border-amber-600 dark:border-amber-400 bg-amber-50 dark:bg-[#78350F]/45"
            : "border-[#CBD5E1] dark:border-[rgba(148,163,184,0.28)] bg-[#F1F5F9] dark:bg-[#162033]"
      }`}
    >
      <div className="flex items-center justify-between gap-2 mb-1">
        <span className="text-xs font-semibold text-[#1E293B] dark:text-[#E2E8F0]">{label}</span>
        {isCheckPin && !unavailable ? (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-amber-50 text-amber-950 border border-amber-600 dark:bg-[#78350F]/90 dark:text-[#FEF08A] dark:border-[#F59E0B]">
            <Wrench className="w-3 h-3 shrink-0" />
            CHECK PIN
          </span>
        ) : (
          <HealthBadge status={health} />
        )}
      </div>
      <div
        className={`${focusMode ? "text-2xl" : "text-lg"} font-bold font-mono tracking-tight tabular-nums text-[#090D16] dark:text-white`}
      >
        {unavailable
          ? health === "NOT_INSTALLED"
            ? "NOT INSTALLED"
            : "OFFLINE"
          : concealed
            ? health
            : value}
      </div>
      {rangeSpec && !unavailable && !concealed && !isCheckPin && (
        <RangeGaugeBar value={rawValue} spec={rangeSpec} />
      )}
      {wiringWarning && (
        <p className="text-[11px] font-medium text-amber-900 dark:text-[#FDE68A] mt-1">
          {wiringWarning}
        </p>
      )}
      {hint && !wiringWarning && (
        <p className="text-[11px] font-normal text-[#334155] dark:text-[#CBD5E1] mt-1">{hint}</p>
      )}
    </div>
  );
}

export function NodeCard({
  config,
  packet,
  deviceStatus,
  focusMode = false,
}: {
  config: NodeConfigItem;
  packet: TelemetryPacket | null;
  deviceStatus?: DeviceStatusItem;
  focusMode?: boolean;
}) {
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const sensors = packet?.health.sensors ?? {};
  const r = packet?.readings ?? {};

  const elapsedSec = packet
    ? Math.max(0, Math.round((nowMs - new Date(packet.timestamp).getTime()) / 1000))
    : null;

  const isSignalLost = Boolean(
    !packet ||
      (elapsedSec !== null && elapsedSec > 15) ||
      deviceStatus?.status === "OFFLINE"
  );
  const dataIsStale = Boolean(
    packet && (isSignalLost || packet.health.summary.is_stale)
  );
  const rssiVal = r.lora_rssi ?? r.rssi_dbm ?? r.rssi;
  const loraRssiLabel =
    typeof rssiVal === "number" && Number.isFinite(rssiVal) ? `${rssiVal} dBm` : null;
  const offlineSensorCount = Object.values(sensors).filter(
    (entry) => entry.status === "SENSOR_OFFLINE"
  ).length;
  const checkPinCount = Object.values(r).filter(
    (val) => typeof val === "number" && (Number.isNaN(val) || val === 0 || val === 4095 || val === -1)
  ).length;

  const fmtNum = (key: string, unit = "", digits = 0) => {
    const val = r[key];
    if (val === null || val === undefined || typeof val === "boolean") return "NULL";
    if (typeof val === "number" && Number.isNaN(val)) return "NaN";
    return `${Number(val).toFixed(digits)}${unit}`;
  };

  const healthOf = (sensorKey: string): SensorHealthStatus => {
    const configured = config.sensors[sensorKey];
    const state =
      sensors[sensorKey]?.status ??
      (configured === "ACTIVE" ? "GOOD" : configured ?? "GOOD");
    if (packet && !packet.is_simulated) {
      if (deviceStatus?.status === "OFFLINE" || deviceStatus?.status === "NOT_SEEN") return "OFFLINE";
      if (packet.health.summary.is_stale || (elapsedSec !== null && elapsedSec > 45)) return "STALE";
    }
    return state;
  };

  const isStructural =
    config.node_id === "node_1" ||
    "mq4_adc" in config.sensors ||
    "mpu6050" in config.sensors ||
    "piezo_adc" in config.sensors;

  const isSurfaceNode = config.node_id === "node_1";

  const pinnedHint = (key: string, health: SensorHealthStatus): string | undefined => {
    const val = r[key];
    if (health === "PIEZO_DISCONNECTED") {
      return "IMU shaking while piezo=0 ADC — inspect piezo JST connector.";
    }
    if (typeof val === "number" && (Number.isNaN(val) || val === 0 || val === 4095 || val === -1)) {
      return `Pinned at ${val} — CHECK PIN wiring, ESP32 ADC divider, or warm-up.`;
    }
    if (health === "FAULT") {
      return "Out-of-range or NULL reading — check sensor power & signal line.";
    }
    if (health === "RECALIBRATION_DUE" || health === "NOT_CALIBRATED") {
      return "Baseline drift detected — run clean-air node calibration.";
    }
    return undefined;
  };

  const isCritical = Boolean(packet && !dataIsStale && packet.risk_level === "CRITICAL");
  const isWarning = Boolean(packet && !dataIsStale && packet.risk_level === "WARNING");

  return (
    <div
      className={`royal-card p-5 animate-card-reveal transition-all duration-300 ease-out ${
        isCritical
          ? "border-rose-500 animate-hazard-alert"
          : isWarning || dataIsStale
            ? "border-amber-500"
            : isSurfaceNode
              ? "border-[#CBD5E1] dark:border-amber-500/50 hover:border-amber-500"
              : "border-[#CBD5E1] dark:border-violet-400/50 hover:border-violet-400"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div className="flex items-center gap-3">
          <div
            className={`p-2 rounded-lg transition-colors duration-300 ${
              isSurfaceNode
                ? "bg-amber-50 text-amber-900 border border-amber-500 dark:bg-[#78350F]/80 dark:text-[#FEF08A] dark:border-[#F59E0B]"
                : "bg-violet-50 text-violet-900 border border-violet-500 dark:bg-[#4C1D95]/80 dark:text-[#C4B5FD] dark:border-violet-400"
            }`}
          >
            <Cpu className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              {packet && !dataIsStale && (
                <PulseBeacon
                  tone={isCritical ? "crimson" : isWarning ? "amber" : "emerald"}
                />
              )}
              <h2 className="text-base font-semibold text-[#090D16] dark:text-white">{config.name}</h2>
              <span
                className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider border ${
                  isSurfaceNode
                    ? "bg-amber-50 text-amber-950 border-amber-600 dark:bg-[#78350F]/85 dark:text-[#FEF08A] dark:border-[#F59E0B]"
                    : "bg-violet-50 text-violet-950 border-violet-600 dark:bg-[#4C1D95]/80 dark:text-[#C4B5FD] dark:border-violet-400"
                }`}
              >
                {isSurfaceNode ? "Node 1 · Surface/Face (Gold)" : "Node 2 · Underground (Amethyst)"}
              </span>
            </div>
            <p className="text-xs font-normal text-[#334155] dark:text-[#CBD5E1] mt-0.5 tabular-nums font-mono">
              {config.location_label} •{" "}
              {packet && elapsedSec !== null
                ? `Last packet: ${new Date(packet.timestamp).toLocaleTimeString()} (${elapsedSec}s ago)`
                : "Last packet: NONE"}
              {loraRssiLabel ? ` • LoRa RSSI: ${loraRssiLabel}` : ""}
              {typeof (r.lora_snr ?? r.snr_db) === "number" ? ` • SNR: ${Number(r.lora_snr ?? r.snr_db).toFixed(1)} dB` : ""}
              {typeof r.battery_pct === "number" ? ` • Batt: ${Number(r.battery_pct).toFixed(0)}%` : ""}
              {deviceStatus?.gateway_status ? ` • GW: ${deviceStatus.gateway_status}` : ""}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!packet || deviceStatus?.status === "OFFLINE" || dataIsStale ? (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-rose-50 text-rose-950 border border-rose-600 dark:bg-[#881337]/90 dark:text-[#FECDD3] dark:border-[#F43F5E]">
              <WifiOff className="w-3 h-3 shrink-0" />
              {packet ? "OFFLINE — STALE SIGNAL" : "OFFLINE — NO PACKETS"}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-emerald-50 text-emerald-950 border border-emerald-600 dark:bg-[#064E3B]/90 dark:text-[#6EE7B7] dark:border-[#10B981]">
              <CheckCircle2 className="w-3 h-3 shrink-0" />
              ONLINE
            </span>
          )}
          {offlineSensorCount > 0 && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-slate-100 text-slate-900 border border-slate-400 dark:bg-[#162033] dark:text-[#E2E8F0] dark:border-slate-500">
              SENSOR_OFFLINE ({offlineSensorCount})
            </span>
          )}
          {checkPinCount > 0 && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-amber-50 text-amber-950 border border-amber-600 dark:bg-[#78350F]/90 dark:text-[#FEF08A] dark:border-[#F59E0B]">
              <Wrench className="w-3 h-3 shrink-0" />
              CHECK PIN ({checkPinCount})
            </span>
          )}
          {packet?.explainability.precursor_dynamics?.precursor_active && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold bg-violet-50 text-violet-950 border border-violet-600 dark:bg-[#4C1D95]/85 dark:text-[#C4B5FD] dark:border-violet-400">
              EXP 5m/15m PRECURSOR ({packet.explainability.precursor_dynamics.overall_urgency.toFixed(2)})
            </span>
          )}
          {packet && !dataIsStale && <RiskBadge level={packet.risk_level} />}
          {packet && dataIsStale && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-rose-50 text-rose-950 border border-rose-600 dark:bg-[#881337]/90 dark:text-[#FECDD3] dark:border-[#F43F5E]">
              <AlertTriangle className="w-3 h-3 shrink-0" />
              STALE — CHECK GATEWAY
            </span>
          )}
        </div>
      </div>

      {!packet ? (
        <div className="py-8 px-4 rounded-xl border border-dashed border-[#94A3B8] dark:border-slate-500 royal-surface-elevated text-center space-y-1.5">
          <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-amber-900 dark:text-[#FEF08A]">
            <Radio className="w-3.5 h-3.5" />
            OFFLINE — WAITING FOR HARDWARE TELEMETRY
          </div>
          <p className="text-xs text-[#334155] dark:text-[#E2E8F0]">
            Waiting for Raspberry Pi 5 Gateway / ESP32 <code className="font-mono font-semibold text-amber-900 dark:text-[#FEF08A]">{config.node_id}</code> on{" "}
            <code className="font-mono font-semibold text-violet-900 dark:text-[#C4B5FD]">POST /api/v1/telemetry/ingest</code>.
          </p>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {isStructural && (
              <>
                <SensorTile
                  label="MQ-4 (CH4)"
                  value={`${fmtNum("mq4_adc")} ADC`}
                  rawValue={r.mq4_adc}
                  health={healthOf("mq4_adc")}
                  hint="Raw ADC only; uncalibrated ppm"
                  wiringWarning={pinnedHint("mq4_adc", healthOf("mq4_adc"))}
                  rangeSpec={{ min: 0, warn: 1150, crit: 1950, max: 3600 }}
                  focusMode={focusMode}
                />
                <SensorTile
                  label="MQ-135 (Air)"
                  value={`${fmtNum("mq135_adc")} ADC`}
                  rawValue={r.mq135_adc}
                  health={healthOf("mq135_adc")}
                  hint="Raw ADC only; uncalibrated ppm"
                  wiringWarning={pinnedHint("mq135_adc", healthOf("mq135_adc"))}
                  rangeSpec={{ min: 0, warn: 980, crit: 1650, max: 3200 }}
                  focusMode={focusMode}
                />
              </>
            )}
            <SensorTile
              label="MQ-2 (Flammable)"
              value={`${fmtNum("mq2_adc")} ADC`}
              rawValue={r.mq2_adc}
              health={healthOf("mq2_adc")}
              hint="Raw ADC only; uncalibrated ppm"
              wiringWarning={pinnedHint("mq2_adc", healthOf("mq2_adc"))}
              rangeSpec={{ min: 0, warn: 1100, crit: 1900, max: 3500 }}
              focusMode={focusMode}
            />
            <SensorTile
              label="DHT11 Temp / RH"
              value={`${fmtNum("temp_c", "°C", 1)} / ${fmtNum("humidity_pct", "%", 0)}`}
              rawValue={r.temp_c}
              health={healthOf("dht11")}
              hint={healthOf("dht11") === "SENSOR_OFFLINE" ? "Hardware replacement pending" : undefined}
              wiringWarning={pinnedHint("temp_c", healthOf("dht11"))}
              focusMode={focusMode}
            />

            {isStructural && (
              <>
                <SensorTile
                  label="Ultrasonic"
                  value={`${fmtNum("distance_cm", " cm", 1)}`}
                  rawValue={r.distance_cm}
                  health={healthOf("ultrasonic_cm")}
                  wiringWarning={pinnedHint("distance_cm", healthOf("ultrasonic_cm"))}
                  rangeSpec={{ min: 120, crit: 160, warn: 175, max: 210, invert: true }}
                  focusMode={focusMode}
                />
                <SensorTile
                  label="Piezo Vibration"
                  value={`${fmtNum("piezo_adc")} ADC`}
                  rawValue={r.piezo_adc}
                  health={healthOf("piezo_adc")}
                  wiringWarning={pinnedHint("piezo_adc", healthOf("piezo_adc"))}
                  rangeSpec={{ min: 0, warn: 850, crit: 1850, max: 3500 }}
                  focusMode={focusMode}
                />
                <SensorTile
                  label="HX711 Strain"
                  value={`${fmtNum("hx711_raw")}`}
                  rawValue={r.hx711_raw}
                  health={healthOf("hx711_raw")}
                  hint="Raw counts; not calibrated load"
                  wiringWarning={pinnedHint("hx711_raw", healthOf("hx711_raw"))}
                  rangeSpec={{ min: 120000, warn: 132000, crit: 145000, max: 180000 }}
                  focusMode={focusMode}
                />
                <SensorTile
                  label="SW-520D Tilt"
                  value={r.tilt_detected ? "TILTED" : "LEVEL"}
                  health={healthOf("sw520d_tilt")}
                  focusMode={focusMode}
                />
                <SensorTile
                  label="MPU6050 IMU"
                  value={
                    r.accel_x !== null && r.accel_y !== null && r.accel_z !== null
                      ? `${Math.sqrt(
                          Number(r.accel_x) ** 2 +
                            Number(r.accel_y) ** 2 +
                            Number(r.accel_z) ** 2
                        ).toFixed(2)} g`
                      : "NULL"
                  }
                  health={healthOf("mpu6050")}
                  focusMode={focusMode}
                />
              </>
            )}
          </div>

          <div className="mt-4 pt-3 border-t border-[#CBD5E1] dark:border-slate-700 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-4 text-[#090D16] dark:text-[#F8FAFC]">
              <span className="flex items-center gap-1.5">
                <Lightbulb
                  className={`w-4 h-4 ${
                    Boolean(r.led_status ?? r.led_state) && String(r.led_status ?? "").toUpperCase() !== "OFF"
                      ? "text-amber-500 dark:text-amber-300"
                      : "text-[#334155] dark:text-[#94A3B8]"
                  }`}
                />
                LED:{" "}
                <strong>
                  {typeof r.led_status === "string"
                    ? r.led_status.toUpperCase()
                    : Boolean(r.led_status ?? r.led_state)
                      ? "ON"
                      : "OFF"}
                </strong>
              </span>
              <span className="flex items-center gap-1.5">
                <Volume2
                  className={`w-4 h-4 ${Boolean(r.buzzer_active ?? r.buzzer_state) ? "text-rose-600 dark:text-rose-400" : "text-[#334155] dark:text-[#94A3B8]"}`}
                />
                Buzzer: <strong>{Boolean(r.buzzer_active ?? r.buzzer_state) ? "ACTIVE" : "OFF"}</strong>
              </span>
              <span className="inline-flex items-center gap-1 text-[#334155] dark:text-[#94A3B8] font-mono">
                <Clock className="w-3.5 h-3.5" />
                {new Date(packet.timestamp).toLocaleTimeString()}
              </span>
            </div>
            <div className="font-mono text-[#334155] dark:text-[#CBD5E1] tabular-nums">
              Anomaly Index:{" "}
              <strong className="text-[#090D16] dark:text-white">
                {packet.anomaly_score !== null ? `${packet.anomaly_score.toFixed(1)} / 100` : "N/A"}
              </strong>
            </div>
          </div>
          {packet.explainability.precursor_dynamics?.precursor_active && (
            <div className="mt-2 px-3 py-1.5 rounded-lg bg-violet-50 text-violet-950 border border-violet-500 dark:bg-[#4C1D95]/75 dark:text-[#C4B5FD] dark:border-violet-400 text-[11px] font-mono">
              <strong>Experimental Precursor:</strong> {packet.explainability.precursor_dynamics.summary}
            </div>
          )}
        </>
      )}
    </div>
  );
}
