import { CheckCircle2, Clock, Cpu, FlaskConical, Lightbulb, Volume2, WifiOff } from "lucide-react";
import type { DeviceStatusItem, NodeConfigItem, SensorHealthStatus, TelemetryPacket } from "../types";
import { HealthBadge, RiskBadge } from "./StatusBadge";

interface SensorTileProps {
  label: string;
  value: string;
  health?: SensorHealthStatus;
  hint?: string;
}

function SensorTile({ label, value, health = "GOOD", hint }: SensorTileProps) {
  const unavailable = health === "NOT_INSTALLED" || health === "SENSOR_OFFLINE";
  const concealed = health === "STALE" || health === "OFFLINE";
  return (
    <div
      className={`p-3 rounded-lg border ${
        unavailable
          ? "border-dashed border-slate-300 dark:border-slate-700 bg-slate-100/60 dark:bg-slate-900/40"
          : "border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60"
      }`}
    >
      <div className="flex items-center justify-between gap-2 mb-1">
        <span className="text-xs font-medium text-slate-500 dark:text-slate-400">{label}</span>
        <HealthBadge status={health} />
      </div>
      <div className="text-lg font-bold font-mono tracking-tight">
        {unavailable ? (health === "NOT_INSTALLED" ? "NOT INSTALLED" : "OFFLINE") : concealed ? health : value}
      </div>
      {hint && <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">{hint}</p>}
    </div>
  );
}

export function NodeCard({
  config,
  packet,
  deviceStatus,
}: {
  config: NodeConfigItem;
  packet: TelemetryPacket | null;
  deviceStatus?: DeviceStatusItem;
}) {
  const sensors = packet?.health.sensors ?? {};
  const r = packet?.readings ?? {};

  const fmtNum = (key: string, unit = "", digits = 0) => {
    const val = r[key];
    if (val === null || val === undefined || typeof val === "boolean") return "NULL";
    return `${Number(val).toFixed(digits)}${unit}`;
  };

  const healthOf = (sensorKey: string): SensorHealthStatus => {
    const configured = config.sensors[sensorKey];
    const state = sensors[sensorKey]?.status ??
      (configured === "ACTIVE" ? "GOOD" : configured ?? "GOOD");
    if (packet && !packet.is_simulated) {
      const age = Date.now() - new Date(packet.timestamp).getTime();
      if (deviceStatus?.status === "OFFLINE" || deviceStatus?.status === "NOT_SEEN") return "OFFLINE";
      if (packet.health.summary.is_stale || age > 45_000) return "STALE";
    }
    return state;
  };
  const dataIsStale = Boolean(
    packet &&
      !packet.is_simulated &&
      (packet.health.summary.is_stale ||
        Date.now() - new Date(packet.timestamp).getTime() > 45_000 ||
        deviceStatus?.status === "OFFLINE" ||
        deviceStatus?.status === "NOT_SEEN")
  );

  const isStructural =
    config.node_id === "node_1" ||
    "mq4_adc" in config.sensors ||
    "mpu6050" in config.sensors ||
    "piezo_adc" in config.sensors;

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-slate-100 dark:bg-slate-800">
            <Cpu className="w-5 h-5 text-indigo-500" />
          </div>
          <div>
            <h2 className="text-base font-bold">{config.name}</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {config.location_label} •{" "}
              {packet
                ? `${dataIsStale ? "Stale" : "Updated"} ${new Date(packet.timestamp).toLocaleTimeString()}`
                : "Awaiting data"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {packet?.is_simulated && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold bg-amber-500/15 text-amber-500 border border-amber-500/30">
              <FlaskConical className="w-3 h-3 shrink-0" />
              SIMULATED
            </span>
          )}
          {deviceStatus && (
            <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold border ${
              deviceStatus.status === "ONLINE"
                ? "bg-emerald-500/15 text-emerald-500 border-emerald-500/30"
                : "bg-slate-500/15 text-slate-500 border-slate-500/30"
            }`}>
              {deviceStatus.status === "ONLINE" ? (
                <CheckCircle2 className="w-3 h-3 shrink-0" />
              ) : (
                <WifiOff className="w-3 h-3 shrink-0" />
              )}
              DEVICE {deviceStatus.status}
            </span>
          )}
          {packet && !dataIsStale && <RiskBadge level={packet.risk_level} />}
          {dataIsStale && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold bg-orange-500/15 text-orange-500 border border-orange-500/30">
              <Clock className="w-3 h-3 shrink-0" />
              STALE DATA — NOT LIVE
            </span>
          )}
        </div>
      </div>

      {!packet ? (
        <div className="py-8 text-center text-sm text-slate-500">
          No telemetry received for {config.node_id} yet.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {isStructural && (
              <>
                <SensorTile
                  label="MQ-4 (CH4)"
                  value={`${fmtNum("mq4_adc")} ADC`}
                  health={healthOf("mq4_adc")}
                  hint="Raw ADC only; concentration is not calibrated"
                />
                <SensorTile
                  label="MQ-135 (Air)"
                  value={`${fmtNum("mq135_adc")} ADC`}
                  health={healthOf("mq135_adc")}
                  hint="Raw ADC only; concentration is not calibrated"
                />
              </>
            )}
            <SensorTile
              label="MQ-2 (Flammable)"
              value={`${fmtNum("mq2_adc")} ADC`}
              health={healthOf("mq2_adc")}
              hint="Raw ADC only; concentration is not calibrated"
            />
            <SensorTile
              label="DHT11 Temp / RH"
              value={`${fmtNum("temp_c", "°C", 1)} / ${fmtNum("humidity_pct", "%", 0)}`}
              health={healthOf("dht11")}
              hint={
                healthOf("dht11") === "SENSOR_OFFLINE"
                  ? "Hardware replacement pending"
                  : undefined
              }
            />

            {isStructural && (
              <>
                <SensorTile
                  label="Ultrasonic"
                  value={`${fmtNum("distance_cm", " cm", 1)}`}
                  health={healthOf("ultrasonic_cm")}
                />
                <SensorTile
                  label="Piezo Vibration"
                  value={`${fmtNum("piezo_adc")} ADC`}
                  health={healthOf("piezo_adc")}
                />
                <SensorTile
                  label="HX711 Strain"
                  value={`${fmtNum("hx711_raw")}`}
                  health={healthOf("hx711_raw")}
                  hint="Raw counts; not calibrated load"
                />
                <SensorTile
                  label="SW-520D Tilt"
                  value={r.tilt_detected ? "TILTED" : "LEVEL"}
                  health={healthOf("sw520d_tilt")}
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
                />
              </>
            )}
          </div>

          <div className="mt-4 pt-3 border-t border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-4">
              <span className="flex items-center gap-1.5">
                <Lightbulb
                  className={`w-4 h-4 ${r.led_state ? "text-amber-400" : "text-slate-400"}`}
                />
                LED: <strong>{r.led_state ? "ON" : "OFF"}</strong>
              </span>
              <span className="flex items-center gap-1.5">
                <Volume2
                  className={`w-4 h-4 ${r.buzzer_state ? "text-rose-500" : "text-slate-400"}`}
                />
                Buzzer: <strong>{r.buzzer_state ? "ACTIVE" : "OFF"}</strong>
              </span>
            </div>
            <div className="font-mono text-slate-500 dark:text-slate-400">
              Anomaly Index:{" "}
              <strong className="text-slate-900 dark:text-slate-100">
                {packet.anomaly_score !== null ? `${packet.anomaly_score.toFixed(1)} / 100` : "N/A"}
              </strong>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
