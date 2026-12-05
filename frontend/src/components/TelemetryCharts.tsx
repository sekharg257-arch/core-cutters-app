import { useEffect, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";
import type { ForecastResponse, TelemetryPacket } from "../types";

export function TelemetryCharts({ history }: { history: TelemetryPacket[] }) {
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const n1 = history.filter((p) => p.node_id === "node_1");
  const n2 = history.filter((p) => p.node_id === "node_2");

  const latestTs = n1.length > 0 ? n1[n1.length - 1].timestamp : "";
  useEffect(() => {
    if (n1.length < 4) return;
    let cancelled = false;
    api
      .getForecast("node_1", "all")
      .then((res) => {
        if (!cancelled) setForecast(res);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [n1.length, latestTs]);

  const cleanChartVal = (val: unknown, isAnalog = true): number | null => {
    if (typeof val !== "number" || !Number.isFinite(val)) return null;
    if (val === -1) return null;
    if (isAnalog && val === 4095) return null;
    return val;
  };

  const n1Points = n1.map((p, i) => ({
    time: new Date(p.timestamp).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }),
    mq4: cleanChartVal(p.readings.mq4_adc, true),
    mq2_n1: cleanChartVal(p.readings.mq2_adc, true),
    mq2_n2: cleanChartVal(n2[i]?.readings.mq2_adc, true),
    mq135: cleanChartVal(p.readings.mq135_adc, true),
    piezo: cleanChartVal(p.readings.piezo_adc, true),
    distance: cleanChartVal(p.readings.distance_cm, false),
    anomaly_n1: p.anomaly_score,
    anomaly_n2: n2[i]?.anomaly_score ?? null,
  }));

  const timelinePoints: Record<string, string | number | [number, number] | null>[] = n1Points.map(
    (pt, idx) => ({
      time: pt.time,
      anomaly_n1: pt.anomaly_n1,
      anomaly_n2: pt.anomaly_n2,
      forecast_pred: idx === n1Points.length - 1 ? pt.anomaly_n1 : null,
      forecast_band:
        idx === n1Points.length - 1 && pt.anomaly_n1 !== null
          ? [pt.anomaly_n1, pt.anomaly_n1]
          : null,
    })
  );

  if (forecast?.available && forecast.points.length > 0) {
    for (const fp of forecast.points) {
      timelinePoints.push({
        time: `+${fp.step_min}m`,
        anomaly_n1: null,
        anomaly_n2: null,
        forecast_pred: fp.predicted,
        forecast_band: [fp.lower, fp.upper],
      });
    }
  }

  if (n1Points.length === 0 && n2.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-8 text-center text-sm text-slate-500">
        Waiting for time-series telemetry samples...
      </div>
    );
  }

  const ttcMin = forecast?.estimated_time_to_critical_min ?? null;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
          <h3 className="text-sm font-bold mb-1">Cross-Node Gas Channels (ADC)</h3>
          <p className="text-xs text-slate-500 mb-4">
            Node 1 MQ-4 / MQ-2 / MQ-135 compared with Node 2 MQ-2
          </p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={n1Points}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.3} />
                <XAxis dataKey="time" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    color: "#f8fafc",
                    fontSize: "12px",
                  }}
                />
                <Legend />
                <Line type="monotone" dataKey="mq4" name="N1 MQ-4" stroke="#f59e0b" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="mq2_n1" name="N1 MQ-2" stroke="#ef4444" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="mq2_n2" name="N2 MQ-2" stroke="#ec4899" dot={false} strokeWidth={2} strokeDasharray="4 2" />
                <Line type="monotone" dataKey="mq135" name="N1 MQ-135" stroke="#3b82f6" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
          <h3 className="text-sm font-bold mb-1">Structural Vibration & Displacement</h3>
          <p className="text-xs text-slate-500 mb-4">Node 1 Piezo ADC & Ultrasonic Distance (cm)</p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={n1Points}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.3} />
                <XAxis dataKey="time" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    borderColor: "#334155",
                    color: "#f8fafc",
                    fontSize: "12px",
                  }}
                />
                <Legend />
                <Line type="monotone" dataKey="piezo" name="Piezo ADC" stroke="#8b5cf6" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="distance" name="Distance (cm)" stroke="#10b981" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
          <h3 className="text-sm font-bold">
            Ensemble Anomaly Score Timeline & 15-Minute Forecast (0–100)
          </h3>
          {ttcMin !== null && (
            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-rose-500/15 text-rose-500 border border-rose-500/30 animate-pulse">
              Fukuzono Time-to-Critical: {ttcMin.toFixed(1)} min ({forecast?.fukuzono_driver})
            </span>
          )}
        </div>
        <p className="text-xs text-slate-500 mb-4">
          Dotted purple line shows Predicted Next 15 Minutes with 95% conformal uncertainty band
        </p>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={timelinePoints}>
              <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.3} />
              <XAxis dataKey="time" tick={{ fontSize: 11 }} />
              <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#0f172a",
                  borderColor: "#334155",
                  color: "#f8fafc",
                  fontSize: "12px",
                }}
              />
              <Legend />
              <ReferenceLine y={60} stroke="#f59e0b" strokeDasharray="4 4" label="Warning" />
              <ReferenceLine y={80} stroke="#ef4444" strokeDasharray="4 4" label="Critical" />
              <Area
                type="monotone"
                dataKey="forecast_band"
                name="95% Conformal Band"
                fill="#a855f7"
                fillOpacity={0.18}
                stroke="none"
              />
              <Line type="monotone" dataKey="anomaly_n1" name="Node 1 Score" stroke="#6366f1" dot={false} strokeWidth={2} />
              <Line type="monotone" dataKey="anomaly_n2" name="Node 2 Score" stroke="#06b6d4" dot={false} strokeWidth={2} />
              <Line
                type="monotone"
                dataKey="forecast_pred"
                name="Predicted Next 15 Minutes"
                stroke="#a855f7"
                strokeDasharray="5 5"
                dot={{ r: 3 }}
                strokeWidth={2}
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
