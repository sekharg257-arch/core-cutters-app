import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { TelemetryPacket } from "../types";

export function TelemetryCharts({ history }: { history: TelemetryPacket[] }) {
  const n1 = history.filter((p) => p.node_id === "node_1");
  const n2 = history.filter((p) => p.node_id === "node_2");

  const n1Points = n1.map((p, i) => ({
    time: new Date(p.timestamp).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }),
    mq4: typeof p.readings.mq4_adc === "number" ? p.readings.mq4_adc : null,
    mq2_n1: typeof p.readings.mq2_adc === "number" ? p.readings.mq2_adc : null,
    mq2_n2: typeof n2[i]?.readings.mq2_adc === "number" ? n2[i].readings.mq2_adc : null,
    mq135: typeof p.readings.mq135_adc === "number" ? p.readings.mq135_adc : null,
    piezo: typeof p.readings.piezo_adc === "number" ? p.readings.piezo_adc : null,
    distance: typeof p.readings.distance_cm === "number" ? p.readings.distance_cm : null,
    anomaly_n1: p.anomaly_score,
    anomaly_n2: n2[i]?.anomaly_score ?? null,
  }));

  if (n1Points.length === 0 && n2.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-8 text-center text-sm text-slate-500">
        Waiting for time-series telemetry samples...
      </div>
    );
  }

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
        <h3 className="text-sm font-bold mb-1">Ensemble Anomaly Score Timeline (0–100)</h3>
        <p className="text-xs text-slate-500 mb-4">
          Dashed lines show Warning (60) and Critical (80) anomaly thresholds
        </p>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={n1Points}>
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
              <Line type="monotone" dataKey="anomaly_n1" name="Node 1 Score" stroke="#6366f1" dot={false} strokeWidth={2} />
              <Line type="monotone" dataKey="anomaly_n2" name="Node 2 Score" stroke="#06b6d4" dot={false} strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}
