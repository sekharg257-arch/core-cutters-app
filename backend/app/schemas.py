"""Pydantic v2 request and response contracts."""

from datetime import datetime, timezone
import math
import re
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_clean_text(value: str | None) -> str | None:
    """Strip ASCII control characters and outer whitespace from user-entered text."""
    if value is None:
        return None
    return _CONTROL_CHARS_RE.sub("", value).strip()


RoleType = Literal["admin", "operator", "viewer"]
PlanType = Literal["starter", "professional", "enterprise"]
ScenarioType = Literal[
    "normal",
    "gas_spike",
    "structural_vibration",
    "sensor_fault",
    "critical_combined",
    "worker_sos",
]


class LoginRequest(BaseModel):
    # Supports username, email (e.g. king@mine.com), or 8-char user_code
    username: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=4, max_length=128)


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=160, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    organization_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=72)
    username: str | None = Field(default=None, min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=4, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=160)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=16, max_length=128)
    new_password: str = Field(min_length=8, max_length=72)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    org_id: int
    username: str
    email: str | None = None
    user_code: str | None = None
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    plan: str
    max_nodes: int
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    organization: OrganizationOut | None = None


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str | None = Field(default=None, max_length=160)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=6, max_length=72)
    role: RoleType = "viewer"


class GenerateUserRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    role: RoleType = "viewer"


class GeneratedCredentialsOut(BaseModel):
    user: UserOut
    generated_user_id: str
    generated_password: str


class UserUpdate(BaseModel):
    role: RoleType | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=120)


class SiteCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    location: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)

    @field_validator("name", "location", "description", mode="before")
    @classmethod
    def _clean_site_fields(cls, v: Any) -> Any:
        return sanitize_clean_text(v) if isinstance(v, str) else v


class SiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    org_id: int
    name: str
    location: str
    description: str
    created_at: datetime


_WEARABLE_STRING_FIELDS = {"worker_id", "worker_name", "vest_link_mode", "led_status", "muster_status"}


class TelemetryIngestRequest(BaseModel):
    node_id: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    node_type: Literal["tunnel", "wearable"] = "tunnel"
    packet_seq: int | None = Field(default=None, ge=0)
    timestamp: datetime | None = None
    is_simulated: bool = False
    scenario: str | None = Field(default=None, max_length=48)
    firmware_version: str | None = Field(default=None, max_length=32)
    lora_rssi: float | None = Field(default=None, ge=-160.0, le=0.0)
    rssi_dbm: float | None = Field(default=None, ge=-160.0, le=0.0)
    lora_snr: float | None = Field(default=None, ge=-40.0, le=30.0)
    snr_db: float | None = Field(default=None, ge=-40.0, le=30.0)
    battery_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    anchor_rssi_map: dict[str, float] | None = None
    readings: dict[str, Any]

    @field_validator("timestamp")
    @classmethod
    def validate_optional_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("timestamp must include a timezone (UTC).")
        if value.astimezone(timezone.utc).timestamp() > datetime.now(timezone.utc).timestamp() + 300:
            raise ValueError("timestamp cannot be more than five minutes in the future.")
        return value


SensorStatusType = Literal[
    "GOOD", "DEGRADED", "FAULT", "STALE", "OFFLINE",
    "NOT_INSTALLED", "NOT_CALIBRATED", "SENSOR_OFFLINE",
]


class SensorTelemetryInput(BaseModel):
    sensor_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    raw_value: float | int | bool | None = None
    calibrated_value: float | int | bool | None = None
    unit: str | None = Field(default=None, max_length=24)
    health: SensorStatusType = "GOOD"
    calibration_status: Literal["CALIBRATED", "NOT_CALIBRATED", "NOT_APPLICABLE", "UNKNOWN"] = "UNKNOWN"

    @field_validator("raw_value", "calibrated_value")
    @classmethod
    def finite_sensor_value(cls, value):
        if isinstance(value, (int, float)) and not isinstance(value, bool) and not math.isfinite(value):
            raise ValueError("Sensor values must be finite.")
        return value


