import type {
  AlertItem,
  AuditLogItem,
  DeviceApiKeyCreatedItem,
  DeviceApiKeyItem,
  DeviceStatusItem,
  FleetKpis,
  GatewayItem,
  GeneratedCredentials,
  NodeConfigItem,
  Organization,
  RoleType,
  ScenarioType,
  SimulatorStatus,
  SiteItem,
  TelemetryPacket,
  User,
  WebhookConfig,
} from "../types";

const TOKEN_KEY = "core_cutters_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null, remember = true): void {
  localStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(TOKEN_KEY);
  if (token) {
    if (remember) {
      localStorage.setItem(TOKEN_KEY, token);
    } else {
      sessionStorage.setItem(TOKEN_KEY, token);
    }
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore JSON parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getSystemInfo: () =>
    request<{
      app_name: string;
      environment: string;
      demo_mode: boolean;
      version: string;
    }>("/api/v1/nodes/system/info"),

  login: (username: string, password: string) =>
    request<{ access_token: string; user: User; organization: Organization | null }>(
      "/api/v1/auth/login",
      {
        method: "POST",
        body: JSON.stringify({ username, password }),
      }
    ),

  register: (payload: {
    full_name: string;
    email: string;
    organization_name: string;
    password: string;
  }) =>
    request<{ access_token: string; user: User; organization: Organization | null }>(
      "/api/v1/auth/register",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  forgotPassword: (identifier: string) =>
    request<{
      accepted: boolean;
      message: string;
      email_delivery_configured: boolean;
      dev_reset_token?: string;
    }>("/api/v1/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ identifier }),
    }),

  resetPassword: (token: string, new_password: string) =>
    request<{ status: string; message: string }>("/api/v1/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ token, new_password }),
    }),

  changePassword: (current_password: string, new_password: string) =>
    request<{ status: string; message: string }>("/api/v1/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),

  me: () => request<User>("/api/v1/auth/me"),

  createWsTicket: () =>
    request<{ ticket: string; expires_in_seconds: number }>("/api/auth/ws-ticket", {
      method: "POST",
    }),

  getOrganization: () => request<Organization>("/api/v1/sites/organization"),

  listSites: () => request<SiteItem[]>("/api/v1/sites"),

  createSite: (payload: { name: string; location: string; description: string }) =>
    request<SiteItem>("/api/v1/sites", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listUsers: () => request<User[]>("/api/v1/auth/users"),

  createUser: (payload: {
    username: string;
    email?: string;
    full_name: string;
    password: string;
    role: RoleType;
  }) =>
    request<User>("/api/v1/auth/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  generateUserCredentials: (payload: {
    full_name: string;
    email?: string;
    role: RoleType;
  }) =>
    request<GeneratedCredentials>("/api/v1/auth/users/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateUser: (userId: number, payload: { role?: RoleType; is_active?: boolean }) =>
    request<User>(`/api/v1/auth/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getFleetSummary: (mode: "all" | "simulated" | "live" = "all") =>
    request<{ latest: Record<string, TelemetryPacket | null>; kpis: FleetKpis }>(
      `/api/v1/telemetry/fleet?mode=${mode}`
    ),

  getTelemetryHistory: (
    nodeId = "all",
    mode: "all" | "simulated" | "live" = "all",
    limit = 60,
    hours?: number,
    bucket: "auto" | "raw" | "1m" | "5m" | "1h" = "auto"
  ) => {
    const params = new URLSearchParams({
      node_id: nodeId,
      mode,
      limit: String(limit),
      bucket,
    });
    if (hours !== undefined) {
      params.set("hours", String(hours));
    }
    return request<TelemetryPacket[]>(`/api/v1/telemetry/history?${params.toString()}`);
  },

  getSimulatorStatus: () => request<SimulatorStatus>("/api/v1/telemetry/simulator/status"),

  controlSimulator: (running: boolean, scenario: ScenarioType, interval_seconds: number) =>
    request<SimulatorStatus>("/api/v1/telemetry/simulator/control", {
      method: "POST",
      body: JSON.stringify({ running, scenario, interval_seconds }),
    }),

  pulseSimulator: () =>
    request<{ generated: TelemetryPacket[] }>("/api/v1/telemetry/simulator/pulse", {
      method: "POST",
    }),

  listAlerts: (statusFilter = "ALL", severity = "ALL") =>
    request<AlertItem[]>(
      `/api/v1/alerts?status_filter=${statusFilter}&severity=${severity}&limit=100`
    ),

  updateAlert: (
    alertId: number,
    status: "ACKNOWLEDGED" | "RESOLVED",
    resolution_note?: string
  ) =>
    request<AlertItem>(`/api/v1/alerts/${alertId}`, {
      method: "PATCH",
      body: JSON.stringify({ status, resolution_note }),
    }),

  downloadAlertsCsv: async () => {
    const token = getStoredToken();
    const res = await fetch("/api/v1/alerts/export.csv", {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error("Failed to export CSV");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "core_cutters_alerts.csv";
    a.click();
    URL.revokeObjectURL(url);
  },

  downloadTelemetryCsv: async (
    nodeId = "all",
    mode: "all" | "simulated" | "live" = "all"
  ) => {
    const token = getStoredToken();
    const res = await fetch(
      `/api/v1/telemetry/export.csv?node_id=${nodeId}&mode=${mode}&limit=500`,
      { headers: token ? { Authorization: `Bearer ${token}` } : {} }
    );
    if (!res.ok) throw new Error("Failed to export telemetry CSV");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "core_cutters_telemetry.csv";
    a.click();
    URL.revokeObjectURL(url);
  },

  listAuditLogs: () => request<AuditLogItem[]>("/api/v1/audit?limit=100"),

  downloadShiftReport: async () => {
    const token = getStoredToken();
    const res = await fetch("/api/v1/audit/shift-report.md", {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error("Failed to generate shift report");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "core_cutters_shift_report.md";
    a.click();
    URL.revokeObjectURL(url);
  },

  askAiAdvisor: (node_id: string, question?: string) =>
    request<{
      mode: "local_deterministic" | "live_llm";
      provider: string;
      advisory: string;
      recommended_actions: string[];
      disclaimer: string;
    }>("/api/v1/ai/analyze", {
      method: "POST",
      body: JSON.stringify({ node_id, question: question || null }),
    }),

  listNodes: () => request<NodeConfigItem[]>("/api/v1/nodes"),

  listDeviceStatus: () => request<DeviceStatusItem[]>("/api/v1/devices/status"),

  listDeviceApiKeys: () => request<DeviceApiKeyItem[]>("/api/v1/devices/api-keys"),

  createDeviceApiKey: (name: string, site_id: number) =>
    request<DeviceApiKeyCreatedItem>("/api/v1/devices/api-keys", {
      method: "POST",
      body: JSON.stringify({ name, site_id }),
    }),

  revokeDeviceApiKey: async (keyId: number) => {
    const token = getStoredToken();
    const response = await fetch(`/api/v1/devices/api-keys/${keyId}`, {
      method: "DELETE",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) {
      let detail = `Request failed (${response.status})`;
      try {
        const body = await response.json();
        if (body?.detail) detail = String(body.detail);
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
  },

  calibrateNode: (
    nodeId: string,
    payload: {
      hx711_tare?: number;
      distance_baseline_cm?: number;
      mq4_baseline_adc?: number;
      mq135_baseline_adc?: number;
      mq2_baseline_adc?: number;
      auto_zero_from_latest?: boolean;
    }
  ) =>
    request<NodeConfigItem>(`/api/v1/devices/nodes/${encodeURIComponent(nodeId)}/calibrate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  resetNodeCalibration: (nodeId: string) =>
    request<NodeConfigItem>(`/api/v1/devices/nodes/${encodeURIComponent(nodeId)}/calibrate`, {
      method: "DELETE",
    }),

  listGateways: () => request<GatewayItem[]>("/api/v1/devices/gateways"),

  registerGateway: (gateway_id: string, site_id: number) =>
    request<{ gateway_id: string; site_id: number; cloud_key: string; warning: string }>(
      "/api/v1/devices/gateways",
      { method: "POST", body: JSON.stringify({ gateway_id, site_id }) }
    ),

  attachDevice: (node_id: string, gateway_id: string) =>
    request<{ node_id: string; gateway_id: string; site_id: number }>("/api/v1/devices/nodes", {
      method: "POST",
      body: JSON.stringify({ node_id, gateway_id }),
    }),

  revokeGateway: async (gateway_id: string) => {
    const token = getStoredToken();
    const response = await fetch(`/api/v1/devices/gateways/${encodeURIComponent(gateway_id)}`, {
      method: "DELETE",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) {
      let detail = `Request failed (${response.status})`;
      try {
        const body = await response.json();
        if (body?.detail) detail = String(body.detail);
      } catch {
        // Keep the HTTP status when the server response has no JSON body.
      }
      throw new Error(detail);
    }
  },

  provisionNode: (payload: {
    node_id: string;
    site_id?: number;
    name: string;
    location_label: string;
    profile: "structural_gas" | "environmental_gas";
  }) =>
    request<NodeConfigItem>("/api/v1/nodes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getWebhookConfig: () => request<WebhookConfig>("/api/v1/nodes/system/webhook"),

  updateWebhookConfig: (payload: WebhookConfig) =>
    request<WebhookConfig>("/api/v1/nodes/system/webhook", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  testWebhook: () =>
    request<{ delivered: boolean; detail: string }>("/api/v1/nodes/system/webhook/test", {
      method: "POST",
    }),

  updateNode: (
    nodeId: string,
    payload: {
      location_label?: string;
      site_id?: number;
      sensors?: Record<string, "ACTIVE" | "SENSOR_OFFLINE" | "NOT_INSTALLED" | "NOT_CALIBRATED">;
      thresholds?: Record<string, number>;
    }
  ) =>
    request<NodeConfigItem>(`/api/v1/nodes/${nodeId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  getKnowledgeDocs: () =>
    request<{
      curated: { id: string; category: string; title: string; summary: string; notes: string }[];
      external_links: { title: string; url: string; source: string }[];
      disclaimer: string;
    }>("/api/v1/knowledge/docs"),

  searchWikipedia: (topic: string) =>
    request<{
      found: boolean;
      title: string;
      summary: string;
      source_url: string;
      source: string;
      retrieved_at: string;
      disclaimer: string;
    }>(`/api/v1/knowledge/wikipedia?topic=${encodeURIComponent(topic)}`),
};
