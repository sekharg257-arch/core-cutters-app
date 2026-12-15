export type RoleType = "admin" | "operator" | "viewer";
export type RiskLevel = "SAFE" | "WARNING" | "CRITICAL" | "INSUFFICIENT_DATA";
export type SensorHealthStatus =
  | "GOOD"
  | "ONLINE"
  | "DEGRADED"
  | "SENSOR_OFFLINE"
  | "STALE"
  | "FAULT"
  | "OFFLINE"
  | "NOT_INSTALLED"
  | "NOT_CALIBRATED"
  | "CALIBRATION_REQUIRED"
  | "RECALIBRATION_DUE"
  | "INVALID_DATA"
  | "PIEZO_DISCONNECTED";
export type ScenarioType =
  | "normal"
  | "gas_spike"
  | "structural_vibration"
  | "sensor_fault"
  | "critical_combined"
  | "worker_sos";

export interface User {
  id: number;
  org_id: number;
  username: string;
  email: string | null;
  user_code: string | null;
  full_name: string;
  role: RoleType;
  is_active: boolean;
  created_at: string;
}

export interface Organization {
  id: number;
  name: string;
  slug: string;
  plan: "starter" | "professional" | "enterprise";
  max_nodes: number;
  created_at: string;
}

export interface SiteItem {
  id: number;
  org_id: number;
  name: string;
  location: string;
  description: string;
  created_at: string;
}

export interface GeneratedCredentials {
  user: User;
  generated_user_id: string;
  generated_password: string;
}

export interface SensorHealthEntry {
  status: SensorHealthStatus;
  reasons: string[];
}

export interface ContributorItem {
  feature: string;
  label: string;
  domain: "gas" | "structural" | "environment";
  value: number;
  baseline_median: number;
  z_score: number | null;
  abs_z: number;
  summary: string;
}

export type WsConnectionState = "LIVE_WS" | "RECONNECTING" | "POLLING_FALLBACK";

export type HriCommandType =
  | "EVACUATE_BUZZER"
  | "LED_STROBE_WARN"
  | "ACK_SOS_RESCUE_DISPATCHED"
  | "SAFE_ALL_CLEAR";

export interface PrecursorChannelMetric {
  slope_5m: number;
  slope_15m: number;
  accel_5m: number;
  accel_15m: number;
  urgency: number;
  accelerating: boolean;
  below_critical_cutoff: boolean;
  samples: number;
}

export interface PrecursorDynamics {
  horizon_minutes: number[];
  timestamp_mode: string;
  overall_urgency: number;
  precursor_active: boolean;
  pre_threshold_lead: boolean;
  accelerating_channels: string[];
  leading_driver: string | null;
  max_slope_5m: number;
  max_slope_15m: number;
  max_accel_5m: number;
  max_accel_15m: number;
  summary: string;
  channels: Record<string, PrecursorChannelMetric>;
}

export interface ExposureAndFatigue {
  available: boolean;
  calibrated_ppm_required?: boolean;
  calibration_verified?: boolean;
  stel_15m_pct: number | null;
  twa_8h_pct: number | null;
  co_15m_mean_ppm: number | null;
  h2s_15m_mean_ppm: number | null;
  heat_fatigue_score: number;
  fatigue_status: "NOMINAL" | "MODERATE" | "ELEVATED" | "CRITICAL";
  dose_status: "NOMINAL" | "ELEVATED" | "CRITICAL" | "UNAVAILABLE_UNCALIBRATED";
  exposure_factors: string[];
}

export interface HriWorkerAssessment {
  available: boolean;
  status: "SAFE" | "WARNING" | "CRITICAL" | "UNAVAILABLE";
  worker_id: string | null;
  worker_name: string | null;
  helmet_battery_pct: number | null;
  vest_link_mode: string | null;
  local_alarm_active: boolean;
  heart_rate_bpm: number | null;
  spo2_pct: number | null;
  body_temp_c: number | null;
  fall_detected: boolean;
  sos_pressed: boolean;
  localized_zone?: string;
  strongest_anchor?: string | null;
  anchor_rssi_dbm?: number | null;
  lora_snr?: number | null;
  stel_15m_pct?: number;
  twa_8h_pct?: number;
  heat_fatigue_score?: number;
  compound_hazards: string[];
  recommended_hri_action: string;
  recommended_actions: string[];
}

