"""Tenant-owned gateways, device registration, and idempotent hardware ingestion."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    DeviceApiKey,
    DeviceCommand,
    DeviceRegistration,
    GatewayRegistration,
    NodeConfig,
    Site,
    TelemetryRecord,
    User,
)
from ..pipeline import (
    dispatch_record_notifications,
    process_telemetry_packet,
    queue_device_command,
    record_audit,
    serialize_node_config,
    serialize_telemetry,
    ws_manager,
)
from ..schemas import (
    DeviceApiKeyCreatedOut,
    DeviceApiKeyCreateRequest,
    DeviceApiKeyOut,
    DeviceAttachRequest,
    DeviceHeartbeatRequest,
    DeviceStatusOut,
    GatewayBatchRequest,
    GatewayCreateRequest,
    GatewayHeartbeatRequest,
    HriCommandDispatchRequest,
    NodeCalibrationRequest,
    NodeConfigOut,
)
from ..security import (
    DeviceKeyContext,
    get_current_user,
    hash_api_key,
    require_roles,
    verify_device_key,
)

router = APIRouter(prefix="/api/v1", tags=["Hardware devices"])

_FIELD_BY_SENSOR = {
    "mq4": "mq4_adc", "mq4_adc": "mq4_adc",
    "mq135": "mq135_adc", "mq135_adc": "mq135_adc",
    "mq2": "mq2_adc", "mq2_adc": "mq2_adc",
    "dht11_temp": "temp_c", "temp_c": "temp_c",
    "dht11_humidity": "humidity_pct", "humidity_pct": "humidity_pct",
    "piezo": "piezo_adc", "piezo_adc": "piezo_adc",
    "hx711": "hx711_raw", "hx711_raw": "hx711_raw",
    "ultrasonic": "distance_cm", "ultrasonic_cm": "distance_cm", "distance_cm": "distance_cm",
    "sw520d": "tilt_detected", "sw520d_tilt": "tilt_detected",
    "accel_x": "accel_x", "accel_y": "accel_y", "accel_z": "accel_z",
    "gyro_x": "gyro_x", "gyro_y": "gyro_y", "gyro_z": "gyro_z",
}
_HEALTH_BY_SENSOR = {
    "mq4": "mq4_adc", "mq4_adc": "mq4_adc",
    "mq135": "mq135_adc", "mq135_adc": "mq135_adc",
    "mq2": "mq2_adc", "mq2_adc": "mq2_adc",
    "dht11_temp": "dht11", "temp_c": "dht11",
    "dht11_humidity": "dht11", "humidity_pct": "dht11",
    "piezo": "piezo_adc", "piezo_adc": "piezo_adc",
    "hx711": "hx711_raw", "hx711_raw": "hx711_raw",
    "ultrasonic": "ultrasonic_cm", "ultrasonic_cm": "ultrasonic_cm", "distance_cm": "ultrasonic_cm",
    "sw520d": "sw520d_tilt", "sw520d_tilt": "sw520d_tilt",
    "accel_x": "mpu6050", "accel_y": "mpu6050", "accel_z": "mpu6050",
    "gyro_x": "mpu6050", "gyro_y": "mpu6050", "gyro_z": "mpu6050",
}


def _credential_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _verify_gateway_key(gateway: GatewayRegistration, supplied: str | None) -> None:
    if not gateway.is_active or not supplied:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid gateway credentials.")
    if not hmac.compare_digest(gateway.credential_hash, _credential_hash(supplied)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid gateway credentials.")


def _get_gateway(db: Session, gateway_id: str) -> GatewayRegistration:
    gateway = db.query(GatewayRegistration).filter(GatewayRegistration.gateway_id == gateway_id).first()
    if gateway is None or not gateway.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active gateway not found.")
    return gateway


@router.post("/devices/gateways", status_code=status.HTTP_201_CREATED)
def register_gateway(
    payload: GatewayCreateRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    site = db.query(Site).filter(
        Site.id == payload.site_id,
        Site.org_id == current_user.org_id,
    ).first()
    if site is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")
    if db.query(GatewayRegistration).filter(GatewayRegistration.gateway_id == payload.gateway_id).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Gateway ID already exists.")

    secret = secrets.token_urlsafe(32)
    gateway = GatewayRegistration(
        gateway_id=payload.gateway_id,
        org_id=current_user.org_id,
        site_id=site.id,
        credential_hash=_credential_hash(secret),
    )
    db.add(gateway)
    db.commit()
    return {
        "gateway_id": gateway.gateway_id,
        "site_id": gateway.site_id,
        "cloud_key": secret,
        "warning": "Save this key now; it cannot be retrieved again.",
    }


@router.post("/devices/nodes", status_code=status.HTTP_201_CREATED)
def attach_node(
    payload: DeviceAttachRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    gateway = db.query(GatewayRegistration).filter(
        GatewayRegistration.gateway_id == payload.gateway_id,
        GatewayRegistration.org_id == current_user.org_id,
        GatewayRegistration.is_active.is_(True),
    ).first()
    if gateway is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gateway not found in your organization.")
    node = db.query(NodeConfig).filter(
        NodeConfig.node_id == payload.node_id,
        NodeConfig.org_id == current_user.org_id,
        NodeConfig.site_id == gateway.site_id,
    ).first()
    if node is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Provision the node at this gateway's site before attaching it.",
        )
    existing = db.query(DeviceRegistration).filter(DeviceRegistration.node_id == payload.node_id).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Node is already registered.")
    db.add(DeviceRegistration(
        node_id=node.node_id,
        gateway_id=gateway.gateway_id,
        org_id=gateway.org_id,
        site_id=gateway.site_id,
    ))
    db.commit()
    return {"node_id": node.node_id, "gateway_id": gateway.gateway_id, "site_id": gateway.site_id}


@router.get("/devices")
def list_registered_devices(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    registrations = db.query(DeviceRegistration).filter(
        DeviceRegistration.org_id == current_user.org_id,
        DeviceRegistration.is_active.is_(True),
    ).order_by(DeviceRegistration.node_id.asc()).all()
    return [
        {
            "node_id": item.node_id,
            "gateway_id": item.gateway_id,
            "site_id": item.site_id,
            "active": item.is_active,
            "last_seen_at": item.last_seen_at.isoformat() if item.last_seen_at else None,
            "status": _connectivity(item.last_heartbeat_at or item.last_seen_at),
            "gateway_status": _connectivity(
                db.query(GatewayRegistration.last_seen_at)
                .filter(GatewayRegistration.gateway_id == item.gateway_id)
                .scalar()
            ),
        }
        for item in registrations
    ]


@router.get("/devices/gateways")
def list_registered_gateways(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    gateways = db.query(GatewayRegistration).filter(
        GatewayRegistration.org_id == current_user.org_id,
    ).order_by(GatewayRegistration.gateway_id.asc()).all()
    return [
        {
            "gateway_id": gateway.gateway_id,
            "site_id": gateway.site_id,
            "active": gateway.is_active,
            "last_seen_at": gateway.last_seen_at.isoformat() if gateway.last_seen_at else None,
            "status": _connectivity(gateway.last_seen_at),
            "health_status": gateway.status,
        }
        for gateway in gateways
    ]


@router.delete("/devices/nodes/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_node(
    node_id: str,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    registration = db.query(DeviceRegistration).filter(
        DeviceRegistration.node_id == node_id,
        DeviceRegistration.org_id == current_user.org_id,
    ).first()
    if registration is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registered node not found.")
    registration.is_active = False
    db.commit()


@router.post("/gateways/{gateway_id}/heartbeat")
def gateway_heartbeat(
    gateway_id: str,
    payload: GatewayHeartbeatRequest,
    x_gateway_key: str | None = Header(default=None, alias="X-Gateway-Key"),
    db: Session = Depends(get_db),
):
    gateway = _get_gateway(db, gateway_id)
    _verify_gateway_key(gateway, x_gateway_key)
    gateway.last_seen_at = datetime.now(timezone.utc)
    gateway.status = payload.status
    gateway.firmware_version = payload.firmware_version
    db.commit()
    return {"gateway_id": gateway_id, "status": payload.status, "last_seen_at": gateway.last_seen_at.isoformat()}


@router.post("/gateways/{gateway_id}/nodes/{node_id}/heartbeat")
def node_heartbeat(
    gateway_id: str,
    node_id: str,
    payload: DeviceHeartbeatRequest,
    x_gateway_key: str | None = Header(default=None, alias="X-Gateway-Key"),
    db: Session = Depends(get_db),
):
    gateway = _get_gateway(db, gateway_id)
    _verify_gateway_key(gateway, x_gateway_key)
    registration = db.query(DeviceRegistration).filter(
        DeviceRegistration.node_id == node_id,
        DeviceRegistration.gateway_id == gateway_id,
        DeviceRegistration.org_id == gateway.org_id,
        DeviceRegistration.site_id == gateway.site_id,
        DeviceRegistration.is_active.is_(True),
    ).first()
    if registration is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Node is not registered to this gateway.")
    registration.last_heartbeat_at = datetime.now(timezone.utc)
    node = db.query(NodeConfig).filter(
        NodeConfig.node_id == node_id,
        NodeConfig.org_id == gateway.org_id,
    ).first()
    if node is not None:
        node.firmware_version = payload.firmware_version
    db.commit()
    return {
        "node_id": node_id,
        "gateway_id": gateway_id,
        "status": payload.status,
        "last_heartbeat_at": registration.last_heartbeat_at.isoformat(),
    }


@router.get("/gateways/{gateway_id}/config")
def gateway_configuration(
    gateway_id: str,
    x_gateway_key: str | None = Header(default=None, alias="X-Gateway-Key"),
    db: Session = Depends(get_db),
):
    gateway = _get_gateway(db, gateway_id)
    _verify_gateway_key(gateway, x_gateway_key)
    registrations = db.query(DeviceRegistration).filter(
        DeviceRegistration.gateway_id == gateway_id,
        DeviceRegistration.org_id == gateway.org_id,
        DeviceRegistration.is_active.is_(True),
    ).all()
    configs = []
    for registration in registrations:
        config = db.query(NodeConfig).filter(
            NodeConfig.node_id == registration.node_id,
            NodeConfig.org_id == gateway.org_id,
        ).first()
        if config is not None:
            configs.append(serialize_node_config(config))
    return {"gateway_id": gateway_id, "nodes": configs}


@router.post("/gateways/{gateway_id}/telemetry/batch")
async def ingest_gateway_batch(
    gateway_id: str,
    payload: GatewayBatchRequest,
    x_gateway_key: str | None = Header(default=None, alias="X-Gateway-Key"),
    db: Session = Depends(get_db),
):
    gateway = _get_gateway(db, gateway_id)
    _verify_gateway_key(gateway, x_gateway_key)
    registered_nodes: dict[str, DeviceRegistration] = {}
    for packet in payload.packets:
        registration = db.query(DeviceRegistration).filter(
            DeviceRegistration.node_id == packet.node_id,
            DeviceRegistration.gateway_id == gateway_id,
            DeviceRegistration.org_id == gateway.org_id,
            DeviceRegistration.site_id == gateway.site_id,
            DeviceRegistration.is_active.is_(True),
        ).first()
        if registration is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Node {packet.node_id} is not registered to this gateway and site.",
            )
        registered_nodes[packet.node_id] = registration

    accepted: list[dict] = []
    duplicate_count = 0
    for packet in payload.packets:
        readings = dict(packet.readings)
        if packet.node_type:
            readings.setdefault("node_type", packet.node_type)
        if packet.lora_rssi is not None:
            readings.setdefault("lora_rssi", packet.lora_rssi)
        if packet.lora_snr is not None:
            readings.setdefault("lora_snr", packet.lora_snr)
        if packet.anchor_rssi_map:
            readings["anchor_rssi_map"] = dict(packet.anchor_rssi_map)
        metadata = [sensor.model_dump() for sensor in packet.sensors]
        health_override: dict[str, dict] = {}
        for sensor in packet.sensors:
            field_name = _FIELD_BY_SENSOR.get(sensor.sensor_id.lower())
            if field_name and sensor.raw_value is not None:
                readings.setdefault(field_name, sensor.raw_value)
            health_status = sensor.health
            if sensor.calibration_status == "NOT_CALIBRATED":
                health_status = "NOT_CALIBRATED"
            health_key = _HEALTH_BY_SENSOR.get(sensor.sensor_id.lower(), sensor.sensor_id)
            health_override[health_key] = {
                "status": health_status,
                "reasons": [],
                "calibration_status": sensor.calibration_status,
            }
        readings["sensor_metadata"] = metadata

        previous = db.query(TelemetryRecord).filter(
            TelemetryRecord.message_id == packet.message_id,
        ).first()
        if previous is not None:
            if previous.org_id != gateway.org_id or previous.node_id != packet.node_id or previous.gateway_id != gateway_id:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Message ID is already used by another device.")
            accepted.append(serialize_telemetry(previous))
            duplicate_count += 1
            continue

        is_dup = False
        batch_alert = None
        try:
            record, batch_alert = process_telemetry_packet(
                db=db,
                node_id=packet.node_id,
                readings=readings,
                timestamp=packet.timestamp,
                packet_seq=packet.packet_seq,
                firmware_version=packet.firmware_version,
                org_id_override=gateway.org_id,
                sensor_health_override=health_override,
                message_id=packet.message_id,
                gateway_id=gateway_id,
                deduplicate_sequence=False,
            )
        except IntegrityError:
            db.rollback()
            is_dup = True
            record = db.query(TelemetryRecord).filter(
                TelemetryRecord.message_id == packet.message_id,
                TelemetryRecord.org_id == gateway.org_id,
                TelemetryRecord.node_id == packet.node_id,
                TelemetryRecord.gateway_id == gateway_id,
            ).first()
            if record is None:
                raise
            duplicate_count += 1
        registration = registered_nodes[packet.node_id]
        registration.last_seen_at = datetime.now(timezone.utc)
        node = db.query(NodeConfig).filter(
            NodeConfig.node_id == packet.node_id,
            NodeConfig.org_id == gateway.org_id,
        ).first()
        if node is not None:
            node.last_seen_at = registration.last_seen_at
        serialized = serialize_telemetry(record)
        accepted.append(serialized)
        if not is_dup:
            await dispatch_record_notifications(
                db,
                record,
                alert=batch_alert,
                readings=readings,
                explainability=serialized.get("explainability", {}),
            )

    gateway.last_seen_at = datetime.now(timezone.utc)
    db.commit()
    return {"accepted": len(accepted) - duplicate_count, "duplicates": duplicate_count, "records": accepted}


def _connectivity(last_seen: datetime | None) -> str:
    if last_seen is None:
        return "NOT_SEEN"
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)
    return "ONLINE" if datetime.now(timezone.utc) - last_seen <= timedelta(seconds=90) else "OFFLINE"


@router.get("/devices/status", response_model=list[DeviceStatusOut])
def device_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    registrations = db.query(DeviceRegistration).filter(
        DeviceRegistration.org_id == current_user.org_id,
        DeviceRegistration.is_active.is_(True),
    ).order_by(DeviceRegistration.node_id.asc()).all()
    return [
        DeviceStatusOut(
            node_id=registration.node_id,
            gateway_id=registration.gateway_id,
            site_id=registration.site_id,
            status=_connectivity(registration.last_heartbeat_at or registration.last_seen_at),
            gateway_status=_connectivity(
                db.query(GatewayRegistration.last_seen_at)
                .filter(GatewayRegistration.gateway_id == registration.gateway_id)
                .scalar()
            ),
            last_seen_at=registration.last_seen_at,
            last_heartbeat_at=registration.last_heartbeat_at,
            last_message_id=(
                db.query(TelemetryRecord.message_id)
                .filter(
                    TelemetryRecord.node_id == registration.node_id,
                    TelemetryRecord.gateway_id == registration.gateway_id,
                    TelemetryRecord.org_id == current_user.org_id,
                    TelemetryRecord.message_id.is_not(None),
                )
                .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
                .limit(1)
                .scalar()
            ),
        )
        for registration in registrations
    ]


@router.delete("/devices/gateways/{gateway_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_gateway(
    gateway_id: str,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    gateway = db.query(GatewayRegistration).filter(
        GatewayRegistration.gateway_id == gateway_id,
        GatewayRegistration.org_id == current_user.org_id,
    ).first()
    if gateway is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gateway not found.")
    gateway.is_active = False
    for device in db.query(DeviceRegistration).filter(DeviceRegistration.gateway_id == gateway_id):
        device.is_active = False
    db.commit()


@router.get("/devices/api-keys", response_model=list[DeviceApiKeyOut])
def list_device_api_keys(
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(DeviceApiKey)
        .filter(DeviceApiKey.org_id == current_user.org_id)
        .order_by(DeviceApiKey.id.desc())
        .all()
    )
    return [DeviceApiKeyOut.model_validate(r) for r in rows]


@router.post("/devices/api-keys", response_model=DeviceApiKeyCreatedOut, status_code=status.HTTP_201_CREATED)
def create_device_api_key(
    payload: DeviceApiKeyCreateRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    site = (
        db.query(Site)
        .filter(Site.id == payload.site_id, Site.org_id == current_user.org_id)
        .first()
    )
    if site is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")

    raw_key = f"cc_dev_{secrets.token_urlsafe(28)}"
    row = DeviceApiKey(
        org_id=current_user.org_id,
        site_id=site.id,
        name=payload.name.strip(),
        key_prefix=raw_key[:12],
        key_hash=hash_api_key(raw_key),
        is_active=True,
        created_by=current_user.username,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="DEVICE_API_KEY_CREATED",
        target=f"key#{row.id}",
        details=f"Created device API key '{row.name}' for site_id={site.id}",
        org_id=current_user.org_id,
    )
    out = DeviceApiKeyOut.model_validate(row).model_dump()
    return DeviceApiKeyCreatedOut(**out, api_key=raw_key)


@router.delete("/devices/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_device_api_key(
    key_id: int,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    row = (
        db.query(DeviceApiKey)
        .filter(DeviceApiKey.id == key_id, DeviceApiKey.org_id == current_user.org_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device API key not found.")
    row.is_active = False
    row.revoked_at = datetime.now(timezone.utc)
    db.commit()
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="DEVICE_API_KEY_REVOKED",
        target=f"key#{row.id}",
        details=f"Revoked device API key '{row.name}'",
        org_id=current_user.org_id,
    )


@router.post("/devices/nodes/{node_id}/calibrate", response_model=NodeConfigOut)
def calibrate_node(
    node_id: str,
    payload: NodeCalibrationRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Store zero/tare and clean-air baseline offsets for a node."""
    node = (
        db.query(NodeConfig)
        .filter(NodeConfig.node_id == node_id, NodeConfig.org_id == current_user.org_id)
        .first()
    )
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Node not found.")

    cal = json.loads(node.calibration_json or "{}")
    if payload.auto_zero_from_latest:
        latest = (
            db.query(TelemetryRecord)
            .filter(TelemetryRecord.org_id == current_user.org_id, TelemetryRecord.node_id == node_id)
            .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
            .first()
        )
        if latest is not None:
            rd = json.loads(latest.readings_json)
            auto_map = (
                ("hx711_tare", "hx711_raw"),
                ("distance_baseline_cm", "distance_cm"),
                ("mq4_baseline_adc", "mq4_adc"),
                ("mq135_baseline_adc", "mq135_adc"),
                ("mq2_baseline_adc", "mq2_adc"),
            )
            for cal_key, rd_key in auto_map:
                val = rd.get(rd_key)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    prev_offset = cal.get(cal_key, 0.0)
                    base_prev = float(prev_offset) if isinstance(prev_offset, (int, float)) else 0.0
                    cal[cal_key] = round(base_prev + float(val), 3)

    explicit_fields = (
        ("hx711_tare", payload.hx711_tare),
        ("distance_baseline_cm", payload.distance_baseline_cm),
        ("mq4_baseline_adc", payload.mq4_baseline_adc),
        ("mq135_baseline_adc", payload.mq135_baseline_adc),
        ("mq2_baseline_adc", payload.mq2_baseline_adc),
    )
    for key, val in explicit_fields:
        if val is not None:
            cal[key] = float(val)

    cal["calibrated_at"] = datetime.now(timezone.utc).isoformat()
    cal["calibrated_by"] = current_user.username
    node.calibration_json = json.dumps(cal)
    node.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(node)

    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="NODE_CALIBRATED",
        target=node_id,
        details=f"Stored baseline calibration offsets: { {k: v for k, v in cal.items() if k not in ('calibrated_at', 'calibrated_by')} }",
        org_id=current_user.org_id,
    )
    return serialize_node_config(node)


