"""Core telemetry processing pipeline, multi-tenant seeding, and WebSocket hub."""

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any

from fastapi import WebSocket
from sqlalchemy import text
from sqlalchemy.orm import Session

from .ai_advisor import generate_ai_advisory
from .config import get_settings
from .ml_engine import analyze_telemetry, estimate_rssi_tunnel_zone
from .models import (
    AlertRecord,
    AuditLog,
    DeviceCommand,
    NodeConfig,
    Organization,
    Site,
    TelemetryRecord,
    User,
)
from .notifier import dispatch_webhook, get_webhook_config
from .security import generate_8char_code, hash_password, verify_password
from .sensor_health import (
    DEFAULT_SENSOR_STATUS,
    DEFAULT_THRESHOLDS,
    evaluate_sensor_health,
)
from .spatial_engine import evaluate_spatial_correlation
from .simulator import TelemetrySimulator


class ConnectionManager:
    """Tracks active WebSocket dashboard subscribers scoped by organization."""

    def __init__(self) -> None:
        self._connections: list[tuple[WebSocket, int]] = []

    async def connect(self, websocket: WebSocket, org_id: int) -> None:
        await websocket.accept()
        self._connections.append((websocket, org_id))

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections = [(ws, oid) for ws, oid in self._connections if ws is not websocket]

    async def broadcast(self, payload: dict[str, Any], org_id: int = 1) -> None:
        stale: list[WebSocket] = []
        for ws, oid in list(self._connections):
            if oid != org_id:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)


ws_manager = ConnectionManager()
simulator = TelemetrySimulator(seed=42)


RAW_SENSOR_UNITS: dict[str, str] = {
    "mq4_adc": "ADC",
    "mq135_adc": "ADC",
    "mq2_adc": "ADC",
    "piezo_adc": "ADC",
    "hx711_raw": "counts",
    "distance_cm": "cm",
    "temp_c": "degC",
    "humidity_pct": "%",
}


def serialize_telemetry(row: TelemetryRecord) -> dict[str, Any]:
    exp = json.loads(row.explainability_json)
    return {
        "id": row.id,
        "org_id": row.org_id,
        "node_id": row.node_id,
        "packet_seq": row.packet_seq,
        "message_id": row.message_id,
        "gateway_id": row.gateway_id,
        "timestamp": row.timestamp.isoformat() if row.timestamp else None,
        "server_received_at": row.server_received_at.isoformat() if getattr(row, "server_received_at", None) else None,
        "is_simulated": row.is_simulated,
        "scenario": row.scenario,
        "readings": json.loads(row.readings_json),
        "raw_units": exp.get("raw_units", RAW_SENSOR_UNITS),
        "health": json.loads(row.health_json),
        "anomaly_score": row.anomaly_score,
        "risk_level": row.risk_level,
        "explainability": exp,
    }


def serialize_alert(row: AlertRecord) -> dict[str, Any]:
    return {
        "id": row.id,
        "org_id": row.org_id,
        "node_id": row.node_id,
        "timestamp": row.timestamp.isoformat() if row.timestamp else None,
        "severity": row.severity,
        "title": row.title,
        "message": row.message,
        "explainability": json.loads(row.explainability_json),
        "is_simulated": row.is_simulated,
        "status": row.status,
        "acknowledged_by": row.acknowledged_by,
        "acknowledged_at": row.acknowledged_at.isoformat() if row.acknowledged_at else None,
        "resolution_note": row.resolution_note,
    }


