"""Alert querying, acknowledgement, and CSV export routes (tenant-isolated)."""

import csv
from datetime import datetime, timezone
import io
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AlertRecord, User
from ..pipeline import record_audit, serialize_alert
from ..schemas import AlertAcknowledgeRequest, AlertOut
from ..security import get_current_user, require_roles

router = APIRouter(prefix="/api/v1/alerts", tags=["Alerts"])


@router.get("", response_model=list[AlertOut])
def list_alerts(
    status_filter: Literal["ALL", "OPEN", "ACKNOWLEDGED", "RESOLVED"] = "ALL",
    severity: Literal["ALL", "WARNING", "CRITICAL", "SENSOR_OFFLINE"] = "ALL",
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AlertRecord).filter(AlertRecord.org_id == current_user.org_id)
    if status_filter != "ALL":
        q = q.filter(AlertRecord.status == status_filter)
    if severity != "ALL":
        q = q.filter(AlertRecord.severity == severity)
    rows = q.order_by(AlertRecord.timestamp.desc(), AlertRecord.id.desc()).limit(limit).all()
    return [serialize_alert(r) for r in rows]


@router.patch("/{alert_id}", response_model=AlertOut)
def update_alert_status(
    alert_id: int,
    payload: AlertAcknowledgeRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    alert = (
        db.query(AlertRecord)
        .filter(AlertRecord.id == alert_id, AlertRecord.org_id == current_user.org_id)
        .first()
    )
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    alert.status = payload.status
    alert.acknowledged_by = current_user.username
    alert.acknowledged_at = datetime.now(timezone.utc)
    if payload.resolution_note is not None:
        alert.resolution_note = payload.resolution_note
    db.commit()
    db.refresh(alert)
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action=f"ALERT_{payload.status}",
        target=f"alert#{alert.id}",
        details=payload.resolution_note or f"Marked alert {payload.status}",
        org_id=current_user.org_id,
    )
    return serialize_alert(alert)


@router.get("/export.csv")
def export_alerts_csv(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(AlertRecord)
        .filter(AlertRecord.org_id == current_user.org_id)
        .order_by(AlertRecord.timestamp.desc())
        .limit(1000)
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id",
        "org_id",
        "node_id",
        "timestamp",
        "severity",
        "status",
        "is_simulated",
        "title",
        "message",
        "acknowledged_by",
        "acknowledged_at",
        "resolution_note",
    ])
    for r in rows:
        writer.writerow([
            r.id,
            r.org_id,
            r.node_id,
            r.timestamp.isoformat() if r.timestamp else "",
            r.severity,
            r.status,
            r.is_simulated,
            r.title,
            r.message,
            r.acknowledged_by or "",
            r.acknowledged_at.isoformat() if r.acknowledged_at else "",
            r.resolution_note or "",
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=core_cutters_alerts.csv"},
    )
