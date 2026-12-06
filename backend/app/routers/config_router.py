"""Node configuration, node provisioning, webhook notifications, and system metadata."""

from datetime import datetime, timezone
import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import NodeConfig, Organization, Site, User
from ..notifier import dispatch_webhook, get_webhook_config, save_webhook_config
from ..pipeline import record_audit, serialize_node_config
from ..schemas import (
    NodeConfigOut,
    NodeConfigUpdate,
    NodeCreateRequest,
    WebhookConfigSchema,
)
from ..security import get_current_user, require_roles
from ..sensor_health import DEFAULT_SENSOR_STATUS, DEFAULT_THRESHOLDS

router = APIRouter(prefix="/api/v1/nodes", tags=["Configuration"])


@router.get("/system/info")
def public_system_info():
    """Public metadata allowing UI to tailor demo vs production login behavior."""
    settings = get_settings()
    return {
        "app_name": settings.app_name,
        "environment": settings.environment,
        "demo_mode": settings.environment.lower() != "production",
        "version": "2.1.0",
    }


@router.get("", response_model=list[NodeConfigOut])
def list_nodes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(NodeConfig)
        .filter(NodeConfig.org_id == current_user.org_id)
        .order_by(NodeConfig.node_id.asc())
        .all()
    )
    return [serialize_node_config(r) for r in rows]


@router.post("", response_model=NodeConfigOut, status_code=status.HTTP_201_CREATED)
def provision_node(
    payload: NodeCreateRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Provision an additional field sensor node within the admin's organization."""
    if db.query(NodeConfig).filter(NodeConfig.node_id == payload.node_id).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Node ID already exists.")

    org = db.query(Organization).filter(Organization.id == current_user.org_id).first()
    existing_count = db.query(NodeConfig).filter(NodeConfig.org_id == current_user.org_id).count()
    if org and existing_count >= org.max_nodes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Organization plan limit reached ({org.max_nodes} nodes).",
        )

    site = (
        db.query(Site)
        .filter(Site.id == payload.site_id, Site.org_id == current_user.org_id)
        .first()
    )
    if site is None:
        site = db.query(Site).filter(Site.org_id == current_user.org_id).first()
    site_id = site.id if site else 1

    if payload.profile == "structural_gas":
        sensor_template = dict(DEFAULT_SENSOR_STATUS["node_1"])
    elif payload.profile == "wearable_hri":
        sensor_template = dict(DEFAULT_SENSOR_STATUS["wearable_hri"])
    else:
        sensor_template = {"mq2_adc": "ACTIVE", "dht11": "ACTIVE"}
    row = NodeConfig(
        node_id=payload.node_id,
        org_id=current_user.org_id,
        site_id=site_id,
        name=payload.name,
        location_label=payload.location_label,
        sensors_json=json.dumps(sensor_template),
        thresholds_json=json.dumps(DEFAULT_THRESHOLDS),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="NODE_PROVISIONED",
        target=payload.node_id,
        details=f"Provisioned {payload.name} ({payload.profile}) at {payload.location_label}",
        org_id=current_user.org_id,
    )
    return serialize_node_config(row)


@router.get("/system/webhook", response_model=WebhookConfigSchema)
def read_webhook_config(
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    return WebhookConfigSchema(**get_webhook_config(db, org_id=current_user.org_id))


@router.patch("/system/webhook", response_model=WebhookConfigSchema)
def update_webhook_config(
    payload: WebhookConfigSchema,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    saved = save_webhook_config(db, payload.model_dump(), org_id=current_user.org_id)
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="WEBHOOK_UPDATED",
        target="alert_webhook",
        details=f"enabled={payload.enabled}, format={payload.format}, min_severity={payload.min_severity}",
        org_id=current_user.org_id,
    )
    return WebhookConfigSchema(**saved)


@router.post("/system/webhook/test")
async def test_webhook_notification(
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    cfg = get_webhook_config(db, org_id=current_user.org_id)
    ok, detail = await dispatch_webhook(
        cfg,
        title="CORE CUTTERS Test Notification",
        message=f"Test alert triggered by {current_user.username}.",
        severity="WARNING",
        node_id="system",
        is_simulated=True,
    )
    return {"delivered": ok, "detail": detail}


@router.patch("/{node_id}", response_model=NodeConfigOut)
def update_node_config(
    node_id: str,
    payload: NodeConfigUpdate,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    row = (
        db.query(NodeConfig)
        .filter(NodeConfig.node_id == node_id, NodeConfig.org_id == current_user.org_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Node not found.")
    changes: list[str] = []
    if payload.location_label is not None:
        row.location_label = payload.location_label
        changes.append(f"location={payload.location_label}")
    if payload.site_id is not None:
        site = (
            db.query(Site)
            .filter(Site.id == payload.site_id, Site.org_id == current_user.org_id)
            .first()
        )
        if site is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Site not found.")
        row.site_id = site.id
        changes.append(f"site_id={site.id}")
    if payload.sensors is not None:
        current = json.loads(row.sensors_json)
        unknown = [key for key in payload.sensors if key not in current]
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unknown sensor key(s) for {node_id}: {', '.join(unknown)}",
            )
        for key, st in payload.sensors.items():
            current[key] = st
            changes.append(f"{key}={st}")
        row.sensors_json = json.dumps(current)
    if payload.thresholds is not None:
        current_th = json.loads(row.thresholds_json)
        unknown_th = [k for k in payload.thresholds if k not in current_th]
        if unknown_th:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unknown threshold key(s): {', '.join(unknown_th)}",
            )
        for k, v in payload.thresholds.items():
            if v <= 0:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Threshold {k} must be positive.",
                )
            current_th[k] = float(v)
            changes.append(f"{k}={v}")
        if current_th.get("warning_zscore", 0) >= current_th.get("critical_zscore", 1):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="warning_zscore must be strictly less than critical_zscore.",
            )
        if current_th.get("warning_anomaly_score", 0) >= current_th.get("critical_anomaly_score", 1):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="warning_anomaly_score must be strictly less than critical_anomaly_score.",
            )
        row.thresholds_json = json.dumps(current_th)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    if changes:
        record_audit(
            db,
            actor_username=current_user.username,
            actor_role=current_user.role,
            action="NODE_CONFIG_UPDATED",
            target=node_id,
            details=", ".join(changes),
            org_id=current_user.org_id,
        )
    return serialize_node_config(row)