def serialize_node_config(row: NodeConfig) -> dict[str, Any]:
    return {
        "node_id": row.node_id,
        "org_id": row.org_id,
        "site_id": row.site_id,
        "name": row.name,
        "location_label": row.location_label,
        "sensors": json.loads(row.sensors_json),
        "thresholds": json.loads(row.thresholds_json),
        "calibration": json.loads(row.calibration_json or "{}"),
        "firmware_version": row.firmware_version,
        "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def normalize_multimodal_readings(readings: dict[str, Any]) -> dict[str, Any]:
    """
    Harmonize tunnel & Smart Helmet/Vest HRI channel names cleanly without
    ever coercing missing/NULL sensors to 0.
    """
    norm = dict(readings)
    alias_pairs = (
        ("heart_rate_bpm", "worker_hr_bpm"),
        ("spo2_pct", "worker_spo2_pct"),
        ("body_temp_c", "worker_body_temp_c"),
        ("fall_detected", "worker_fall_detected"),
        ("sos_pressed", "worker_sos_active"),
        ("temperature_c", "temp_c"),
        ("strain_hx711", "hx711_raw"),
        ("piezo_vibration", "piezo_adc"),
        ("air_quality_raw", "mq135_adc"),
        ("buzzer_active", "buzzer_state"),
        ("led_status", "led_state"),
    )
    for canonical, legacy in alias_pairs:
        if canonical in norm and norm[canonical] is not None and (legacy not in norm or norm[legacy] is None):
            norm[legacy] = norm[canonical]
        elif legacy in norm and norm[legacy] is not None and (canonical not in norm or norm[canonical] is None):
            norm[canonical] = norm[legacy]
    if "displacement_mm" in norm and isinstance(norm["displacement_mm"], (int, float)) and not isinstance(norm["displacement_mm"], bool):
        if "distance_cm" not in norm or norm["distance_cm"] is None:
            norm["distance_cm"] = round(float(norm["displacement_mm"]) / 10.0, 2)
    return norm


def queue_device_command(
    db: Session,
    *,
    org_id: int,
    site_id: int,
    node_id: str,
    command: str,
    issued_by: str,
    actor_role: str = "operator",
    params: dict[str, Any] | None = None,
    dedup_pending: bool = False,
) -> DeviceCommand | None:
    """Persist a downlink HRI/actuation command for Raspberry Pi 5 gateway pickup."""
    if dedup_pending:
        existing = (
            db.query(DeviceCommand)
            .filter(
                DeviceCommand.org_id == org_id,
                DeviceCommand.node_id == node_id,
                DeviceCommand.command == command,
                DeviceCommand.status == "PENDING",
            )
            .first()
        )
        if existing is not None:
            return None

    cmd = DeviceCommand(
        org_id=org_id,
        site_id=site_id,
        node_id=node_id,
        command=command,
        params_json=json.dumps(params or {}),
        status="PENDING",
        issued_by=issued_by,
    )
    db.add(cmd)
    db.commit()
    db.refresh(cmd)
    record_audit(
        db,
        actor_username=issued_by,
        actor_role=actor_role,
        action="DOWNLINK_COMMAND_ISSUED",
        target=node_id,
        details=f"Queued actuation command #{cmd.id}: {command}",
        org_id=org_id,
    )
    return cmd


_CALIBRATION_FIELD_MAP: tuple[tuple[str, str], ...] = (
    ("hx711_raw", "hx711_tare"),
    ("distance_cm", "distance_baseline_cm"),
    ("mq4_adc", "mq4_baseline_adc"),
    ("mq135_adc", "mq135_baseline_adc"),
    ("mq2_adc", "mq2_baseline_adc"),
)


def apply_calibration_offsets(
    readings: dict[str, Any],
    calibration: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Apply per-node zero/tare baseline offsets to raw numeric readings."""
    if not calibration:
        return dict(readings), False
    adjusted = dict(readings)
    applied = False
    for reading_key, cal_key in _CALIBRATION_FIELD_MAP:
        offset = calibration.get(cal_key)
        raw_val = adjusted.get(reading_key)
        if (
            isinstance(offset, (int, float))
            and not isinstance(offset, bool)
            and isinstance(raw_val, (int, float))
            and not isinstance(raw_val, bool)
        ):
            adjusted[reading_key] = round(float(raw_val) - float(offset), 3)
            applied = True
    return adjusted, applied


GENESIS_AUDIT_HASH = "0" * 64


def compute_audit_entry_hash(
    prev_hash: str,
    org_id: int,
    timestamp: datetime,
    actor_username: str,
    action: str,
    target: str,
    details: str,
) -> str:
    """Compute canonical SHA-256 hash linking an audit record to its predecessor."""
    ts_utc = timestamp.replace(tzinfo=timezone.utc) if timestamp.tzinfo is None else timestamp.astimezone(timezone.utc)
    ts_str = ts_utc.strftime("%Y-%m-%dT%H:%M:%S")
    payload = f"{prev_hash}|{org_id}|{ts_str}|{actor_username}|{action}|{target}|{details}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def record_audit(
    db: Session,
    actor_username: str,
    actor_role: str,
    action: str,
    target: str,
    details: str,
    org_id: int = 1,
) -> None:
    """Persist an immutable SHA-256 hash-chained operator/admin action into audit_logs."""
    last_entry = (
        db.query(AuditLog)
        .filter(AuditLog.org_id == org_id)
        .order_by(AuditLog.id.desc())
        .first()
    )
    prev_hash = (last_entry.entry_hash if last_entry and last_entry.entry_hash else GENESIS_AUDIT_HASH)
    ts = datetime.now(timezone.utc).replace(microsecond=0)
    entry_hash = compute_audit_entry_hash(
        prev_hash=prev_hash,
        org_id=org_id,
        timestamp=ts,
        actor_username=actor_username,
        action=action,
        target=target,
        details=details,
    )
    db.add(
        AuditLog(
            org_id=org_id,
            timestamp=ts,
            actor_username=actor_username,
            actor_role=actor_role,
            action=action,
            target=target,
            details=details,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
    )
    db.commit()


def _primary_metric_key(explainability: dict[str, Any]) -> str:
    contributors = explainability.get("top_contributors") or []
    if contributors and isinstance(contributors[0], dict):
        return str(contributors[0].get("feature") or "ensemble")
    return "ensemble"


def _maybe_create_alert(
    db: Session,
    record: TelemetryRecord,
    explainability: dict[str, Any],
) -> AlertRecord | None:
    """Create an alert with consecutive-frame hysteresis, deduplication, and cooldown."""
    settings = get_settings()
    offline = explainability.get("offline_sensors", [])
    hysteresis_frames = max(1, int(settings.alert_hysteresis_frames))
    cooldown_seconds = max(0, int(settings.alert_cooldown_seconds))

    if record.risk_level in ("WARNING", "CRITICAL"):
        recent = (
            db.query(TelemetryRecord)
            .filter(
                TelemetryRecord.org_id == record.org_id,
                TelemetryRecord.node_id == record.node_id,
                TelemetryRecord.is_simulated == record.is_simulated,
            )
            .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
            .limit(hysteresis_frames)
            .all()
        )
        if len(recent) < hysteresis_frames:
            return None
        if not all(r.risk_level in ("WARNING", "CRITICAL") for r in recent):
            return None

        if record.risk_level == "CRITICAL" and all(r.risk_level == "CRITICAL" for r in recent):
            severity = "CRITICAL"
        else:
            severity = "WARNING"
        title_suffix = f"{severity} Anomaly"
        msg = explainability.get("summary", "Abnormal multi-sensor pattern detected.")
        metric_key = _primary_metric_key(explainability)
    elif offline:
        severity = "SENSOR_OFFLINE"
        title_suffix = "Sensor Offline"
        msg = f"Offline sensor(s) excluded from scoring: {', '.join(offline)}."
        metric_key = "offline"
    else:
        return None

    existing_open = (
        db.query(AlertRecord)
        .filter(
            AlertRecord.org_id == record.org_id,
            AlertRecord.node_id == record.node_id,
            AlertRecord.severity == severity,
            AlertRecord.status == "OPEN",
            AlertRecord.is_simulated == record.is_simulated,
        )
        .order_by(AlertRecord.timestamp.desc())
        .first()
    )
    if existing_open is not None:
        return None

    if cooldown_seconds > 0:
        rec_ts = (
            record.timestamp
            if record.timestamp.tzinfo
            else record.timestamp.replace(tzinfo=timezone.utc)
        )
        cutoff = rec_ts - timedelta(seconds=cooldown_seconds)
        recent_alerts = (
            db.query(AlertRecord)
            .filter(
                AlertRecord.org_id == record.org_id,
                AlertRecord.node_id == record.node_id,
                AlertRecord.severity == severity,
                AlertRecord.is_simulated == record.is_simulated,
                AlertRecord.timestamp >= cutoff,
            )
            .order_by(AlertRecord.timestamp.desc())
            .all()
        )
        for prev in recent_alerts:
            try:
                prev_exp = json.loads(prev.explainability_json)
            except Exception:
                prev_exp = {}
            prev_metric = "offline" if severity == "SENSOR_OFFLINE" else _primary_metric_key(prev_exp)
            if prev_metric == metric_key or severity == "SENSOR_OFFLINE":
                return None

    prefix = "[SIMULATED] " if record.is_simulated else ""
    alert = AlertRecord(
        org_id=record.org_id,
        node_id=record.node_id,
        timestamp=record.timestamp,
        severity=severity,
        title=f"{prefix}{record.node_id.upper()} {title_suffix}",
        message=msg,
        explainability_json=json.dumps(explainability),
        is_simulated=record.is_simulated,
        status="OPEN",
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def process_telemetry_packet(
    db: Session,
    node_id: str,
    readings: dict[str, Any],
    timestamp: datetime | None = None,
    is_simulated: bool = False,
    scenario: str | None = None,
    packet_seq: int | None = None,
    firmware_version: str | None = None,
    org_id_override: int | None = None,
    sensor_health_override: dict[str, dict[str, Any]] | None = None,
    message_id: str | None = None,
    gateway_id: str | None = None,
    deduplicate_sequence: bool = True,
    now_override: datetime | None = None,
) -> tuple[TelemetryRecord, AlertRecord | None]:
    """Validate, deduplicate, score, persist, and optionally alert on a single node packet."""
    ts = timestamp or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)

    node_cfg = db.query(NodeConfig).filter(NodeConfig.node_id == node_id).first()
    org_id = node_cfg.org_id if node_cfg else (org_id_override or 1)
    if org_id_override is not None and node_cfg is not None and node_cfg.org_id != org_id_override:
        raise ValueError(f"Node {node_id} does not belong to organization {org_id_override}.")

    if message_id is not None:
        duplicate_message = (
            db.query(TelemetryRecord)
            .filter(TelemetryRecord.message_id == message_id)
            .first()
        )
        if duplicate_message is not None:
            return duplicate_message, None

    # Duplicate packet protection for real hardware sequence IDs
    if deduplicate_sequence and packet_seq is not None and not is_simulated:
        dup = (
            db.query(TelemetryRecord)
            .filter(
                TelemetryRecord.org_id == org_id,
                TelemetryRecord.node_id == node_id,
                TelemetryRecord.packet_seq == packet_seq,
                TelemetryRecord.is_simulated.is_(False),
            )
            .order_by(TelemetryRecord.id.desc())
            .first()
        )
        if dup is not None:
            return dup, None

    if node_cfg is not None:
        node_cfg.last_seen_at = now_override or datetime.now(timezone.utc)
        if firmware_version:
            node_cfg.firmware_version = firmware_version

    sensor_cfg = (
        json.loads(node_cfg.sensors_json)
        if node_cfg
        else dict(DEFAULT_SENSOR_STATUS.get(node_id, {}))
    )
    thresholds = (
        json.loads(node_cfg.thresholds_json)
        if node_cfg
        else dict(DEFAULT_THRESHOLDS)
    )

    hist_rows = (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.org_id == org_id,
            TelemetryRecord.node_id == node_id,
            TelemetryRecord.is_simulated == is_simulated,
        )
        .order_by(TelemetryRecord.timestamp.desc())
        .limit(80)
        .all()
    )
    hist_rows_chrono = list(reversed(hist_rows))
    recent_readings = [json.loads(r.readings_json) for r in hist_rows_chrono]
    stale_limit_sec = float(thresholds.get("stale_seconds", 45.0))
    now_ref = now_override or datetime.now(timezone.utc)
    ts_aware = ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)
    prev_ts = hist_rows_chrono[-1].timestamp if hist_rows_chrono else None
    if prev_ts is not None and prev_ts.tzinfo is None:
        prev_ts = prev_ts.replace(tzinfo=timezone.utc)
    wall_delay_sec = (now_ref - ts_aware).total_seconds()
    is_backfilled = bool(
        (gateway_id is not None and wall_delay_sec > stale_limit_sec)
        or (prev_ts is not None and prev_ts > ts_aware)
    )

    health = evaluate_sensor_health(
        node_id=node_id,
        readings=readings,
        sensor_config=sensor_cfg,
        timestamp=ts,
        recent_readings=recent_readings,
        stale_seconds=stale_limit_sec,
        stuck_window=int(thresholds.get("stuck_window", 6.0)),
        now=now_override,
        is_backfilled=is_backfilled,
        reference_timestamp=prev_ts,
    )
    if sensor_health_override:
        for sensor_name, sensor_health in sensor_health_override.items():
            health["sensors"][sensor_name] = sensor_health
        counts: dict[str, int] = {}
        for sensor_health in health["sensors"].values():
            state = sensor_health["status"]
            counts[state] = counts.get(state, 0) + 1
        health["summary"]["total"] = len(health["sensors"])
        health["summary"]["counts"] = counts

    ml_history_rows = [
        r for r in hist_rows_chrono if r.risk_level in ("SAFE", "INSUFFICIENT_DATA")
    ]
    if len(ml_history_rows) < 10:
        ml_history_rows = hist_rows_chrono
    ml_history = [
        {
            "timestamp": r.timestamp,
            "readings": json.loads(r.readings_json),
            "health": json.loads(r.health_json),
        }
        for r in ml_history_rows
    ]

    peer_row = (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.org_id == org_id,
            TelemetryRecord.node_id != node_id,
            TelemetryRecord.is_simulated == is_simulated,
        )
        .order_by(TelemetryRecord.timestamp.desc())
        .first()
    )
    peer_latest = (
        {
            "node_id": peer_row.node_id,
            "risk_level": peer_row.risk_level,
            "readings": json.loads(peer_row.readings_json),
        }
        if peer_row
        else None
    )

    normalized_readings = normalize_multimodal_readings(readings)
    calibration = json.loads(node_cfg.calibration_json or "{}") if node_cfg else {}
    processed_readings, calibration_applied = apply_calibration_offsets(normalized_readings, calibration)

    anomaly_score, risk_level, explainability = analyze_telemetry(
        node_id=node_id,
        readings=processed_readings,
        health=health,
        history_records=ml_history,
        peer_latest=peer_latest,
        thresholds=thresholds,
        packet_timestamp=ts,
    )
    server_received_at = now_override or datetime.now(timezone.utc)
    ts_utc = ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)
    clock_skew_seconds = round((server_received_at - ts_utc).total_seconds(), 2)
    explainability["raw_readings"] = dict(readings)
    explainability["raw_units"] = dict(RAW_SENSOR_UNITS)
    explainability["server_received_at"] = server_received_at.isoformat()
    explainability["clock_skew_seconds"] = clock_skew_seconds
    if abs(clock_skew_seconds) > 120.0:
        explainability["clock_skew_warning"] = True
    if calibration_applied:
        explainability["calibration_applied"] = True

    peer_window_rows = (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.org_id == org_id,
            TelemetryRecord.node_id != node_id,
            TelemetryRecord.is_simulated == is_simulated,
        )
        .order_by(TelemetryRecord.timestamp.desc())
        .limit(20)
        .all()
    )
    spatial_corr = evaluate_spatial_correlation(
        current_node_id=node_id,
        current_risk_level=risk_level,
        current_ts=ts,
        peer_packets=[
            {
                "node_id": pr.node_id,
                "risk_level": pr.risk_level,
                "timestamp": pr.timestamp,
            }
            for pr in peer_window_rows
        ],
        window_seconds=60,
    )
    if spatial_corr.get("correlated"):
        explainability["cross_node"] = {
            **explainability.get("cross_node", {}),
            **spatial_corr,
        }
    else:
        explainability.setdefault("cross_node", {}).update(
            {
                "event_type": None,
                "affected_nodes": spatial_corr.get("affected_nodes", []),
                "window_seconds": 60,
            }
        )

    record = TelemetryRecord(
        org_id=org_id,
        node_id=node_id,
        packet_seq=packet_seq,
        message_id=message_id,
        gateway_id=gateway_id,
        timestamp=ts,
        server_received_at=server_received_at,
        is_simulated=is_simulated,
        scenario=scenario,
        readings_json=json.dumps(processed_readings),
        health_json=json.dumps(health),
        anomaly_score=anomaly_score,
        risk_level=risk_level,
        explainability_json=json.dumps(explainability),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    alert = _maybe_create_alert(db, record, explainability)
    if risk_level == "CRITICAL" and not is_simulated:
        site_id_for_cmd = node_cfg.site_id if node_cfg is not None else 1
        hri_meta = explainability.get("hri_worker_assessment") or {}
        auto_cmd = "EVACUATE_BUZZER"
        queue_device_command(
            db,
            org_id=org_id,
            site_id=site_id_for_cmd,
            node_id=node_id,
            command=auto_cmd,
            issued_by="ml_early_warning_engine",
            actor_role="system",
            params={
                "auto_triggered": True,
                "reason": explainability.get("summary", "Critical hazard detected"),
                "worker_id": hri_meta.get("worker_id"),
            },
            dedup_pending=True,
        )
    return record, alert


def seed_database(
    db: Session,
    seed_sim_baseline: bool = True,
    seed_demo_users: bool = True,
    bootstrap_admin: tuple[str, str] | None = None,
) -> None:
    """Create initial organization, site, node configs, accounts, and optional simulated warmup."""
    default_org = db.query(Organization).filter(Organization.id == 1).first()
    if default_org is None:
        default_org = Organization(
            id=1,
            name="CORE CUTTERS Demo Org",
            slug="core-cutters-demo",
            plan="professional",
            max_nodes=25,
        )
        db.add(default_org)
        db.flush()

    default_site = db.query(Site).filter(Site.id == 1).first()
    if default_site is None:
        default_site = Site(
            id=1,
            org_id=1,
            name="Mine Alpha — Open Lab",
            location="Underground Section A & Drift B",
            description="Primary multi-node instrumentation testbed.",
        )
        db.add(default_site)
        db.flush()

    default_nodes = [
        {
            "node_id": "node_1",
            "name": "Node 1 — Underground Structural & Gas",
            "location_label": "Tunnel Face Section A",
            "sensors": DEFAULT_SENSOR_STATUS["node_1"],
        },
        {
            "node_id": "node_2",
            "name": "Node 2 — Environmental & Gas",
            "location_label": "Ventilation Drift B",
            "sensors": DEFAULT_SENSOR_STATUS["node_2"],
        },
    ]
    for n in default_nodes:
        if db.query(NodeConfig).filter(NodeConfig.node_id == n["node_id"]).first() is None:
            db.add(
                NodeConfig(
                    node_id=n["node_id"],
                    org_id=1,
                    site_id=1,
                    name=n["name"],
                    location_label=n["location_label"],
                    sensors_json=json.dumps(n["sensors"]),
                    thresholds_json=json.dumps(DEFAULT_THRESHOLDS),
                )
            )

    default_users = [
        ("admin", "admin@corecutters.local", "Mine Safety Administrator", "Admin@1234", "admin"),
        ("operator", "operator@corecutters.local", "Control Room Operator", "Operator@1234", "operator"),
        ("viewer", "viewer@corecutters.local", "Project Reviewer (Read-Only)", "Viewer@1234", "viewer"),
    ]
    if seed_demo_users:
        for username, email, full_name, password, role in default_users:
            existing = db.query(User).filter(User.username == username).first()
            if existing is None:
                db.add(
                    User(
                        org_id=1,
                        username=username,
                        email=email,
                        user_code=generate_8char_code("CC"),
                        full_name=full_name,
                        hashed_password=hash_password(password),
                        role=role,
                        is_active=True,
                    )
                )
            else:
                if not existing.email:
                    existing.email = email
                if not existing.user_code:
                    existing.user_code = generate_8char_code("CC")
    else:
        disabled_demo_users: set[str] = set()
        for username, _, _, password, _ in default_users:
            user = db.query(User).filter(User.username == username).first()
            if user is not None and verify_password(password, user.hashed_password):
                user.is_active = False
                disabled_demo_users.add(username)
        db.flush()

        active_admin = (
            db.query(User)
            .filter(User.role == "admin", User.is_active.is_(True))
            .first()
        )
        if active_admin is None:
            if bootstrap_admin is None:
                raise RuntimeError(
                    "No active administrator exists. Configure BOOTSTRAP_ADMIN_USERNAME "
                    "and BOOTSTRAP_ADMIN_PASSWORD to initialize production access."
                )
            username, password = bootstrap_admin
            existing = db.query(User).filter(User.username == username).first()
            if existing is not None and username not in disabled_demo_users:
                raise RuntimeError(
                    "BOOTSTRAP_ADMIN_USERNAME is already assigned to a non-active-admin account."
                )
            if existing is not None:
                existing.full_name = "Initial Administrator"
                existing.hashed_password = hash_password(password)
                existing.role = "admin"
                existing.is_active = True
            else:
                db.add(
                    User(
                        org_id=1,
                        username=username,
                        user_code=generate_8char_code("CC"),
                        full_name="Initial Administrator",
                        hashed_password=hash_password(password),
                        role="admin",
                        is_active=True,
                    )
                )
    db.commit()

    if db.bind is not None and db.bind.dialect.name == "postgresql":
        for table_name in ("organizations", "sites"):
            db.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {table_name}), 1), true)"
                )
            )
        db.commit()

    if seed_sim_baseline and db.query(TelemetryRecord).count() == 0:
        warmup_sim = TelemetrySimulator(seed=101)
        base_time = datetime.now(timezone.utc) - timedelta(seconds=45)
        for i in range(14):
            tick_ts = base_time + timedelta(seconds=i * 3)
            for pkt in warmup_sim.generate_pair(dht11_node2_active=False):
                process_telemetry_packet(
                    db=db,
                    node_id=pkt["node_id"],
                    readings=pkt["readings"],
                    timestamp=tick_ts,
                    is_simulated=True,
                    scenario="normal",
                    now_override=tick_ts,
                )


async def enrich_alert_with_ai_diagnosis(
    db: Session,
    record: TelemetryRecord,
    alert: AlertRecord,
) -> None:
    """When GEMINI_API_KEY is configured, populate 30s cached AI diagnosis on alert creation."""
    if alert.severity not in ("WARNING", "CRITICAL"):
        return
    if not get_settings().gemini_api_key.strip():
        return
    recent_rows = (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.org_id == record.org_id,
            TelemetryRecord.node_id == record.node_id,
        )
        .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
        .limit(10)
        .all()
    )
    recent_packets = [serialize_telemetry(r) for r in reversed(recent_rows)]
    await generate_ai_advisory(
        node_id=record.node_id,
        packet=serialize_telemetry(record),
        recent_packets=recent_packets,
        org_id=record.org_id,
    )


async def dispatch_record_notifications(
    db: Session,
    record: TelemetryRecord,
    *,
    alert: AlertRecord | None = None,
    readings: dict[str, Any] | None = None,
    explainability: dict[str, Any] | None = None,
) -> None:
    """Broadcast alerts and forward structured JSON context to configured webhooks (e.g. n8n)."""
    parsed_readings = readings if readings is not None else json.loads(record.readings_json or "{}")
    parsed_explain = explainability if explainability is not None else json.loads(record.explainability_json or "{}")
    sos_active = bool(parsed_readings.get("sos_pressed"))
    fall_active = bool(parsed_readings.get("fall_detected"))
    should_notify = alert is not None or sos_active or fall_active or record.risk_level in ("WARNING", "CRITICAL")
    if not should_notify:
        return

    hri = parsed_explain.get("hri_worker_assessment") or {}
    precursor = parsed_explain.get("precursor_dynamics") or {}
    if sos_active:
        event_type = "SOS_EMERGENCY"
    elif fall_active:
        event_type = "FALL_DETECTED"
    elif alert is not None:
        event_type = f"ALERT_{alert.severity}"
    else:
        event_type = f"RISK_{record.risk_level}"

    severity = (
        alert.severity
        if alert is not None
        else ("CRITICAL" if (sos_active or fall_active) else record.risk_level)
    )
    recommended = (
        hri.get("recommended_hri_action")
        or ("ACK_SOS_RESCUE_DISPATCHED" if sos_active else "EVACUATE_BUZZER" if severity == "CRITICAL" else "INSPECT_AND_VENTILATE")
    )
    context = {
        "event_type": event_type,
        "severity": severity,
        "node_id": record.node_id,
        "worker_id": hri.get("worker_id") or parsed_readings.get("worker_id"),
        "risk_score": record.anomaly_score,
        "precursor_dynamics": precursor,
        "hri_worker_assessment": hri,
        "recommended_action": recommended,
        "timestamp": record.timestamp.isoformat() if record.timestamp else datetime.now(timezone.utc).isoformat(),
    }
    title = alert.title if alert is not None else f"{event_type} on {record.node_id}"
    message = (
        alert.message
        if alert is not None
        else f"Immediate HRI/hazard trigger ({event_type}) detected on {record.node_id} (score={record.anomaly_score})."
    )

    if alert is not None:
        await ws_manager.broadcast(
            {"type": "alert", "data": serialize_alert(alert)},
            org_id=record.org_id,
        )
    wh_cfg = get_webhook_config(db, org_id=record.org_id)
    await dispatch_webhook(
        wh_cfg,
        title=title,
        message=message,
        severity=severity,
        node_id=record.node_id,
        is_simulated=record.is_simulated,
        org_id=record.org_id,
        metric_key=_primary_metric_key(parsed_explain),
        db=db,
        context=context,
    )
    if alert is not None:
        await enrich_alert_with_ai_diagnosis(db, record, alert)


async def run_simulator_loop(session_factory) -> None:
    """Background task generating simulated packets while simulator.running is True."""
    while True:
        try:
            await asyncio.sleep(simulator.interval_seconds)
            if not simulator.running:
                continue

            db = session_factory()
            try:
                n2_cfg = db.query(NodeConfig).filter(NodeConfig.node_id == "node_2").first()
                n2_sensors = json.loads(n2_cfg.sensors_json) if n2_cfg else {}
                dht11_active = n2_sensors.get("dht11") == "ACTIVE"

                packets = simulator.generate_pair(dht11_node2_active=dht11_active)
                for pkt in packets:
                    rec, alert = process_telemetry_packet(
                        db=db,
                        node_id=pkt["node_id"],
                        readings=pkt["readings"],
                        timestamp=pkt["timestamp"],
                        is_simulated=True,
                        scenario=pkt["scenario"],
                    )
                    await ws_manager.broadcast(
                        {"type": "telemetry", "data": serialize_telemetry(rec)},
                        org_id=rec.org_id,
                    )
                    if alert is not None:
                        await dispatch_record_notifications(
                            db,
                            rec,
                            alert=alert,
                            readings=pkt["readings"],
                        )
            finally:
                db.close()
        except asyncio.CancelledError:
            break
        except Exception:
            await asyncio.sleep(2.0)


def compute_digital_tag_board(
    db: Session,
    org_id: int,
    stale_seconds: float = 120.0,
) -> dict[str, Any]:
    """Compute Digital Tag-Board underground headcount, RSSI zone localization, and muster status."""
    now_utc = datetime.now(timezone.utc)
    open_critical_alerts = (
        db.query(AlertRecord)
        .filter(
            AlertRecord.org_id == org_id,
            AlertRecord.status == "OPEN",
            AlertRecord.severity == "CRITICAL",
        )
        .count()
    )
    pending_evac_cmds = (
        db.query(DeviceCommand)
        .filter(
            DeviceCommand.org_id == org_id,
            DeviceCommand.status == "PENDING",
            DeviceCommand.command.in_(("EVACUATE_BUZZER", "ACK_SOS_RESCUE_DISPATCHED")),
        )
        .count()
    )
    evacuation_active = bool(open_critical_alerts > 0 or pending_evac_cmds > 0)

    nodes = db.query(NodeConfig).filter(NodeConfig.org_id == org_id).order_by(NodeConfig.node_id.asc()).all()
    workers: list[dict[str, Any]] = []
    active_underground = 0
    surface_mustered = 0
    unaccounted = 0

    for node in nodes:
        sensors_cfg = json.loads(node.sensors_json or "{}")
        is_wearable_cfg = "max30102" in sensors_cfg or "sos_button" in sensors_cfg or "helmet" in node.node_id.lower()
        latest = (
            db.query(TelemetryRecord)
            .filter(TelemetryRecord.org_id == org_id, TelemetryRecord.node_id == node.node_id)
            .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
            .first()
        )
        if latest is None:
            if not is_wearable_cfg:
                continue
            status_val = "UNACCOUNTED" if evacuation_active else "WAITING_TELEMETRY"
            if status_val == "UNACCOUNTED":
                unaccounted += 1
            workers.append(
                {
                    "node_id": node.node_id,
                    "worker_id": None,
                    "worker_name": node.name,
                    "localized_zone": node.location_label or "Unlocalized (Offline)",
                    "strongest_anchor": None,
                    "rssi_dbm": None,
                    "last_heartbeat_at": None,
                    "age_seconds": None,
                    "status": status_val,
                    "heart_rate_bpm": None,
                    "spo2_pct": None,
                    "stel_15m_pct": 0.0,
                    "twa_8h_pct": 0.0,
                    "heat_fatigue_score": 0.0,
                }
            )
            continue

        readings = json.loads(latest.readings_json or "{}")
        exp = json.loads(latest.explainability_json or "{}")
        hri = exp.get("hri_worker_assessment") or {}
        fatigue_meta = exp.get("exposure_and_fatigue") or {}
        has_worker_payload = bool(
            is_wearable_cfg
            or readings.get("node_type") == "wearable"
            or readings.get("worker_id")
            or readings.get("worker_name")
            or hri.get("worker_id")
            or hri.get("heart_rate_bpm") is not None
            or hri.get("sos_pressed")
            or hri.get("fall_detected")
        )
        if not has_worker_payload:
            continue

        ts = latest.timestamp.replace(tzinfo=timezone.utc) if latest.timestamp.tzinfo is None else latest.timestamp.astimezone(timezone.utc)
        age_sec = max(0.0, (now_utc - ts).total_seconds())
        zone_info = estimate_rssi_tunnel_zone(node.node_id, readings)
        zone = hri.get("localized_zone") or zone_info["localized_zone"]

        if zone == "Surface Mustered":
            w_status = "SURFACE_MUSTERED"
            surface_mustered += 1
        elif hri.get("sos_pressed") or hri.get("fall_detected") or hri.get("status") == "CRITICAL":
            w_status = "SOS_CRITICAL"
            active_underground += 1
        elif age_sec > stale_seconds:
            w_status = "UNACCOUNTED"
            unaccounted += 1
        else:
            w_status = "ACTIVE_UNDERGROUND"
            active_underground += 1

        workers.append(
            {
                "node_id": node.node_id,
                "worker_id": hri.get("worker_id") or readings.get("worker_id"),
                "worker_name": hri.get("worker_name") or readings.get("worker_name") or node.name,
                "localized_zone": zone,
                "strongest_anchor": hri.get("strongest_anchor") or zone_info["strongest_anchor"],
                "rssi_dbm": hri.get("anchor_rssi_dbm") if hri.get("anchor_rssi_dbm") is not None else zone_info["anchor_rssi_dbm"],
                "last_heartbeat_at": ts.isoformat(),
                "age_seconds": round(age_sec, 1),
                "status": w_status,
                "heart_rate_bpm": hri.get("heart_rate_bpm"),
                "spo2_pct": hri.get("spo2_pct"),
                "stel_15m_pct": fatigue_meta.get("stel_15m_pct", hri.get("stel_15m_pct", 0.0)),
                "twa_8h_pct": fatigue_meta.get("twa_8h_pct", hri.get("twa_8h_pct", 0.0)),
                "heat_fatigue_score": fatigue_meta.get("heat_fatigue_score", hri.get("heat_fatigue_score", 0.0)),
            }
        )

    return {
        "evacuation_active": evacuation_active,
        "active_underground_count": active_underground,
        "surface_mustered_count": surface_mustered,
        "unaccounted_count": unaccounted,
        "total_tracked_workers": len(workers),
        "workers": workers,
    }


def build_incident_blackbox(
    db: Session,
    org_id: int,
    *,
    alert_id: int | None = None,
    node_id: str | None = None,
    minutes: int = 10,
) -> dict[str, Any]:
    """Build a 10-minute pre-incident black-box telemetry and XAI timeline leading up to a CRITICAL event."""
    target_alert: AlertRecord | None = None
    q_alert = db.query(AlertRecord).filter(AlertRecord.org_id == org_id)
    if alert_id is not None:
        target_alert = q_alert.filter(AlertRecord.id == alert_id).first()
    else:
        if node_id:
            q_alert = q_alert.filter(AlertRecord.node_id == node_id)
        target_alert = (
            q_alert.filter(AlertRecord.severity == "CRITICAL")
            .order_by(AlertRecord.timestamp.desc(), AlertRecord.id.desc())
            .first()
        )

    incident_node_id: str | None = None
    incident_ts: datetime | None = None
    incident_title: str | None = None
    incident_severity: str = "CRITICAL"
    alert_exp: dict[str, Any] = {}

    if target_alert is not None:
        incident_node_id = target_alert.node_id
        incident_ts = target_alert.timestamp
        incident_title = target_alert.title
        incident_severity = target_alert.severity
        alert_exp = json.loads(target_alert.explainability_json or "{}")
    else:
        q_tel = db.query(TelemetryRecord).filter(
            TelemetryRecord.org_id == org_id,
            TelemetryRecord.risk_level == "CRITICAL",
        )
        if node_id:
            q_tel = q_tel.filter(TelemetryRecord.node_id == node_id)
        crit_pkt = q_tel.order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc()).first()
        if crit_pkt is None:
            return {
                "available": False,
                "message": "No CRITICAL incidents recorded for this organization.",
                "window_minutes": minutes,
                "sample_count": 0,
                "timeline": [],
            }
        incident_node_id = crit_pkt.node_id
        incident_ts = crit_pkt.timestamp
        alert_exp = json.loads(crit_pkt.explainability_json or "{}")
        incident_title = str(alert_exp.get("summary") or f"CRITICAL event on {incident_node_id}")

    window_start = incident_ts - timedelta(minutes=minutes)
    rows = (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.org_id == org_id,
            TelemetryRecord.node_id == incident_node_id,
            TelemetryRecord.timestamp >= window_start,
            TelemetryRecord.timestamp <= incident_ts,
        )
        .order_by(TelemetryRecord.timestamp.asc(), TelemetryRecord.id.asc())
        .all()
    )

    timeline: list[dict[str, Any]] = []
    peak_score = 0.0
    for r in rows:
        exp = json.loads(r.explainability_json or "{}")
        readings = json.loads(r.readings_json or "{}")
        if r.anomaly_score is not None:
            peak_score = max(peak_score, float(r.anomaly_score))
        ts_val = r.timestamp.replace(tzinfo=timezone.utc) if r.timestamp.tzinfo is None else r.timestamp.astimezone(timezone.utc)
        timeline.append(
            {
                "id": r.id,
                "timestamp": ts_val.isoformat(),
                "risk_level": r.risk_level,
                "anomaly_score": r.anomaly_score,
                "readings": readings,
                "top_contributors": (exp.get("top_contributors") or [])[:3],
                "precursor_urgency": (exp.get("precursor_dynamics") or {}).get("overall_urgency"),
                "hri_status": (exp.get("hri_worker_assessment") or {}).get("status"),
                "localized_zone": (exp.get("hri_worker_assessment") or {}).get("localized_zone"),
                "exposure_and_fatigue": exp.get("exposure_and_fatigue"),
            }
        )

    return {
        "available": True,
        "alert_id": target_alert.id if target_alert else None,
        "node_id": incident_node_id,
        "incident_timestamp": incident_ts.isoformat() if incident_ts else None,
        "severity": incident_severity,
        "title": incident_title,
        "window_minutes": minutes,
        "sample_count": len(timeline),
        "peak_anomaly_score": round(peak_score, 1),
        "localized_zone": (alert_exp.get("hri_worker_assessment") or {}).get("localized_zone"),
        "top_xai_drivers": (alert_exp.get("top_contributors") or [])[:4],
        "exposure_and_fatigue": alert_exp.get("exposure_and_fatigue"),
        "hri_worker_assessment": alert_exp.get("hri_worker_assessment"),
        "timeline": timeline,
    }
