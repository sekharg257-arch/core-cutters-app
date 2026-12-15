import { useState } from "react";
import {
  Activity,
  ArrowRight,
  Cpu,
  Database,
  HeartPulse,
  Moon,
  Radio,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Wifi,
} from "lucide-react";
import {
  PulseBeacon,
  RoyalShieldEmblem,
  ScrollReveal,
} from "../components/RoyalPrimitives";
import { useTheme } from "../context/ThemeContext";

interface LandingPageProps {
  onOpenAuth: (mode: "login" | "register") => void;
}

const PREVIEW_TABS = [
  {
    id: "architecture",
    label: "LoRa Tunnel Architecture",
    icon: <Radio className="w-3.5 h-3.5" />,
    headline: "Zero-blind-spot multi-node ESP32 mesh with 433 MHz LoRa TDMA slotting",
    detail:
      "Node 1 (Surface Shaft) and Node 2 (Underground Roof Support) sample methane, smoke, tilt, ultrasonic distance, piezo microseismic, and strain every 2.5s—forwarding cleanly over conflict-free TDMA slots to a SQLite-WAL Raspberry Pi 5 edge gateway.",
    metrics: [
      { label: "Node 1 TDMA Slot", value: "0–450 ms (Beacon)" },
      { label: "Node 2 TDMA Slot", value: "500–950 ms (Beacon)" },
      { label: "EMA Denoising", value: "α = 0.25" },
    ],
  },
  {
    id: "ai",
    label: "Hybrid ML & Experimental Indicators",
    icon: <Activity className="w-3.5 h-3.5" />,
    headline: "Balanced RF + Isolation Forest + Page-Hinkley + Experimental Fukuzono 1/v",
    detail:
      "Scores incoming telemetry across UCI Seismic Bumps, MOX Gas Drift, coal methane, and panel structural benchmarks without look-ahead leakage; experimental Fukuzono 1/v and precursor indicators remain unvalidated on live collapses.",
    metrics: [
      { label: "MOX Gas ROC-AUC (Offline)", value: "0.9999" },
      { label: "Seismic Cal-F1 / Methane AUC", value: "60.8% / 0.647" },
      { label: "Pin Fault Guard", value: "0 / 4095 / -1" },
    ],
  },
  {
    id: "wearables",
    label: "Smart Crew & Alerts",
    icon: <HeartPulse className="w-3.5 h-3.5" />,
    headline: "Smart Helmet / Vest vitals fused with multi-channel emergency dispatch",
    detail:
      "Tracks Heart Rate (BPM), SpO2 (%), skin temperature, and fall/SOS triggers in real time, escalating immediately to audible Web Audio sirens, multi-language voice guidance, Gmail hazard emails, Telegram, and Teams/Slack webhooks.",
    metrics: [
      { label: "Hold Safety Confirm", value: "1,500 ms" },
      { label: "Stale Detection", value: "> 3.0 s" },
      { label: "Audit Chain", value: "SHA-256" },
    ],
  },
] as const;

