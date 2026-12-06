"""Gmail inbox reader, outbound email composer, connection verify, and command sync."""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..gmail_service import (
    fetch_gmail_inbox,
    sync_gmail_safety_commands,
    verify_gmail_connection,
)
from ..models import User
from ..notifier import send_gmail_message
from ..pipeline import record_audit
from ..security import get_current_user, require_roles

router = APIRouter(prefix="/api/v1/gmail", tags=["Gmail Integration"])


class GmailSendRequest(BaseModel):
    to: str = Field(min_length=3, max_length=320)
    subject: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=2, max_length=4000)


@router.get("/inbox")
async def read_gmail_inbox(
    limit: int = Query(default=15, ge=1, le=50),
    q: str | None = Query(default=None, max_length=120),
    _: User = Depends(get_current_user),
):
    """Fetch recent Gmail messages via IMAP/OAuth2 with keyword parsing (returns configured=false if unset)."""
    return await fetch_gmail_inbox(limit=limit, query=q)


@router.post("/send")
async def send_outbound_gmail(
    payload: GmailSendRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Send an outbound Gmail message or shift status email."""
    recipients = [r.strip() for r in payload.to.replace(";", ",").split(",") if "@" in r]
    html_body = (
        '<div style="font-family:Inter,Arial,sans-serif;background:#070B19;color:#F8FAFC;padding:20px;">'
        '<div style="max-width:560px;margin:0 auto;background:#0F172A;border:1px solid #F59E0B;border-radius:10px;padding:18px;">'
        '<div style="font-size:11px;color:#FBBF24;font-weight:700;text-transform:uppercase;">CORE CUTTERS Dispatch</div>'
        f'<h3 style="margin:6px 0 10px;color:#FFFFFF;">{payload.subject}</h3>'
        f'<p style="white-space:pre-line;font-size:13px;color:#E2E8F0;">{payload.body}</p>'
        "</div></div>"
    )
    res = await send_gmail_message(
        recipients=recipients,
        subject=payload.subject.strip(),
        text_body=payload.body.strip(),
        html_body=html_body,
    )
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="GMAIL_OUTBOUND_SEND",
        target=", ".join(recipients) or "unconfigured",
        details=f"subject={payload.subject[:80]} mode={res.get('mode')}",
        org_id=current_user.org_id,
    )
    return res


@router.post("/test")
async def test_gmail_bidirectional(
    _: User = Depends(require_roles("admin", "operator")),
):
    """Verify IMAP connectivity and attempt SMTP/OAuth2 test email delivery."""
    return await verify_gmail_connection()


@router.post("/sync-commands")
async def sync_gmail_commands(
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Scan unread inbox messages for ACK/STATUS/HAZARD commands and record audit events."""
    return await sync_gmail_safety_commands(
        db,
        org_id=current_user.org_id,
        actor_username=current_user.username,
        actor_role=current_user.role,
    )