@router.delete("/devices/nodes/{node_id}/calibrate", response_model=NodeConfigOut)
def reset_node_calibration(
    node_id: str,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Clear stored calibration offsets for a node."""
    node = (
        db.query(NodeConfig)
        .filter(NodeConfig.node_id == node_id, NodeConfig.org_id == current_user.org_id)
        .first()
    )
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Node not found.")
    node.calibration_json = "{}"
    node.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(node)
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="NODE_CALIBRATION_RESET",
        target=node_id,
        details="Reset baseline calibration offsets",
        org_id=current_user.org_id,
    )
    return serialize_node_config(node)


ALLOWED_DOWNLINK_COMMANDS = {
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
}


class DownlinkCommandRequest(BaseModel):
    command: str = Field(min_length=3, max_length=64)
    params: dict = Field(default_factory=dict)


class DownlinkCommandAckRequest(BaseModel):
    status: str = Field(default="ACKED", max_length=24)


def _serialize_command(row: DeviceCommand) -> dict:
    return {
        "id": row.id,
        "org_id": row.org_id,
        "site_id": row.site_id,
        "node_id": row.node_id,
        "command": row.command,
        "params": json.loads(row.params_json or "{}"),
        "status": row.status,
        "issued_by": row.issued_by,
        "acked_by_key_id": row.acked_by_key_id,
        "acked_at": row.acked_at.isoformat() if row.acked_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.post("/devices/nodes/{node_id}/command", status_code=status.HTTP_201_CREATED)
async def issue_downlink_command(
    node_id: str,
    payload: DownlinkCommandRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Queue a safety relay/HRI actuation command for the Raspberry Pi 5 gateway to poll and execute."""
    cmd_name = payload.command.strip().upper()
    if cmd_name not in ALLOWED_DOWNLINK_COMMANDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported command '{cmd_name}'. Allowed: {sorted(ALLOWED_DOWNLINK_COMMANDS)}",
        )

    node = (
        db.query(NodeConfig)
        .filter(NodeConfig.node_id == node_id, NodeConfig.org_id == current_user.org_id)
        .first()
    )
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Node not found.")

    cmd = queue_device_command(
        db,
        org_id=current_user.org_id,
        site_id=node.site_id,
        node_id=node_id,
        command=cmd_name,
        issued_by=current_user.username,
        actor_role=current_user.role,
        params=payload.params or {},
        dedup_pending=False,
    )
    assert cmd is not None
    serialized = _serialize_command(cmd)
    await ws_manager.broadcast({"type": "command", "data": serialized}, org_id=current_user.org_id)
    return serialized


