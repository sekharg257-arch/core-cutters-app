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
  DeviceStatusItem,
  FleetKpis,
  NodeConfigItem,
  TelemetryPacket,
} from "./types";

function DashboardShell() {
  const { user, loading, sessionMessage } = useAuth();
  const [authScreen, setAuthScreen] = useState<"landing" | "login" | "register">(() =>
    typeof window !== "undefined" && window.location.pathname === "/login" ? "login" : "landing"
  );
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [nodes, setNodes] = useState<NodeConfigItem[]>([]);
  const [devices, setDevices] = useState<DeviceStatusItem[]>([]);
  const [latestByNode, setLatestByNode] = useState<Record<string, TelemetryPacket | null>>({});
  const [kpis, setKpis] = useState<FleetKpis | null>(null);
  const [history, setHistory] = useState<TelemetryPacket[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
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
    const [n, devs, fleet, h, a] = await Promise.all([
      api.listNodes(),
      api.listDeviceStatus().catch(() => [] as DeviceStatusItem[]),
      api.getFleetSummary("live"),
      api.getTelemetryHistory("all", "live", 80),
      api.listAlerts("ALL", "ALL"),
    ]);
    setNodes(n);
    setDevices(devs);
    setLatestByNode(fleet.latest);
    setKpis(fleet.kpis);
    setHistory(h);
    setAlerts(a.filter((item) => !item.is_simulated));
  }, [user]);

  useEffect(() => {
    if (!user) return;
    loadAll().catch(() => {});
  }, [user, loadAll]);

  const handleWsTelemetry = useCallback((pkt: TelemetryPacket) => {
    if (pkt.is_simulated) return;
    setLatestByNode((prev) => ({ ...prev, [pkt.node_id]: pkt }));
    setHistory((prev) => [...prev.slice(-119), pkt]);
  }, []);

  const handleWsAlert = useCallback((alert: AlertItem) => {
    if (alert.is_simulated) return;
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
      <div className="min-h-screen flex items-center justify-center text-sm text-[#334155] dark:text-[#CBD5E1]">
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
  const dataMode: "live" | "waiting" = packets.length > 0 ? "live" : "waiting";

  const handleAcknowledgeCritical = async () => {
    if (user.role === "viewer" || openCriticalAlerts.length === 0) return;
    await Promise.all(
      openCriticalAlerts.map((a) =>
        api.updateAlert(a.id, "ACKNOWLEDGED", "Acknowledged via critical alarm banner")
      )
    );
    setAlerts((await api.listAlerts("ALL", "ALL")).filter((item) => !item.is_simulated));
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
          devices={devices}
          latestByNode={latestByNode}
          kpis={kpis}
          history={history}
          focusMode={focusMode}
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
