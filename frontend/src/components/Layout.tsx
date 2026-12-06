import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bell,
  BookOpen,
  Command,
  HelpCircle,
  LogOut,
  Maximize2,
  Minimize2,
  Moon,
  Settings,
  ShieldCheck,
  Sun,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import type { AlertItem, FleetKpis, RiskLevel, RoleType, WsConnectionState } from "../types";
import { CommandPalette } from "./CommandPalette";
import { HoldConfirmButton } from "./HoldConfirmButton";
import { RoyalShieldEmblem } from "./RoyalPrimitives";
import { SimBanner } from "./SimBanner";
import { RiskBadge } from "./StatusBadge";

export type NavTab = "overview" | "analytics" | "alerts" | "settings" | "knowledge" | "admin";

interface LayoutProps {
  activeTab: NavTab;
  onTabChange: (tab: NavTab) => void;
  openAlertsCount: number;
  kpis: FleetKpis | null;
  dataMode: "live" | "waiting";
  wsState: WsConnectionState;
  criticalNodes: string[];
  openCriticalAlerts: AlertItem[];
  overallRisk: RiskLevel;
  focusMode: boolean;
  onToggleFocusMode: () => void;
  onAcknowledgeCritical?: () => Promise<void>;
  children: React.ReactNode;
}

