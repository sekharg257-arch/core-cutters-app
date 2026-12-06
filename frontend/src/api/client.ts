import type {
  AlertItem,
  AuditLogItem,
  DeviceApiKeyCreatedItem,
  DeviceApiKeyItem,
  DeviceStatusItem,
  EnvironmentSummary,
  FleetKpis,
  ForecastResponse,
  GatewayItem,
  GeneratedCredentials,
  GmailAlertConfig,
  GmailInboxMessage,
  HriCommandType,
  IncidentBlackBoxResponse,
  MusterBoardResponse,
  NodeConfigItem,
  Organization,
  RegionalSeismicReport,
  RoleType,
  ScenarioType,
  SecurityAuditReport,
  SimulatorStatus,
  SiteItem,
  SurfaceConditionsReport,
  SurfaceWeatherReport,
  SystemTelemetryReport,
  TelemetryPacket,
  User,
  WebhookConfig,
} from "../types";

const TOKEN_KEY = "core_cutters_token";
const API_BASE_URL = (import.meta.env.VITE_API_URL || "").trim().replace(/\/+$/, "");

function resolveApiUrl(path: string): string {
  if (!API_BASE_URL || /^https?:\/\//i.test(path)) {
    return path;
  }
  return `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

export class UnauthorizedError extends Error {
  status = 401;
  constructor(message = "Session expired, please sign in again.") {
    super(message);
    this.name = "UnauthorizedError";
  }
}

type UnauthorizedListener = (message: string) => void;
const unauthorizedListeners = new Set<UnauthorizedListener>();

export function subscribeUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

function handleUnauthorizedResponse(path: string, message: string): never {
  const isAuthEndpoint =
    path.startsWith("/api/v1/auth/login") || path.startsWith("/api/v1/auth/register");
  if (!isAuthEndpoint) {
    setStoredToken(null);
    unauthorizedListeners.forEach((cb) => cb("Session expired, please sign in again."));
  }
  throw new UnauthorizedError(message);
}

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

function extractErrorDetail(body: unknown, status: number, statusText?: string): string {
  if (body && typeof body === "object") {
    const rec = body as { detail?: unknown; error?: unknown; message?: unknown };
    if (Array.isArray(rec.detail) && rec.detail.length > 0) {
      const parts = rec.detail
        .slice(0, 4)
        .map((item) => {
          if (item && typeof item === "object") {
            const it = item as { loc?: unknown[]; msg?: unknown };
            const loc = Array.isArray(it.loc) ? it.loc.slice(1).join(".") : "";
            const msg = it.msg ? String(it.msg) : "Invalid field";
            return loc ? `${loc}: ${msg}` : msg;
          }
          return String(item);
        });
      return parts.join("; ");
    }
    if (typeof rec.detail === "string" && rec.detail.trim()) return rec.detail;
    if (typeof rec.error === "string" && rec.error.trim()) return rec.error;
    if (typeof rec.message === "string" && rec.message.trim()) return rec.message;
  }
  return statusText ? `Request failed (${status} ${statusText})` : `Request failed (${status})`;
}

async function authFetch(
  path: string,
  options: RequestInit & { timeoutMs?: number } = {}
): Promise<Response> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const { timeoutMs = 15000, ...fetchOpts } = options;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(resolveApiUrl(path), {
      ...fetchOpts,
      headers,
      signal: fetchOpts.signal ?? controller.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new Error(`Request timed out after ${Math.round(timeoutMs / 1000)}s — check backend or gateway connectivity.`);
    }
    throw new Error(
      err instanceof Error
        ? `Network error: ${err.message}`
        : "Unable to reach CORE CUTTERS backend server."
    );
  } finally {
    window.clearTimeout(timer);
  }
  if (res.status === 401) {
    let detail = "Session expired, please sign in again.";
    try {
      const body = await res.clone().json();
      detail = extractErrorDetail(body, 401, res.statusText);
    } catch {
      // ignore JSON parse error
    }
    handleUnauthorizedResponse(path, detail);
  }
  return res;
}

async function request<T>(
  path: string,
  options: RequestInit & { timeoutMs?: number } = {}
): Promise<T> {
  const res = await authFetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers as Record<string, string> | undefined),
    },
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = extractErrorDetail(body, res.status, res.statusText);
    } catch {
      if (res.statusText) detail = `Request failed (${res.status} ${res.statusText})`;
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

  getGoogleAuthConfig: () =>
    request<{ enabled: boolean; client_id: string; provider: string; message: string }>(
      "/api/v1/auth/google/config"
    ),

  requestRecoveryOtp: (identifier: string) =>
    request<{
      accepted: boolean;
      email_sent: boolean;
      delivery_mode: string;
      masked_email: string | null;
      message: string;
      demo_otp?: string;
    }>("/api/v1/auth/recover/request-otp", {
      method: "POST",
      body: JSON.stringify({ identifier }),
    }),

  verifyRecoveryOtp: (identifier: string, otp: string, new_password: string) =>
    request<{ status: string; message: string }>("/api/v1/auth/recover/verify-otp", {
      method: "POST",
      body: JSON.stringify({ identifier, otp, new_password }),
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

  getForecast: (nodeId = "node_1", mode: "all" | "simulated" | "live" = "all") =>
    request<ForecastResponse>(
      `/api/v1/telemetry/forecast?node_id=${encodeURIComponent(nodeId)}&mode=${mode}`
    ),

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

  submitAlertFeedback: (
    alertId: number,
    label: "CONFIRMED_HAZARD" | "FALSE_ALARM",
    notes = ""
  ) =>
    request<{ id: number; alert_id: number; label: string }>(
      `/api/v1/alerts/${alertId}/feedback`,
      {
        method: "POST",
        body: JSON.stringify({ label, notes }),
      }
    ),

  getMlMetrics: () =>
    request<{
      metrics: Record<string, unknown>;
      real_dataset_metrics?: {
        generated_at?: string;
        split_strategy?: string;
        datasets?: Record<
          string,
          {
            name: string;
            dataset_source: string;
            sample_count: number;
            accuracy: number;
            f1_macro: number;
            roc_auc: number;
            isolation_forest_roc_auc?: number;
            optimal_threshold?: number;
            calibrated_f1_macro?: number;
          }
        >;
        summary?: {
          datasets_evaluated: number;
          avg_accuracy: number;
          avg_f1_macro: number;
          avg_roc_auc: number;
        };
        disclaimer?: string;
      };
      feedback_samples: number;
    }>("/api/v1/ml/metrics"),

  retrainMlModel: () =>
    request<{
      retrained: boolean;
      swapped: boolean;
      active_f1: number;
      new_f1: number;
      feedback_samples_used: number;
      metrics: Record<string, unknown>;
    }>("/api/v1/ml/retrain", { method: "POST" }),

  downloadEsp32Header: async () => {
    const res = await authFetch("/api/v1/ml/export-esp32-header");
    if (!res.ok) throw new Error("Failed to export ESP32 TinyML header");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "core_cutters_tinyml.h";
    a.click();
    URL.revokeObjectURL(url);
  },

  downloadAlertsCsv: async () => {
    const res = await authFetch("/api/v1/alerts/export.csv");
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
    const res = await authFetch(
      `/api/v1/telemetry/export.csv?node_id=${nodeId}&mode=${mode}&limit=500`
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
    const res = await authFetch("/api/v1/audit/shift-report.md");
    if (!res.ok) throw new Error("Failed to generate shift report");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "core_cutters_shift_report.md";
    a.click();
    URL.revokeObjectURL(url);
  },

  downloadShiftReportPdf: async () => {
    const res = await authFetch("/api/v1/audit/shift-report/pdf");
    if (!res.ok) throw new Error("Failed to generate PDF shift report");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "core_cutters_shift_report.pdf";
    a.click();
    URL.revokeObjectURL(url);
  },

  askAiAdvisor: (node_id: string, question?: string, force_refresh = false) =>
    request<{
      mode: "local_deterministic" | "live_llm";
      provider: "gemini" | "local_fallback";
      model: string;
      model_used?: string;
      root_cause: string;
      sensor_fault_likelihood: string;
      severity_assessment: string;
      advisory: string;
      recommended_actions: string[];
      citations?: {
        id: string;
        source: string;
        category: string;
        title: string;
        content: string;
        score: number;
      }[];
      cached?: boolean;
      disclaimer: string;
    }>("/api/v1/ai/diagnose", {
      method: "POST",
      body: JSON.stringify({ node_id, question: question || null, force_refresh }),
    }),

  chatWithCopilot: (question: string, node_id = "node_1") =>
    request<{
      answer: string;
      citations: {
        id: string;
        source: string;
        category: string;
        title: string;
        content: string;
        score: number;
      }[];
      provider: "gemini" | "local_fallback";
      model_used: string;
      mode: "local_deterministic" | "live_llm";
      context_summary: string;
    }>("/api/v1/ai/chat", {
      method: "POST",
      body: JSON.stringify({ question, node_id }),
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
    profile: "structural_gas" | "environmental_gas" | "wearable_hri";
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

  getEvacuationRoute: (startNode = "node_1") =>
    request<{
      start_node: string;
      target_portal: string;
      path: string[];
      edges_used: { from: string; to: string; distance_m: number; airflow: string }[];
      total_distance_m: number;
      route_risk_cost: number;
      blocked_nodes: string[];
      warning_nodes: string[];
      guidance: string;
      spatial_correlation: {
        correlated: boolean;
        event_type: string | null;
        affected_nodes: string[];
        summary: string;
      };
      graph: {
        nodes: {
          id: string;
          label: string;
          kind: string;
          x: number;
          y: number;
          z: number;
          risk_level: string;
          anomaly_score: number | null;
        }[];
        edges: { source: string; target: string; distance_m: number; airflow: string }[];
      };
    }>(`/api/v1/sites/evacuation-route?start_node=${encodeURIComponent(startNode)}`),

  issueDownlinkCommand: (nodeId: string, command: string, params: Record<string, unknown> = {}) =>
    request<{
      id: number;
      node_id: string;
      command: string;
      status: string;
      issued_by: string;
      acked_at: string | null;
      created_at: string;
    }>(`/api/v1/devices/nodes/${encodeURIComponent(nodeId)}/command`, {
      method: "POST",
      body: JSON.stringify({ command, params }),
    }),

  listDownlinkCommands: (limit = 20) =>
    request<
      {
        id: number;
        node_id: string;
        command: string;
        status: string;
        issued_by: string;
        acked_at: string | null;
        created_at: string;
      }[]
    >(`/api/v1/devices/commands?limit=${limit}`),

  verifyAuditLedger: () =>
    request<{
      status: "VERIFIED" | "TAMPERED";
      total_entries: number;
      chain_head_hash: string;
      broken_ids: number[];
    }>("/api/v1/audit/verify"),

  runStressTest: (scenario: "VENTILATION_FAILURE" | "METHANE_SURGE" | "ROOF_SAG_CASCADE") =>
    request<{ scenario: string; is_simulated: boolean; generated: unknown[] }>(
      `/api/v1/telemetry/stress-test?scenario=${encodeURIComponent(scenario)}`,
      { method: "POST" }
    ),

  getGmailConfig: () => request<GmailAlertConfig>("/api/v1/notifications/gmail-config"),

  updateGmailConfig: (payload: GmailAlertConfig) =>
    request<GmailAlertConfig>("/api/v1/notifications/gmail-config", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  testGmail: (recipient?: string, kind: "hazard" | "shift_summary" = "hazard") =>
    request<{
      delivered: boolean;
      mode: string;
      detail: string;
      setup_instructions?: string;
    }>("/api/v1/notifications/test-gmail", {
      method: "POST",
      body: JSON.stringify({ recipient: recipient || null, kind }),
    }),

  testWebhookDirect: (url?: string, format?: WebhookConfig["format"]) =>
    request<{ delivered: boolean; detail: string; format: string }>(
      "/api/v1/notifications/webhook-test",
      {
        method: "POST",
        body: JSON.stringify({ url: url || null, format: format || null }),
      }
    ),

  getSurfaceWeather: () =>
    request<SurfaceWeatherReport>("/api/v1/environment/surface-weather"),

  getSurfaceConditions: () =>
    request<SurfaceConditionsReport>("/api/v1/environment/surface-conditions"),

  getRegionalSeismic: () =>
    request<RegionalSeismicReport>("/api/v1/environment/regional-seismic"),

  getEnvironmentSummary: (lat?: number, lon?: number) => {
    const params = new URLSearchParams();
    if (lat !== undefined) params.set("lat", String(lat));
    if (lon !== undefined) params.set("lon", String(lon));
    const qs = params.toString();
    return request<EnvironmentSummary>(`/api/v1/environment/summary${qs ? `?${qs}` : ""}`);
  },

  dispatchHriCommand: (
    node_id: string,
    command: HriCommandType,
    params: Record<string, unknown> = {}
  ) =>
    request<{
      id: number;
      org_id: number;
      site_id: number;
      node_id: string;
      command: string;
      status: string;
      issued_by: string;
      created_at: string;
    }>("/api/v1/commands/dispatch", {
      method: "POST",
      body: JSON.stringify({ node_id, command, params }),
    }),

  downloadTelemetryExport: async (
    format: "csv" | "json",
    nodeId = "all",
    mode: "all" | "simulated" | "live" = "all"
  ) => {
    const res = await authFetch(
      `/api/v1/telemetry/export?format=${format}&node_id=${encodeURIComponent(nodeId)}&mode=${mode}`
    );
    if (!res.ok) throw new Error(`Failed to export ${format.toUpperCase()} telemetry`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `core_cutters_telemetry.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  },

  getGmailInbox: (limit = 15, q = "") =>
    request<{
      configured: boolean;
      mode: string;
      detail?: string;
      setup_instructions?: string;
      messages: GmailInboxMessage[];
      count: number;
    }>(`/api/v1/gmail/inbox?limit=${limit}${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}`),

  sendGmail: (to: string, subject: string, body: string) =>
    request<{ delivered: boolean; mode: string; detail: string; setup_instructions?: string }>(
      "/api/v1/gmail/send",
      {
        method: "POST",
        body: JSON.stringify({ to, subject, body }),
      }
    ),

  testGmailConnection: () =>
    request<{
      imap_ok: boolean;
      imap_detail: string;
      smtp: { delivered: boolean; mode: string; detail: string; setup_instructions?: string };
    }>("/api/v1/gmail/test", { method: "POST" }),

  syncGmailCommands: () =>
    request<{
      mode: string;
      scanned: number;
      commands_logged: number;
      commands: { id: string; subject: string; sender: string; keywords: string[] }[];
    }>("/api/v1/gmail/sync-commands", { method: "POST" }),

  squirtAlert: (payload: {
    title: string;
    message: string;
    severity: "WARNING" | "CRITICAL";
    node_id: string;
  }) =>
    request<{
      dispatched: boolean;
      channels: Record<string, Record<string, unknown>>;
    }>("/api/v1/ops/squirt-alert", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getSecurityAudit: () => request<SecurityAuditReport>("/api/v1/ops/security-audit"),

  queueOpsNodeCommand: (node_id: string, command: string, reason = "") =>
    request<{ id: number; node_id: string; command: string; status: string; issued_by: string }>(
      "/api/v1/ops/node-command",
      {
        method: "POST",
        body: JSON.stringify({ node_id, command, reason }),
      }
    ),

  getSystemTelemetry: () => request<SystemTelemetryReport>("/api/v1/ops/system-telemetry"),

  getMusterBoard: () => request<MusterBoardResponse>("/api/v1/ops/muster"),

  getIncidentBlackBox: (nodeId?: string, alertId?: number, minutes = 10) => {
    const qs = new URLSearchParams({ minutes: String(minutes) });
    if (nodeId) qs.set("node_id", nodeId);
    if (alertId !== undefined) qs.set("alert_id", String(alertId));
    return request<IncidentBlackBoxResponse>(`/api/v1/ops/incident-blackbox?${qs.toString()}`);
  },
};