@router.post("/commands/dispatch", status_code=status.HTTP_201_CREATED, tags=["HRI Commands"])
async def dispatch_hri_command(
    payload: HriCommandDispatchRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Dispatch HRI feedback (EVACUATE_BUZZER, LED_STROBE_WARN, ACK_SOS_RESCUE_DISPATCHED, SAFE_ALL_CLEAR) via LoRa gateway."""
    return await issue_downlink_command(
        node_id=payload.node_id,
        payload=DownlinkCommandRequest(command=payload.command, params=payload.params),
        current_user=current_user,
        db=db,
    )


@router.get("/devices/commands")
def list_downlink_commands(
    limit: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List recent downlink actuation commands for this organization."""
    rows = (
        db.query(DeviceCommand)
        .filter(DeviceCommand.org_id == current_user.org_id)
        .order_by(DeviceCommand.id.desc())
        .limit(limit)
        .all()
    )
    return [_serialize_command(r) for r in rows]


@router.get("/devices/commands/pending")
def poll_pending_commands(
    device_ctx: DeviceKeyContext = Depends(verify_device_key),
    db: Session = Depends(get_db),
):
    """Gateway poll endpoint authenticated via X-Device-Key returning PENDING commands."""
    q = db.query(DeviceCommand).filter(DeviceCommand.status == "PENDING")
    if device_ctx.org_id is not None:
        q = q.filter(DeviceCommand.org_id == device_ctx.org_id)
    if device_ctx.site_id:
        q = q.filter(DeviceCommand.site_id == device_ctx.site_id)
    rows = q.order_by(DeviceCommand.id.asc()).limit(50).all()
    return [_serialize_command(r) for r in rows]


@router.post("/devices/commands/{cmd_id}/ack")
def ack_downlink_command(
    cmd_id: int,
    payload: DownlinkCommandAckRequest | None = None,
    device_ctx: DeviceKeyContext = Depends(verify_device_key),
    db: Session = Depends(get_db),
):
    """Gateway acknowledgment endpoint after local relay execution."""
    q = db.query(DeviceCommand).filter(DeviceCommand.id == cmd_id)
    if device_ctx.org_id is not None:
        q = q.filter(DeviceCommand.org_id == device_ctx.org_id)
    cmd = q.first()
    if cmd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Command not found.")

    cmd.status = (payload.status if payload else "ACKED").upper()[:24]
    cmd.acked_at = datetime.now(timezone.utc)
    cmd.acked_by_key_id = device_ctx.key_id
    db.commit()
    db.refresh(cmd)

    record_audit(
        db,
        actor_username=f"gateway_key#{device_ctx.key_id or 0}",
        actor_role="gateway",
        action="DOWNLINK_COMMAND_ACKED",
        target=cmd.node_id,
        details=f"Command #{cmd.id} ({cmd.command}) acknowledged as {cmd.status}",
        org_id=cmd.org_id,
    )
    return _serialize_command(cmd)
