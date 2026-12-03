"""Audit log and shift incident summary report routes (tenant-isolated)."""

from datetime import datetime, timezone
import json

from fastapi import APIRouter, Depends, Query, Response
from fpdf import FPDF
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..ml_engine import get_model_metrics
from ..models import AlertRecord, AuditLog, NodeConfig, TelemetryRecord, User
from ..pipeline import GENESIS_AUDIT_HASH, compute_audit_entry_hash
from ..schemas import AuditLogOut
from ..security import get_current_user

router = APIRouter(prefix="/api/v1/audit", tags=["Audit & Reports"])


def verify_audit_chain(db: Session, org_id: int) -> dict:
    """Verify SHA-256 hash chaining across all audit_logs entries for an org."""
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.org_id == org_id)
        .order_by(AuditLog.id.asc())
        .all()
    )
    expected_prev = GENESIS_AUDIT_HASH
    broken_ids: list[int] = []
    for row in rows:
        if not row.entry_hash or not row.prev_hash:
            if expected_prev == GENESIS_AUDIT_HASH:
                # Legacy entry created before hash-chaining was enabled
                continue
            broken_ids.append(row.id)
            continue
        recomputed = compute_audit_entry_hash(
            prev_hash=row.prev_hash,
            org_id=row.org_id,
            timestamp=row.timestamp,
            actor_username=row.actor_username,
            action=row.action,
            target=row.target,
            details=row.details,
        )
        if row.prev_hash != expected_prev or row.entry_hash != recomputed:
            broken_ids.append(row.id)
        expected_prev = row.entry_hash

    return {
        "status": "VERIFIED" if not broken_ids else "TAMPERED",
        "total_entries": len(rows),
        "chain_head_hash": expected_prev,
        "broken_ids": broken_ids,
    }


@router.get("/verify")
def verify_audit_ledger(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return verify_audit_chain(db, current_user.org_id)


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


def _pdf_safe(text: str) -> str:
    """Transliterate common Unicode punctuation to ASCII for core Helvetica PDF rendering."""
    replacements = {
        "—": "-",
        "–": "-",
        "•": "*",
        "σ": "sigma",
        "₄": "4",
        "₂": "2",
        "“": '"',
        "”": '"',
        "’": "'",
    }
    out = text
    for src, dst in replacements.items():
        out = out.replace(src, dst)
    return out.encode("latin-1", errors="replace").decode("latin-1")


@router.get("/shift-report/pdf")
def download_shift_report_pdf(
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
    open_alerts = db.query(func.count(AlertRecord.id)).filter(AlertRecord.org_id == org_id, AlertRecord.status == "OPEN").scalar() or 0
    ack_alerts = db.query(func.count(AlertRecord.id)).filter(AlertRecord.org_id == org_id, AlertRecord.status == "ACKNOWLEDGED").scalar() or 0
    res_alerts = db.query(func.count(AlertRecord.id)).filter(AlertRecord.org_id == org_id, AlertRecord.status == "RESOLVED").scalar() or 0

    nodes = db.query(NodeConfig).filter(NodeConfig.org_id == org_id).order_by(NodeConfig.node_id.asc()).all()
    recent_alerts = (
        db.query(AlertRecord)
        .filter(AlertRecord.org_id == org_id)
        .order_by(AlertRecord.timestamp.desc())
        .limit(15)
        .all()
    )
    ml_metrics = get_model_metrics()
    audit_count = db.query(func.count(AuditLog.id)).filter(AuditLog.org_id == org_id).scalar() or 0
    audit_integrity = verify_audit_chain(db, org_id)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, _pdf_safe("CORE CUTTERS - Shift Safety & ML Report"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        0,
        6,
        _pdf_safe(f"Organization ID: {org_id}  |  Generated: {now}  |  Operator: {current_user.username}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, "1. Shift Telemetry & Alert Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        0,
        6,
        _pdf_safe(f"Telemetry Packets: Total={total_tel} (Live={live_tel}, Simulated={sim_tel})"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.cell(
        0,
        6,
        _pdf_safe(f"Alerts: Open={open_alerts}, Acknowledged={ack_alerts}, Resolved={res_alerts}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.cell(
        0,
        6,
        _pdf_safe(
            f"Audit Entries Logged: {audit_count} | Hash-Chain Integrity: {audit_integrity['status']} "
            f"(Head: {str(audit_integrity['chain_head_hash'])[:16]}...)"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, "2. Hybrid ML Model Health", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(
        0,
        6,
        _pdf_safe(
            f"Model: {ml_metrics.get('hybrid_model_name', 'Hybrid RF + IsolationForest')} "
            f"v{ml_metrics.get('model_version', '3.0.0')} | "
            f"Accuracy={ml_metrics.get('accuracy', 'N/A')} | F1={ml_metrics.get('f1_macro', 'N/A')}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, "3. Node & Calibration Status", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for n in nodes:
        cal = json.loads(n.calibration_json or "{}")
        cal_txt = f"Calibrated ({cal.get('calibrated_at', 'yes')})" if cal else "Uncalibrated"
        sensors = json.loads(n.sensors_json)
        offline = [k for k, v in sensors.items() if v in ("SENSOR_OFFLINE", "NOT_INSTALLED")]
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(
            pdf.epw,
            5,
            _pdf_safe(f"* {n.node_id} ({n.name} @ {n.location_label}) | {cal_txt} | Inactive={offline or 'None'}"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
    pdf.ln(3)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, "4. Recent Alerts (Latest 15)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    if not recent_alerts:
        pdf.cell(0, 6, "No alerts recorded.", new_x="LMARGIN", new_y="NEXT")
    else:
        for a in recent_alerts:
            ts = a.timestamp.strftime("%Y-%m-%d %H:%M:%S") if a.timestamp else ""
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                pdf.epw,
                5,
                _pdf_safe(f"[{ts}] {a.severity} ({a.status}) {a.node_id}: {a.title} - {a.message}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )

    pdf.ln(4)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(
        pdf.epw,
        4,
        _pdf_safe(
            "Disclaimer: Simulated packets are labeled [SIMULATED] for demonstration only. "
            "Anomaly scores are early-warning indicators and do not predict exact collapse timing."
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf_bytes = bytes(pdf.output())
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=core_cutters_shift_report.pdf"},
    )
