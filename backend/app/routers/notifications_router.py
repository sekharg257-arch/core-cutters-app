"""Multi-channel notification management: Gmail alert recipients, test sends, and webhook tests."""

from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AlertRecord, Organization, TelemetryRecord, User
from ..notifier import (
    GMAIL_SETUP_INSTRUCTIONS,
    build_hazard_email,
    build_shift_summary_email,
    dispatch_webhook,
    get_gmail_config,
    get_webhook_config,
    save_gmail_config,
    send_gmail_message,
)
from ..pipeline import record_audit
from ..schemas import GmailAlertConfigSchema, GmailTestRequest, WebhookTestRequest
from ..security import require_roles

router = APIRouter(prefix="/api/v1/notifications", tags=["Notifications"])


@router.get("/gmail-config")
def read_gmail_config(
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    return get_gmail_config(db, org_id=current_user.org_id)


@router.put("/gmail-config")
def update_gmail_config(
    payload: GmailAlertConfigSchema,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    saved = save_gmail_config(db, payload.model_dump(), org_id=current_user.org_id)
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="GMAIL_CONFIG_UPDATED",
        target="notifications",
        details=f"enabled={saved['enabled']}, min_severity={saved['min_severity']}",
        org_id=current_user.org_id,
    )
    return saved


@router.post("/test-gmail")
async def test_gmail_notification(
    payload: GmailTestRequest = Body(default=GmailTestRequest()),
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Send a test hazard or shift summary email via configured Gmail SMTP / OAuth2."""
    cfg = get_gmail_config(db, org_id=current_user.org_id)
    raw_targets = payload.recipient or cfg.get("recipients") or current_user.email or ""
    recipients = [r.strip() for r in str(raw_targets).replace(";", ",").split(",") if "@" in r]

    if not recipients:
        return {
            "delivered": False,
            "mode": "no_recipients",
            "detail": "Enter a Gmail recipient address or set ADMIN_ALERT_GMAIL first.",
            "setup_instructions": GMAIL_SETUP_INSTRUCTIONS,
        }

    if payload.kind == "shift_summary":
        org = db.query(Organization).filter(Organization.id == current_user.org_id).first()
        total_packets = db.query(func.count(TelemetryRecord.id)).filter(
            TelemetryRecord.org_id == current_user.org_id
        ).scalar() or 0
        live_packets = db.query(func.count(TelemetryRecord.id)).filter(
            TelemetryRecord.org_id == current_user.org_id,
            TelemetryRecord.is_simulated.is_(False),
        ).scalar() or 0
        open_alerts = db.query(func.count(AlertRecord.id)).filter(
            AlertRecord.org_id == current_user.org_id,
            AlertRecord.status == "OPEN",
        ).scalar() or 0
        peak_score = db.query(func.max(TelemetryRecord.anomaly_score)).filter(
            TelemetryRecord.org_id == current_user.org_id
        ).scalar() or 0.0
        subject, text_body, html_body = build_shift_summary_email(
            org_name=org.name if org else "CORE CUTTERS",
            summary={
                "total_packets": int(total_packets),
                "live_packets": int(live_packets),
                "sim_packets": max(0, int(total_packets) - int(live_packets)),
                "open_alerts": int(open_alerts),
                "peak_anomaly_score": round(float(peak_score), 1),
            },
        )
    else:
        subject, text_body, html_body = build_hazard_email(
            title="Test Gmail Mine Safety Alert",
            message=(
                f"Test notification triggered by {current_user.username} ({current_user.role}). "
                "Critical hazard and recovery channels are verified."
            ),
            severity="CRITICAL",
            node_id="node_1",
            is_simulated=False,
        )

    res = await send_gmail_message(
        recipients=recipients,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
    return res


@router.post("/webhook-test")
async def test_webhook_channel(
    payload: WebhookTestRequest = Body(default=WebhookTestRequest()),
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Test outbound webhook delivery (ntfy, Slack, Discord, Microsoft Teams, or custom JSON)."""
    cfg = dict(get_webhook_config(db, org_id=current_user.org_id))
    if payload.url is not None and payload.url.strip():
        cfg["url"] = payload.url.strip()
    if payload.format is not None:
        cfg["format"] = payload.format
    cfg["enabled"] = True

    ok, detail = await dispatch_webhook(
        cfg,
        title="CORE CUTTERS Webhook Connectivity Test",
        message=f"Test hazard alert triggered by {current_user.username} ({cfg.get('format', 'ntfy')}).",
        severity="WARNING",
        node_id="system",
        is_simulated=False,
        org_id=current_user.org_id,
        context={
            "event_type": "WEBHOOK_TEST",
            "severity": "WARNING",
            "node_id": "system",
            "worker_id": None,
            "risk_score": 0.0,
            "precursor_dynamics": {},
            "hri_worker_assessment": {},
            "recommended_action": "VERIFY_N8N_WORKFLOW",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )
    return {"delivered": ok, "detail": detail, "format": cfg.get("format", "ntfy")}
