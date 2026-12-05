import { useCallback, useEffect, useState } from "react";
import { api } from "./api/client";
import { Layout, type NavTab } from "./components/Layout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import { useTelemetrySocket } from "./hooks/useTelemetrySocket";
import { AdminPage } from "./pages/AdminPage";
import { AlertsPage } from "./pages/AlertsPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { KnowledgeHubPage } from "./pages/KnowledgeHubPage";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SettingsPage } from "./pages/SettingsPage";
import type {
  AlertItem,
  FleetKpis,
  NodeConfigItem,
  ScenarioType,
  SimulatorStatus,
  TelemetryPacket,
} from "./types";

function DashboardShell() {
  const { user, loading, sessionMessage } = useAuth();
  const [authScreen, setAuthScreen] = useState<"landing" | "login" | "register">(() =>
    typeof window !== "undefined" && window.location.pathname === "/login" ? "login" : "landing"
  );
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [nodes, setNodes] = useState<NodeConfigItem[]>([]);
  const [latestByNode, setLatestByNode] = useState<Record<string, TelemetryPacket | null>>({});
  const [kpis, setKpis] = useState<FleetKpis | null>(null);
  const [history, setHistory] = useState<TelemetryPacket[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [simStatus, setSimStatus] = useState<SimulatorStatus | null>(null);
  const [focusMode, setFocusMode] = useState(false);

  // Reset tab if current user's role does not permit activeTab
  useEffect(() => {
    if (!user) return;
    if (user.role === "viewer" && !["overview", "analytics", "knowledge"].includes(activeTab)) {
      setActiveTab("overview");
    } else if (user.role === "operator" && activeTab === "admin") {
      setActiveTab("overview");
    }
  }, [user, activeTab]);

  const loadAll = useCallback(async () => {
    if (!user) return;
    const [n, fleet, h, a, s] = await Promise.all([
      api.listNodes(),
      api.getFleetSummary("all"),
      api.getTelemetryHistory("all", "all", 80),
      api.listAlerts("ALL", "ALL"),
      api.getSimulatorStatus(),
    ]);
    setNodes(n);
    setLatestByNode(fleet.latest);
    setKpis(fleet.kpis);
    setHistory(h);
    setAlerts(a);
    setSimStatus(s);
  }, [user]);

  useEffect(() => {
    if (!user) return;
    loadAll().catch(() => {});
  }, [user, loadAll]);

  const handleWsTelemetry = useCallback((pkt: TelemetryPacket) => {
    setLatestByNode((prev) => ({ ...prev, [pkt.node_id]: pkt }));
    setHistory((prev) => [...prev.slice(-119), pkt]);
  }, []);

  const handleWsAlert = useCallback((alert: AlertItem) => {
    setAlerts((prev) => [alert, ...prev.slice(0, 99)]);
  }, []);

  const wsState = useTelemetrySocket({
    enabled: Boolean(user),
    onTelemetry: handleWsTelemetry,
    onAlert: handleWsAlert,
    onPollFallback: loadAll,
  });

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-slate-500">
        Loading CORE CUTTERS session...
      </div>
    );
  }

  if (!user) {
    if (authScreen === "landing" && !sessionMessage && window.location.pathname !== "/login") {
      return <LandingPage onOpenAuth={(m) => setAuthScreen(m)} />;
    }
    return (
      <LoginPage
        initialMode={authScreen === "register" ? "register" : "login"}
        onBackToLanding={() => {
          if (window.location.pathname === "/login") {
            window.history.replaceState({}, "", "/");
          }
          setAuthScreen("landing");
        }}
      />
    );
  }

  const handleSimControl = async (
    running: boolean,
    scenario: ScenarioType,
    interval: number
  ) => {
    const updated = await api.controlSimulator(running, scenario, interval);
    setSimStatus((prev) => (prev ? { ...prev, ...updated } : null));
  };

  const handleSimPulse = async () => {
    await api.pulseSimulator();
    await loadAll();
  };

  const openAlertsCount = alerts.filter((a) => a.status === "OPEN").length;
  const openCriticalAlerts = alerts.filter(
    (a) => a.status === "OPEN" && a.severity === "CRITICAL"
  );
  const packets = Object.values(latestByNode).filter((p): p is TelemetryPacket => p !== null);
  const criticalNodes = packets
    .filter((p) => p.risk_level === "CRITICAL")
    .map((p) => p.node_id);
  const overallRisk: "SAFE" | "WARNING" | "CRITICAL" | "INSUFFICIENT_DATA" =
    criticalNodes.length > 0 || openCriticalAlerts.length > 0
      ? "CRITICAL"
      : packets.some((p) => p.risk_level === "WARNING")
        ? "WARNING"
        : packets.some((p) => p.risk_level === "SAFE")
          ? "SAFE"
          : "INSUFFICIENT_DATA";
  const hasLive = packets.some((p) => !p.is_simulated);
  const hasSim = packets.some((p) => p.is_simulated);
  const dataMode: "simulated" | "live" | "mixed" | "waiting" =
    hasLive && hasSim
      ? "mixed"
      : hasLive
      ? "live"
      : hasSim || simStatus?.running
      ? "simulated"
      : "waiting";

  const handleAcknowledgeCritical = async () => {
    if (user.role === "viewer" || openCriticalAlerts.length === 0) return;
    await Promise.all(
      openCriticalAlerts.map((a) =>
        api.updateAlert(a.id, "ACKNOWLEDGED", "Acknowledged via critical alarm banner")
      )
    );
    setAlerts(await api.listAlerts("ALL", "ALL"));
  };

  return (
    <Layout
      activeTab={activeTab}
      onTabChange={setActiveTab}
      openAlertsCount={openAlertsCount}
      kpis={kpis}
      dataMode={dataMode}
      wsState={wsState}
      criticalNodes={criticalNodes}
      openCriticalAlerts={openCriticalAlerts}
      overallRisk={overallRisk}
      focusMode={focusMode}
      onToggleFocusMode={() => setFocusMode((f) => !f)}
      onAcknowledgeCritical={handleAcknowledgeCritical}
    >
      {activeTab === "overview" && (
        <OverviewPage
          nodes={nodes}
          latestByNode={latestByNode}
          kpis={kpis}
          history={history}
          simStatus={simStatus}
          focusMode={focusMode}
          onSimControl={handleSimControl}
          onSimPulse={handleSimPulse}
        />
      )}
      {activeTab === "analytics" && <AnalyticsPage history={history} />}
      {activeTab === "alerts" && user.role !== "viewer" && (
        <AlertsPage
          alerts={alerts}
          onRefresh={async () => {
            setAlerts(await api.listAlerts("ALL", "ALL"));
          }}
        />
      )}
      {activeTab === "settings" && user.role !== "viewer" && (
        <SettingsPage
          nodes={nodes}
          onNodesUpdated={async () => {
            await loadAll();
          }}
        />
      )}
      {activeTab === "knowledge" && (
        <KnowledgeHubPage
          node1={latestByNode["node_1"] ?? null}
          node2={latestByNode["node_2"] ?? null}
        />
      )}
      {activeTab === "admin" && user.role === "admin" && (
        <AdminPage
          nodeCount={nodes.length}
          onDataChanged={async () => {
            await loadAll();
          }}
        />
      )}
    </Layout>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <DashboardShell />
      </AuthProvider>
    </ThemeProvider>
  );
}