const WS_BADGE: Record<WsConnectionState, { label: string; dot: string; box: string }> = {
  LIVE_WS: {
    label: "LIVE HARDWARE (WS)",
    dot: "bg-emerald-500 animate-pulse",
    box: "border-emerald-500/30 bg-emerald-500/10 text-emerald-500",
  },
  RECONNECTING: {
    label: "DISCONNECTED — CHECK GATEWAY",
    dot: "bg-amber-500 animate-pulse",
    box: "border-amber-500/35 bg-amber-500/10 text-amber-500",
  },
  POLLING_FALLBACK: {
    label: "DISCONNECTED — CHECK GATEWAY",
    dot: "bg-rose-500",
    box: "border-rose-500/35 bg-rose-500/10 text-rose-500",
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
    desc: "Read-only access: Live Hardware Overview, Telemetry Analytics & Exports, and Knowledge Hub. Hardware actuation and admin controls are restricted.",
  },
  operator: {
    title: "Operator Control Room (5 Links)",
    badge: "bg-amber-500/15 text-amber-400 border-amber-500/30",
    desc: "Operations access: Hardware node telemetry, Alert acknowledgement/resolution, Sensor health toggles, Thresholds, and Knowledge Hub.",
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
  overallRisk,
  focusMode,
  onToggleFocusMode,
  onAcknowledgeCritical,
  children,
}: LayoutProps) {
  const { user, organization, logout } = useAuth();
  const { dark, toggleTheme } = useTheme();
  const role: RoleType = user?.role ?? "viewer";
  const [alarmMuted, setAlarmMuted] = useState(false);
  const [ackLog, setAckLog] = useState<string | null>(null);
  const [safetyRestoredBanner, setSafetyRestoredBanner] = useState<string | null>(null);
  const [scrolled, setScrolled] = useState(false);
  const [voiceLang, setVoiceLang] = useState<VoiceLang>("en-IN");
  const [guideOpen, setGuideOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [guideStep, setGuideStep] = useState<number>(1);
  const [acknowledging, setAcknowledging] = useState(false);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const prevCriticalRef = useRef<boolean>(false);

  const hasCritical = criticalNodes.length > 0 || openCriticalAlerts.length > 0;
  const criticalSignature = `${criticalNodes.join(",")}:${openCriticalAlerts.map((a) => a.id).join(",")}`;

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (prevCriticalRef.current && !hasCritical) {
      const ts = new Date().toLocaleTimeString();
      setSafetyRestoredBanner(`Safety Restored @ ${ts} — All monitored corridors back within normal operating limits.`);
      const timer = window.setTimeout(() => setSafetyRestoredBanner(null), 7000);
      prevCriticalRef.current = false;
      return () => window.clearTimeout(timer);
    }
    prevCriticalRef.current = hasCritical;
    return undefined;
  }, [hasCritical]);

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
    const ts = new Date().toLocaleTimeString();
    setAlarmMuted(true);
    setAckLog(`MUTED/ACK @ ${ts} by ${user?.username ?? role}`);
    if (onAcknowledgeCritical && openCriticalAlerts.length > 0 && role !== "viewer") {
      setAcknowledging(true);
      try {
        await onAcknowledgeCritical();
      } finally {
        setAcknowledging(false);
      }
    }
  }, [onAcknowledgeCritical, openCriticalAlerts.length, role, user?.username]);

  const wsBadge = WS_BADGE[wsState];

  const allNavItems: {
    id: NavTab;
    label: string;
    icon: React.ReactNode;
    badge?: number;
    roles: RoleType[];
  }[] = [
    { id: "overview", label: "Overview", icon: <Activity className="w-4 h-4" />, roles: ["viewer", "operator", "admin"] },
    { id: "analytics", label: "Telemetry", icon: <BarChart3 className="w-4 h-4" />, roles: ["viewer", "operator", "admin"] },
    {
      id: "alerts",
      label: "Alerts",
      icon: <Bell className="w-4 h-4" />,
      badge: openAlertsCount,
      roles: ["operator", "admin"],
    },
    { id: "settings", label: "Hardware & Nodes", icon: <Settings className="w-4 h-4" />, roles: ["operator", "admin"] },
    { id: "knowledge", label: "AI & ML", icon: <BookOpen className="w-4 h-4" />, roles: ["viewer", "operator", "admin"] },
    { id: "admin", label: "Administration", icon: <ShieldCheck className="w-4 h-4" />, roles: ["admin"] },
  ];

  const navItems = allNavItems.filter((item) => item.roles.includes(role));
  const roleMeta = ROLE_SUMMARY[role];

  return (
    <div className="min-h-screen flex flex-col bg-[#FAF8F2] dark:bg-[#070B19]">
      <SimBanner dataMode={dataMode} />

      <header
        className={`sticky top-0 z-20 border-b border-slate-200 dark:border-slate-800/90 backdrop-blur transition-[box-shadow,background-color] duration-200 ${
          scrolled
            ? "bg-white/95 dark:bg-[#070B19]/95 shadow-lg shadow-slate-900/10 dark:shadow-black/40"
            : "bg-white/90 dark:bg-[#0F172A]/95"
        }`}
      >
        <div className="max-w-[1440px] mx-auto px-3 sm:px-5 h-16 flex items-center justify-between gap-2.5">
          <div className="flex items-center gap-2.5 shrink-0 min-w-0">
            <RoyalShieldEmblem size="md" />
            <div className="min-w-0">
              <h1 className="text-sm sm:text-base font-bold tracking-tight flex items-center gap-1.5 whitespace-nowrap">
                <span>CORE CUTTERS</span>
                <span className="hidden md:inline-flex items-center whitespace-nowrap text-[10px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-500 dark:text-amber-400 border border-amber-500/30">
                  ROYAL SAFETY
                </span>
              </h1>
              <p className="hidden 2xl:block text-[11px] text-slate-500 dark:text-slate-400 truncate max-w-[180px] whitespace-nowrap">
                {organization ? organization.name : "Multi-Node Mine Telemetry"}
              </p>
            </div>
          </div>

          <nav className="hidden lg:flex items-center gap-1 shrink-0">
            {navItems.map((item) => {
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => onTabChange(item.id)}
                  className={`royal-btn whitespace-nowrap shrink-0 flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold ${
                    active
                      ? "bg-gradient-to-r from-violet-600 to-amber-500 text-white shadow-sm ring-1 ring-amber-400/50"
                      : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-[#1E293B]"
                  }`}
                >
                  {item.icon}
                  <span>{item.label}</span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="ml-0.5 px-1.5 py-0.5 text-[10px] rounded-full bg-rose-500 text-white font-semibold tabular-nums">
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-1.5 shrink-0">
            <span className="hidden 2xl:inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-500 whitespace-nowrap">
              AI Risk: <RiskBadge level={overallRisk} />
            </span>

            <span
              title="Telemetry stream transport status"
              className={`hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] font-mono font-semibold tabular-nums whitespace-nowrap shrink-0 ${wsBadge.box}`}
            >
              <span className="relative flex h-2 w-2 shrink-0">
                {wsState === "LIVE_WS" && (
                  <span className="animate-radar-ping absolute inline-flex h-full w-full rounded-full opacity-75 bg-emerald-400" />
                )}
                <span className={`relative inline-flex rounded-full h-2 w-2 ${wsBadge.dot}`} />
              </span>
              <span>{wsBadge.label}</span>
            </span>

            <button
              type="button"
              onClick={onToggleFocusMode}
              title={focusMode ? "Exit Focus Mode" : "Focus Mode (enlarge key telemetry metrics)"}
              className={`royal-btn whitespace-nowrap shrink-0 hidden md:inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold ${
                focusMode
                  ? "border-amber-400/60 bg-amber-500/15 text-amber-400"
                  : "border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-[#1E293B] text-slate-600 dark:text-slate-300"
              }`}
            >
              {focusMode ? <Minimize2 className="w-3.5 h-3.5 shrink-0" /> : <Maximize2 className="w-3.5 h-3.5 shrink-0" />}
              <span>{focusMode ? "Exit Focus" : "Focus Mode"}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setGuideStep(1);
                setGuideOpen(true);
              }}
              title="How to Use & Diagnostics Guide"
              className="royal-btn animate-gold-ring whitespace-nowrap shrink-0 hidden sm:inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-amber-400/50 bg-amber-500/10 hover:bg-amber-500/20 text-xs font-semibold text-amber-600 dark:text-amber-300"
            >
              <HelpCircle className="w-3.5 h-3.5 shrink-0" />
              <span>? Quick Guide</span>
            </button>

            <select
              aria-label="Voice alert language"
              title="Voice alert language"
              value={voiceLang}
              onChange={(e) => setVoiceLang(e.target.value as VoiceLang)}
              className="hidden xl:block px-2 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-transparent text-[11px] font-semibold whitespace-nowrap shrink-0"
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
              className="royal-btn shrink-0 p-2 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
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
              className="royal-btn shrink-0 p-2 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              {dark ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
            </button>

            {user && (
              <div className="hidden 2xl:flex flex-col items-end px-1.5 whitespace-nowrap">
                <span className="text-xs font-semibold">{user.full_name}</span>
                <span className="text-[10px] uppercase tracking-wider text-amber-500 dark:text-amber-400 font-semibold">
                  {user.role} {user.user_code ? `• ${user.user_code}` : ""}
                </span>
              </div>
            )}

            <button
              onClick={logout}
              className="royal-btn whitespace-nowrap shrink-0 flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <LogOut className="w-3.5 h-3.5 shrink-0" />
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
                className={`royal-btn flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium whitespace-nowrap ${
                  active
                    ? "bg-gradient-to-r from-violet-600 to-amber-500 text-white"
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
            <div className="flex flex-wrap items-center gap-2.5">
              {kpis && (
                <div className="font-mono text-[11px] text-slate-500 tabular-nums">
                  Sites: <strong>{kpis.total_sites}</strong> • Nodes:{" "}
                  <strong>
                    {kpis.reporting_nodes}/{kpis.total_nodes}
                  </strong>{" "}
                  • Open Alerts: <strong>{kpis.open_alerts}</strong>
                </div>
              )}
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                className="royal-btn inline-flex items-center gap-1 px-2 py-0.5 rounded border border-amber-500/35 bg-amber-500/10 hover:bg-amber-500/20 text-[11px] font-mono text-amber-500 dark:text-amber-300 whitespace-nowrap"
              >
                <Command className="w-3 h-3" />
                <span>Ctrl+K Palette</span>
              </button>
            </div>
          </div>
        </div>
      </header>

      {wsState !== "LIVE_WS" && (
        <div className="border-b border-amber-500/30 bg-amber-500/10 px-4 sm:px-6 py-2 text-xs text-amber-700 dark:text-amber-300">
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong>Stream Notice ({wsBadge.label}):</strong> Real-time WebSocket push is temporarily unavailable;
              auto-fetching updates via 5s REST polling. Verify backend Uvicorn process or proxy WebSocket headers.
            </span>
          </div>
        </div>
      )}

      {safetyRestoredBanner && !hasCritical && (
        <div
          role="status"
          className="animate-safe-restore border-b border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 px-4 sm:px-6 py-2 text-xs font-semibold flex items-center justify-center gap-2"
        >
          <ShieldCheck className="w-4 h-4 text-emerald-500 shrink-0" />
          <span>{safetyRestoredBanner}</span>
        </div>
      )}

      {hasCritical && (
        <div
          role="alert"
          className="animate-hazard-alert border-b border-rose-500/60 bg-rose-600 text-white px-4 sm:px-6 py-2.5"
        >
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex flex-wrap items-center gap-2 font-semibold">
              <AlertTriangle className="w-4 h-4 shrink-0 animate-bounce" />
              <span>
                CRITICAL ANOMALY ACTIVE
                {criticalNodes.length > 0 ? ` — ${criticalNodes.map((n) => n.toUpperCase()).join(", ")}` : ""}
                {openCriticalAlerts.length > 0 ? ` (${openCriticalAlerts.length} open critical alert${openCriticalAlerts.length > 1 ? "s" : ""})` : ""}
                {alarmMuted ? " [SIREN MUTED]" : " [SIREN ARMED]"}
              </span>
              {ackLog && (
                <span className="px-2 py-0.5 rounded bg-black/25 font-mono text-[10px] tabular-nums">
                  {ackLog}
                </span>
              )}
            </div>
            <HoldConfirmButton
              disabled={acknowledging}
              holdDurationMs={1500}
              onConfirm={handleMuteOrAck}
              label={
                acknowledging
                  ? "Acknowledging..."
                  : openCriticalAlerts.length > 0 && role !== "viewer"
                    ? "Hold 1.5s: Mute / Ack"
                    : "Hold 1.5s: Mute Alarm"
              }
              holdLabel="Hold to confirm..."
              className="px-3 py-1 rounded-md bg-white text-rose-700 font-bold hover:bg-rose-50"
            />
          </div>
        </div>
      )}

      <main key={activeTab} className="flex-1 max-w-7xl w-full mx-auto p-6 animate-panel-enter">
        {children}
      </main>

      {guideOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-panel-enter"
        >
          <div className="w-full max-w-xl rounded-2xl border border-amber-500/40 bg-white dark:bg-[#0F172A] p-6 shadow-2xl space-y-4 animate-modal-enter">
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <HelpCircle className="w-5 h-5 text-amber-400" />
                <h2 className="text-base font-bold">How to Use CORE CUTTERS & Quick Diagnostics</h2>
              </div>
              <button
                type="button"
                onClick={() => setGuideOpen(false)}
                className="royal-btn p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-[#1E293B]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="space-y-2.5 text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
              {[
                {
                  step: 1,
                  title: "1. Real-Time Hardware Ingestion:",
                  color: "text-amber-400",
                  body: "Generate a Device API Key in Hardware & Nodes and stream ESP32 Node 1 & Node 2 packets via Raspberry Pi 5 Gateway using X-Device-Key on POST /api/v1/telemetry/ingest.",
                },
                {
                  step: 2,
                  title: "2. Sensor Wiring & CHECK PIN Hints:",
                  color: "text-violet-300",
                  body: "MQ gas & piezo channels report raw ADC (0–4095). Pinned values (0, 4095, -1) trigger a CHECK PIN warning. Node 2 DHT11 remains strictly SENSOR_OFFLINE.",
                },
                {
                  step: 3,
                  title: "3. Safe Actuation, 1.5s Hold & Audit Chain:",
                  color: "text-emerald-400",
                  body: "Critical alarm muting and relay actuation require a 1.5s Press-and-Hold confirmation and write tamper-evident records to the SHA-256 ledger.",
                },
              ].map((s) => (
                <button
                  key={s.step}
                  type="button"
                  onClick={() => setGuideStep(s.step)}
                  className={`w-full text-left p-3 rounded-lg transition-all duration-200 border ${
                    guideStep === s.step
                      ? "royal-surface-elevated border-amber-400/70 shadow-sm ring-1 ring-amber-400/30"
                      : "royal-surface-elevated border-transparent opacity-80 hover:opacity-100"
                  }`}
                >
                  <strong className={s.color}>{s.title}</strong> {s.body}
                </button>
              ))}
            </div>
            <div className="flex justify-end pt-2">
              <button
                type="button"
                onClick={() => setGuideOpen(false)}
                className="royal-btn px-4 py-2 rounded-lg bg-gradient-to-r from-violet-600 to-amber-500 text-white text-xs font-semibold"
              >
                Got it
              </button>
            </div>
          </div>
        </div>
      )}

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        role={role}
        onTabChange={onTabChange}
        onToggleFocusMode={onToggleFocusMode}
        onToggleTheme={toggleTheme}
        onOpenGuide={() => {
          setGuideStep(1);
          setGuideOpen(true);
        }}
        onExportCsv={() => api.downloadTelemetryExport("csv")}
        onExportJson={() => api.downloadTelemetryExport("json")}
        onExportPdf={() => api.downloadShiftReportPdf()}
      />
    </div>
  );
}
