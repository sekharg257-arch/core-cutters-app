import React, { useEffect, useState } from "react";
import { BellRing, Cloud, Download, Mail, PlusCircle, RefreshCw, Smartphone } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type {
  GmailAlertConfig,
  NodeConfigItem,
  RoleType,
  SurfaceWeatherReport,
  User,
  WebhookConfig,
} from "../types";

export function SettingsPage({
  nodes,
  onNodesUpdated,
}: {
  nodes: NodeConfigItem[];
  onNodesUpdated: () => Promise<void>;
}) {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const canEditNodes = isAdmin || user?.role === "operator";

  const [users, setUsers] = useState<User[]>([]);
  const [newUsername, setNewUsername] = useState("");
  const [newFullName, setNewFullName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<RoleType>("operator");

  const [newNodeId, setNewNodeId] = useState("");
  const [newNodeName, setNewNodeName] = useState("");
  const [newNodeLoc, setNewNodeLoc] = useState("");
  const [newNodeProfile, setNewNodeProfile] = useState<
    "structural_gas" | "environmental_gas" | "wearable_hri"
  >("structural_gas");

  const [webhook, setWebhook] = useState<WebhookConfig>({
    enabled: false,
    url: "",
    format: "ntfy",
    min_severity: "WARNING",
  });
  const [gmailCfg, setGmailCfg] = useState<GmailAlertConfig>({
    enabled: false,
    recipients: "",
    min_severity: "CRITICAL",
    smtp_configured: false,
  });
  const [surfaceWeather, setSurfaceWeather] = useState<SurfaceWeatherReport | null>(null);
  const [weatherLoading, setWeatherLoading] = useState(false);

  const [thresholdDrafts, setThresholdDrafts] = useState<Record<string, Record<string, number>>>({});
  const [savingThresholdNode, setSavingThresholdNode] = useState<string | null>(null);
  const [userDrafts, setUserDrafts] = useState<
    Record<number, { role: RoleType; is_active: boolean }>
  >({});
  const [savingUserId, setSavingUserId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const drafts: Record<string, Record<string, number>> = {};
    for (const n of nodes) {
      drafts[n.node_id] = { ...n.thresholds };
    }
    setThresholdDrafts(drafts);
  }, [nodes]);

  const refreshWeather = async () => {
    setWeatherLoading(true);
    try {
      const w = await api.getSurfaceWeather();
      setSurfaceWeather(w);
    } catch {
      // ignore transient weather error
    } finally {
      setWeatherLoading(false);
    }
  };

  useEffect(() => {
    let cancelled = false;
    const loadSettings = async () => {
      try {
        const [loadedUsers, loadedWebhook, loadedGmail, loadedWeather] = await Promise.all([
          isAdmin ? api.listUsers() : Promise.resolve(null),
          canEditNodes ? api.getWebhookConfig() : Promise.resolve(null),
          canEditNodes ? api.getGmailConfig().catch(() => null) : Promise.resolve(null),
          api.getSurfaceWeather().catch(() => null),
        ]);
        if (cancelled) return;
        if (loadedUsers) setUsers(loadedUsers);
        if (loadedWebhook) setWebhook(loadedWebhook);
        if (loadedGmail) setGmailCfg(loadedGmail);
        if (loadedWeather) setSurfaceWeather(loadedWeather);
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Failed to load settings.");
        }
      }
    };
    void loadSettings();
    return () => {
      cancelled = true;
    };
  }, [isAdmin, canEditNodes]);

  const toggleSensor = async (
    nodeId: string,
    sensorKey: string,
    current: "ACTIVE" | "SENSOR_OFFLINE" | "NOT_INSTALLED" | "NOT_CALIBRATED"
  ) => {
    setError(null);
    setFeedback(null);
    const next = current === "ACTIVE" ? "SENSOR_OFFLINE" : "ACTIVE";
    try {
      await api.updateNode(nodeId, { sensors: { [sensorKey]: next } });
      await onNodesUpdated();
      setFeedback(`Updated ${nodeId} ${sensorKey} -> ${next}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update sensor config");
    }
  };

  const saveThresholds = async (nodeId: string) => {
    setError(null);
    setFeedback(null);
    setSavingThresholdNode(nodeId);
    try {
      await api.updateNode(nodeId, { thresholds: thresholdDrafts[nodeId] });
      await onNodesUpdated();
      setFeedback(`Saved ML/health thresholds for ${nodeId}.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save thresholds");
    } finally {
      setSavingThresholdNode(null);
    }
  };

  const saveUser = async (target: User) => {
    const draft = userDrafts[target.id];
    if (!draft) return;
    setError(null);
    setFeedback(null);
    setSavingUserId(target.id);
    try {
      await api.updateUser(target.id, { role: draft.role, is_active: draft.is_active });
      const updated = await api.listUsers();
      setUsers(updated);
      setFeedback(`Updated user ${target.username}.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update user");
    } finally {
      setSavingUserId(null);
    }
  };

  const handleProvisionNode = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    try {
      await api.provisionNode({
        node_id: newNodeId.trim().toLowerCase(),
        name: newNodeName.trim(),
        location_label: newNodeLoc.trim(),
        profile: newNodeProfile,
      });
      setNewNodeId("");
      setNewNodeName("");
      setNewNodeLoc("");
      await onNodesUpdated();
      setFeedback("Provisioned new monitoring node.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to provision node");
    }
  };

  const handleSaveWebhook = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    try {
      const saved = await api.updateWebhookConfig(webhook);
      setWebhook(saved);
      setFeedback("Saved outbound alert webhook settings.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save webhook");
    }
  };

  const handleTestWebhook = async () => {
    setError(null);
    setFeedback(null);
    try {
      const res = await api.testWebhookDirect(webhook.url, webhook.format);
      if (res.delivered) {
        setFeedback(`Test ${res.format} notification delivered (${res.detail}).`);
      } else {
        setError(`Webhook not delivered: ${res.detail}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to test webhook");
    }
  };

  const handleSaveGmail = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    try {
      const saved = await api.updateGmailConfig(gmailCfg);
      setGmailCfg(saved);
      setFeedback("Saved Gmail hazard alert recipient settings.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save Gmail settings");
    }
  };

  const handleTestGmail = async (kind: "hazard" | "shift_summary") => {
    setError(null);
    setFeedback(null);
    try {
      const res = await api.testGmail(gmailCfg.recipients, kind);
      if (res.delivered) {
        setFeedback(`Gmail test delivered (${res.detail}).`);
      } else {
        setError(`${res.detail}${res.setup_instructions ? ` — ${res.setup_instructions}` : ""}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to test Gmail delivery");
    }
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    try {
      await api.createUser({
        username: newUsername.trim(),
        full_name: newFullName.trim(),
        password: newPassword,
        role: newRole,
      });
      setNewUsername("");
      setNewFullName("");
      setNewPassword("");
      const updated = await api.listUsers();
      setUsers(updated);
      setFeedback("Created new user account.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create user");
    }
  };

  return (
    <div className="space-y-6">
      {feedback && (
        <div className="animate-safe-pulse p-3 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-500 font-medium">
          {feedback}
        </div>
      )}
      {error && (
        <div key={error} className="animate-error-shake p-3 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-500 font-medium">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {nodes.map((node) => (
          <div
            key={node.node_id}
            className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4"
          >
            <div>
              <h3 className="text-base font-bold mb-1">{node.name}</h3>
              <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
                ID: <code className="font-mono">{node.node_id}</code> • {node.location_label}
              </p>
            </div>

            <div className="space-y-2">
              {Object.entries(node.sensors).map(([sensorKey, st]) => (
                <div
                  key={sensorKey}
                  className="flex items-center justify-between px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#1E293B]/60 text-xs"
                >
                  <span className="font-mono font-semibold">{sensorKey}</span>
                  <button
                    disabled={!canEditNodes}
                    onClick={() => toggleSensor(node.node_id, sensorKey, st)}
                    className={`px-2.5 py-1 rounded font-semibold disabled:opacity-50 ${
                      st === "ACTIVE"
                        ? "bg-emerald-500/15 text-emerald-500 border border-emerald-500/30"
                        : "bg-slate-500/20 text-[#334155] dark:text-[#CBD5E1] border border-slate-500/30"
                    }`}
                  >
                    {st}
                  </button>
                </div>
              ))}
            </div>

            <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold">ML & Alert Thresholds</span>
                {canEditNodes && (
                  <button
                    disabled={savingThresholdNode === node.node_id}
                    onClick={() => saveThresholds(node.node_id)}
                    className="px-3 py-1 rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold"
                  >
                    {savingThresholdNode === node.node_id ? "Saving..." : "Save Thresholds"}
                  </button>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {[
                  ["warning_zscore", "Warning Z-Score (σ)"],
                  ["critical_zscore", "Critical Z-Score (σ)"],
                  ["warning_anomaly_score", "Warning Anomaly (0-100)"],
                  ["critical_anomaly_score", "Critical Anomaly (0-100)"],
                ].map(([key, label]) => (
                  <label key={key} className="block">
                    <span className="text-[11px] text-[#334155] dark:text-[#CBD5E1]">{label}</span>
                    <input
                      type="number"
                      min="0.1"
                      max="100"
                      step="0.5"
                      disabled={!canEditNodes}
                      value={thresholdDrafts[node.node_id]?.[key] ?? node.thresholds[key] ?? 0}
                      onChange={(e) =>
                        setThresholdDrafts((prev) => ({
                          ...prev,
                          [node.node_id]: {
                            ...(prev[node.node_id] ?? {}),
                            [key]: Number(e.target.value),
                          },
                        }))
                      }
                      className="mt-1 w-full px-2.5 py-1.5 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] font-mono"
                    />
                  </label>
                ))}
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Live Surface Weather Barometric Correlation & Offline Safety Exports */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="royal-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Cloud className="w-4 h-4 text-amber-400" />
              <h3 className="text-base font-bold">Surface Weather &amp; Barometric Methane Risk</h3>
            </div>
            <button
              type="button"
              disabled={weatherLoading}
              onClick={() => void refreshWeather()}
              className="royal-btn inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-[#1E293B]"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${weatherLoading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>

          {surfaceWeather ? (
            <div className="space-y-2.5 text-xs">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                <div className="p-2.5 rounded-lg royal-surface-elevated">
                  <div className="text-[#334155] dark:text-[#CBD5E1]">Pressure</div>
                  <div className="font-mono font-bold tabular-nums text-sm">
                    {surfaceWeather.surface_pressure_hpa.toFixed(1)} hPa
                  </div>
                </div>
                <div className="p-2.5 rounded-lg royal-surface-elevated">
                  <div className="text-[#334155] dark:text-[#CBD5E1]">Surface Temp</div>
                  <div className="font-mono font-bold tabular-nums text-sm">
                    {surfaceWeather.temperature_c.toFixed(1)}°C
                  </div>
                </div>
                <div className="p-2.5 rounded-lg royal-surface-elevated">
                  <div className="text-[#334155] dark:text-[#CBD5E1]">Rainfall</div>
                  <div className="font-mono font-bold tabular-nums text-sm">
                    {surfaceWeather.rainfall_mm.toFixed(1)} mm
                  </div>
                </div>
                <div className="p-2.5 rounded-lg royal-surface-elevated">
                  <div className="text-[#334155] dark:text-[#CBD5E1]">CH4 Outgassing</div>
                  <div
                    className={`font-bold text-sm ${
                      surfaceWeather.methane_outgassing_risk === "ELEVATED"
                        ? "text-rose-500"
                        : surfaceWeather.methane_outgassing_risk === "MODERATE"
                          ? "text-amber-400"
                          : "text-emerald-500"
                    }`}
                  >
                    {surfaceWeather.methane_outgassing_risk}
                  </div>
                </div>
              </div>
              <p className="text-slate-600 dark:text-slate-300">{surfaceWeather.advisory}</p>
              <div className="text-[11px] font-mono text-[#334155] dark:text-[#CBD5E1]">
                Source: {surfaceWeather.source} • ΔP={surfaceWeather.barometric_drop_hpa} hPa
              </div>
            </div>
          ) : (
            <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">Fetching surface barometric weather...</p>
          )}
        </div>

        <div className="royal-card p-5 space-y-3 flex flex-col justify-between">
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <Download className="w-4 h-4 text-violet-400" />
              <h3 className="text-base font-bold">Offline Safety Audit &amp; Telemetry Exports</h3>
            </div>
            <p className="text-xs text-[#334155] dark:text-[#E2E8F0]">
              Stream raw sensor logs directly from `/api/v1/telemetry/export` for compliance audits,
              offline Python retraining (`--csv`), or shift archive verification.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 pt-2">
            <button
              type="button"
              onClick={() => void api.downloadTelemetryExport("csv")}
              className="royal-btn inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#FBBF24] hover:bg-[#F59E0B] text-[#090D16] text-xs font-bold"
            >
              <Download className="w-3.5 h-3.5" />
              Download Telemetry CSV
            </button>
            <button
              type="button"
              onClick={() => void api.downloadTelemetryExport("json")}
              className="royal-btn inline-flex items-center gap-1.5 px-4 py-2 rounded-lg border border-[#CBD5E1] dark:border-slate-600 bg-white dark:bg-[#162033] text-[#090D16] dark:text-white hover:bg-slate-100 dark:hover:bg-slate-700 text-xs font-semibold"
            >
              <Download className="w-3.5 h-3.5 text-amber-600 dark:text-[#FBBF24]" />
              Download Telemetry JSON
            </button>
          </div>
        </div>
      </div>

      {canEditNodes && (
        <div className="royal-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Mail className="w-4 h-4 text-amber-400" />
              <h3 className="text-base font-bold">Gmail Hazard Alerts &amp; Shift Email Dispatch</h3>
            </div>
            <span
              className={`px-2 py-0.5 rounded text-[11px] font-mono font-semibold ${
                gmailCfg.smtp_configured
                  ? "bg-emerald-500/15 text-emerald-500 border border-emerald-500/30"
                  : "bg-amber-500/15 text-amber-400 border border-amber-500/30"
              }`}
            >
              {gmailCfg.smtp_configured ? "GMAIL SMTP / OAUTH READY" : "SMTP CREDENTIALS NOT SET"}
            </span>
          </div>
          <p className="text-xs text-[#334155] dark:text-[#E2E8F0]">
            Automatically dispatch cooldown-throttled HTML hazard emails when risk enters CRITICAL.
            Configure <code className="font-mono">GMAIL_SENDER</code> &amp;{" "}
            <code className="font-mono">GMAIL_APP_PASSWORD</code> (or <code className="font-mono">GMAIL_TOKEN_JSON</code>) in backend <code className="font-mono">.env</code>.
          </p>

          <form onSubmit={handleSaveGmail} className="grid grid-cols-1 md:grid-cols-4 gap-2 text-xs">
            <label className="flex items-center gap-2 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]">
              <input
                type="checkbox"
                checked={gmailCfg.enabled}
                onChange={(e) => setGmailCfg((g) => ({ ...g, enabled: e.target.checked }))}
              />
              <span>Enable Gmail Alerts</span>
            </label>
            <input
              type="text"
              placeholder="safety.chief@gmail.com, engineer@gmail.com"
              value={gmailCfg.recipients}
              onChange={(e) => setGmailCfg((g) => ({ ...g, recipients: e.target.value }))}
              className="md:col-span-2 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <select
              value={gmailCfg.min_severity}
              onChange={(e) =>
                setGmailCfg((g) => ({
                  ...g,
                  min_severity: e.target.value as GmailAlertConfig["min_severity"],
                }))
              }
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            >
              <option value="CRITICAL">Critical Only</option>
              <option value="WARNING">Warning &amp; Critical</option>
            </select>

            <div className="md:col-span-4 flex flex-wrap gap-2 pt-1">
              <button
                type="submit"
                className="royal-btn px-4 py-2 rounded-lg bg-[#FBBF24] hover:bg-[#F59E0B] text-[#090D16] font-bold"
              >
                Save Gmail Recipients
              </button>
              <button
                type="button"
                onClick={() => void handleTestGmail("hazard")}
                className="royal-btn px-4 py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-[#1E293B] font-semibold"
              >
                Test Gmail Hazard Alert
              </button>
              <button
                type="button"
                onClick={() => void handleTestGmail("shift_summary")}
                className="royal-btn px-4 py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-[#1E293B] font-semibold"
              >
                Send Shift Summary Email
              </button>
            </div>
          </form>
        </div>
      )}

      {canEditNodes && (
        <div className="royal-card p-5 space-y-4">
          <div className="flex items-center gap-2">
            <BellRing className="w-4 h-4 text-amber-500" />
            <h3 className="text-base font-bold">Mobile Push &amp; Webhook Alerts (ntfy.sh / Slack / Discord / Teams)</h3>
          </div>
          <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
            Optional phone alerts can use{" "}
            <code className="font-mono">https://ntfy.sh/your-mine-topic</code>, Slack, Discord,
            Microsoft Teams, or a custom HTTP webhook. CRITICAL alerts forward automatically to active webhooks.
          </p>

          <form onSubmit={handleSaveWebhook} className="grid grid-cols-1 md:grid-cols-5 gap-2 text-xs">
            <label className="flex items-center gap-2 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]">
              <input
                type="checkbox"
                checked={webhook.enabled}
                onChange={(e) => setWebhook((w) => ({ ...w, enabled: e.target.checked }))}
              />
              <span>Enable Alerts</span>
            </label>
            <input
              type="url"
              placeholder="https://ntfy.sh/core-cutters-alerts"
              value={webhook.url}
              onChange={(e) => setWebhook((w) => ({ ...w, url: e.target.value }))}
              className="md:col-span-2 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <select
              value={webhook.format}
              onChange={(e) =>
                setWebhook((w) => ({
                  ...w,
                  format: e.target.value as WebhookConfig["format"],
                }))
              }
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            >
              <option value="ntfy">ntfy.sh Push</option>
              <option value="slack">Slack Webhook</option>
              <option value="discord">Discord Webhook</option>
              <option value="teams">Microsoft Teams Webhook</option>
              <option value="json">Custom JSON</option>
            </select>
            <select
              value={webhook.min_severity}
              onChange={(e) =>
                setWebhook((w) => ({
                  ...w,
                  min_severity: e.target.value as WebhookConfig["min_severity"],
                }))
              }
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            >
              <option value="WARNING">Warning &amp; Critical</option>
              <option value="CRITICAL">Critical Only</option>
            </select>

            <div className="md:col-span-5 flex flex-wrap gap-2 pt-1">
              {isAdmin && (
                <button
                  type="submit"
                  className="royal-btn px-4 py-2 rounded-lg bg-[#FBBF24] hover:bg-[#F59E0B] text-[#090D16] font-bold"
                >
                  Save Webhook
                </button>
              )}
              <button
                type="button"
                onClick={handleTestWebhook}
                className="royal-btn px-4 py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-[#1E293B] font-semibold"
              >
                Send Test Notification
              </button>
            </div>
          </form>
        </div>
      )}

      {isAdmin && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
          <div className="flex items-center gap-2">
            <PlusCircle className="w-4 h-4 text-indigo-500" />
            <h3 className="text-base font-bold">Provision New Monitoring Node (Multi-Site Scaling)</h3>
          </div>
          <form onSubmit={handleProvisionNode} className="grid grid-cols-1 sm:grid-cols-5 gap-2 text-xs">
            <input
              required
              placeholder="Node ID (e.g. node_3)"
              value={newNodeId}
              onChange={(e) => setNewNodeId(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] font-mono"
            />
            <input
              required
              placeholder="Node Display Name"
              value={newNodeName}
              onChange={(e) => setNewNodeName(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <input
              required
              placeholder="Mine Section / Location"
              value={newNodeLoc}
              onChange={(e) => setNewNodeLoc(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <select
              value={newNodeProfile}
              onChange={(e) =>
                setNewNodeProfile(
                  e.target.value as "structural_gas" | "environmental_gas" | "wearable_hri"
                )
              }
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            >
              <option value="structural_gas">Full Structural + Gas</option>
              <option value="environmental_gas">Environmental + Gas</option>
              <option value="wearable_hri">Smart Helmet / Vest HRI</option>
            </select>
            <button
              type="submit"
              className="px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold"
            >
              Provision Node
            </button>
          </form>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-2">
          <div className="flex items-center gap-2 font-bold text-sm">
            <Cloud className="w-4 h-4 text-indigo-500" />
            <span>Share with Client/Friend & Cloud Deployment</span>
          </div>
          <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
            <strong>Production hardware mode:</strong> Run with{" "}
            <code className="font-mono">SIM_ENABLED_ON_START=false</code> and provision dedicated
            site <code className="font-mono">X-Device-Key</code> credentials per Raspberry Pi 5 / ESP32 node.
            See <code className="font-mono">REAL_HARDWARE_SETUP.md</code>.
          </p>
          <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
            <strong>Cloud hosting:</strong> Deploy the{" "}
            <code className="font-mono">Dockerfile</code> with persistent storage and production
            secrets. See <code className="font-mono">docs/CLOUD_DEPLOYMENT.md</code>.
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-2">
          <div className="flex items-center gap-2 font-bold text-sm">
            <Smartphone className="w-4 h-4 text-emerald-500" />
            <span>Mobile-Responsive Website</span>
          </div>
          <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
            Open the secure website link in a phone browser. The layout adapts to mobile screens.
          </p>
          <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
            This project currently provides a responsive website, not a PWA or installable Android
            APK. Share access by creating a separate Viewer account.
          </p>
        </div>
      </div>

      {isAdmin && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
          <h3 className="text-base font-bold">User & Role Management (Admin)</h3>

          <form onSubmit={handleCreateUser} className="grid grid-cols-1 sm:grid-cols-5 gap-2">
            <input
              required
              placeholder="Username"
              value={newUsername}
              onChange={(e) => setNewUsername(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] text-xs"
            />
            <input
              required
              placeholder="Full Name"
              value={newFullName}
              onChange={(e) => setNewFullName(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] text-xs"
            />
            <input
              required
              type="password"
              placeholder="Password (min 6 chars)"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] text-xs"
            />
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value as RoleType)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] text-xs"
            >
              <option value="viewer">Viewer</option>
              <option value="operator">Operator</option>
              <option value="admin">Admin</option>
            </select>
            <button
              type="submit"
              className="px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold"
            >
              Add User
            </button>
          </form>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#F1F5F9] dark:bg-[#162033] text-[#1E293B] dark:text-[#E2E8F0] uppercase">
                <tr>
                  <th className="px-3 py-2">Username</th>
                  <th className="px-3 py-2">Full Name</th>
                  <th className="px-3 py-2">Role</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="px-3 py-2 font-mono">{u.username}</td>
                    <td className="px-3 py-2">{u.full_name}</td>
                    <td className="px-3 py-2">
                      <select
                        aria-label={`Role for ${u.username}`}
                        value={(userDrafts[u.id] ?? u).role}
                        disabled={u.id === user?.id}
                        onChange={(e) =>
                          setUserDrafts((current) => ({
                            ...current,
                            [u.id]: {
                              ...(current[u.id] ?? { role: u.role, is_active: u.is_active }),
                              role: e.target.value as RoleType,
                            },
                          }))
                        }
                        className="px-2 py-1 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] uppercase font-semibold text-indigo-500"
                      >
                        <option value="admin">Admin</option>
                        <option value="operator">Operator</option>
                        <option value="viewer">Viewer</option>
                      </select>
                    </td>
                    <td className="px-3 py-2">
                      <label className="inline-flex items-center gap-2">
                        <input
                          type="checkbox"
                          checked={(userDrafts[u.id] ?? u).is_active}
                          disabled={u.id === user?.id}
                          onChange={(e) =>
                            setUserDrafts((current) => ({
                              ...current,
                              [u.id]: {
                                ...(current[u.id] ?? { role: u.role, is_active: u.is_active }),
                                is_active: e.target.checked,
                              },
                            }))
                          }
                        />
                        {(userDrafts[u.id] ?? u).is_active ? "Active" : "Disabled"}
                      </label>
                    </td>
                    <td className="px-3 py-2">
                      <button
                        type="button"
                        disabled={
                          savingUserId === u.id ||
                          ((userDrafts[u.id] ?? u).role === u.role &&
                            (userDrafts[u.id] ?? u).is_active === u.is_active)
                        }
                        onClick={() => saveUser(u)}
                        className="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-semibold"
                      >
                        {savingUserId === u.id ? "Saving..." : "Save"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
