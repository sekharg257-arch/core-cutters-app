"""Audit log and shift incident summary report routes (tenant-isolated)."""

from datetime import datetime, timezone
import json

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AlertRecord, AuditLog, NodeConfig, TelemetryRecord, User
from ..schemas import AuditLogOut
from ..security import get_current_user

router = APIRouter(prefix="/api/v1/audit", tags=["Audit & Reports"])


@router.get("", response_model=list[AuditLogOut])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.org_id == current_user.org_id)
        .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    return [AuditLogOut.model_validate(r) for r in rows]


@router.get("/shift-report.md")
def download_shift_report(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_id = current_user.org_id
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    total_tel = db.query(func.count(TelemetryRecord.id)).filter(TelemetryRecord.org_id == org_id).scalar() or 0
    sim_tel = (
        db.query(func.count(TelemetryRecord.id))
        .filter(TelemetryRecord.org_id == org_id, TelemetryRecord.is_simulated.is_(True))
        .scalar()
        or 0
    )
    live_tel = total_tel - sim_tel

    open_alerts = (
        db.query(func.count(AlertRecord.id))
        .filter(AlertRecord.org_id == org_id, AlertRecord.status == "OPEN")
        .scalar()
        or 0
    )
    ack_alerts = (
        db.query(func.count(AlertRecord.id))
        .filter(AlertRecord.org_id == org_id, AlertRecord.status == "ACKNOWLEDGED")
        .scalar()
        or 0
    )
    res_alerts = (
        db.query(func.count(AlertRecord.id))
        .filter(AlertRecord.org_id == org_id, AlertRecord.status == "RESOLVED")
        .scalar()
        or 0
    )

    nodes = db.query(NodeConfig).filter(NodeConfig.org_id == org_id).order_by(NodeConfig.node_id.asc()).all()
    recent_alerts = (
        db.query(AlertRecord)
        .filter(AlertRecord.org_id == org_id)
        .order_by(AlertRecord.timestamp.desc())
        .limit(15)
        .all()
    )

    lines = [
        "# CORE CUTTERS — Shift Monitoring & Incident Summary",
        f"- **Organization ID:** {org_id}",
        f"- **Generated:** {now}",
        f"- **Telemetry Packets:** Total={total_tel} (Live={live_tel}, Simulated={sim_tel})",
        f"- **Alerts Summary:** Open={open_alerts}, Acknowledged={ack_alerts}, Resolved={res_alerts}",
        "",
        "> **Disclaimer:** Simulated telemetry is tagged `[SIMULATED]` and is for demonstration only, not real safety decisions. Anomaly detection does not predict exact mine-collapse timing.",
        "",
        "## Node Status & Sensor Configuration",
    ]
    for n in nodes:
        sensors = json.loads(n.sensors_json)
        offline = [k for k, v in sensors.items() if v == "SENSOR_OFFLINE"]
        lines.append(f"- **{n.name}** (`{n.location_label}`): offline={offline if offline else 'None'}")

    lines.append("")
    lines.append("## Recent Alerts (Latest 15)")
    if not recent_alerts:
        lines.append("- No alerts recorded.")
    else:
        for a in recent_alerts:
            ts = a.timestamp.isoformat() if a.timestamp else ""
            lines.append(
                f"- `{ts}` | **{a.severity}** | `{a.status}` | `{a.node_id}` | {a.title}: {a.message}"
            )

    md_text = "\n".join(lines) + "\n"
    return Response(
        content=md_text,
        media_type="text/markdown",
        headers={"Content-Disposition": "attachment; filename=core_cutters_shift_report.md"},
    )
