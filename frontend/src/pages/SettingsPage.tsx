import React, { useEffect, useState } from "react";
import { BellRing, Cloud, PlusCircle, Smartphone } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type { NodeConfigItem, RoleType, User, WebhookConfig } from "../types";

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
  const [newNodeProfile, setNewNodeProfile] = useState<"structural_gas" | "environmental_gas">(
    "structural_gas"
  );

  const [webhook, setWebhook] = useState<WebhookConfig>({
    enabled: false,
    url: "",
    format: "ntfy",
    min_severity: "WARNING",
  });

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

  useEffect(() => {
    let cancelled = false;
    const loadSettings = async () => {
      try {
        const [loadedUsers, loadedWebhook] = await Promise.all([
          isAdmin ? api.listUsers() : Promise.resolve(null),
          canEditNodes ? api.getWebhookConfig() : Promise.resolve(null),
        ]);
        if (cancelled) return;
        if (loadedUsers) setUsers(loadedUsers);
        if (loadedWebhook) setWebhook(loadedWebhook);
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
      const res = await api.testWebhook();
      if (res.delivered) {
        setFeedback(`Test notification delivered (${res.detail}).`);
      } else {
        setError(`Webhook not delivered: ${res.detail}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to test webhook");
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
        <div className="p-3 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-500">
          {feedback}
        </div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs text-rose-500">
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
              <p className="text-xs text-slate-500">
                ID: <code className="font-mono">{node.node_id}</code> • {node.location_label}
              </p>
            </div>

            <div className="space-y-2">
              {Object.entries(node.sensors).map(([sensorKey, st]) => (
                <div
                  key={sensorKey}
                  className="flex items-center justify-between px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60 text-xs"
                >
                  <span className="font-mono font-semibold">{sensorKey}</span>
                  <button
                    disabled={!canEditNodes}
                    onClick={() => toggleSensor(node.node_id, sensorKey, st)}
                    className={`px-2.5 py-1 rounded font-semibold disabled:opacity-50 ${
                      st === "ACTIVE"
                        ? "bg-emerald-500/15 text-emerald-500 border border-emerald-500/30"
                        : "bg-slate-500/20 text-slate-400 border border-slate-500/30"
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
                    <span className="text-[11px] text-slate-500">{label}</span>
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
                      className="mt-1 w-full px-2.5 py-1.5 rounded border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 font-mono"
                    />
                  </label>
                ))}
              </div>
            </div>
          </div>
        ))}
      </div>

      {canEditNodes && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm space-y-4">
          <div className="flex items-center gap-2">
            <BellRing className="w-4 h-4 text-amber-500" />
            <h3 className="text-base font-bold">Mobile Push & Webhook Alerts (ntfy.sh / Slack / Discord)</h3>
          </div>
          <p className="text-xs text-slate-500">
            Optional phone alerts can use{" "}
            <code className="font-mono">https://ntfy.sh/your-mine-topic</code> (install ntfy app on
            Android/iOS), Slack, Discord, or a custom HTTP webhook. Alerts are sent to the configured
            third-party endpoint; check its privacy and pricing before enabling.
          </p>

          <form onSubmit={handleSaveWebhook} className="grid grid-cols-1 md:grid-cols-5 gap-2 text-xs">
            <label className="flex items-center gap-2 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950">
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
              className="md:col-span-2 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950"
            />
            <select
              value={webhook.format}
              onChange={(e) =>
                setWebhook((w) => ({
                  ...w,
                  format: e.target.value as WebhookConfig["format"],
                }))
              }
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950"
            >
              <option value="ntfy">ntfy.sh Push</option>
              <option value="slack">Slack Webhook</option>
              <option value="discord">Discord Webhook</option>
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
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950"
            >
              <option value="WARNING">Warning & Critical</option>
              <option value="CRITICAL">Critical Only</option>
            </select>

            <div className="md:col-span-5 flex flex-wrap gap-2 pt-1">
              {isAdmin && (
                <button
                  type="submit"
                  className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold"
                >
                  Save Webhook
                </button>
              )}
              <button
                type="button"
                onClick={handleTestWebhook}
                className="px-4 py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 font-semibold"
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
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 font-mono"
            />
            <input
              required
              placeholder="Node Display Name"
              value={newNodeName}
              onChange={(e) => setNewNodeName(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950"
            />
            <input
              required
              placeholder="Mine Section / Location"
              value={newNodeLoc}
              onChange={(e) => setNewNodeLoc(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950"
            />
            <select
              value={newNodeProfile}
              onChange={(e) =>
                setNewNodeProfile(e.target.value as "structural_gas" | "environmental_gas")
              }
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950"
            >
              <option value="structural_gas">Full Structural + Gas</option>
              <option value="environmental_gas">Environmental + Gas</option>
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
            <strong>Local demo:</strong> Do not expose the development server with a public tunnel;
            it uses demo accounts and simulated data.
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
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
            />
            <input
              required
              placeholder="Full Name"
              value={newFullName}
              onChange={(e) => setNewFullName(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
            />
            <input
              required
              type="password"
              placeholder="Password (min 6 chars)"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
            />
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value as RoleType)}
              className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-xs"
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
              <thead className="bg-slate-100 dark:bg-slate-950 text-slate-500 uppercase">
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
                        className="px-2 py-1 rounded border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 uppercase font-semibold text-indigo-500"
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