export interface ExplainabilityData {
  model: string;
  model_name?: string;
  model_version?: string;
  training_accuracy?: number;
  model_is_synthetic?: boolean;
  training_data_source?: string;
  training_accuracy_note?: string;
  confidence?: number;
  rf_probability?: number;
  rf_hazard_score?: number;
  rf_predicted_class?: RiskLevel;
  rf_class_probabilities?: Record<string, number>;
  anomaly_score?: number;
  fused_risk_score?: number;
  noise_filtered_channels?: string[];
  feature_attributions?: { feature: string; label: string; impact_pct: number }[];
  microseismic_fft?: {
    available: boolean;
    dominant_freq_hz: number;
    high_freq_energy_ratio: number;
    microfracture_flag: boolean;
    summary: string;
  };
  calibration_applied?: boolean;
  calibration_method?: string;
  cross_sensor_features?: {
    gas_composite_ratio: number;
    structural_energy_index: number;
    seismic_imu_coherence: number;
  };
  downsampled_bucket?: string;
  sample_count?: number;
  summary: string;
  top_contributors: ContributorItem[];
  domain_scores: Record<string, number>;
  domain_risk_index?: Record<string, number>;
  detector_breakdown?: {
    isolation_forest: number;
    pca_residual: number;
    temporal_roc: number;
  };
  precursor_dynamics?: PrecursorDynamics;
  hri_worker_assessment?: HriWorkerAssessment;
  exposure_and_fatigue?: ExposureAndFatigue;
  temporal_alerts?: string[];
  cross_node: {
    correlated: boolean;
    summary: string;
  };
  fault_sensors: string[];
  offline_sensors: string[];
  baseline_samples?: number;
  disclaimer: string;
}

export interface AuditLogItem {
  id: number;
  org_id: number;
  timestamp: string;
  actor_username: string;
  actor_role: string;
  action: string;
  target: string;
  details: string;
}

export interface TelemetryPacket {
  id: number;
  org_id: number;
  node_id: string;
  packet_seq?: number | null;
  message_id?: string | null;
  gateway_id?: string | null;
  timestamp: string;
  is_simulated: boolean;
  scenario: string | null;
  readings: Record<string, string | number | boolean | null>;
  health: {
    sensors: Record<string, SensorHealthEntry>;
    summary: {
      total: number;
      counts: Record<string, number>;
      is_stale: boolean;
      age_seconds: number;
    };
  };
  anomaly_score: number | null;
  risk_level: RiskLevel;
  explainability: ExplainabilityData;
}

export interface AlertItem {
  id: number;
  org_id: number;
  node_id: string;
  timestamp: string;
  severity: "WARNING" | "CRITICAL" | "SENSOR_OFFLINE";
  title: string;
  message: string;
  explainability: ExplainabilityData;
  is_simulated: boolean;
  status: "OPEN" | "ACKNOWLEDGED" | "RESOLVED";
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  resolution_note: string | null;
  feedback_label?: "CONFIRMED_HAZARD" | "FALSE_ALARM" | null;
}

export interface ForecastPoint {
  step_min: number;
  timestamp: string;
  predicted: number;
  lower: number;
  upper: number;
  mq4_adc?: number;
  mq2_adc?: number;
  distance_cm?: number;
  hx711_raw?: number;
}

export interface ForecastResponse {
  available: boolean;
  node_id: string;
  horizon_minutes?: number;
  conformal_radius?: number;
  points: ForecastPoint[];
  estimated_time_to_critical_min: number | null;
  fukuzono_driver: string | null;
}

export interface NodeConfigItem {
  node_id: string;
  org_id: number;
  site_id: number;
  name: string;
  location_label: string;
  sensors: Record<string, "ACTIVE" | "SENSOR_OFFLINE" | "NOT_INSTALLED" | "NOT_CALIBRATED">;
  thresholds: Record<string, number>;
  calibration?: Record<string, number | string>;
  firmware_version: string;
  last_seen_at: string | null;
  updated_at: string;
}

