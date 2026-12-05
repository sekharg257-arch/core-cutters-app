import {
  Activity,
  ArrowRight,
  Cpu,
  Database,
  Moon,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Wifi,
} from "lucide-react";
import { RoyalShieldEmblem } from "../components/RoyalPrimitives";
import { useTheme } from "../context/ThemeContext";

interface LandingPageProps {
  onOpenAuth: (mode: "login" | "register") => void;
}

export function LandingPage({ onOpenAuth }: LandingPageProps) {
  const { dark, toggleTheme } = useTheme();

  return (
    <div className="min-h-screen bg-[#FAF8F2] dark:bg-[#070B19] text-slate-900 dark:text-slate-100 flex flex-col">
      <header className="border-b border-slate-200 dark:border-slate-800/80 bg-white/90 dark:bg-[#070B19]/90 backdrop-blur sticky top-0 z-20 transition-shadow duration-200 shadow-sm">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <RoyalShieldEmblem size="md" />
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold tracking-tight text-base">CORE CUTTERS</span>
                <span className="hidden md:inline-block text-[10px] font-bold uppercase tracking-widest px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-500 dark:text-amber-400 border border-amber-500/30">
                  Royal Safety HMI
                </span>
              </div>
              <span className="hidden sm:inline text-xs text-slate-500 dark:text-slate-400">
                Mine Subsidence, Gas & Predictive AI Platform
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleTheme}
              title="Toggle Royal Dark / Sunlit Ivory Theme"
              className="royal-btn p-2 rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-[#1E293B]"
            >
              {dark ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-violet-600" />}
            </button>
            <button
              onClick={() => onOpenAuth("login")}
              className="royal-btn px-3.5 py-2 rounded-lg text-xs font-semibold border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-[#1E293B]"
            >
              Sign In
            </button>
            <button
              onClick={() => onOpenAuth("register")}
              className="royal-btn px-3.5 py-2 rounded-lg text-xs font-semibold bg-gradient-to-r from-violet-600 to-amber-500 hover:from-violet-500 hover:to-amber-400 text-white shadow-sm"
            >
              Create Organization
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-14 sm:py-20 text-center space-y-6 animate-panel-enter">
          <div className="flex justify-center">
            <RoyalShieldEmblem size="lg" />
          </div>
          <span className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-600 dark:text-amber-300 border border-amber-500/35">
            ESP32 LoRa RA-02 • Raspberry Pi 5 Edge • Hybrid RF + IsolationForest AI
          </span>
          <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight max-w-3xl mx-auto leading-tight">
            Intelligent Multi-Node Mine Monitoring &{" "}
            <span className="bg-gradient-to-r from-amber-500 via-amber-400 to-violet-500 bg-clip-text text-transparent">
              Early Warning
            </span>
          </h1>
          <p className="text-sm sm:text-base text-slate-600 dark:text-slate-300 max-w-2xl mx-auto">
            Stream gas, environmental, tilt, piezo microseismic, strain, and ultrasonic roof
            displacement telemetry from dual ESP32 nodes through a resilient SQLite-WAL Raspberry Pi 5
            gateway into an explainable ISA-101 control console.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <button
              onClick={() => onOpenAuth("login")}
              className="royal-btn inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-gradient-to-r from-violet-600 via-purple-600 to-amber-500 hover:from-violet-500 hover:to-amber-400 text-sm font-semibold text-white shadow-lg shadow-violet-600/20"
            >
              Open Monitoring Console <ArrowRight className="w-4 h-4" />
            </button>
            <button
              onClick={() => onOpenAuth("register")}
              className="royal-btn inline-flex items-center gap-2 px-5 py-3 rounded-xl border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-[#1E293B] text-sm font-semibold"
            >
              Register New Organization
            </button>
          </div>
          <p className="text-xs text-amber-600 dark:text-amber-400/90 max-w-2xl mx-auto pt-2 font-medium">
            Research & monitoring prototype — not a certified mine safety instrument. All synthetic
            training runs remain strictly labeled SIMULATED and isolated from live hardware.
          </p>
        </section>

        {/* Architecture & Features */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-8 grid grid-cols-1 md:grid-cols-3 gap-5">
          {[
            {
              icon: <Cpu className="w-5 h-5 text-amber-400" />,
              title: "Node 1 & Node 2 Hardware",
              desc: "Dual ESP32 nodes with EMA (α=0.25) denoising, LoRa TDMA slots, 5V->3.3V ECHO divider, and missing Node 2 DHT11 explicitly tagged SENSOR_OFFLINE.",
              stagger: "stagger-1",
            },
            {
              icon: <Wifi className="w-5 h-5 text-emerald-400" />,
              title: "Offline-First RPi 5 Edge",
              desc: "SQLite WAL store-and-forward persistence, SHA-256 audit ledger, and monotonic sequence deduplication survive network dropouts cleanly.",
              stagger: "stagger-2",
            },
            {
              icon: <Activity className="w-5 h-5 text-violet-400" />,
              title: "Hybrid Explainable AI",
              desc: "Hybrid Random Forest + Isolation Forest + Page-Hinkley drift + Fukuzono forecasting validated on UCI Seismic Bumps, MOX Gas, and mine archives.",
              stagger: "stagger-3",
            },
            {
              icon: <ShieldCheck className="w-5 h-5 text-amber-400" />,
              title: "Multi-Tenant RBAC Security",
              desc: "Organization isolation, Admin/Operator/Viewer role guards, 1.5s Press-and-Hold Poka-Yoke safety confirmation, and WebSocket ticket auth.",
              stagger: "stagger-1",
            },
            {
              icon: <Database className="w-5 h-5 text-violet-300" />,
              title: "Exports, PDF & Telegram/Webhooks",
              desc: "Download PDF/Markdown shift reports and CSV logs, or dispatch ntfy.sh / Slack / Discord / Telegram hazard alerts automatically.",
              stagger: "stagger-2",
            },
            {
              icon: <ShieldAlert className="w-5 h-5 text-rose-400" />,
              title: "2D/3D Map & Gemini Co-Pilot",
              desc: "Real-time SVG Mine Gallery Cross-Section Map, Dijkstra safest egress path, 60-FPS piezo Canvas waveform, and RAG-grounded Gemini AI advisor.",
              stagger: "stagger-3",
            },
          ].map((item) => (
            <div
              key={item.title}
              className={`royal-card-interactive p-5 space-y-2 ${item.stagger}`}
            >
              <div className="p-2 w-fit rounded-lg royal-surface-elevated">{item.icon}</div>
              <h3 className="text-sm font-bold">{item.title}</h3>
              <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">{item.desc}</p>
            </div>
          ))}
        </section>

        {/* Commercial Plan Architecture */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-12">
          <div className="text-center mb-8">
            <h2 className="text-2xl font-bold">Commercial Plan Architecture</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              Subscription-ready quota isolation (payment billing remains disabled in prototype deployments)
            </p>
          </div>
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
                desc: "Multi-site organizations, Telegram/webhook push alerts, full audit chain & exports.",
              },
              {
                name: "Enterprise",
                nodes: "Custom Multi-Site Fleet",
                desc: "Dedicated PostgreSQL hosting, custom retention policies, and multi-gateway failover.",
              },
            ].map((plan, idx) => (
              <div
                key={plan.name}
                className={`royal-card-interactive p-6 flex flex-col justify-between space-y-4 stagger-${(idx % 3) + 1}`}
              >
                <div>
                  <div className="text-sm font-bold text-amber-500 dark:text-amber-400">{plan.name}</div>
                  <div className="text-xl font-extrabold mt-1">{plan.nodes}</div>
                  <p className="text-xs text-slate-600 dark:text-slate-400 mt-2">{plan.desc}</p>
                </div>
                <button
                  onClick={() => onOpenAuth("register")}
                  className="royal-btn w-full py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-[#1E293B] text-xs font-semibold"
                >
                  Start Workspace
                </button>
              </div>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200 dark:border-slate-800 py-6 text-center text-xs text-slate-500">
        CORE CUTTERS • Research & Industrial IoT Monitoring Platform • Not a certified life-safety instrument
      </footer>
    </div>
  );
}
