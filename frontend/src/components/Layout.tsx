import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bell,
  BookOpen,
  LogOut,
  Moon,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import type { AlertItem, FleetKpis, RoleType, WsConnectionState } from "../types";
import { SimBanner } from "./SimBanner";

export type NavTab = "overview" | "analytics" | "alerts" | "settings" | "knowledge" | "admin";

interface LayoutProps {
  activeTab: NavTab;
  onTabChange: (tab: NavTab) => void;
  openAlertsCount: number;
  kpis: FleetKpis | null;
  dataMode: "simulated" | "live" | "mixed" | "waiting";
  wsState: WsConnectionState;
  criticalNodes: string[];
  openCriticalAlerts: AlertItem[];
  onAcknowledgeCritical?: () => Promise<void>;
  children: React.ReactNode;
}

const WS_BADGE: Record<WsConnectionState, { label: string; dot: string; box: string }> = {
  LIVE_WS: {
    label: "LIVE (WS)",
    dot: "bg-emerald-500 animate-pulse",
    box: "border-emerald-500/30 bg-emerald-500/10 text-emerald-500",
  },
  RECONNECTING: {
    label: "RECONNECTING",
    dot: "bg-amber-500 animate-pulse",
    box: "border-amber-500/30 bg-amber-500/10 text-amber-500",
  },
  POLLING_FALLBACK: {
    label: "POLLING FALLBACK",
    dot: "bg-slate-400",
    box: "border-slate-400/30 bg-slate-500/10 text-slate-400",
  },
};

function playCriticalChime(ctxRef: React.MutableRefObject<AudioContext | null>): void {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    if (!ctxRef.current) {
      ctxRef.current = new AudioCtx();
    }
    const ctx = ctxRef.current;
    if (ctx.state === "suspended") {
      void ctx.resume();
    }
    const now = ctx.currentTime;
    const playTone = (freq: number, start: number, dur: number) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(freq, start);
      gain.gain.setValueAtTime(0.001, start);
      gain.gain.exponentialRampToValueAtTime(0.08, start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, start + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(start + dur);
    };
    playTone(880, now, 0.18);
    playTone(660, now + 0.22, 0.22);
  } catch {
    // Browser autoplay blocked or Web Audio unavailable
  }
}

type VoiceLang = "en-IN" | "hi-IN" | "te-IN" | "ta-IN";

const VOICE_CRITICAL_TEMPLATES: Record<VoiceLang, (nodes: string[]) => string> = {
  "en-IN": (nodes) =>
    `Critical mine hazard alert on ${nodes.join(", ") || "underground face"}. Follow green evacuation path to surface portal.`,
  "hi-IN": (nodes) =>
    `चेतावनी: ${nodes.join(", ") || "खदान क्षेत्र"} में गंभीर खतरा। कृपया सुरक्षित हरे मार्ग से बाहर निकलें।`,
  "te-IN": (nodes) =>
    `హెచ్చరిక: ${nodes.join(", ") || "గని ప్రాంతంలో"} అత్యవసర ప్రమాదం. ఆకుపచ్చ సురక్షిత మార్గం ద్వారా బయటకు వెళ్లండి.`,
  "ta-IN": (nodes) =>
    `எச்சரிக்கை: ${nodes.join(", ") || "சுரங்கப் பகுதியில்"} அவசர ஆபத்து. பச்சை வெளியேறும் பாதை வழியாக வெளியேறவும்.`,
};

function speakVoiceAlert(text: string, lang: VoiceLang): void {
  try {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utt = new SpeechSynthesisUtterance(text);
    utt.lang = lang;
    utt.rate = 0.98;
    window.speechSynthesis.speak(utt);
  } catch {
    // Web Speech API unavailable
  }
}

const ROLE_SUMMARY: Record<RoleType, { title: string; badge: string; desc: string }> = {
  viewer: {
    title: "Viewer Workspace (3 Links)",
    badge: "bg-slate-500/15 text-slate-300 border-slate-500/30",
    desc: "Read-only access: Live Overview, Analytics & CSV Exports, and Knowledge Hub. Hardware, simulator, and admin controls are restricted.",
  },
  operator: {
    title: "Operator Control Room (5 Links)",
    badge: "bg-amber-500/15 text-amber-400 border-amber-500/30",
    desc: "Operations access: Simulator scenarios, Alert acknowledgement/resolution, Sensor health toggles, Thresholds, and Knowledge Hub.",
  },
  admin: {
    title: "Administrator Console (6 Links)",
    badge: "bg-indigo-500/15 text-indigo-400 border-indigo-500/30",
    desc: "Full SaaS control: All Operations + Node provisioning, Webhooks, Multi-Site setup, 8-Char User ID/Password generator, and Audit Trail.",
  },
};

