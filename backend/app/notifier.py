"""Outbound notifications: Webhooks (ntfy/Slack/Discord/Teams), Telegram, and Gmail SMTP/API."""

import asyncio
import base64
from datetime import datetime, timezone
from email.message import EmailMessage
import html
import json
import smtplib
import time
from typing import Any

import httpx
from sqlalchemy.orm import Session

from .config import get_settings
from .models import SystemSetting

WEBHOOK_SETTING_KEY = "alert_webhook"
GMAIL_SETTING_KEY = "alert_gmail"
_LAST_WEBHOOK_SENT: dict[tuple[int, str, str, str, bool], float] = {}
_LAST_GMAIL_SENT: dict[tuple[int, str, str, bool], float] = {}

GMAIL_SETUP_INSTRUCTIONS = (
    "Configure GMAIL_SENDER, GMAIL_APP_PASSWORD (smtp.gmail.com:587 STARTTLS), and ADMIN_ALERT_GMAIL "
    "(plus optional TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID) in backend/.env."
)


def reset_webhook_cooldowns() -> None:
    """Clear in-memory notification cooldown tracking (primarily for tests)."""
    _LAST_WEBHOOK_SENT.clear()
    _LAST_GMAIL_SENT.clear()


def _setting_key(org_id: int, base: str = WEBHOOK_SETTING_KEY) -> str:
    return base if org_id == 1 else f"org_{org_id}_{base}"


def get_webhook_config(db: Session, org_id: int = 1) -> dict[str, Any]:
    row = db.query(SystemSetting).filter(SystemSetting.key == _setting_key(org_id, WEBHOOK_SETTING_KEY)).first()
    if row is None:
        settings = get_settings()
        env_url = (settings.alert_webhook_url or "").strip()
        if org_id == 1 and env_url:
            return {
                "enabled": True,
                "url": env_url,
                "format": settings.alert_webhook_format or "json",
                "min_severity": settings.alert_webhook_min_severity,
            }
        return {"enabled": False, "url": "", "format": "ntfy", "min_severity": "WARNING"}
    return json.loads(row.value_json)


def save_webhook_config(db: Session, cfg: dict[str, Any], org_id: int = 1) -> dict[str, Any]:
    key = _setting_key(org_id, WEBHOOK_SETTING_KEY)
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    payload = json.dumps(cfg)
    if row is None:
        row = SystemSetting(key=key, value_json=payload)
        db.add(row)
    else:
        row.value_json = payload
    db.commit()
    return cfg


def get_gmail_config(db: Session, org_id: int = 1) -> dict[str, Any]:
    settings = get_settings()
    row = db.query(SystemSetting).filter(SystemSetting.key == _setting_key(org_id, GMAIL_SETTING_KEY)).first()
    smtp_ready = bool(settings.gmail_sender.strip() and settings.gmail_app_password.strip())
    api_ready = bool(settings.gmail_token_json.strip())
    if row is None:
        env_recipients = settings.admin_alert_gmail.strip() if org_id == 1 else ""
        return {
            "enabled": bool(env_recipients),
            "recipients": env_recipients,
            "min_severity": "CRITICAL",
            "smtp_configured": smtp_ready or api_ready,
            "sender": settings.gmail_sender.strip(),
        }
    data = json.loads(row.value_json)
    return {
        "enabled": bool(data.get("enabled", True)),
        "recipients": str(data.get("recipients", "")).strip(),
        "min_severity": str(data.get("min_severity", "CRITICAL")),
        "smtp_configured": smtp_ready or api_ready,
        "sender": settings.gmail_sender.strip(),
    }


def save_gmail_config(db: Session, cfg: dict[str, Any], org_id: int = 1) -> dict[str, Any]:
    key = _setting_key(org_id, GMAIL_SETTING_KEY)
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    stored = {
        "enabled": bool(cfg.get("enabled", True)),
        "recipients": str(cfg.get("recipients", "")).strip(),
        "min_severity": str(cfg.get("min_severity", "CRITICAL")),
    }
    payload = json.dumps(stored)
    if row is None:
        db.add(SystemSetting(key=key, value_json=payload))
    else:
        row.value_json = payload
    db.commit()
    return get_gmail_config(db, org_id=org_id)


