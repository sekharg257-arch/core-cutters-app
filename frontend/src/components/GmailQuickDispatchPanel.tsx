import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Cpu,
  Inbox,
  Mail,
  RefreshCw,
  Send,
  ShieldCheck,
  Terminal,
  Zap,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import type {
  GmailInboxMessage,
  SecurityAuditReport,
  SystemTelemetryReport,
} from "../types";

export function GmailQuickDispatchPanel() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const canOperate = isAdmin || user?.role === "operator";

  const [inbox, setInbox] = useState<GmailInboxMessage[]>([]);
  const [inboxMode, setInboxMode] = useState("unconfigured");
  const [setupInstructions, setSetupInstructions] = useState<string | null>(null);
  const [inboxQuery, setInboxQuery] = useState("");
  const [loadingInbox, setLoadingInbox] = useState(false);

  const [sendTo, setSendTo] = useState("");
  const [sendSubj, setSendSubj] = useState("CORE CUTTERS Shift Hazard Summary");
  const [sendBody, setSendBody] = useState(
    "Routine safety check: Node 1 (Surface) & Node 2 (Underground) monitored."
  );

  const [squirtTitle, setSquirtTitle] = useState("Immediate Tunnel Evacuation Check");
  const [squirtMsg, setSquirtMsg] = useState(
    "Priority operator broadcast across Gmail, Telegram & registered Webhooks."
  );
  const [squirtSeverity, setSquirtSeverity] = useState<"WARNING" | "CRITICAL">("CRITICAL");
  const [squirtNode, setSquirtNode] = useState("node_1");

  const [cmdNode, setCmdNode] = useState("node_1");
  const [cmdName, setCmdName] = useState("PING");

  const [secAudit, setSecAudit] = useState<SecurityAuditReport | null>(null);
  const [sysTelem, setSysTelem] = useState<SystemTelemetryReport | null>(null);

  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refreshAll = useCallback(async () => {
    setLoadingInbox(true);
    try {
      const [inboxRes, sysRes, secRes] = await Promise.all([
        api.getGmailInbox(10, inboxQuery),
        api.getSystemTelemetry().catch(() => null),
        isAdmin ? api.getSecurityAudit().catch(() => null) : Promise.resolve(null),
      ]);
      setInbox(inboxRes.messages);
      setInboxMode(inboxRes.mode);
      setSetupInstructions(inboxRes.setup_instructions ?? null);
      if (sysRes) setSysTelem(sysRes);
      if (secRes) setSecAudit(secRes);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load Gmail & Ops panel");
    } finally {
      setLoadingInbox(false);
    }
  }, [inboxQuery, isAdmin]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  const handleSyncCommands = async () => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await api.syncGmailCommands();
      setFeedback(
        `Scanned ${res.scanned} messages (${res.mode}); logged ${res.commands_logged} ACK/STATUS/HAZARD entries to Audit Ledger (audit-log only — no hardware/alert actions executed from email).`
      );
      await refreshAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Command sync failed");
    } finally {
      setBusy(false);
    }
  };

  const handleSendGmail = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await api.sendGmail(sendTo.trim(), sendSubj.trim(), sendBody.trim());
      if (res.delivered) {
        setFeedback(`Email delivered (${res.detail}).`);
      } else {
        setFeedback(`${res.detail}${res.setup_instructions ? ` — ${res.setup_instructions}` : ""}`);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Gmail dispatch failed");
    } finally {
      setBusy(false);
    }
  };

  const handleSquirtAlert = async () => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await api.squirtAlert({
        title: squirtTitle.trim(),
        message: squirtMsg.trim(),
        severity: squirtSeverity,
        node_id: squirtNode,
      });
      const gMode = String((res.channels.gmail as { mode?: string })?.mode ?? "done");
      const tgOk = Boolean((res.channels.telegram as { delivered?: boolean })?.delivered);
      const whOk = Boolean((res.channels.webhook as { delivered?: boolean })?.delivered);
      setFeedback(
        `Squirt blast dispatched -> Gmail: ${gMode} | Telegram: ${tgOk ? "SENT" : "skipped/unconfigured"} | Webhook: ${whOk ? "SENT" : "skipped"}`
      );
      await refreshAll();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Squirt alert failed");
    } finally {
      setBusy(false);
    }
  };

  const handleNodeCmd = async () => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await api.queueOpsNodeCommand(cmdNode, cmdName, "Admin quick diagnostic");
      setFeedback(`Queued command #${res.id}: ${res.command} for ${res.node_id} (${res.status}).`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Node command failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {feedback && (
        <div className="animate-safe-pulse p-3 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-xs text-emerald-500 font-medium">
          {feedback}
        </div>
      )}
      {error && (
        <div key={error} className="animate-error-shake p-3 rounded-lg bg-rose-500/15 border border-rose-500/35 text-xs text-rose-500 font-medium">
          {error}
        </div>
      )}

      {/* Gmail Inbox Reader & Command Sync */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="royal-card p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Inbox className="w-4 h-4 text-amber-400" />
              <h3 className="text-base font-bold">Gmail Safety Inbox &amp; Command Sync</h3>
            </div>
            <span className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-violet-500/15 text-violet-300 border border-violet-500/30">
              {inboxMode.toUpperCase()}
            </span>
          </div>

          <div className="flex flex-wrap gap-2 text-xs">
            <input
              type="text"
              placeholder="Filter messages (ACK, STATUS, HAZARD)..."
              value={inboxQuery}
              onChange={(e) => setInboxQuery(e.target.value)}
              className="flex-1 min-w-[160px] px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
            />
            <button
              type="button"
              onClick={() => void refreshAll()}
              disabled={loadingInbox}
              className="royal-btn inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 font-semibold"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingInbox ? "animate-spin" : ""}`} />
              Refresh
            </button>
            {canOperate && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSyncCommands()}
                className="royal-btn inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#FBBF24] hover:bg-[#F59E0B] text-[#090D16] font-bold"
              >
                <Zap className="w-3.5 h-3.5" />
                Log Email Keywords (Audit Only)
              </button>
            )}
          </div>

          <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
            {inbox.length === 0 && (
              <div className="p-4 rounded-lg border border-dashed border-amber-500/40 bg-amber-500/5 text-xs space-y-1.5">
                <div className="font-bold text-amber-400">
                  {inboxMode === "unconfigured"
                    ? "Gmail Credentials Not Configured (configured: false)"
                    : "No Matching Inbox Messages Found"}
                </div>
                <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
                  {setupInstructions ??
                    "Set GMAIL_SENDER, GMAIL_APP_PASSWORD, ADMIN_ALERT_GMAIL, TELEGRAM_BOT_TOKEN, and TELEGRAM_CHAT_ID in backend/.env to enable real bidirectional Gmail & Telegram alert delivery."}
                </p>
              </div>
            )}
            {inbox.map((m) => (
              <div
                key={m.id}
                className="p-3 rounded-lg royal-surface-elevated text-xs space-y-1"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-slate-900 dark:text-slate-100">
                    {m.unread && (
                      <span className="inline-block w-2 h-2 rounded-full bg-amber-400 mr-1.5" />
                    )}
                    {m.subject}
                  </span>
                  <div className="flex flex-wrap gap-1">
                    {m.keywords.map((kw) => (
                      <span
                        key={kw}
                        className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-400 font-mono text-[10px] font-bold"
                      >
                        {kw}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="text-[11px] text-[#334155] dark:text-[#CBD5E1] font-mono">{m.sender}</div>
                <p className="text-slate-600 dark:text-slate-300">{m.snippet}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Outbound Gmail Composer + One-Click Squirt Multi-Channel Blast */}
        <div className="space-y-5">
          {canOperate && (
            <form onSubmit={handleSendGmail} className="royal-card p-5 space-y-3 text-xs">
              <div className="flex items-center gap-2">
                <Mail className="w-4 h-4 text-amber-400" />
                <h3 className="text-base font-bold">Sync &amp; Send Outbound Gmail</h3>
              </div>
              <input
                required
                type="email"
                placeholder="Recipient Gmail (e.g. mine.director@gmail.com)"
                value={sendTo}
                onChange={(e) => setSendTo(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
              />
              <input
                required
                placeholder="Subject"
                value={sendSubj}
                onChange={(e) => setSendSubj(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
              />
              <textarea
                required
                rows={2}
                value={sendBody}
                onChange={(e) => setSendBody(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
              />
              <button
                type="submit"
                disabled={busy}
                className="royal-btn inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#FBBF24] hover:bg-[#F59E0B] text-[#090D16] font-bold"
              >
                <Send className="w-3.5 h-3.5" />
                Send Gmail Report
              </button>
            </form>
          )}

          {canOperate && (
            <div className="royal-card p-5 space-y-3 text-xs border-rose-500/35">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Zap className="w-4 h-4 text-rose-500" />
                  <h3 className="text-base font-bold">One-Click &quot;Squirt&quot; Multi-Channel Blast</h3>
                </div>
                <span className="font-mono text-[10px] text-[#334155] dark:text-[#CBD5E1]">Gmail + Telegram + Webhook</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <input
                  value={squirtTitle}
                  onChange={(e) => setSquirtTitle(e.target.value)}
                  placeholder="Alert Title"
                  className="sm:col-span-2 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
                />
                <select
                  value={squirtSeverity}
                  onChange={(e) => setSquirtSeverity(e.target.value as "WARNING" | "CRITICAL")}
                  className="px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
                >
                  <option value="CRITICAL">CRITICAL</option>
                  <option value="WARNING">WARNING</option>
                </select>
              </div>
              <input
                value={squirtMsg}
                onChange={(e) => setSquirtMsg(e.target.value)}
                placeholder="Broadcast message"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B]"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  <select
                    value={squirtNode}
                    onChange={(e) => setSquirtNode(e.target.value)}
                    className="px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] font-mono"
                  >
                    <option value="node_1">node_1</option>
                    <option value="node_2">node_2</option>
                  </select>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSquirtAlert()}
                    className="royal-btn inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-rose-600 hover:bg-rose-500 text-white font-bold"
                  >
                    <Zap className="w-3.5 h-3.5" />
                    Squirt Alert Now
                  </button>
                </div>

                <div className="flex items-center gap-1.5">
                  <select
                    value={cmdNode}
                    onChange={(e) => setCmdNode(e.target.value)}
                    className="px-2 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] font-mono"
                  >
                    <option value="node_1">node_1</option>
                    <option value="node_2">node_2</option>
                  </select>
                  <select
                    value={cmdName}
                    onChange={(e) => setCmdName(e.target.value)}
                    className="px-2 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-[#1E293B] font-mono"
                  >
                    <option value="PING">PING</option>
                    <option value="BUZZER_TEST">BUZZER_TEST</option>
                    <option value="LED_TEST">LED_TEST</option>
                    <option value="CALIBRATE_ZERO">CALIBRATE_ZERO</option>
                    <option value="RESET_ALARM">RESET_ALARM</option>
                  </select>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleNodeCmd()}
                    className="royal-btn inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-400 font-semibold"
                  >
                    <Terminal className="w-3.5 h-3.5" />
                    Run Cmd
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Live Host Telemetry & Security Audit Posture */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {sysTelem && (
          <div className="royal-card p-5 space-y-3 text-xs">
            <div className="flex items-center gap-2">
              <Cpu className="w-4 h-4 text-violet-400" />
              <h3 className="text-base font-bold">Host &amp; SQLite WAL Telemetry</h3>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <div className="p-2.5 rounded-lg royal-surface-elevated">
                <div className="text-[#334155] dark:text-[#CBD5E1]">CPU Cores</div>
                <div className="font-mono font-bold text-sm tabular-nums">{sysTelem.host.cpu_count}</div>
              </div>
              <div className="p-2.5 rounded-lg royal-surface-elevated">
                <div className="text-[#334155] dark:text-[#CBD5E1]">RAM Used</div>
                <div className="font-mono font-bold text-sm tabular-nums">{sysTelem.host.ram_used_pct}%</div>
              </div>
              <div className="p-2.5 rounded-lg royal-surface-elevated">
                <div className="text-[#334155] dark:text-[#CBD5E1]">Disk Free</div>
                <div className="font-mono font-bold text-sm tabular-nums">{sysTelem.host.disk_free_gb} GB</div>
              </div>
              <div className="p-2.5 rounded-lg royal-surface-elevated">
                <div className="text-[#334155] dark:text-[#CBD5E1]">DB + WAL</div>
                <div className="font-mono font-bold text-sm tabular-nums">
                  {sysTelem.database.db_size_mb} / {sysTelem.database.wal_size_mb} MB
                </div>
              </div>
            </div>
            <div className="font-mono text-[11px] text-[#334155] dark:text-[#CBD5E1] tabular-nums">
              Rows — Telemetry: {sysTelem.database.rows.telemetry} • Alerts: {sysTelem.database.rows.alerts} •
              Audit: {sysTelem.database.rows.audit_logs} • Users: {sysTelem.database.rows.users}
            </div>
          </div>
        )}

        {secAudit && (
          <div className="royal-card p-5 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-500" />
                <h3 className="text-base font-bold">Security Audit &amp; Masked Secrets</h3>
              </div>
              <Activity className="w-4 h-4 text-amber-400" />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              {Object.entries(secAudit.env_checklist).map(([key, st]) => (
                <div key={key} className="p-2 rounded-lg royal-surface-elevated">
                  <div className="font-mono text-[10px] text-[#334155] dark:text-[#CBD5E1] truncate">{key}</div>
                  <div
                    className={`font-mono text-[11px] font-semibold ${
                      st.configured ? "text-emerald-500" : "text-amber-400"
                    }`}
                  >
                    {st.configured ? `SET (${st.preview})` : "UNSET"}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