export function Layout({
  activeTab,
  onTabChange,
  openAlertsCount,
  kpis,
  dataMode,
  wsState,
  criticalNodes,
  openCriticalAlerts,
  onAcknowledgeCritical,
  children,
}: LayoutProps) {
  const { user, organization, logout } = useAuth();
  const { dark, toggleTheme } = useTheme();
  const role: RoleType = user?.role ?? "viewer";
  const [alarmMuted, setAlarmMuted] = useState(false);
  const [voiceLang, setVoiceLang] = useState<VoiceLang>("en-IN");
  const [acknowledging, setAcknowledging] = useState(false);
  const audioCtxRef = useRef<AudioContext | null>(null);

  const hasCritical = criticalNodes.length > 0 || openCriticalAlerts.length > 0;
  const criticalSignature = `${criticalNodes.join(",")}:${openCriticalAlerts.map((a) => a.id).join(",")}`;

  // Automatically unmute when a brand-new critical alert/node incident occurs
  useEffect(() => {
    if (hasCritical) {
      setAlarmMuted(false);
      const nodes = criticalNodes.length > 0 ? criticalNodes : openCriticalAlerts.map((a) => a.node_id);
      speakVoiceAlert(VOICE_CRITICAL_TEMPLATES[voiceLang](nodes), voiceLang);
    }
  }, [criticalSignature, hasCritical, voiceLang]);

  useEffect(() => {
    if (!hasCritical || alarmMuted) return;
    playCriticalChime(audioCtxRef);
    const id = window.setInterval(() => {
      playCriticalChime(audioCtxRef);
    }, 6000);
    return () => window.clearInterval(id);
  }, [hasCritical, alarmMuted]);

  const handleMuteOrAck = useCallback(async () => {
    setAlarmMuted(true);
    if (onAcknowledgeCritical && openCriticalAlerts.length > 0 && role !== "viewer") {
      setAcknowledging(true);
      try {
        await onAcknowledgeCritical();
      } finally {
        setAcknowledging(false);
      }
    }
  }, [onAcknowledgeCritical, openCriticalAlerts.length, role]);

  const wsBadge = WS_BADGE[wsState];

  const allNavItems: {
    id: NavTab;
    label: string;
    icon: React.ReactNode;
    badge?: number;
    roles: RoleType[];
  }[] = [
    { id: "overview", label: "Overview", icon: <Activity className="w-4 h-4" />, roles: ["viewer", "operator", "admin"] },
    { id: "analytics", label: "Analytics", icon: <BarChart3 className="w-4 h-4" />, roles: ["viewer", "operator", "admin"] },
    {
      id: "alerts",
      label: "Alerts & Reports",
      icon: <Bell className="w-4 h-4" />,
      badge: openAlertsCount,
      roles: ["operator", "admin"],
    },
    { id: "settings", label: "Hardware & Config", icon: <Settings className="w-4 h-4" />, roles: ["operator", "admin"] },
    { id: "knowledge", label: "Knowledge Hub", icon: <BookOpen className="w-4 h-4" />, roles: ["viewer", "operator", "admin"] },
    { id: "admin", label: "Administration", icon: <ShieldCheck className="w-4 h-4" />, roles: ["admin"] },
  ];

  const navItems = allNavItems.filter((item) => item.roles.includes(role));
  const roleMeta = ROLE_SUMMARY[role];

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 dark:bg-slate-950">
      <SimBanner dataMode={dataMode} />

      <header className="sticky top-0 z-20 border-b border-slate-200 dark:border-slate-800 bg-white/90 dark:bg-slate-900/90 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-indigo-600 text-white">
              <ShieldAlert className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight">CORE CUTTERS</h1>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {organization ? organization.name : "Multi-Node Mine Telemetry"}
              </p>
            </div>
          </div>

          <nav className="hidden lg:flex items-center gap-1">
            {navItems.map((item) => {
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => onTabChange(item.id)}
                  className={`flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-semibold transition ${
                    active
                      ? "bg-indigo-600 text-white"
                      : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
                  }`}
                >
                  {item.icon}
                  <span>{item.label}</span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="ml-1 px-1.5 py-0.5 text-[10px] rounded-full bg-rose-500 text-white font-semibold">
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-2">
            <span
              title="Telemetry stream transport status"
              className={`hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-mono font-semibold ${wsBadge.box}`}
            >
              <span className={`w-2 h-2 rounded-full ${wsBadge.dot}`} />
              {wsBadge.label}
            </span>

            <select
              aria-label="Voice alert language"
              title="Voice alert language"
              value={voiceLang}
              onChange={(e) => setVoiceLang(e.target.value as VoiceLang)}
              className="hidden md:block px-2 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-transparent text-[11px] font-semibold"
            >
              <option value="en-IN">EN Voice</option>
              <option value="hi-IN">HI हिन्दी</option>
              <option value="te-IN">TE తెలుగు</option>
              <option value="ta-IN">TA தமிழ்</option>
            </select>

            <button
              type="button"
              onClick={() => setAlarmMuted((m) => !m)}
              title={alarmMuted ? "Unmute critical audio alarm" : "Mute critical audio alarm"}
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              {alarmMuted ? (
                <VolumeX className="w-4 h-4 text-slate-400" />
              ) : (
                <Volume2 className={`w-4 h-4 ${hasCritical ? "text-rose-500 animate-pulse" : "text-slate-500"}`} />
              )}
            </button>

            <button
              onClick={toggleTheme}
              title="Toggle Dark/Light Theme"
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              {dark ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
            </button>

            {user && (
              <div className="hidden sm:flex flex-col items-end px-2">
                <span className="text-xs font-semibold">{user.full_name}</span>
                <span className="text-[11px] uppercase tracking-wider text-indigo-500 font-semibold">
                  {user.role} {user.user_code ? `• ${user.user_code}` : ""}
                </span>
              </div>
            )}

            <button
              onClick={logout}
              className="flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Logout</span>
            </button>
          </div>
        </div>

        {/* Mobile / Tablet navigation */}
        <div className="lg:hidden flex border-t border-slate-200 dark:border-slate-800 overflow-x-auto px-2 py-1.5 gap-1">
          {navItems.map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onTabChange(item.id)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium whitespace-nowrap ${
                  active
                    ? "bg-indigo-600 text-white"
                    : "text-slate-600 dark:text-slate-300"
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
                {item.badge !== undefined && item.badge > 0 && (
                  <span className="px-1.5 py-0.2 text-[10px] rounded-full bg-rose-500 text-white">
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {/* Role & Live Inventory Context Strip */}
        <div className="border-t border-slate-200 dark:border-slate-800 bg-slate-100/70 dark:bg-slate-950/70 px-4 sm:px-6 py-2">
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`px-2 py-0.5 rounded border font-semibold ${roleMeta.badge}`}>
                {roleMeta.title}
              </span>
              <span className="text-slate-600 dark:text-slate-400">{roleMeta.desc}</span>
            </div>
            {kpis && (
              <div className="font-mono text-[11px] text-slate-500">
                Sites: <strong>{kpis.total_sites}</strong> • Nodes:{" "}
                <strong>
                  {kpis.reporting_nodes}/{kpis.total_nodes}
                </strong>{" "}
                • Open Alerts: <strong>{kpis.open_alerts}</strong>
              </div>
            )}
          </div>
        </div>
      </header>

      {hasCritical && (
        <div
          role="alert"
          className="border-b border-rose-500/40 bg-rose-600 text-white px-4 sm:px-6 py-2.5"
        >
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2 font-semibold">
              <AlertTriangle className="w-4 h-4 shrink-0 animate-pulse" />
              <span>
                CRITICAL ANOMALY ACTIVE
                {criticalNodes.length > 0 ? ` — ${criticalNodes.map((n) => n.toUpperCase()).join(", ")}` : ""}
                {openCriticalAlerts.length > 0 ? ` (${openCriticalAlerts.length} open critical alert${openCriticalAlerts.length > 1 ? "s" : ""})` : ""}
                {alarmMuted ? " [Audio Muted]" : ""}
              </span>
            </div>
            <button
              type="button"
              disabled={acknowledging}
              onClick={() => void handleMuteOrAck()}
              className="px-3 py-1 rounded-md bg-white text-rose-700 font-bold hover:bg-rose-50 disabled:opacity-60"
            >
              {acknowledging
                ? "Acknowledging..."
                : openCriticalAlerts.length > 0 && role !== "viewer"
                ? "Mute / Acknowledge"
                : "Mute Alarm"}
            </button>
          </div>
        </div>
      )}

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6">{children}</main>
    </div>
  );
}