class GatewayTelemetryInput(BaseModel):
    message_id: str = Field(min_length=8, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    node_id: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    node_type: Literal["tunnel", "wearable"] = "tunnel"
    packet_seq: int = Field(ge=0)
    timestamp: datetime
    firmware_version: str = Field(min_length=1, max_length=32)
    lora_rssi: float | None = Field(default=None, ge=-160.0, le=0.0)
    lora_snr: float | None = Field(default=None, ge=-40.0, le=30.0)
    anchor_rssi_map: dict[str, float] | None = None
    readings: dict[str, Any]
    sensors: list[SensorTelemetryInput] = Field(default_factory=list, max_length=32)

    @field_validator("timestamp")
    @classmethod
    def require_timezone_and_reasonable_future(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include a timezone.")
        if value.astimezone(timezone.utc).timestamp() > datetime.now(timezone.utc).timestamp() + 300:
            raise ValueError("timestamp cannot be more than five minutes in the future.")
        return value

    @model_validator(mode="after")
    def unique_sensor_ids(self):
        ids = [sensor.sensor_id for sensor in self.sensors]
        if len(ids) != len(set(ids)):
            raise ValueError("Sensor IDs must be unique within a packet.")
        for key, value in self.readings.items():
            if not isinstance(key, str) or len(key) > 64:
                raise ValueError("Reading names must be strings of at most 64 characters.")
            if key in _WEARABLE_STRING_FIELDS:
                if value is not None and (not isinstance(value, str) or len(value) > 64):
                    raise ValueError(f"Wearable metadata {key} must be a short string or null.")
                continue
            if value is not None and not isinstance(value, (bool, int, float)):
                raise ValueError(f"Reading {key} must be a scalar number, boolean, or null.")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"Reading {key} must be finite.")
        return self


class GatewayBatchRequest(BaseModel):
    packets: list[GatewayTelemetryInput] = Field(min_length=1, max_length=100)


class GatewayCreateRequest(BaseModel):
    gateway_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    site_id: int = Field(gt=0)


class DeviceAttachRequest(BaseModel):
    node_id: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    gateway_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")


class GatewayHeartbeatRequest(BaseModel):
    status: Literal["ONLINE", "DEGRADED"] = "ONLINE"
    firmware_version: str | None = Field(default=None, max_length=32)


class DeviceHeartbeatRequest(BaseModel):
    status: Literal["ONLINE", "DEGRADED", "ERROR"] = "ONLINE"
    firmware_version: str = Field(min_length=1, max_length=32)
    timestamp: datetime

    @field_validator("timestamp")
    @classmethod
    def require_heartbeat_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include a timezone.")
        return value


class DeviceStatusOut(BaseModel):
    node_id: str
    gateway_id: str
    site_id: int
    status: Literal["ONLINE", "OFFLINE", "NOT_SEEN"]
    gateway_status: Literal["ONLINE", "OFFLINE", "NOT_SEEN"]
    last_seen_at: datetime | None
    last_heartbeat_at: datetime | None = None
    last_message_id: str | None = None


class TelemetryOut(BaseModel):
    id: int
    org_id: int
    node_id: str
    packet_seq: int | None = None
    message_id: str | None = None
    gateway_id: str | None = None
    timestamp: datetime
    server_received_at: datetime | None = None
    is_simulated: bool
    scenario: str | None
    readings: dict[str, Any]
    raw_units: dict[str, str] | None = None
    health: dict[str, Any]
    anomaly_score: float | None
    risk_level: str
    explainability: dict[str, Any]


class SimulatorControlRequest(BaseModel):
    running: bool
    scenario: ScenarioType = "normal"
    interval_seconds: float = Field(default=2.5, ge=1.0, le=15.0)


class SimulatorStatusOut(BaseModel):
    running: bool
    scenario: str
    interval_seconds: float
    ticks_generated: int


class AlertAcknowledgeRequest(BaseModel):
    status: Literal["ACKNOWLEDGED", "RESOLVED"]
    resolution_note: str | None = Field(default=None, max_length=500)

    @field_validator("resolution_note", mode="before")
    @classmethod
    def _clean_note(cls, v: Any) -> Any:
        return sanitize_clean_text(v) if isinstance(v, str) else v


class AlertOut(BaseModel):
    id: int
    org_id: int
    node_id: str
    timestamp: datetime
    severity: str
    title: str
    message: str
    explainability: dict[str, Any]
    is_simulated: bool
    status: str
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    resolution_note: str | None
    feedback_label: str | None = None


class AlertFeedbackRequest(BaseModel):
    label: Literal["CONFIRMED_HAZARD", "FALSE_ALARM"]
    notes: str = Field(default="", max_length=500)

    @field_validator("notes", mode="before")
    @classmethod
    def _clean_feedback_notes(cls, v: Any) -> Any:
        return sanitize_clean_text(v) if isinstance(v, str) else v


class AlertFeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    org_id: int
    alert_id: int
    node_id: str
    telemetry_id: int | None = None
    label: str
    submitted_by: str
    notes: str
    created_at: datetime


class NodeConfigOut(BaseModel):
    node_id: str
    org_id: int
    site_id: int
    name: str
    location_label: str
    sensors: dict[str, str]
    thresholds: dict[str, float]
    calibration: dict[str, Any] = Field(default_factory=dict)
    firmware_version: str
    last_seen_at: datetime | None = None
    updated_at: datetime


class NodeCalibrationRequest(BaseModel):
    hx711_tare: float | None = None
    distance_baseline_cm: float | None = None
    mq4_baseline_adc: float | None = None
    mq135_baseline_adc: float | None = None
    mq2_baseline_adc: float | None = None
    auto_zero_from_latest: bool = False


class NodeConfigUpdate(BaseModel):
    location_label: str | None = Field(default=None, min_length=2, max_length=120)
    site_id: int | None = None
    sensors: dict[str, Literal["ACTIVE", "SENSOR_OFFLINE", "NOT_INSTALLED", "NOT_CALIBRATED"]] | None = None
    thresholds: dict[str, float] | None = None


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    org_id: int
    timestamp: datetime
    actor_username: str
    actor_role: str
    action: str
    target: str
    details: str


class NodeCreateRequest(BaseModel):
    node_id: str = Field(min_length=2, max_length=32, pattern=r"^[a-z0-9_-]+$")
    site_id: int = 1
    name: str = Field(min_length=3, max_length=120)
    location_label: str = Field(min_length=2, max_length=120)
    profile: Literal["structural_gas", "environmental_gas", "wearable_hri"] = "structural_gas"


class HriCommandDispatchRequest(BaseModel):
    node_id: str = Field(min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$")
    command: Literal[
        "EVACUATE_BUZZER",
        "LED_STROBE_WARN",
        "ACK_SOS_RESCUE_DISPATCHED",
        "SAFE_ALL_CLEAR",
        "EXHAUST_FAN_ON",
        "EXHAUST_FAN_OFF",
        "EVAC_STROBE_ON",
        "EVAC_STROBE_OFF",
        "POWER_CUTOFF_RELAY",
        "BUZZER_TEST",
    ]
    params: dict[str, Any] = Field(default_factory=dict)


class WebhookConfigSchema(BaseModel):
    enabled: bool = False
    url: str = Field(default="", max_length=500)
    format: Literal["ntfy", "slack", "discord", "teams", "json"] = "ntfy"
    min_severity: Literal["WARNING", "CRITICAL"] = "WARNING"


class OtpRequestPayload(BaseModel):
    identifier: str = Field(min_length=2, max_length=160)


class OtpVerifyPayload(BaseModel):
    identifier: str = Field(min_length=2, max_length=160)
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    new_password: str = Field(min_length=8, max_length=72)


class GoogleAuthLoginPayload(BaseModel):
    id_token: str = Field(min_length=10, max_length=4096)


class GmailAlertConfigSchema(BaseModel):
    enabled: bool = True
    recipients: str = Field(default="", max_length=500)
    min_severity: Literal["WARNING", "CRITICAL"] = "CRITICAL"


class GmailTestRequest(BaseModel):
    recipient: str | None = Field(default=None, max_length=160)
    kind: Literal["hazard", "shift_summary"] = "hazard"


class WebhookTestRequest(BaseModel):
    url: str | None = Field(default=None, max_length=500)
    format: Literal["ntfy", "slack", "discord", "teams", "json"] | None = None


class WsTicketOut(BaseModel):
    ticket: str
    expires_in_seconds: int


class DeviceApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    site_id: int = Field(gt=0)


class DeviceApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    org_id: int
    site_id: int
    name: str
    key_prefix: str
    is_active: bool
    created_by: str
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime


class DeviceApiKeyCreatedOut(DeviceApiKeyOut):
    api_key: str
    warning: str = "Save this device API key now; it cannot be retrieved again."
