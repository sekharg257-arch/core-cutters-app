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
import { useTheme } from "../context/ThemeContext";
import { api } from "../api/client";
import type { ForecastResponse, TelemetryPacket } from "../types";

export function TelemetryCharts({ history }: { history: TelemetryPacket[] }) {
  const { dark } = useTheme();
  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const axisTickColor = dark ? "#E2E8F0" : "#0F172A";
  const gridStroke = dark ? "#334155" : "#CBD5E1";
  const tooltipStyle = {
    backgroundColor: dark ? "#0F172A" : "#FFFFFF",
    borderColor: dark ? "#475569" : "#94A3B8",
    color: dark ? "#FFFFFF" : "#090D16",
    fontSize: "12px",
  };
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
      <div className="royal-card p-8 text-center text-sm text-[#334155] dark:text-[#CBD5E1]">
        Waiting for time-series telemetry samples...
      </div>
    );
  }

  const ttcMin = forecast?.estimated_time_to_critical_min ?? null;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="royal-card p-5">
          <h3 className="text-sm font-bold mb-1 text-[#090D16] dark:text-white">Cross-Node Gas Channels (ADC)</h3>
          <p className="text-xs text-[#334155] dark:text-[#CBD5E1] mb-4">
            Node 1 MQ-4 / MQ-2 / MQ-135 compared with Node 2 MQ-2
          </p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={n1Points}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} opacity={0.45} />
                <XAxis dataKey="time" tick={{ fontSize: 11, fill: axisTickColor }} stroke={axisTickColor} />
                <YAxis tick={{ fontSize: 11, fill: axisTickColor }} stroke={axisTickColor} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ color: axisTickColor, fontSize: "12px" }} />
                <Line type="monotone" dataKey="mq4" name="N1 MQ-4" stroke="#f59e0b" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="mq2_n1" name="N1 MQ-2" stroke="#ef4444" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="mq2_n2" name="N2 MQ-2" stroke="#ec4899" dot={false} strokeWidth={2} strokeDasharray="4 2" />
                <Line type="monotone" dataKey="mq135" name="N1 MQ-135" stroke="#3b82f6" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="royal-card p-5">
          <h3 className="text-sm font-bold mb-1 text-[#090D16] dark:text-white">Structural Vibration &amp; Displacement</h3>
          <p className="text-xs text-[#334155] dark:text-[#CBD5E1] mb-4">Node 1 Piezo ADC &amp; Ultrasonic Distance (cm)</p>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={n1Points}>
                <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} opacity={0.45} />
                <XAxis dataKey="time" tick={{ fontSize: 11, fill: axisTickColor }} stroke={axisTickColor} />
                <YAxis tick={{ fontSize: 11, fill: axisTickColor }} stroke={axisTickColor} />
                <Tooltip contentStyle={tooltipStyle} />
                <Legend wrapperStyle={{ color: axisTickColor, fontSize: "12px" }} />
                <Line type="monotone" dataKey="piezo" name="Piezo ADC" stroke="#8b5cf6" dot={false} strokeWidth={2} />
                <Line type="monotone" dataKey="distance" name="Distance (cm)" stroke="#10b981" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="royal-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
          <h3 className="text-sm font-bold text-[#090D16] dark:text-white">
            Ensemble Anomaly Score Timeline &amp; 15-Minute Forecast (0–100)
          </h3>
          {ttcMin !== null && (
            <span
              title="Experimental heuristic derived from 1/v slope — not validated on real mine collapse incidents."
              className="px-2.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-rose-50 text-rose-950 border border-rose-600 dark:bg-[#881337]/95 dark:text-white dark:border-[#F43F5E] animate-pulse"
            >
              Experimental Fukuzono 1/v Est.: {ttcMin.toFixed(1)} min ({forecast?.fukuzono_driver})
            </span>
          )}
        </div>
        <p className="text-xs text-[#334155] dark:text-[#CBD5E1] mb-4">
          Dotted purple line shows Predicted Next 15 Minutes with 95% conformal uncertainty band
        </p>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={timelinePoints}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} opacity={0.45} />
              <XAxis dataKey="time" tick={{ fontSize: 11, fill: axisTickColor }} stroke={axisTickColor} />
              <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: axisTickColor }} stroke={axisTickColor} />
              <Tooltip contentStyle={tooltipStyle} />
              <Legend wrapperStyle={{ color: axisTickColor, fontSize: "12px" }} />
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
