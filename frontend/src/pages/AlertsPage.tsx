import { useEffect, useState } from "react";
import { CheckCircle2, Download, FileText, History, Mail } from "lucide-react";
import { api } from "../api/client";
import { GmailQuickDispatchPanel } from "../components/GmailQuickDispatchPanel";
import { useAuth } from "../context/AuthContext";
import type { AlertItem, AuditLogItem } from "../types";

export function AlertsPage({
  alerts,
  onRefresh,
}: {
  alerts: AlertItem[];
  onRefresh: () => Promise<void>;
}) {
  const { user } = useAuth();
  const canManage = user?.role === "admin" || user?.role === "operator";
  const [subTab, setSubTab] = useState<"alerts" | "audit" | "gmail">("alerts");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [noteById, setNoteById] = useState<Record<number, string>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (subTab === "audit") {
      api.listAuditLogs().then(setAuditLogs).catch(() => {});
    }
  }, [subTab]);

  const visible = alerts.filter((a) => statusFilter === "ALL" || a.status === statusFilter);

  const handleAction = async (id: number, nextStatus: "ACKNOWLEDGED" | "RESOLVED") => {
    setBusyId(id);
    setErr(null);
    setNotice(null);
    try {
      await api.updateAlert(id, nextStatus, noteById[id] || undefined);
      setNotice(`Alert #${id} marked ${nextStatus} and logged to the SHA-256 audit ledger.`);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to update alert");
    } finally {
      setBusyId(null);
    }
  };

  const handleFeedback = async (id: number, label: "CONFIRMED_HAZARD" | "FALSE_ALARM") => {
    setBusyId(id);
    setErr(null);
    setNotice(null);
    try {
      await api.submitAlertFeedback(id, label, noteById[id] || "");
      setNotice(`Recorded active-learning label ${label} for alert #${id}.`);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to submit feedback");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-5">
      {notice && (
        <div className="animate-safe-pulse p-3 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-500 font-medium">
          {notice}
        </div>
      )}
      {err && (
        <div key={err} className="animate-error-shake p-3 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-500 font-medium">
          {err}
        </div>
      )}
      <div className="royal-card p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            onClick={() => setSubTab("alerts")}
            className={`royal-btn px-3 py-1.5 rounded-lg text-xs font-semibold ${
              subTab === "alerts"
                ? "bg-gradient-to-r from-violet-600 to-amber-500 text-white"
                : "border border-slate-300 dark:border-slate-700"
            }`}
          >
            Alerts Log ({alerts.length})
          </button>
          <button
            onClick={() => setSubTab("audit")}
            className={`royal-btn flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
              subTab === "audit"
                ? "bg-gradient-to-r from-violet-600 to-amber-500 text-white"
                : "border border-slate-300 dark:border-slate-700"
            }`}
          >
            <History className="w-3.5 h-3.5" />
            Operator Audit Trail
          </button>
          <button
            onClick={() => setSubTab("gmail")}
            className={`royal-btn flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
              subTab === "gmail"
                ? "bg-gradient-to-r from-violet-600 to-amber-500 text-white"
                : "border border-slate-300 dark:border-slate-700"
            }`}
          >
            <Mail className="w-3.5 h-3.5" />
            Gmail &amp; Quick Dispatch
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {subTab === "alerts" && (
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
            >
              <option value="ALL">All Statuses</option>
              <option value="OPEN">Open</option>
              <option value="ACKNOWLEDGED">Acknowledged</option>
              <option value="RESOLVED">Resolved</option>
            </select>
          )}

          <button
            onClick={() => api.downloadAlertsCsv()}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
          >
            <Download className="w-3.5 h-3.5" />
            Alerts CSV
          </button>

          <button
            onClick={() => api.downloadShiftReport()}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-xs font-semibold"
          >
            <FileText className="w-3.5 h-3.5 text-emerald-500" />
            Shift Report (.md)
          </button>

          <button
            onClick={() => api.downloadShiftReportPdf()}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-xs font-semibold"
          >
            <Download className="w-3.5 h-3.5 text-rose-500" />
            Shift Report (PDF)
          </button>
        </div>
      </div>

      {subTab === "gmail" ? (
        <GmailQuickDispatchPanel />
      ) : subTab === "audit" ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-100 dark:bg-slate-950 text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5">Timestamp</th>
                  <th className="px-4 py-2.5">Actor</th>
                  <th className="px-4 py-2.5">Action</th>
                  <th className="px-4 py-2.5">Target</th>
                  <th className="px-4 py-2.5">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {auditLogs.map((log) => (
                  <tr key={log.id}>
                    <td className="px-4 py-2.5 font-mono whitespace-nowrap">
                      {new Date(log.timestamp).toLocaleString()}
                    </td>
                    <td className="px-4 py-2.5 font-semibold">
                      {log.actor_username} ({log.actor_role})
                    </td>
                    <td className="px-4 py-2.5 font-mono text-indigo-500">{log.action}</td>
                    <td className="px-4 py-2.5 font-mono">{log.target}</td>
                    <td className="px-4 py-2.5">{log.details}</td>
                  </tr>
                ))}
                {auditLogs.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                      No operator audit actions logged yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          {visible.length === 0 ? (
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-8 text-center text-sm text-slate-500">
              No alerts found for this filter.
            </div>
          ) : (
            visible.map((alert) => (
              <div
                key={alert.id}
                className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                          alert.severity === "CRITICAL"
                            ? "bg-rose-500/20 text-rose-500"
                            : "bg-amber-500/20 text-amber-500"
                        }`}
                      >
                        {alert.severity}
                      </span>
                      <span className="text-sm font-bold">{alert.title}</span>
                    </div>
                    <p className="text-xs text-slate-500 mt-1">
                      {new Date(alert.timestamp).toLocaleString()} • {alert.node_id}
                      {alert.explainability.precursor_dynamics?.precursor_active
                        ? ` • Precursor Lead (${alert.explainability.precursor_dynamics.accelerating_channels.join(", ")})`
                        : ""}
                      {alert.explainability.hri_worker_assessment?.available
                        ? ` • HRI: ${alert.explainability.hri_worker_assessment.recommended_hri_action}`
                        : ""}
                    </p>
                  </div>

                  <span
                    className={`px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                      alert.status === "OPEN"
                        ? "bg-rose-500/10 text-rose-500 border-rose-500/30"
                        : alert.status === "ACKNOWLEDGED"
                        ? "bg-amber-500/10 text-amber-500 border-amber-500/30"
                        : "bg-emerald-500/10 text-emerald-500 border-emerald-500/30"
                    }`}
                  >
                    {alert.status}
                  </span>
                </div>

                <p className="text-sm text-slate-700 dark:text-slate-300">{alert.message}</p>

                {alert.acknowledged_by && (
                  <p className="text-xs text-slate-500">
                    Handled by <strong>{alert.acknowledged_by}</strong>
                    {alert.resolution_note ? ` — "${alert.resolution_note}"` : ""}
                  </p>
                )}

                {alert.feedback_label && (
                  <p className="text-[11px] font-mono text-indigo-500">
                    Active Learning Label: <strong>{alert.feedback_label}</strong>
                  </p>
                )}

                {canManage && (
                  <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-200 dark:border-slate-800">
                    <input
                      type="text"
                      placeholder="Optional operator note..."
                      value={noteById[alert.id] ?? ""}
                      onChange={(e) =>
                        setNoteById((prev) => ({ ...prev, [alert.id]: e.target.value }))
                      }
                      className="flex-1 min-w-[200px] px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
                    />
                    {alert.status === "OPEN" && (
                      <button
                        disabled={busyId === alert.id}
                        onClick={() => handleAction(alert.id, "ACKNOWLEDGED")}
                        className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-semibold disabled:opacity-50"
                      >
                        Acknowledge
                      </button>
                    )}
                    {alert.status !== "RESOLVED" && (
                      <button
                        disabled={busyId === alert.id}
                        onClick={() => handleAction(alert.id, "RESOLVED")}
                        className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold disabled:opacity-50"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Resolve
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busyId === alert.id}
                      onClick={() => handleFeedback(alert.id, "CONFIRMED_HAZARD")}
                      className="px-2.5 py-1.5 rounded-lg border border-rose-500/40 text-rose-500 hover:bg-rose-500/10 text-xs font-semibold disabled:opacity-50"
                    >
                      Confirm Hazard
                    </button>
                    <button
                      type="button"
                      disabled={busyId === alert.id}
                      onClick={() => handleFeedback(alert.id, "FALSE_ALARM")}
                      className="px-2.5 py-1.5 rounded-lg border border-slate-400/40 text-slate-500 hover:bg-slate-500/10 text-xs font-semibold disabled:opacity-50"
                    >
                      Mark False Alarm
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
