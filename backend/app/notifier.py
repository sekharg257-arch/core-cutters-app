"""Outbound webhook & mobile push notification dispatcher (Slack, Discord, ntfy.sh, custom HTTP)."""

import json
import time
from typing import Any

import httpx
from sqlalchemy.orm import Session

from .config import get_settings
from .models import SystemSetting


WEBHOOK_SETTING_KEY = "alert_webhook"
_LAST_WEBHOOK_SENT: dict[tuple[int, str, str, str, bool], float] = {}


def reset_webhook_cooldowns() -> None:
    """Clear in-memory webhook cooldown tracking (primarily for tests)."""
    _LAST_WEBHOOK_SENT.clear()


def _setting_key(org_id: int) -> str:
    return WEBHOOK_SETTING_KEY if org_id == 1 else f"org_{org_id}_{WEBHOOK_SETTING_KEY}"


def get_webhook_config(db: Session, org_id: int = 1) -> dict[str, Any]:
    row = db.query(SystemSetting).filter(SystemSetting.key == _setting_key(org_id)).first()
    if row is None:
        settings = get_settings()
        if org_id == 1 and settings.alert_webhook_url.strip():
            return {
                "enabled": True,
                "url": settings.alert_webhook_url.strip(),
                "format": settings.alert_webhook_format,
                "min_severity": settings.alert_webhook_min_severity,
            }
        return {"enabled": False, "url": "", "format": "ntfy", "min_severity": "WARNING"}
    return json.loads(row.value_json)


def save_webhook_config(db: Session, cfg: dict[str, Any], org_id: int = 1) -> dict[str, Any]:
    key = _setting_key(org_id)
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    payload = json.dumps(cfg)
    if row is None:
        row = SystemSetting(key=key, value_json=payload)
        db.add(row)
    else:
        row.value_json = payload
    db.commit()
    return cfg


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
        return (200 <= resp.status_code < 300), f"HTTP {resp.status_code}"
    except Exception as exc:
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
) -> tuple[bool, str]:
    """Send an alert notification if webhook is enabled, configured, and outside cooldown."""
    settings = get_settings()
    if not cfg.get("enabled") or not cfg.get("url"):
        if settings.telegram_bot_token.strip() and settings.telegram_chat_id.strip():
            return await dispatch_telegram_alert(title, message, severity, node_id, is_simulated)
        return False, "Webhook disabled or URL empty"

    min_sev = cfg.get("min_severity", "WARNING")
    if min_sev == "CRITICAL" and severity != "CRITICAL":
        return False, "Below configured min_severity"

    cd = int(
        cooldown_seconds
        if cooldown_seconds is not None
        else get_settings().alert_cooldown_seconds
    )
    if cd > 0 and node_id != "system":
        cache_key = (org_id, node_id, severity, metric_key, is_simulated)
        now_m = time.monotonic()
        last = _LAST_WEBHOOK_SENT.get(cache_key)
        if last is not None and (now_m - last) < cd:
            return False, f"Suppressed by {cd}s notification cooldown"
        _LAST_WEBHOOK_SENT[cache_key] = now_m

    url = str(cfg["url"]).strip()
    fmt = cfg.get("format", "ntfy")

    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            if fmt == "ntfy":
                priority = "5" if severity == "CRITICAL" else "4"
                resp = await client.post(
                    url,
                    content=f"[{node_id}] {message}".encode("utf-8"),
                    headers={
                        "Title": title[:120],
                        "Priority": priority,
                        "Tags": "warning,rotating_light" if severity == "CRITICAL" else "warning",
                    },
                )
            elif fmt == "discord":
                resp = await client.post(url, json={"content": f"**{title}**\n{message}"})
            elif fmt == "slack":
                resp = await client.post(url, json={"text": f"*{title}*\n{message}"})
            else:
                resp = await client.post(
                    url,
                    json={
                        "title": title,
                        "message": message,
                        "severity": severity,
                        "node_id": node_id,
                        "is_simulated": is_simulated,
                    },
                )
        return (200 <= resp.status_code < 300), f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, str(exc)