def _parse_recipients(raw: str) -> list[str]:
    return [addr.strip() for addr in raw.replace(";", ",").split(",") if "@" in addr]


def build_hazard_email(
    *,
    title: str,
    message: str,
    severity: str,
    node_id: str,
    is_simulated: bool,
) -> tuple[str, str, str]:
    sim_tag = "[SIMULATED] " if is_simulated else ""
    subject = f"{sim_tag}[CORE CUTTERS {severity}] {node_id.upper()} — {title}"
    text_body = (
        f"CORE CUTTERS Mine Safety Notification\n"
        f"Severity: {severity}{' (SIMULATED)' if is_simulated else ''}\n"
        f"Node: {node_id}\n"
        f"Title: {title}\n"
        f"Details: {message}\n\n"
        "Inspect live sensor streams and acknowledge via the CORE CUTTERS Monitoring Console."
    )
    accent = "#F43F5E" if severity == "CRITICAL" else "#F59E0B"
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;background:#070B19;color:#F8FAFC;padding:24px;border-radius:12px;">
      <div style="max-width:560px;margin:0 auto;background:#0F172A;border:1px solid {accent};border-radius:12px;padding:20px;">
        <div style="font-size:12px;letter-spacing:1.2px;text-transform:uppercase;color:#FBBF24;font-weight:700;">
          CORE CUTTERS • Early Warning System
        </div>
        <h2 style="margin:8px 0 4px;color:{accent};">{html.escape(sim_tag)}{html.escape(severity)}: {html.escape(title)}</h2>
        <p style="margin:0 0 12px;font-size:13px;color:#CBD5E1;">Node: <strong>{html.escape(node_id)}</strong></p>
        <div style="background:#1E293B;padding:12px 14px;border-radius:8px;font-size:13px;color:#F8FAFC;">
          {html.escape(message)}
        </div>
        <p style="margin:14px 0 0;font-size:11px;color:#94A3B8;">
          Research & monitoring prototype. Verify physical conditions and log acknowledgement in the dashboard.
        </p>
      </div>
    </div>
    """
    return subject, text_body, html_body


def build_otp_email(*, otp_code: str, recipient_email: str, expires_minutes: int = 15) -> tuple[str, str, str]:
    subject = "CORE CUTTERS — 6-Digit Password Recovery OTP"
    text_body = (
        f"CORE CUTTERS Password Recovery Verification\n\n"
        f"Your 6-digit one-time verification code is: {otp_code}\n"
        f"Account: {recipient_email}\n"
        f"This code expires in {expires_minutes} minutes.\n"
        "If you did not request a password reset, ignore this message."
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;background:#070B19;color:#F8FAFC;padding:24px;">
      <div style="max-width:480px;margin:0 auto;background:#0F172A;border:1px solid #F59E0B;border-radius:12px;padding:22px;">
        <div style="font-size:12px;letter-spacing:1.2px;text-transform:uppercase;color:#FBBF24;font-weight:700;">
          CORE CUTTERS Account Recovery
        </div>
        <h2 style="margin:10px 0 6px;color:#FFFFFF;">Password Reset Verification Code</h2>
        <p style="font-size:13px;color:#CBD5E1;">Use this 6-digit OTP to verify ownership of <strong>{html.escape(recipient_email)}</strong>:</p>
        <div style="margin:16px 0;padding:14px;background:#1E293B;border:1px solid #8B5CF6;border-radius:8px;text-align:center;font-size:28px;font-weight:800;letter-spacing:6px;color:#FBBF24;">
          {html.escape(otp_code)}
        </div>
        <p style="font-size:11px;color:#94A3B8;">Valid for {expires_minutes} minutes. Do not share this OTP.</p>
      </div>
    </div>
    """
    return subject, text_body, html_body