export interface DeviceApiKeyItem {
  id: number;
  org_id: number;
  site_id: number;
  name: string;
  key_prefix: string;
  is_active: boolean;
  created_by: string;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface DeviceApiKeyCreatedItem extends DeviceApiKeyItem {
  api_key: string;
  warning: string;
}

export interface DeviceStatusItem {
  node_id: string;
  gateway_id: string;
  site_id: number;
  status: "ONLINE" | "OFFLINE" | "NOT_SEEN";
  gateway_status: "ONLINE" | "OFFLINE" | "NOT_SEEN";
  last_seen_at: string | null;
  last_heartbeat_at: string | null;
  last_message_id: string | null;
}

export interface GatewayItem {
  gateway_id: string;
  site_id: number;
  active: boolean;
  last_seen_at: string | null;
  status: "ONLINE" | "OFFLINE" | "NOT_SEEN";
  health_status: "ONLINE" | "DEGRADED";
}

export interface FleetKpis {
  total_sites: number;
  total_nodes: number;
  reporting_nodes: number;
  open_alerts: number;
  total_packets: number;
  live_packets: number;
  sim_packets: number;
  peak_anomaly_score: number;
}

export interface WebhookConfig {
  enabled: boolean;
  url: string;
  format: "ntfy" | "slack" | "discord" | "teams" | "json";
  min_severity: "WARNING" | "CRITICAL";
}

export interface GmailAlertConfig {
  enabled: boolean;
  recipients: string;
  min_severity: "WARNING" | "CRITICAL";
  smtp_configured?: boolean;
  sender?: string;
}

export interface SurfaceWeatherReport {
  source: string;
  live: boolean;
  latitude: number;
  longitude: number;
  observed_at: string;
  temperature_c: number;
  humidity_pct: number;
  surface_pressure_hpa: number;
  rainfall_mm: number;
  barometric_drop_hpa: number;
  methane_outgassing_risk: "LOW" | "MODERATE" | "ELEVATED";
  rainfall_seepage_risk: "LOW" | "ELEVATED";
  advisory: string;
}

export interface SurfaceConditionsReport extends SurfaceWeatherReport {
  cached: boolean;
  wind_speed_kmh: number;
  air_quality: {
    co_ug_m3: number | null;
    pm2_5_ug_m3: number | null;
    pm10_ug_m3: number | null;
  };
}

export interface RegionalSeismicEvent {
  id: string;
  magnitude: number | null;
  place: string;
  depth_km: number;
  distance_km: number;
  timestamp: string;
}

export interface RegionalSeismicReport {
  source: string;
  live: boolean;
  cached: boolean;
  latitude: number;
  longitude: number;
  radius_km: number;
  lookback_days: number;
  event_count: number;
  nearest_event: RegionalSeismicEvent | null;
  events: RegionalSeismicEvent[];
  tectonic_advisory: string;
}

export interface EnvironmentSummary {
  source: string;
  live: boolean;
  cached: boolean;
  latitude: number;
  longitude: number;
  surface_conditions: SurfaceConditionsReport;
  regional_seismic: RegionalSeismicReport;
}

export interface GmailInboxMessage {
  id: string;
  subject: string;
  sender: string;
  timestamp: string;
  snippet: string;
  unread: boolean;
  keywords: string[];
  source: string;
}

export interface SecurityAuditReport {
  environment: string;
  demo_mode: boolean;
  auth_posture: {
    jwt_algorithm: string;
    access_token_expire_minutes: number;
    ws_ticket_ttl_seconds: number;
    google_oauth_enabled: boolean;
  };
  role_permissions: Record<string, string[]>;
  env_checklist: Record<string, { configured: boolean; preview: string }>;
  recent_audit_entries: {
    id: number;
    timestamp: string | null;
    actor: string;
    role: string;
    action: string;
    target: string;
    details: string;
  }[];
}

export interface SystemTelemetryReport {
  host: {
    platform: string;
    release: string;
    cpu_count: number;
    ram_total_gb: number;
    ram_available_gb: number;
    ram_used_pct: number;
    disk_free_gb: number;
    disk_total_gb: number;
  };
  database: {
    engine: string;
    db_size_mb: number;
    wal_size_mb: number;
    rows: {
      telemetry: number;
      alerts: number;
      audit_logs: number;
      users: number;
    };
  };
}

export interface SimulatorStatus {
  running: boolean;
  scenario: ScenarioType;
  interval_seconds: number;
  ticks_generated: number;
  scenarios: Record<string, string>;
}

export interface MusterWorkerItem {
  node_id: string;
  worker_id: string | null;
  worker_name: string | null;
  localized_zone: string;
  strongest_anchor: string | null;
  rssi_dbm: number | null;
  last_heartbeat_at: string | null;
  age_seconds: number | null;
  status:
    | "ACTIVE_UNDERGROUND"
    | "SOS_CRITICAL"
    | "UNACCOUNTED"
    | "SURFACE_MUSTERED"
    | "WAITING_TELEMETRY";
  heart_rate_bpm: number | null;
  spo2_pct: number | null;
  stel_15m_pct: number;
  twa_8h_pct: number;
  heat_fatigue_score: number;
}

export interface MusterBoardResponse {
  evacuation_active: boolean;
  active_underground_count: number;
  surface_mustered_count: number;
  unaccounted_count: number;
  total_tracked_workers: number;
  workers: MusterWorkerItem[];
}

export interface IncidentBlackBoxPoint {
  id: number;
  timestamp: string;
  risk_level: RiskLevel;
  anomaly_score: number | null;
  readings: Record<string, string | number | boolean | null>;
  top_contributors: ContributorItem[];
  precursor_urgency: number | null;
  hri_status?: string;
  localized_zone?: string;
  exposure_and_fatigue?: ExposureAndFatigue;
}

export interface IncidentBlackBoxResponse {
  available: boolean;
  message?: string;
  alert_id?: number | null;
  node_id?: string;
  incident_timestamp?: string | null;
  severity?: string;
  title?: string;
  window_minutes: number;
  sample_count: number;
  peak_anomaly_score?: number;
  localized_zone?: string | null;
  top_xai_drivers?: ContributorItem[];
  exposure_and_fatigue?: ExposureAndFatigue;
  hri_worker_assessment?: HriWorkerAssessment;
  timeline: IncidentBlackBoxPoint[];
}
