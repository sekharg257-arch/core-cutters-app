"""Dedicated Gmail IMAP/SMTP & OAuth2 service with strict real-credential enforcement."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import email
from email.header import decode_header
import imaplib
import json
import re
from typing import Any

import httpx
from sqlalchemy.orm import Session

from .config import get_settings
from .notifier import GMAIL_SETUP_INSTRUCTIONS, send_gmail_message
from .pipeline import record_audit

_KEYWORD_PATTERNS: dict[str, re.Pattern[str]] = {
    "ACK": re.compile(r"\bACK(?:NOWLEDGE)?\b", re.IGNORECASE),
    "STATUS": re.compile(r"\bSTATUS\b", re.IGNORECASE),
    "HAZARD": re.compile(r"\bHAZARD\b|\bCRITICAL\b|\bMETHANE\b|\bSUBSIDENCE\b", re.IGNORECASE),
    "REPORT": re.compile(r"\bREPORT\b|\bSHIFT\b|\bSUMMARY\b", re.IGNORECASE),
    "SOS": re.compile(r"\bSOS\b|\bEMERGENCY\b", re.IGNORECASE),
}


def extract_safety_keywords(subject: str, body_snippet: str) -> list[str]:
    """Extract standardized mine-safety command & alert keywords from email text."""
    text = f"{subject} {body_snippet}"
    return [kw for kw, pat in _KEYWORD_PATTERNS.items() if pat.search(text)]


def _decode_mime_header(raw: str | None) -> str:
    if not raw:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(raw):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(charset or "utf-8", errors="ignore"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _unconfigured_inbox_response(detail: str) -> dict[str, Any]:
    """Return explicit unconfigured state without fabricating fake inbox messages."""
    return {
        "configured": False,
        "mode": "unconfigured",
        "detail": detail,
        "setup_instructions": GMAIL_SETUP_INSTRUCTIONS,
        "messages": [],
        "count": 0,
    }


def _fetch_imap_sync(sender: str, app_password: str, limit: int, query: str | None) -> list[dict[str, Any]]:
    mail = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=10)
    try:
        mail.login(sender, app_password)
        mail.select("INBOX")
        criteria = "ALL"
        if query and query.strip():
            safe_q = re.sub(r'["\\]', "", query.strip())[:80]
            criteria = f'(OR SUBJECT "{safe_q}" BODY "{safe_q}")'
        status_code, data = mail.search(None, criteria)
        if status_code != "OK" or not data or not data[0]:
            return []
        msg_ids = data[0].split()[-max(1, limit) :]

        status_unseen, unseen_data = mail.search(None, "UNSEEN")
        unseen_set = set(unseen_data[0].split()) if status_unseen == "OK" and unseen_data and unseen_data[0] else set()

        items: list[dict[str, Any]] = []
        for mid in reversed(msg_ids):
            f_status, msg_data = mail.fetch(mid, "(RFC822.PEEK)")
            if f_status != "OK" or not msg_data:
                continue
            raw_bytes = None
            for part in msg_data:
                if isinstance(part, tuple) and len(part) >= 2:
                    raw_bytes = part[1]
                    break
            if not raw_bytes:
                continue
            parsed = email.message_from_bytes(raw_bytes)
            subject = _decode_mime_header(parsed.get("Subject")) or "(No Subject)"
            from_addr = _decode_mime_header(parsed.get("From"))
            date_hdr = parsed.get("Date") or datetime.now(timezone.utc).isoformat()

            snippet = ""
            if parsed.is_multipart():
                for part in parsed.walk():
                    ctype = part.get_content_type()
                    if ctype == "text/plain" and "attachment" not in str(part.get("Content-Disposition") or ""):
                        payload = part.get_payload(decode=True)
                        if payload:
                            snippet = payload.decode(part.get_content_charset() or "utf-8", errors="ignore").strip()
                            break
            else:
                payload = parsed.get_payload(decode=True)
                if payload:
                    snippet = payload.decode(parsed.get_content_charset() or "utf-8", errors="ignore").strip()
            snippet = re.sub(r"\s+", " ", snippet)[:220]
            items.append(
                {
                    "id": mid.decode("ascii", errors="ignore"),
                    "subject": subject,
                    "sender": from_addr,
                    "timestamp": date_hdr,
                    "snippet": snippet,
                    "unread": mid in unseen_set,
                    "keywords": extract_safety_keywords(subject, snippet),
                    "source": "gmail_imap",
                }
            )
        return items
    finally:
        try:
            mail.logout()
        except Exception:
            pass


async def _fetch_gmail_api_inbox(token_raw: str, limit: int, query: str | None) -> list[dict[str, Any]]:
    parsed_tok = json.loads(token_raw) if token_raw.startswith("{") else {"access_token": token_raw}
    access_token = parsed_tok.get("access_token") or parsed_tok.get("token") or ""
    if not access_token:
        raise ValueError("Missing access_token in GMAIL_TOKEN_JSON")
    headers = {"Authorization": f"Bearer {access_token}"}
    params: dict[str, Any] = {"maxResults": max(1, min(limit, 50))}
    if query and query.strip():
        params["q"] = query.strip()
    async with httpx.AsyncClient(timeout=8.0) as client:
        list_resp = await client.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages",
            headers=headers,
            params=params,
        )
        list_resp.raise_for_status()
        refs = list_resp.json().get("messages", [])[:limit]
        items: list[dict[str, Any]] = []
        for ref in refs:
            m_resp = await client.get(
                f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{ref['id']}",
                headers=headers,
                params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]},
            )
            if m_resp.status_code != 200:
                continue
            m = m_resp.json()
            hdrs = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
            subj = hdrs.get("subject", "(No Subject)")
            snip = m.get("snippet", "")
            items.append(
                {
                    "id": m["id"],
                    "subject": subj,
                    "sender": hdrs.get("from", ""),
                    "timestamp": hdrs.get("date", datetime.now(timezone.utc).isoformat()),
                    "snippet": snip,
                    "unread": "UNREAD" in m.get("labelIds", []),
                    "keywords": extract_safety_keywords(subj, snip),
                    "source": "gmail_api_oauth2",
                }
            )
        return items


async def fetch_gmail_inbox(limit: int = 15, query: str | None = None) -> dict[str, Any]:
    """Read recent Gmail inbox messages via OAuth2 API or IMAP SSL (returns unconfigured if unset)."""
    settings = get_settings()
    token_raw = settings.gmail_token_json.strip()
    sender = settings.gmail_sender.strip()
    app_pw = settings.gmail_app_password.strip()

    if token_raw:
        try:
            msgs = await _fetch_gmail_api_inbox(token_raw, limit=limit, query=query)
            return {
                "configured": True,
                "mode": "gmail_api_oauth2",
                "messages": msgs,
                "count": len(msgs),
            }
        except Exception as exc:
            if not (sender and app_pw):
                return _unconfigured_inbox_response(f"Gmail API error ({exc}); real credentials required.")

    if sender and app_pw:
        try:
            msgs = await asyncio.to_thread(_fetch_imap_sync, sender, app_pw, limit, query)
            return {
                "configured": True,
                "mode": "gmail_imap",
                "messages": msgs,
                "count": len(msgs),
            }
        except Exception as exc:
            return _unconfigured_inbox_response(f"IMAP authentication failed ({exc}).")

    return _unconfigured_inbox_response(
        "Gmail credentials are not configured. Set GMAIL_SENDER, GMAIL_APP_PASSWORD, and ADMIN_ALERT_GMAIL in backend/.env."
    )


async def verify_gmail_connection() -> dict[str, Any]:
    """Check IMAP/OAuth connectivity and send a diagnostic test email."""
    settings = get_settings()
    sender = settings.gmail_sender.strip()
    app_pw = settings.gmail_app_password.strip()
    imap_ok = False
    imap_detail = "IMAP credentials not configured"
    if sender and app_pw:
        try:
            def _ping() -> str:
                m = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=8)
                try:
                    m.login(sender, app_pw)
                    m.select("INBOX")
                    return "IMAP SSL authenticated on imap.gmail.com:993"
                finally:
                    try:
                        m.logout()
                    except Exception:
                        pass

            imap_detail = await asyncio.to_thread(_ping)
            imap_ok = True
        except Exception as exc:
            imap_detail = f"IMAP connection failed: {exc}"

    targets = [r.strip() for r in settings.admin_alert_gmail.split(",") if "@" in r]
    if not targets and sender and "@" in sender:
        targets = [sender]
    smtp_res = await send_gmail_message(
        recipients=targets,
        subject="[CORE CUTTERS] Gmail IMAP/SMTP Verification Alert",
        text_body="CORE CUTTERS Gmail bidirectional diagnostics test passed.",
        html_body="<p><strong>CORE CUTTERS</strong> Gmail bidirectional diagnostics test passed.</p>",
    )
    return {
        "imap_ok": imap_ok,
        "imap_detail": imap_detail,
        "smtp": smtp_res,
        "setup_instructions": GMAIL_SETUP_INSTRUCTIONS,
    }


async def sync_gmail_safety_commands(
    db: Session,
    *,
    org_id: int,
    actor_username: str,
    actor_role: str,
) -> dict[str, Any]:
    """Scan unread emails for ACK / STATUS / HAZARD commands and log audit entries."""
    inbox = await fetch_gmail_inbox(limit=20, query=None)
    matched: list[dict[str, Any]] = []
    for msg in inbox["messages"]:
        kws = msg.get("keywords") or extract_safety_keywords(msg["subject"], msg["snippet"])
        if any(k in {"ACK", "STATUS", "HAZARD", "SOS"} for k in kws) and msg.get("unread", True):
            matched.append(
                {
                    "id": msg["id"],
                    "subject": msg["subject"],
                    "sender": msg["sender"],
                    "keywords": kws,
                }
            )
            record_audit(
                db,
                actor_username=actor_username,
                actor_role=actor_role,
                action="GMAIL_COMMAND_SYNCED",
                target=str(msg["id"]),
                details=f"Parsed {', '.join(kws)} from '{msg['subject'][:90]}' ({msg['sender'][:60]})",
                org_id=org_id,
            )

    return {
        "configured": inbox["configured"],
        "mode": inbox["mode"],
        "execution_mode": "audit_log_only",
        "security_note": (
            "Read-only audit log: email From headers can be spoofed; "
            "no alerts, relays, or device controls are executed from email messages."
        ),
        "scanned": len(inbox["messages"]),
        "commands_logged": len(matched),
        "commands": matched,
    }
