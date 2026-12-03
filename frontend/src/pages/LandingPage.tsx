import {
  Activity,
  ArrowRight,
  Cpu,
  Database,
  ShieldAlert,
  ShieldCheck,
  Wifi,
} from "lucide-react";

interface LandingPageProps {
  onOpenAuth: (mode: "login" | "register") => void;
}

export function LandingPage({ onOpenAuth }: LandingPageProps) {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <header className="border-b border-slate-800 bg-slate-950/90 backdrop-blur sticky top-0 z-20">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-indigo-600 text-white">
              <ShieldAlert className="w-5 h-5" />
            </div>
            <div>
              <span className="font-bold tracking-tight text-base">CORE CUTTERS</span>
              <span className="hidden sm:inline ml-2 text-xs text-slate-400">
                Mine Telemetry & Anomaly SaaS
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => onOpenAuth("login")}
              className="px-3.5 py-2 rounded-lg text-xs font-semibold border border-slate-700 hover:bg-slate-800"
            >
              Sign In
            </button>
            <button
              onClick={() => onOpenAuth("register")}
              className="px-3.5 py-2 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white"
            >
              Create Organization
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-14 sm:py-20 text-center space-y-6">
          <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-semibold bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
            ESP32 • Raspberry Pi 5 • Multi-Tenant Cloud SaaS
          </span>
          <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight max-w-3xl mx-auto leading-tight">
            Intelligent Multi-Node Mine Monitoring & Anomaly Analytics
          </h1>
          <p className="text-sm sm:text-base text-slate-400 max-w-2xl mx-auto">
            Collect gas, environmental, tilt, vibration, strain, and displacement telemetry from
            distributed ESP32 nodes through a Raspberry Pi 5 edge gateway into an isolated,
            role-controlled cloud console.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
            <button
              onClick={() => onOpenAuth("login")}
              className="inline-flex items-center gap-2 px-5 py-3 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-sm font-semibold text-white"
            >
              Open Monitoring Console <ArrowRight className="w-4 h-4" />
            </button>
            <button
              onClick={() => onOpenAuth("register")}
              className="inline-flex items-center gap-2 px-5 py-3 rounded-xl border border-slate-700 hover:bg-slate-900 text-sm font-semibold"
            >
              Register New Organization
            </button>
          </div>
          <p className="text-xs text-amber-400/90 max-w-2xl mx-auto pt-2">
            Research & monitoring prototype — not a certified mine safety instrument and does not
            predict exact mine-collapse timing. Simulated data is always labeled SIMULATED.
          </p>
        </section>

        {/* Architecture & Features */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-10 grid grid-cols-1 md:grid-cols-3 gap-5">
          {[
            {
              icon: <Cpu className="w-5 h-5 text-indigo-400" />,
              title: "Node 1 & Node 2 Hardware",
              desc: "Supports MQ-4, MQ-135, MQ-2, DHT11, SW-520D, MPU6050, Piezo, HX711, and Ultrasonic sensors. Unavailable sensors report SENSOR_OFFLINE cleanly.",
            },
            {
              icon: <Wifi className="w-5 h-5 text-emerald-400" />,
              title: "Offline-First RPi 5 Edge",
              desc: "Local SQLite store-and-forward buffering and packet deduplication ensure telemetry survives internet dropouts and syncs on reconnect.",
            },
            {
              icon: <Activity className="w-5 h-5 text-amber-400" />,
              title: "Explainable ML Ensemble",
              desc: "NumPy Isolation Forest, PCA correlation residuals, and temporal rate-of-change z-scores with ranked feature explanations and cross-node fusion.",
            },
            {
              icon: <ShieldCheck className="w-5 h-5 text-cyan-400" />,
              title: "Multi-Tenant RBAC Security",
              desc: "Strict organization isolation, Admin/Operator/Viewer role separation, email or 8-char ID login, audit trails, and bcrypt password hashing.",
            },
            {
              icon: <Database className="w-5 h-5 text-purple-400" />,
              title: "Reports, Exports & Webhooks",
              desc: "Export telemetry/alerts CSV and shift Markdown reports, or dispatch real-time ntfy.sh / Slack / Discord notifications.",
            },
            {
              icon: <ShieldAlert className="w-5 h-5 text-rose-400" />,
              title: "Knowledge Hub & AI Co-Pilot",
              desc: "Integrated hardware reference, official MediaWiki search, and local/API-backed diagnostic summaries.",
            },
          ].map((item) => (
            <div
              key={item.title}
              className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-2"
            >
              <div className="p-2 w-fit rounded-lg bg-slate-800">{item.icon}</div>
              <h3 className="text-sm font-bold">{item.title}</h3>
              <p className="text-xs text-slate-400 leading-relaxed">{item.desc}</p>
            </div>
          ))}
        </section>

        {/* Subscription-ready plans preview (non-billing) */}
        <section className="max-w-6xl mx-auto px-4 sm:px-6 py-12">
          <div className="text-center mb-8">
            <h2 className="text-2xl font-bold">Commercial Plan Architecture</h2>
            <p className="text-xs text-slate-400 mt-1">
              Subscription-ready limits (payment billing disabled until merchant integration is configured)
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {[
              {
                name: "Starter",
                nodes: "Up to 5 Sensor Nodes",
                desc: "Ideal for university labs, pilot benches, and single-zone monitoring.",
              },
              {
                name: "Professional",
                nodes: "Up to 25 Sensor Nodes",
                desc: "Multi-site organizations, webhook push alerts, full audit trail & exports.",
              },
              {
                name: "Enterprise",
                nodes: "Custom Multi-Site Fleet",
                desc: "Dedicated PostgreSQL hosting, custom retention, and priority onboarding.",
              },
            ].map((plan) => (
              <div
                key={plan.name}
                className="rounded-xl border border-slate-800 bg-slate-900 p-6 flex flex-col justify-between space-y-4"
              >
                <div>
                  <div className="text-sm font-bold text-indigo-400">{plan.name}</div>
                  <div className="text-xl font-extrabold mt-1">{plan.nodes}</div>
                  <p className="text-xs text-slate-400 mt-2">{plan.desc}</p>
                </div>
                <button
                  onClick={() => onOpenAuth("register")}
                  className="w-full py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-xs font-semibold"
                >
                  Start Workspace
                </button>
              </div>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-800 py-6 text-center text-xs text-slate-500">
        CORE CUTTERS • Research & Industrial IoT Monitoring Platform • Not a certified life-safety instrument
      </footer>
    </div>
  );
}