def build_shift_summary_email(*, org_name: str, summary: dict[str, Any]) -> tuple[str, str, str]:
    subject = f"CORE CUTTERS Shift Telemetry & AI Risk Summary — {org_name}"
    text_body = (
        f"CORE CUTTERS Shift Report ({org_name})\n"
        f"Packets Logged: {summary.get('total_packets', 0)} "
        f"(Live={summary.get('live_packets', 0)}, Sim={summary.get('sim_packets', 0)})\n"
        f"Open Alerts: {summary.get('open_alerts', 0)}\n"
        f"Peak Anomaly Score: {summary.get('peak_anomaly_score', 0)}\n"
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;background:#070B19;color:#F8FAFC;padding:24px;">
      <div style="max-width:540px;margin:0 auto;background:#0F172A;border:1px solid #8B5CF6;border-radius:12px;padding:20px;">
        <div style="font-size:12px;color:#FBBF24;font-weight:700;text-transform:uppercase;">CORE CUTTERS Shift Summary</div>
        <h2 style="margin:8px 0 10px;color:#FFFFFF;">{html.escape(org_name)}</h2>
        <ul style="font-size:13px;color:#E2E8F0;line-height:1.7;">
          <li>Total Packets: <strong>{summary.get('total_packets', 0)}</strong> (Live {summary.get('live_packets', 0)} / Sim {summary.get('sim_packets', 0)})</li>
          <li>Open Alerts: <strong>{summary.get('open_alerts', 0)}</strong></li>
          <li>Peak Anomaly Score: <strong>{summary.get('peak_anomaly_score', 0)}</strong> / 100</li>
        </ul>
      </div>
    </div>
    """
    return subject, text_body, html_body


def _send_smtp_sync(sender: str, app_password: str, recipients: list[str], msg: EmailMessage) -> None:
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(sender, app_password)
        server.send_message(msg, from_addr=sender, to_addrs=recipients)


async def send_gmail_message(
    *,
    recipients: list[str],
    subject: str,
    text_body: str,
    html_body: str,
) -> dict[str, Any]:
    """Send email via Gmail API OAuth2 token or Gmail SMTP STARTTLS, with safe fallback."""
    clean_recipients = [r.strip() for r in recipients if "@" in r]
    if not clean_recipients:
        return {
            "delivered": False,
            "mode": "no_recipients",
            "detail": "No valid Gmail recipient address configured.",
            "setup_instructions": GMAIL_SETUP_INSTRUCTIONS,
        }

    settings = get_settings()
    sender = settings.gmail_sender.strip()
    app_pw = settings.gmail_app_password.strip()
    token_raw = settings.gmail_token_json.strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender or "unconfigured@localhost"
    msg["To"] = ", ".join(clean_recipients)
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    # Prefer Gmail API OAuth2 access token if supplied
    if token_raw:
        try:
            parsed = json.loads(token_raw) if token_raw.startswith("{") else {"token": token_raw}
            access_token = parsed.get("access_token") or parsed.get("token") or ""
            if access_token:
                raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
                async with httpx.AsyncClient(timeout=8.0) as client:
                    resp = await client.post(
                        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                        headers={"Authorization": f"Bearer {access_token}"},
                        json={"raw": raw_b64},
                    )
                if 200 <= resp.status_code < 300:
                    return {
                        "delivered": True,
                        "mode": "gmail_api_oauth2",
                        "detail": f"Sent to {', '.join(clean_recipients)} via Gmail API.",
                    }
                if not app_pw:
                    return {
                        "delivered": False,
                        "mode": "gmail_api_error",
                        "detail": f"Gmail API HTTP {resp.status_code}",
                        "setup_instructions": GMAIL_SETUP_INSTRUCTIONS,
                    }
        except Exception as exc:
            if not app_pw:
                return {
                    "delivered": False,
                    "mode": "gmail_api_error",
                    "detail": str(exc),
                    "setup_instructions": GMAIL_SETUP_INSTRUCTIONS,
                }

    # Gmail SMTP (smtp.gmail.com:587)
    if settings.gmail_sender.strip() and app_pw:
        try:
            await asyncio.to_thread(
                _send_smtp_sync,
                settings.gmail_sender.strip(),
                app_pw,
                clean_recipients,
                msg,
            )
            return {
                "delivered": True,
                "mode": "gmail_smtp",
                "detail": f"Sent via smtp.gmail.com:587 to {', '.join(clean_recipients)}.",
            }
        except Exception as exc:
            return {
                "delivered": False,
                "mode": "gmail_smtp_error",
                "detail": str(exc),
                "setup_instructions": GMAIL_SETUP_INSTRUCTIONS,
            }

    return {
        "configured": False,
        "delivered": False,
        "mode": "fallback_unconfigured",
        "detail": (
            "Gmail SMTP/OAuth2 credentials are not configured. "
            "Set GMAIL_SENDER, GMAIL_APP_PASSWORD, ADMIN_ALERT_GMAIL, "
            "TELEGRAM_BOT_TOKEN, and TELEGRAM_CHAT_ID in backend/.env."
        ),
        "setup_instructions": GMAIL_SETUP_INSTRUCTIONS,
    }


async def dispatch_critical_gmail(
    db: Session,
    *,
    title: str,
    message: str,
    severity: str,
    node_id: str,
    is_simulated: bool,
    org_id: int = 1,
) -> dict[str, Any]:
    """Dispatch CRITICAL (or matching) alert email with per-node/severity cooldown."""
    cfg = get_gmail_config(db, org_id=org_id)
    recipients = _parse_recipients(cfg.get("recipients", ""))
    if not cfg.get("enabled") or not recipients:
        return {"delivered": False, "mode": "disabled", "detail": "Gmail alerts disabled or recipient list empty."}
    if cfg.get("min_severity", "CRITICAL") == "CRITICAL" and severity != "CRITICAL":
        return {"delivered": False, "mode": "skipped_severity", "detail": "Below configured min_severity."}

    cd = int(get_settings().alert_cooldown_seconds)
    if cd > 0 and node_id != "system":
        cache_key = (org_id, node_id, severity, is_simulated)
        now_m = time.monotonic()
        last = _LAST_GMAIL_SENT.get(cache_key)
        if last is not None and (now_m - last) < cd:
            return {"delivered": False, "mode": "cooldown", "detail": f"Suppressed by {cd}s email cooldown."}
        _LAST_GMAIL_SENT[cache_key] = now_m

    subject, text_body, html_body = build_hazard_email(
        title=title,
        message=message,
        severity=severity,
        node_id=node_id,
        is_simulated=is_simulated,
    )
    return await send_gmail_message(
        recipients=recipients,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )


async def dispatch_telegram_alert(
    title: str,
    message: str,
    severity: str,
    node_id: str,
    is_simulated: bool,
) -> tuple[bool, str]:
    """Send optional Telegram Bot notification when credentials are configured."""
    settings = get_settings()
    token = settings.telegram_bot_token.strip()
    chat_id = settings.telegram_chat_id.strip()
    if not token or not chat_id:
        return False, "Telegram bot unconfigured"
    prefix = "[SIMULATED] " if is_simulated else ""
    text = f"{prefix}{severity} [{node_id}] {title}\n{message}"
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(url, json={"chat_id": chat_id, "text": text})
        if tg_configured:
            await dispatch_telegram_alert(title, message, severity, node_id, is_simulated)
        return (200 <= resp.status_code < 300), f"HTTP {resp.status_code}"
    except Exception as exc:
        if tg_configured:
            await dispatch_telegram_alert(title, message, severity, node_id, is_simulated)
        return False, str(exc)


async def dispatch_webhook(
    cfg: dict[str, Any],
    title: str,
    message: str,
    severity: str,
    node_id: str,
    is_simulated: bool,
    org_id: int = 1,
    metric_key: str = "ensemble",
    cooldown_seconds: int | None = None,
    db: Session | None = None,
    context: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """Send an alert notification across configured webhook (n8n/Slack/Discord/JSON), Telegram, and Gmail."""
    settings = get_settings()
    if db is not None and severity == "CRITICAL":
        await dispatch_critical_gmail(
            db,
            title=title,
            message=message,
            severity=severity,
            node_id=node_id,
            is_simulated=is_simulated,
            org_id=org_id,
        )

    eff_cfg = dict(cfg or {})
    env_url = (settings.alert_webhook_url or "").strip()
    if (not eff_cfg.get("url")) and org_id == 1 and env_url:
        eff_cfg = {
            "enabled": True,
            "url": env_url,
            "format": settings.alert_webhook_format or "json",
            "min_severity": settings.alert_webhook_min_severity or "WARNING",
        }

    tg_configured = bool(settings.telegram_bot_token.strip() and settings.telegram_chat_id.strip())
    if not eff_cfg.get("enabled") or not eff_cfg.get("url"):
        if tg_configured:
            return await dispatch_telegram_alert(title, message, severity, node_id, is_simulated)
        return False, "Webhook disabled or URL empty"

    min_sev = eff_cfg.get("min_severity", "WARNING")
    if min_sev == "CRITICAL" and severity != "CRITICAL":
        return False, "Below configured min_severity"

    cd = int(
        cooldown_seconds
        if cooldown_seconds is not None
        else settings.alert_cooldown_seconds
    )
    if cd > 0 and node_id != "system":
        cache_key = (org_id, node_id, severity, metric_key, is_simulated)
        now_m = time.monotonic()
        last = _LAST_WEBHOOK_SENT.get(cache_key)
        if last is not None and (now_m - last) < cd:
            return False, f"Suppressed by {cd}s notification cooldown"
        _LAST_WEBHOOK_SENT[cache_key] = now_m

    url = str(eff_cfg["url"]).strip()
    fmt = eff_cfg.get("format", "json")
    secret = (settings.alert_webhook_secret or "").strip()
    base_headers: dict[str, str] = {"X-Webhook-Secret": secret} if secret else {}
    ctx = dict(context or {})
    structured_payload = {
        "event_type": ctx.get("event_type", f"HAZARD_{severity}"),
        "severity": ctx.get("severity", severity),
        "node_id": ctx.get("node_id", node_id),
        "worker_id": ctx.get("worker_id"),
        "risk_score": ctx.get("risk_score"),
        "precursor_dynamics": ctx.get("precursor_dynamics", {}),
        "hri_worker_assessment": ctx.get("hri_worker_assessment", {}),
        "recommended_action": ctx.get("recommended_action", "INSPECT_NODE_AND_VERIFY"),
        "timestamp": ctx.get("timestamp") or datetime.now(timezone.utc).isoformat(),
        "title": title,
        "message": message,
        "is_simulated": is_simulated,
    }

    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            if fmt == "ntfy":
                priority = "5" if severity == "CRITICAL" else "4"
                resp = await client.post(
                    url,
                    content=f"[{node_id}] {message}".encode("utf-8"),
                    headers={
                        **base_headers,
                        "Title": title[:120],
                        "Priority": priority,
                        "Tags": "warning,rotating_light" if severity == "CRITICAL" else "warning",
                    },
                )
            elif fmt == "discord":
                resp = await client.post(url, headers=base_headers, json={"content": f"**{title}**\n{message}"})
            elif fmt == "slack":
                resp = await client.post(url, headers=base_headers, json={"text": f"*{title}*\n{message}"})
            elif fmt == "teams":
                resp = await client.post(
                    url,
                    headers=base_headers,
                    json={
                        "@type": "MessageCard",
                        "@context": "https://schema.org/extensions",
                        "summary": title,
                        "themeColor": "F43F5E" if severity == "CRITICAL" else "F59E0B",
                        "title": f"[{severity}] {title}",
                        "text": f"Node `{node_id}`: {message}",
                    },
                )
            else:
                resp = await client.post(url, headers=base_headers, json=structured_payload)
        if tg_configured:
            await dispatch_telegram_alert(title, message, severity, node_id, is_simulated)
        return (200 <= resp.status_code < 300), f"HTTP {resp.status_code}"
    except Exception as exc:
        if tg_configured:
            await dispatch_telegram_alert(title, message, severity, node_id, is_simulated)
        return False, str(exc)
