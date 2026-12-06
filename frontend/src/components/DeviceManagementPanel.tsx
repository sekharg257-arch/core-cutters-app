import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { HoldConfirmButton } from "./HoldConfirmButton";
import type {
  DeviceApiKeyItem,
  DeviceStatusItem,
  GatewayItem,
  NodeConfigItem,
  SiteItem,
} from "../types";

function stateStyle(state: string): string {
  return state === "ONLINE"
    ? "text-emerald-500"
    : state === "OFFLINE"
      ? "text-rose-500"
      : "text-[#334155] dark:text-[#CBD5E1]";
}

export function DeviceManagementPanel() {
  const { user } = useAuth();
  const [gateways, setGateways] = useState<GatewayItem[]>([]);
  const [devices, setDevices] = useState<DeviceStatusItem[]>([]);
  const [nodes, setNodes] = useState<NodeConfigItem[]>([]);
  const [sites, setSites] = useState<SiteItem[]>([]);
  const [apiKeys, setApiKeys] = useState<DeviceApiKeyItem[]>([]);
  const [gatewayId, setGatewayId] = useState("");
  const [siteId, setSiteId] = useState("");
  const [keyName, setKeyName] = useState("");
  const [keySiteId, setKeySiteId] = useState("");
  const [oneTimeDeviceKey, setOneTimeDeviceKey] = useState("");
  const [selectedGateway, setSelectedGateway] = useState("");
  const [selectedNode, setSelectedNode] = useState("");
  const [oneTimeKey, setOneTimeKey] = useState("");
  const [commands, setCommands] = useState<
    { id: number; node_id: string; command: string; status: string; issued_by: string; created_at: string }[]
  >([]);
  const [cmdNodeId, setCmdNodeId] = useState("node_1");
  const [confirmCutoffOpen, setConfirmCutoffOpen] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const canManageCalibration = user?.role === "admin" || user?.role === "operator";

  const refresh = useCallback(async () => {
    const [gatewayRows, deviceRows, nodeRows, siteRows, keyRows, cmdRows] = await Promise.all([
      api.listGateways(),
      api.listDeviceStatus(),
      api.listNodes(),
      api.listSites(),
      user?.role === "admin" || user?.role === "operator"
        ? api.listDeviceApiKeys()
        : Promise.resolve([] as DeviceApiKeyItem[]),
      api.listDownlinkCommands(12).catch(() => []),
    ]);
    setGateways(gatewayRows);
    setDevices(deviceRows);
    setNodes(nodeRows);
    setSites(siteRows);
    setCommands(cmdRows);
    setApiKeys(keyRows);
    setSiteId((current) => current || String(siteRows[0]?.id ?? ""));
    setKeySiteId((current) => current || String(siteRows[0]?.id ?? ""));
    setSelectedGateway((current) => current || gatewayRows.find((item) => item.active)?.gateway_id || "");
    setSelectedNode((current) =>
      current || nodeRows.find((item) => !deviceRows.some((device) => device.node_id === item.node_id))?.node_id || ""
    );
  }, [user?.role]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        await refresh();
        if (active) setError("");
      } catch (reason) {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load device status.");
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 15_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [refresh]);

  const availableNodes = useMemo(
    () => nodes.filter((node) => !devices.some((device) => device.node_id === node.node_id)),
    [devices, nodes]
  );

  const createGateway = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setOneTimeKey("");
    try {
      const created = await api.registerGateway(gatewayId.trim(), Number(siteId));
      setOneTimeKey(created.cloud_key);
      setGatewayId("");
      await refresh();
      setSelectedGateway(created.gateway_id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Gateway registration failed.");
    } finally {
      setBusy(false);
    }
  };

  const attachNode = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.attachDevice(selectedNode, selectedGateway);
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Node registration failed.");
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (gateway: GatewayItem) => {
    if (!window.confirm(`Revoke ${gateway.gateway_id} and disable its attached nodes? Telemetry history is retained.`)) {
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.revokeGateway(gateway.gateway_id);
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Gateway revocation failed.");
    } finally {
      setBusy(false);
    }
  };

  const createApiKey = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setFeedback("");
    setOneTimeDeviceKey("");
    try {
      const created = await api.createDeviceApiKey(keyName.trim(), Number(keySiteId));
      setOneTimeDeviceKey(created.api_key);
      setKeyName("");
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Failed to create device API key.");
    } finally {
      setBusy(false);
    }
  };

  const revokeApiKey = async (keyId: number) => {
    setBusy(true);
    setError("");
    try {
      await api.revokeDeviceApiKey(keyId);
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Failed to revoke device API key.");
    } finally {
      setBusy(false);
    }
  };

  const zeroCalibrate = async (nodeId: string) => {
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      await api.calibrateNode(nodeId, { auto_zero_from_latest: true });
      await refresh();
      setFeedback(`Stored zero/tare baseline calibration for ${nodeId}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Node calibration failed.");
    } finally {
      setBusy(false);
    }
  };

  const resetCalibration = async (nodeId: string) => {
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      await api.resetNodeCalibration(nodeId);
      await refresh();
      setFeedback(`Cleared calibration offsets for ${nodeId}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Failed to reset calibration.");
    } finally {
      setBusy(false);
    }
  };

  const sendCommand = async (command: string) => {
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      const res = await api.issueDownlinkCommand(cmdNodeId, command);
      await refresh();
      setFeedback(`Queued downlink command #${res.id}: ${res.command} -> ${res.node_id} (${res.status}).`);
      setConfirmCutoffOpen(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Failed to send downlink command.");
    } finally {
      setBusy(false);
    }
  };

  const safeResetAllRelays = async () => {
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      await api.issueDownlinkCommand(cmdNodeId, "EXHAUST_FAN_OFF");
      await api.issueDownlinkCommand(cmdNodeId, "EVAC_STROBE_OFF");
      await refresh();
      setFeedback(`Safe-state reset queued for ${cmdNodeId}: EXHAUST_FAN_OFF & EVAC_STROBE_OFF.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Failed to queue safe-state reset.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="royal-card p-5 space-y-4">
      <header>
        <h2 className="text-base font-bold">Hardware gateways, calibration & API keys</h2>
        <p className="text-xs text-[#334155] dark:text-[#CBD5E1] mt-1">
          Device status is based on authenticated gateway heartbeats and received hardware packets. Simulation is shown separately.
        </p>
      </header>

      {feedback && (
        <div className="animate-safe-pulse rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-500 font-medium">
          {feedback}
        </div>
      )}

      {error && (
        <div key={error} role="alert" className="animate-error-shake rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-600 font-medium">
          {error}
        </div>
      )}

      {oneTimeKey && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3">
          <p className="text-sm font-semibold text-amber-700 dark:text-amber-300">Gateway key — copy it now</p>
          <p className="text-xs text-slate-600 dark:text-slate-300 mt-1">
            Store this secret in the Raspberry Pi gateway environment file. It will not be shown again.
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code className="break-all text-xs">{oneTimeKey}</code>
            <button
              type="button"
              onClick={() => navigator.clipboard.writeText(oneTimeKey).catch(() => setError("Clipboard access was denied; copy the key manually."))}
              className="rounded border border-amber-600/30 px-2 py-1 text-xs"
            >
              Copy key
            </button>
            <button type="button" onClick={() => setOneTimeKey("")} className="rounded border px-2 py-1 text-xs">
              Hide
            </button>
          </div>
        </div>
      )}

      {user?.role === "admin" && (
        <div className="grid gap-4 lg:grid-cols-2">
          <form onSubmit={createGateway} className="space-y-2 rounded-lg border border-slate-200 dark:border-slate-800 p-3">
            <h3 className="text-sm font-semibold">Register Raspberry Pi gateway</h3>
            <label className="block text-xs text-[#334155] dark:text-[#CBD5E1]">
              Gateway ID
              <input
                required
                minLength={2}
                maxLength={64}
                pattern="[A-Za-z0-9_-]+"
                value={gatewayId}
                onChange={(event) => setGatewayId(event.target.value)}
                className="mt-1 w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5 text-sm"
              />
            </label>
            <label className="block text-xs text-[#334155] dark:text-[#CBD5E1]">
              Site
              <select
                required
                value={siteId}
                onChange={(event) => setSiteId(event.target.value)}
                className="mt-1 w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5 text-sm"
              >
                {sites.map((site) => <option key={site.id} value={site.id}>{site.name}</option>)}
              </select>
            </label>
            <button disabled={busy || !siteId} className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50">
              Create gateway
            </button>
          </form>

          <form onSubmit={attachNode} className="space-y-2 rounded-lg border border-slate-200 dark:border-slate-800 p-3">
            <h3 className="text-sm font-semibold">Attach provisioned node</h3>
            <label className="block text-xs text-[#334155] dark:text-[#CBD5E1]">
              Active gateway
              <select
                required
                value={selectedGateway}
                onChange={(event) => setSelectedGateway(event.target.value)}
                className="mt-1 w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5 text-sm"
              >
                {gateways.filter((gateway) => gateway.active).map((gateway) => (
                  <option key={gateway.gateway_id} value={gateway.gateway_id}>{gateway.gateway_id}</option>
                ))}
              </select>
            </label>
            <label className="block text-xs text-[#334155] dark:text-[#CBD5E1]">
              Unattached node
              <select
                required
                value={selectedNode}
                onChange={(event) => setSelectedNode(event.target.value)}
                className="mt-1 w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5 text-sm"
              >
                {availableNodes.map((node) => <option key={node.node_id} value={node.node_id}>{node.name}</option>)}
              </select>
            </label>
            <button disabled={busy || !selectedGateway || !selectedNode} className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50">
              Attach node
            </button>
          </form>
        </div>
      )}

      {gateways.length === 0 ? (
        <p className="text-sm text-[#334155] dark:text-[#CBD5E1]">No hardware gateways are registered for this organization.</p>
      ) : (
        <div className="space-y-3">
          {gateways.map((gateway) => {
            const gatewayDevices = devices.filter((device) => device.gateway_id === gateway.gateway_id);
            return (
              <div key={gateway.gateway_id} className="rounded-lg border border-slate-200 dark:border-slate-800 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold">{gateway.gateway_id}</p>
                    <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
                      Gateway <strong className={stateStyle(gateway.status)}>{gateway.status}</strong>
                      {" · "}Health {gateway.health_status}
                      {" · "}Last heartbeat: {gateway.last_seen_at ? new Date(gateway.last_seen_at).toLocaleString() : "Never"}
                    </p>
                  </div>
                  {user?.role === "admin" && gateway.active && (
                    <button type="button" disabled={busy} onClick={() => void revoke(gateway)} className="rounded border border-rose-500/40 px-2 py-1 text-xs text-rose-500 disabled:opacity-50">
                      Revoke gateway
                    </button>
                  )}
                </div>
                {gatewayDevices.length === 0 ? (
                  <p className="mt-2 text-xs text-[#334155] dark:text-[#CBD5E1]">No node attached.</p>
                ) : (
                  <ul className="mt-2 divide-y divide-slate-200 dark:divide-slate-800">
                    {gatewayDevices.map((device) => (
                      <li key={device.node_id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
                        <span className="font-medium">{device.node_id}</span>
                        <span>
                          Node <strong className={stateStyle(device.status)}>{device.status}</strong>
                          {" · "}Last packet: {device.last_seen_at ? new Date(device.last_seen_at).toLocaleString() : "Never"}
                          {" · "}Last heartbeat: {device.last_heartbeat_at ? new Date(device.last_heartbeat_at).toLocaleString() : "Never"}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            );
          })}
        </div>
      )}

      {nodes.length > 0 && (
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 space-y-2">
          <h3 className="text-sm font-semibold">Node Sensor Calibration (Zero / Tare Baselines)</h3>
          <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
            Captures load-cell tare, roof ultrasonic distance baseline, and clean-air gas ADC offsets from the latest reading and applies them during telemetry preprocessing.
          </p>
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {nodes.map((node) => {
              const cal = node.calibration ?? {};
              const hasCal =
                cal.hx711_tare !== undefined ||
                cal.distance_baseline_cm !== undefined ||
                cal.mq4_baseline_adc !== undefined ||
                cal.mq135_baseline_adc !== undefined ||
                cal.mq2_baseline_adc !== undefined;
              return (
                <div key={node.node_id} className="py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <span className="font-semibold">{node.name}</span>{" "}
                    <code className="font-mono text-[#334155] dark:text-[#CBD5E1]">({node.node_id})</code>
                    <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1] font-mono mt-0.5">
                      {hasCal
                        ? `Tare=${cal.hx711_tare ?? "—"} · Dist=${cal.distance_baseline_cm ?? "—"}cm · MQ4=${cal.mq4_baseline_adc ?? "—"} · MQ135=${cal.mq135_baseline_adc ?? "—"} · MQ2=${cal.mq2_baseline_adc ?? "—"}`
                        : "Uncalibrated (raw sensor units)"}
                    </div>
                  </div>
                  {canManageCalibration && (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void zeroCalibrate(node.node_id)}
                        className="rounded bg-indigo-600 hover:bg-indigo-500 px-2.5 py-1 text-xs font-semibold text-white disabled:opacity-50"
                      >
                        Zero / Calibrate Node
                      </button>
                      {hasCal && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void resetCalibration(node.node_id)}
                          className="rounded border border-slate-300 dark:border-slate-700 px-2.5 py-1 text-xs disabled:opacity-50"
                        >
                          Reset
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {canManageCalibration && (
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold">Emergency Actuation & Relay Downlink (Raspberry Pi 5)</h3>
              <p className="text-xs text-[#334155] dark:text-[#CBD5E1]">
                Queue verified hardware commands polled via X-Device-Key with automatic relay acknowledgment.
              </p>
            </div>
            <select
              value={cmdNodeId}
              onChange={(e) => setCmdNodeId(e.target.value)}
              className="rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1 text-xs"
            >
              {(nodes.length > 0 ? nodes : [{ node_id: "node_1", name: "Node 1" } as NodeConfigItem]).map((n) => (
                <option key={n.node_id} value={n.node_id}>
                  {n.node_id} ({n.name})
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <HoldConfirmButton
              disabled={busy}
              holdDurationMs={1500}
              onConfirm={() => sendCommand("EXHAUST_FAN_ON")}
              label="Hold 1.5s: Exhaust Fan ON"
              className="rounded bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-white"
            />
            <HoldConfirmButton
              disabled={busy}
              holdDurationMs={1500}
              onConfirm={() => sendCommand("EXHAUST_FAN_OFF")}
              label="Hold 1.5s: Exhaust Fan OFF"
              className="rounded border border-slate-300 dark:border-slate-700 px-3 py-1.5 text-xs font-semibold"
            />
            <HoldConfirmButton
              disabled={busy}
              holdDurationMs={1500}
              onConfirm={() => sendCommand("EVAC_STROBE_ON")}
              label="Hold 1.5s: Evacuate Strobe ON"
              className="rounded bg-amber-600 hover:bg-amber-500 px-3 py-1.5 text-xs font-semibold text-white"
            />
            <HoldConfirmButton
              disabled={busy}
              holdDurationMs={1500}
              onConfirm={() => sendCommand("BUZZER_TEST")}
              label="Hold 1.5s: Test Buzzer"
              className="rounded bg-violet-600 hover:bg-violet-500 px-3 py-1.5 text-xs font-semibold text-white"
            />
            <HoldConfirmButton
              disabled={busy}
              holdDurationMs={1500}
              onConfirm={() => setConfirmCutoffOpen(true)}
              label="Hold 1.5s: Power Cutoff"
              className="rounded bg-rose-600 hover:bg-rose-500 px-3 py-1.5 text-xs font-semibold text-white"
            />
            <HoldConfirmButton
              disabled={busy}
              holdDurationMs={1500}
              onConfirm={() => safeResetAllRelays()}
              label="Hold 1.5s: Reset Safe State"
              className="rounded border border-amber-500/50 bg-amber-500/10 hover:bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-500"
            />
          </div>

          {confirmCutoffOpen && (
            <div className="rounded-lg border border-rose-500/50 bg-rose-500/10 p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-rose-600 dark:text-rose-300">
                Confirm POWER_CUTOFF_RELAY on {cmdNodeId}? Non-intrinsic underground face power will be isolated.
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void sendCommand("POWER_CUTOFF_RELAY")}
                  className="rounded bg-rose-600 px-3 py-1 text-xs font-bold text-white"
                >
                  Confirm Cutoff
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmCutoffOpen(false)}
                  className="rounded border border-slate-400/40 px-2.5 py-1 text-xs"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {commands.length > 0 && (
            <div className="divide-y divide-slate-200 dark:divide-slate-800 text-xs">
              {commands.slice(0, 6).map((c) => (
                <div key={c.id} className="py-1.5 flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <strong className="font-mono">{c.command}</strong> on <code>{c.node_id}</code> · by {c.issued_by}
                  </span>
                  <span
                    className={
                      c.status === "ACKED"
                        ? "px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-500 font-semibold"
                        : "px-2 py-0.5 rounded bg-amber-500/15 text-amber-500 font-semibold"
                    }
                  >
                    {c.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {user?.role === "admin" && (
        <div className="rounded-lg border border-slate-200 dark:border-slate-800 p-3 space-y-3">
          <h3 className="text-sm font-semibold">Scoped Device API Keys (X-Device-Key)</h3>

          {oneTimeDeviceKey && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3">
              <p className="text-xs font-semibold text-amber-600 dark:text-amber-300">
                Device API Key — copy it now (shown once)
              </p>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <code className="break-all text-xs">{oneTimeDeviceKey}</code>
                <button
                  type="button"
                  onClick={() =>
                    navigator.clipboard
                      .writeText(oneTimeDeviceKey)
                      .catch(() => setError("Clipboard access denied."))
                  }
                  className="rounded border border-amber-600/30 px-2 py-0.5 text-xs"
                >
                  Copy
                </button>
                <button
                  type="button"
                  onClick={() => setOneTimeDeviceKey("")}
                  className="rounded border px-2 py-0.5 text-xs"
                >
                  Hide
                </button>
              </div>
            </div>
          )}

          <form onSubmit={createApiKey} className="flex flex-wrap items-end gap-2 text-xs">
            <label className="flex-1 min-w-[160px] text-[#334155] dark:text-[#CBD5E1]">
              Key Label
              <input
                required
                minLength={2}
                maxLength={120}
                placeholder="Pi5 Drift B Gateway"
                value={keyName}
                onChange={(e) => setKeyName(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5 text-xs"
              />
            </label>
            <label className="text-[#334155] dark:text-[#CBD5E1]">
              Scoped Site
              <select
                required
                value={keySiteId}
                onChange={(e) => setKeySiteId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5 text-xs"
              >
                {sites.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <button
              disabled={busy || !keySiteId}
              className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
            >
              Generate Device Key
            </button>
          </form>

          {apiKeys.length > 0 && (
            <ul className="divide-y divide-slate-200 dark:divide-slate-800 text-xs">
              {apiKeys.map((k) => (
                <li key={k.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold">{k.name}</span>{" "}
                    <code className="font-mono text-[#334155] dark:text-[#CBD5E1]">{k.key_prefix}…</code>{" "}
                    <span className="text-[#334155] dark:text-[#CBD5E1]">· Site #{k.site_id}</span>{" "}
                    <span className={k.is_active ? "text-emerald-500" : "text-rose-500"}>
                      · {k.is_active ? "Active" : "Revoked"}
                    </span>
                  </div>
                  {k.is_active && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void revokeApiKey(k.id)}
                      className="rounded border border-rose-500/40 px-2 py-0.5 text-xs text-rose-500"
                    >
                      Revoke
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
