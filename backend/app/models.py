"""ORM models for multi-tenant organizations, sites, users, nodes, telemetry, alerts, and audit."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, Index, Integer, String, Text

from .database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    slug = Column(String(64), unique=True, nullable=False, index=True)
    plan = Column(String(32), nullable=False, default="starter")  # starter | professional | enterprise
    max_nodes = Column(Integer, nullable=False, default=10)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class Site(Base):
    __tablename__ = "sites"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, nullable=False, default=1, index=True)
    name = Column(String(120), nullable=False)
    location = Column(String(160), nullable=False)
    description = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, nullable=False, default=1, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    email = Column(String(160), unique=True, nullable=True, index=True)
    user_code = Column(String(16), unique=True, nullable=True, index=True)
    full_name = Column(String(120), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(24), nullable=False, default="viewer")  # admin | operator | viewer
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class WsTicket(Base):
    __tablename__ = "ws_tickets"

    id = Column(Integer, primary_key=True, index=True)
    ticket_hash = Column(String(128), unique=True, nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    org_id = Column(Integer, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class DeviceApiKey(Base):
    __tablename__ = "device_api_keys"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, nullable=False, index=True)
    site_id = Column(Integer, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    key_prefix = Column(String(16), nullable=False)
    key_hash = Column(String(128), unique=True, nullable=False, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by = Column(String(64), nullable=False)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class NodeConfig(Base):
    __tablename__ = "node_configs"

    node_id = Column(String(32), primary_key=True)
    org_id = Column(Integer, nullable=False, default=1, index=True)
    site_id = Column(Integer, nullable=False, default=1, index=True)
    name = Column(String(120), nullable=False)
    location_label = Column(String(120), nullable=False)
    sensors_json = Column(Text, nullable=False)
    thresholds_json = Column(Text, nullable=False)
    calibration_json = Column(Text, nullable=False, default="{}")
    firmware_version = Column(String(32), nullable=False, default="v1.0.0")
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class TelemetryRecord(Base):
    __tablename__ = "telemetry_records"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, nullable=False, default=1, index=True)
    node_id = Column(String(32), nullable=False, index=True)
    packet_seq = Column(Integer, nullable=True)
    message_id = Column(String(64), nullable=True, unique=True, index=True)
    gateway_id = Column(String(64), nullable=True, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True, default=utc_now)
    server_received_at = Column(DateTime(timezone=True), nullable=True, default=utc_now)
    is_simulated = Column(Boolean, nullable=False, default=False, index=True)
    scenario = Column(String(48), nullable=True)
    readings_json = Column(Text, nullable=False)
    health_json = Column(Text, nullable=False)
    anomaly_score = Column(Float, nullable=True)
    risk_level = Column(String(32), nullable=False, default="INSUFFICIENT_DATA")
    explainability_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        Index("ix_telemetry_node_ts", "node_id", "timestamp"),
        Index("ix_telemetry_org_node_ts", "org_id", "node_id", "timestamp"),
    )


class GatewayRegistration(Base):
    __tablename__ = "gateway_registrations"

    gateway_id = Column(String(64), primary_key=True)
    org_id = Column(Integer, nullable=False, index=True)
    site_id = Column(Integer, nullable=False, index=True)
    credential_hash = Column(String(64), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    status = Column(String(24), nullable=False, default="ONLINE")
    firmware_version = Column(String(32), nullable=True)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class DeviceRegistration(Base):
    __tablename__ = "device_registrations"

    node_id = Column(String(32), primary_key=True)
    gateway_id = Column(String(64), nullable=False, index=True)
    org_id = Column(Integer, nullable=False, index=True)
    site_id = Column(Integer, nullable=False, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class AlertRecord(Base):
    __tablename__ = "alert_records"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, nullable=False, default=1, index=True)
    node_id = Column(String(32), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True, default=utc_now)
    severity = Column(String(32), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    message = Column(Text, nullable=False)
    explainability_json = Column(Text, nullable=False)
    is_simulated = Column(Boolean, nullable=False, default=False, index=True)
    status = Column(String(24), nullable=False, default="OPEN", index=True)
    acknowledged_by = Column(String(64), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    resolution_note = Column(Text, nullable=True)


class AlertFeedback(Base):
    __tablename__ = "alert_feedback"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, nullable=False, index=True)
    alert_id = Column(Integer, nullable=False, index=True)
    node_id = Column(String(32), nullable=False, index=True)
    telemetry_id = Column(Integer, nullable=True)
    label = Column(String(32), nullable=False)  # CONFIRMED_HAZARD | FALSE_ALARM
    submitted_by = Column(String(64), nullable=False)
    notes = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class DeviceCommand(Base):
    __tablename__ = "device_commands"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, nullable=False, default=1, index=True)
    site_id = Column(Integer, nullable=False, default=1, index=True)
    node_id = Column(String(32), nullable=False, index=True)
    command = Column(String(64), nullable=False)
    params_json = Column(Text, nullable=False, default="{}")
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    issued_by = Column(String(64), nullable=False)
    acked_by_key_id = Column(Integer, nullable=True)
    acked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, nullable=False, default=1, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True, default=utc_now)
    actor_username = Column(String(64), nullable=False, index=True)
    actor_role = Column(String(24), nullable=False)
    action = Column(String(64), nullable=False, index=True)
    target = Column(String(120), nullable=False)
    details = Column(Text, nullable=False)
    prev_hash = Column(String(64), nullable=True)
    entry_hash = Column(String(64), nullable=True, index=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    key = Column(String(64), primary_key=True)
    value_json = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