export function LandingPage({ onOpenAuth }: LandingPageProps) {
  const { dark, toggleTheme } = useTheme();
  const [previewId, setPreviewId] = useState<(typeof PREVIEW_TABS)[number]["id"]>("architecture");
  const activePreview = PREVIEW_TABS.find((t) => t.id === previewId) ?? PREVIEW_TABS[0];

  return (
    <div className="min-h-screen relative overflow-x-hidden bg-[#F8FAFC] dark:bg-[#060A14] text-[#090D16] dark:text-[#FFFFFF] flex flex-col">
      {/* Ambient floating gradient mesh orbs */}
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 overflow-hidden z-0">
        <div className="animate-ambient-float absolute -top-24 left-[8%] w-80 h-80 rounded-full bg-violet-600/10 blur-3xl" />
        <div
          className="animate-ambient-float absolute top-40 right-[6%] w-72 h-72 rounded-full bg-amber-500/8 blur-3xl"
          style={{ animationDelay: "1.4s" }}
        />
      </div>

      <header className="border-b border-[#CBD5E1] dark:border-[rgba(148,163,184,0.28)] bg-white dark:bg-[#0F172A] sticky top-0 z-20 transition-shadow duration-200 shadow-sm">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 whitespace-nowrap">
            <RoyalShieldEmblem size="md" />
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold tracking-tight text-base text-[#090D16] dark:text-white">CORE CUTTERS</span>
                <span className="hidden md:inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-widest px-2 py-0.5 rounded bg-amber-50 text-amber-950 border border-amber-600 dark:bg-[#78350F]/85 dark:text-[#FEF08A] dark:border-[#F59E0B] whitespace-nowrap">
                  <PulseBeacon tone="amber" />
                  Royal Safety HMI
                </span>
              </div>
              <span className="hidden sm:inline text-xs text-[#334155] dark:text-[#CBD5E1]">
                Mine Subsidence, Gas &amp; Predictive AI Platform
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2 whitespace-nowrap">
            <button
              type="button"
              onClick={toggleTheme}
              title="Toggle Royal Dark / Sunlit High-Contrast Theme"
              className="royal-btn p-2 rounded-lg border border-[#CBD5E1] dark:border-slate-600 bg-white dark:bg-[#162033] hover:bg-slate-100 dark:hover:bg-slate-700"
            >
              {dark ? <Sun className="w-4 h-4 text-amber-300" /> : <Moon className="w-4 h-4 text-violet-700" />}
            </button>
            <button
              onClick={() => onOpenAuth("login")}
              className="royal-btn px-3.5 py-2 rounded-lg text-xs font-semibold border border-[#CBD5E1] dark:border-slate-600 bg-white dark:bg-[#162033] text-[#090D16] dark:text-white hover:bg-slate-100 dark:hover:bg-slate-700"
            >
              Sign In
            </button>
            <button
              onClick={() => onOpenAuth("register")}
              className="royal-btn royal-btn-shimmer px-3.5 py-2 rounded-lg text-xs font-bold bg-[#FBBF24] hover:bg-[#F59E0B] text-[#090D16] shadow-sm"
            >
              Create Organization
            </button>
          </div>
        </div>
      </header>

      <main className="relative z-10 flex-1">
        {/* Hero */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 pt-14 pb-10 sm:pt-20 sm:pb-12 text-center space-y-6">
          <div className="flex justify-center animate-card-reveal">
            <RoyalShieldEmblem size="lg" floating />
          </div>
          <div className="stagger-1">
            <span className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-950 border border-amber-600 dark:bg-[#78350F]/85 dark:text-[#FEF08A] dark:border-[#F59E0B]">
              <PulseBeacon tone="emerald" />
              ESP32 LoRa RA-02 • Raspberry Pi 5 Edge • Hybrid RF + IsolationForest AI
            </span>
          </div>
          <h1 className="stagger-2 text-3xl sm:text-5xl font-extrabold tracking-tight max-w-3xl mx-auto leading-tight text-[#090D16] dark:text-white">
            Intelligent Multi-Node Mine Monitoring &amp;{" "}
            <span className="text-amber-700 dark:text-[#FBBF24]">
              Early Warning
            </span>
          </h1>
          <p className="stagger-3 text-sm sm:text-base text-[#1E293B] dark:text-[#E2E8F0] max-w-2xl mx-auto">
            Stream gas, environmental, tilt, piezo microseismic, strain, ultrasonic convergence, and
            Smart Crew vitals through a resilient SQLite-WAL Raspberry Pi 5 gateway into a live
            ISA-101 control console.
          </p>
          <div className="stagger-3 flex flex-wrap items-center justify-center gap-3 pt-2">
            <button
              onClick={() => onOpenAuth("login")}
              className="royal-btn royal-btn-shimmer inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-[#FBBF24] hover:bg-[#F59E0B] text-sm font-bold text-[#090D16] shadow-lg"
            >
              Open Monitoring Console <ArrowRight className="w-4 h-4" />
            </button>
            <button
              onClick={() => onOpenAuth("register")}
              className="royal-btn inline-flex items-center gap-2 px-5 py-3 rounded-xl border border-[#CBD5E1] dark:border-slate-600 bg-white dark:bg-[#162033] hover:bg-slate-100 dark:hover:bg-slate-700 text-sm font-semibold text-[#090D16] dark:text-white"
            >
              Register New Organization
            </button>
          </div>
          <p className="text-xs text-amber-800 dark:text-[#FDE68A] max-w-2xl mx-auto pt-1 font-medium">
            Real-hardware mine monitoring platform — ingests live ESP32 &amp; Raspberry Pi 5 gateway packets
            authenticated via <code className="font-mono">X-Device-Key</code> on{" "}
            <code className="font-mono">POST /api/v1/telemetry/ingest</code>.
          </p>
        </section>

        {/* Interactive Feature Showcase Tabs */}
        <section className="max-w-5xl mx-auto px-4 sm:px-6 pb-10">
          <ScrollReveal>
            <div className="royal-card royal-glass-sweep p-5 sm:p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#CBD5E1] dark:border-slate-700 pb-3">
                <span className="text-xs font-bold uppercase tracking-widest text-amber-800 dark:text-[#FBBF24]">
                  Interactive System Preview
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {PREVIEW_TABS.map((tab) => {
                    const active = tab.id === previewId;
                    return (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setPreviewId(tab.id)}
                        className={`royal-btn whitespace-nowrap inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold ${
                          active
                            ? "bg-[#FBBF24] text-[#090D16] font-bold shadow-sm"
                            : "border border-[#CBD5E1] dark:border-slate-600 text-[#1E293B] dark:text-[#E2E8F0] hover:bg-slate-100 dark:hover:bg-[#162033]"
                        }`}
                      >
                        {tab.icon}
                        <span>{tab.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div key={activePreview.id} className="grid grid-cols-1 md:grid-cols-3 gap-4 items-center animate-panel-enter">
                <div className="md:col-span-2 space-y-2 text-left">
                  <h2 className="text-base sm:text-lg font-bold text-[#090D16] dark:text-white">{activePreview.headline}</h2>
                  <p className="text-xs sm:text-sm text-[#1E293B] dark:text-[#CBD5E1] leading-relaxed">
                    {activePreview.detail}
                  </p>
                </div>
                <div className="grid grid-cols-3 md:grid-cols-1 gap-2">
                  {activePreview.metrics.map((m) => (
                    <div key={m.label} className="p-2.5 rounded-lg royal-surface-elevated text-left">
                      <div className="text-[10px] uppercase tracking-wider text-[#334155] dark:text-[#CBD5E1]">{m.label}</div>
                      <div className="font-mono font-bold text-sm text-amber-800 dark:text-[#FBBF24] tabular-nums">
                        {m.value}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </ScrollReveal>
        </section>

        {/* Architecture & Features */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-6 grid grid-cols-1 md:grid-cols-3 gap-5">
          {[
            {
              icon: <Cpu className="w-5 h-5 text-amber-600 dark:text-amber-300" />,
              title: "Node 1 & Node 2 Hardware",
              desc: "Dual ESP32 nodes with EMA (α=0.25) denoising, LoRa TDMA slots, 5V->3.3V ECHO divider, and missing Node 2 DHT11 explicitly tagged SENSOR_OFFLINE.",
            },
            {
              icon: <Wifi className="w-5 h-5 text-emerald-700 dark:text-emerald-300" />,
              title: "Offline-First RPi 5 Edge",
              desc: "SQLite WAL store-and-forward persistence, SHA-256 audit ledger, and monotonic sequence deduplication survive network dropouts cleanly.",
            },
            {
              icon: <Activity className="w-5 h-5 text-violet-700 dark:text-[#C4B5FD]" />,
              title: "Hybrid Explainable AI",
              desc: "Hybrid Random Forest + Isolation Forest + Page-Hinkley drift + experimental Fukuzono 1/v evaluated leak-free on UCI Seismic Bumps, MOX Gas, and mine archives.",
            },
            {
              icon: <ShieldCheck className="w-5 h-5 text-amber-600 dark:text-amber-300" />,
              title: "Multi-Tenant RBAC Security",
              desc: "Organization isolation, Admin/Operator/Viewer role guards, 1.5s Press-and-Hold Poka-Yoke safety confirmation, and WebSocket ticket auth.",
            },
            {
              icon: <Database className="w-5 h-5 text-violet-700 dark:text-[#C4B5FD]" />,
              title: "Gmail, Telegram & Exports",
              desc: "Gmail alerts & audit-log-only inbox parser, multi-channel webhooks (n8n/Telegram), Open-Meteo barometric weather, and CSV/JSON/PDF exports.",
            },
            {
              icon: <ShieldAlert className="w-5 h-5 text-rose-600 dark:text-rose-300" />,
              title: "2D/3D Map & Gemini Co-Pilot",
              desc: "Real-time SVG Mine Gallery Cross-Section Map, Dijkstra safest egress path, 60-FPS piezo Canvas waveform, and RAG-grounded Gemini AI advisor.",
            },
          ].map((item, idx) => (
            <ScrollReveal key={item.title} delayMs={(idx % 3) * 75}>
              <div className="royal-card-interactive royal-glass-sweep p-5 space-y-2 h-full">
                <div className="p-2 w-fit rounded-lg royal-surface-elevated">{item.icon}</div>
                <h3 className="text-sm font-bold text-[#090D16] dark:text-white">{item.title}</h3>
                <p className="text-xs text-[#334155] dark:text-[#CBD5E1] leading-relaxed">{item.desc}</p>
              </div>
            </ScrollReveal>
          ))}
        </section>

        {/* Before vs After CORE CUTTERS Real-World Impact */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-10">
          <ScrollReveal>
            <div className="text-center mb-7">
              <span className="text-[11px] font-bold uppercase tracking-widest text-amber-800 dark:text-[#FBBF24]">
                Mine Operational Safety Comparison
              </span>
              <h2 className="text-2xl font-bold mt-1 text-[#090D16] dark:text-white">Real-World Impact: Before vs. After CORE CUTTERS</h2>
            </div>
          </ScrollReveal>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {[
              {
                title: "1. Gas Leak Detection (CH4 / CO / MQ-4 / MQ-2)",
                before: "Delayed manual spot-checks allow pockets of methane or toxic gas to build undetected between shifts.",
                after: "Continuous raw ADC streaming with EMA denoising, barometric pressure correlation, instant siren & Gmail/Telegram evacuation alerts.",
              },
              {
                title: "2. Ground Movement & Subsidence Risk",
                before: "Slow roof sag, strain creep, and microseismic cracking go unnoticed until support failure becomes visible.",
                after: "Monitoring via ultrasonic clearance velocity, HX711 counts, SW-520D tilt, piezo FFT, and experimental Fukuzono 1/v heuristics.",
              },
              {
                title: "3. Worker Safety (Smart Helmet & Vest / Belt)",
                before: "Isolated miners in blind drifts lack automated vital monitoring or rapid fall distress signaling.",
                after: "Real-time Smart Wearable tracking of Heart Rate (BPM), SpO2 (%), Body Temp (°C), impact/fall flags, and 1-tap SOS dispatch.",
              },
            ].map((row, idx) => (
              <ScrollReveal key={row.title} delayMs={idx * 85}>
                <div className="royal-card-interactive p-5 space-y-3 h-full">
                  <h3 className="text-sm font-bold text-amber-800 dark:text-[#FBBF24]">{row.title}</h3>
                  <div className="p-2.5 rounded-lg bg-rose-50 dark:bg-[#881337]/45 border border-rose-300 dark:border-rose-500/60 text-xs">
                    <span className="font-bold text-rose-900 dark:text-[#FECDD3]">Before: </span>
                    <span className="text-[#1E293B] dark:text-[#E2E8F0]">{row.before}</span>
                  </div>
                  <div className="p-2.5 rounded-lg bg-emerald-50 dark:bg-[#064E3B]/55 border border-emerald-400 dark:border-emerald-500/60 text-xs">
                    <span className="font-bold text-emerald-900 dark:text-[#A7F3D0]">After: </span>
                    <span className="text-[#090D16] dark:text-white">{row.after}</span>
                  </div>
                </div>
              </ScrollReveal>
            ))}
          </div>
        </section>

        {/* Commercial Plan Architecture */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-10">
          <ScrollReveal>
            <div className="text-center mb-8">
              <h2 className="text-2xl font-bold text-[#090D16] dark:text-white">Commercial Plan Architecture</h2>
              <p className="text-xs text-[#334155] dark:text-[#CBD5E1] mt-1">
                Subscription-ready quota isolation (payment billing remains disabled in prototype deployments)
              </p>
            </div>
          </ScrollReveal>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {[
              {
                name: "Starter",
                nodes: "Up to 5 Sensor Nodes",
                desc: "Ideal for university labs, pilot benches, and single-zone mine gallery validation.",
              },
              {
                name: "Professional",
                nodes: "Up to 25 Sensor Nodes",
                desc: "Multi-site organizations, Gmail/Telegram/webhook push alerts, full audit chain & exports.",
              },
              {
                name: "Enterprise",
                nodes: "Custom Multi-Site Fleet",
                desc: "Dedicated PostgreSQL hosting, custom retention policies, and multi-gateway failover.",
              },
            ].map((plan, idx) => (
              <ScrollReveal key={plan.name} delayMs={idx * 85}>
                <div className="royal-card-interactive royal-glass-sweep p-6 flex flex-col justify-between space-y-4 h-full">
                  <div>
                    <div className="text-sm font-bold text-amber-800 dark:text-[#FBBF24]">{plan.name}</div>
                    <div className="text-xl font-extrabold mt-1 text-[#090D16] dark:text-white">{plan.nodes}</div>
                    <p className="text-xs text-[#334155] dark:text-[#CBD5E1] mt-2">{plan.desc}</p>
                  </div>
                  <button
                    onClick={() => onOpenAuth("register")}
                    className="royal-btn w-full py-2 rounded-lg border border-[#CBD5E1] dark:border-slate-600 bg-white dark:bg-[#162033] text-[#090D16] dark:text-white hover:bg-slate-100 dark:hover:bg-slate-700 text-xs font-semibold"
                  >
                    Start Workspace
                  </button>
                </div>
              </ScrollReveal>
            ))}
          </div>
        </section>
      </main>

      <footer className="relative z-10 border-t border-[#CBD5E1] dark:border-[rgba(148,163,184,0.28)] py-6 text-center text-xs text-[#334155] dark:text-[#94A3B8]">
        CORE CUTTERS • Research &amp; Industrial IoT Monitoring Platform • Not a certified life-safety instrument
      </footer>
    </div>
  );
}
