"""Operational quick-action ('squirt'), security audit, node commands, and host telemetry."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import platform
import shutil
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import (
    AlertRecord,
    AuditLog,
    DeviceCommand,
    NodeConfig,
    TelemetryRecord,
    User,
)
from ..notifier import (
    build_hazard_email,
    dispatch_telegram_alert,
    dispatch_webhook,
    get_gmail_config,
    get_webhook_config,
    send_gmail_message,
)
from ..pipeline import (
    build_incident_blackbox,
    compute_digital_tag_board,
    record_audit,
    ws_manager,
)
from ..security import get_current_user, require_roles

router = APIRouter(prefix="/api/v1/ops", tags=["Operations & Security"])

_ALLOWED_NODE_COMMANDS = {
    "BUZZER_TEST",
    "LED_TEST",
    "PING",
    "CALIBRATE_ZERO",
    "RESET_ALARM",
    "POWER_CUTOFF_RELAY",
}
_SQUIRT_LAST_BY_ORG: dict[int, float] = {}


class SquirtAlertRequest(BaseModel):
    title: str = Field(default="Emergency Mine Dispatch", min_length=3, max_length=160)
    message: str = Field(min_length=3, max_length=1000)
    severity: Literal["WARNING", "CRITICAL"] = "CRITICAL"
    node_id: str = Field(default="node_1", min_length=2, max_length=32)


class OpsNodeCommandRequest(BaseModel):
    node_id: str = Field(min_length=2, max_length=32)
    command: str = Field(min_length=2, max_length=64)
    reason: str = Field(default="", max_length=240)


def _mask_secret(raw: str) -> dict[str, object]:
    cleaned = raw.strip()
    if not cleaned:
        return {"configured": False, "preview": "not_set"}
    tail = cleaned[-4:] if len(cleaned) >= 4 else "***"
    return {"configured": True, "preview": f"***{tail}"}


def _read_memory_stats() -> dict[str, float]:
    """Read host total/available RAM safely across Windows and Linux without psutil."""
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):  # type: ignore[attr-defined]
            total_gb = round(mem.ullTotalPhys / (1024**3), 2)
            avail_gb = round(mem.ullAvailPhys / (1024**3), 2)
            return {
                "ram_total_gb": total_gb,
                "ram_available_gb": avail_gb,
                "ram_used_pct": float(mem.dwMemoryLoad),
            }
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        vals: dict[str, int] = {}
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split(":")
            if len(parts) == 2:
                num = parts[1].strip().split()[0]
                if num.isdigit():
                    vals[parts[0]] = int(num)
        tot_kb = vals.get("MemTotal", 0)
        avail_kb = vals.get("MemAvailable", vals.get("MemFree", 0))
        if tot_kb > 0:
            used_pct = round(100.0 * (tot_kb - avail_kb) / tot_kb, 1)
            return {
                "ram_total_gb": round(tot_kb / (1024**2), 2),
                "ram_available_gb": round(avail_kb / (1024**2), 2),
                "ram_used_pct": used_pct,
            }
    return {"ram_total_gb": 0.0, "ram_available_gb": 0.0, "ram_used_pct": 0.0}


@router.post("/squirt-alert")
async def squirt_multichannel_alert(
    payload: SquirtAlertRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """One-shot ('squirt') simultaneous dispatch across Gmail, Telegram, Webhook & WS."""
    now_m = time.monotonic()
    last_ts = _SQUIRT_LAST_BY_ORG.get(current_user.org_id)
    if last_ts is not None and (now_m - last_ts) < 3.0:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Quick dispatch rate-limited; wait 3 seconds between blasts.",
        )
    _SQUIRT_LAST_BY_ORG[current_user.org_id] = now_m

    wh_cfg = get_webhook_config(db, org_id=current_user.org_id)
    wh_ok, wh_detail = await dispatch_webhook(
        wh_cfg,
        title=payload.title,
        message=payload.message,
        severity=payload.severity,
        node_id=payload.node_id,
        is_simulated=False,
        org_id=current_user.org_id,
        cooldown_seconds=0,
    )
    tg_ok, tg_detail = await dispatch_telegram_alert(
        title=payload.title,
        message=payload.message,
        severity=payload.severity,
        node_id=payload.node_id,
        is_simulated=False,
    )

    gmail_cfg = get_gmail_config(db, org_id=current_user.org_id)
    recipients = [r.strip() for r in str(gmail_cfg.get("recipients", "")).split(",") if "@" in r]
    if not recipients and current_user.email:
        recipients = [current_user.email]
    subj, text_body, html_body = build_hazard_email(
        title=payload.title,
        message=payload.message,
        severity=payload.severity,
        node_id=payload.node_id,
        is_simulated=False,
    )
    gmail_res = await send_gmail_message(
        recipients=recipients,
        subject=subj,
        text_body=text_body,
        html_body=html_body,
    )

    await ws_manager.broadcast(
        {
            "type": "ops_squirt",
            "data": {
                "title": payload.title,
                "message": payload.message,
                "severity": payload.severity,
                "node_id": payload.node_id,
                "actor": current_user.username,
            },
        },
        org_id=current_user.org_id,
    )
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="SQUIRT_ALERT_DISPATCHED",
        target=payload.node_id,
        details=f"severity={payload.severity} gmail={gmail_res.get('mode')} telegram={tg_ok} webhook={wh_ok}",
        org_id=current_user.org_id,
    )
    return {
        "dispatched": True,
        "channels": {
            "gmail": gmail_res,
            "telegram": {"delivered": tg_ok, "detail": tg_detail},
            "webhook": {"delivered": wh_ok, "detail": wh_detail},
        },
    }


@router.get("/security-audit")
def read_security_audit(
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Return RBAC role permissions, recent audit trail entries, and masked secret posture."""
    settings = get_settings()
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.org_id == admin_user.org_id)
        .order_by(AuditLog.id.desc())
        .limit(15)
        .all()
    )
    return {
        "environment": settings.environment,
        "demo_mode": settings.environment.lower() != "production",
        "auth_posture": {
            "jwt_algorithm": settings.jwt_algorithm,
            "access_token_expire_minutes": settings.access_token_expire_minutes,
            "ws_ticket_ttl_seconds": settings.ws_ticket_ttl_seconds,
            "google_oauth_enabled": bool(settings.google_client_id.strip()),
        },
        "role_permissions": {
            "admin": ["all_read", "simulator_control", "alerts_manage", "node_provisioning", "ops_squirt", "security_audit"],
            "operator": ["telemetry_read", "simulator_control", "alerts_manage", "node_command", "ops_squirt", "gmail_sync"],
            "viewer": ["telemetry_read", "exports_read", "knowledge_read", "weather_read"],
        },
        "env_checklist": {
            "jwt_secret_key": _mask_secret(settings.jwt_secret_key),
            "device_api_key": _mask_secret(settings.device_api_key),
            "gemini_api_key": _mask_secret(settings.gemini_api_key),
            "gmail_sender": _mask_secret(settings.gmail_sender),
            "gmail_app_password": _mask_secret(settings.gmail_app_password),
            "telegram_bot_token": _mask_secret(settings.telegram_bot_token),
            "google_client_id": _mask_secret(settings.google_client_id),
        },
        "recent_audit_entries": [
            {
                "id": entry.id,
                "timestamp": entry.timestamp.isoformat() if entry.timestamp else None,
                "actor": entry.actor_username,
                "role": entry.actor_role,
                "action": entry.action,
                "target": entry.target,
                "details": entry.details,
            }
            for entry in logs
        ],
    }


@router.post("/node-command", status_code=status.HTTP_201_CREATED)
def queue_ops_node_command(
    payload: OpsNodeCommandRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Queue a hardware diagnostic or relay command for an org node with audit logging."""
    cmd_name = payload.command.strip().upper()
    if cmd_name not in _ALLOWED_NODE_COMMANDS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported command. Allowed: {', '.join(sorted(_ALLOWED_NODE_COMMANDS))}",
        )
    node = (
        db.query(NodeConfig)
        .filter(NodeConfig.node_id == payload.node_id, NodeConfig.org_id == current_user.org_id)
        .first()
    )
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Node not found in organization.")

    cmd = DeviceCommand(
        org_id=current_user.org_id,
        site_id=node.site_id,
        node_id=node.node_id,
        command=cmd_name,
        params_json=json.dumps({"reason": payload.reason.strip()}),
        status="PENDING",
        issued_by=current_user.username,
    )
    db.add(cmd)
    db.commit()
    db.refresh(cmd)
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="OPS_NODE_COMMAND",
        target=node.node_id,
        details=f"Queued command #{cmd.id}: {cmd_name} ({payload.reason.strip() or 'manual'})",
        org_id=current_user.org_id,
    )
    return {
        "id": cmd.id,
        "node_id": cmd.node_id,
        "command": cmd.command,
        "status": cmd.status,
        "issued_by": cmd.issued_by,
        "created_at": cmd.created_at.isoformat() if cmd.created_at else None,
    }


@router.get("/system-telemetry")
def read_system_telemetry(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return host CPU, RAM, disk, and database table/WAL file statistics."""
    settings = get_settings()
    disk = shutil.disk_usage(str(Path(__file__).resolve().parent))
    ram = _read_memory_stats()

    db_url = settings.resolved_database_url()
    db_size_mb = 0.0
    wal_size_mb = 0.0
    if db_url.startswith("sqlite:///"):
        db_file = Path(db_url.replace("sqlite:///", "", 1))
        if db_file.is_file():
            db_size_mb = round(db_file.stat().st_size / (1024**2), 3)
        wal_file = Path(f"{db_file}-wal")
        if wal_file.is_file():
            wal_size_mb = round(wal_file.stat().st_size / (1024**2), 3)

    telemetry_count = db.query(func.count(TelemetryRecord.id)).filter(
        TelemetryRecord.org_id == current_user.org_id
    ).scalar() or 0
    alert_count = db.query(func.count(AlertRecord.id)).filter(
        AlertRecord.org_id == current_user.org_id
    ).scalar() or 0
    audit_count = db.query(func.count(AuditLog.id)).filter(
        AuditLog.org_id == current_user.org_id
    ).scalar() or 0
    user_count = db.query(func.count(User.id)).filter(
        User.org_id == current_user.org_id
    ).scalar() or 0

    return {
        "host": {
            "platform": platform.system(),
            "release": platform.release(),
            "cpu_count": os.cpu_count() or 1,
            **ram,
            "disk_free_gb": round(disk.free / (1024**3), 2),
            "disk_total_gb": round(disk.total / (1024**3), 2),
        },
        "database": {
            "engine": "sqlite_wal" if db_url.startswith("sqlite") else "postgresql",
            "db_size_mb": db_size_mb,
            "wal_size_mb": wal_size_mb,
            "rows": {
                "telemetry": int(telemetry_count),
                "alerts": int(alert_count),
                "audit_logs": int(audit_count),
                "users": int(user_count),
            },
        },
    }


@router.get("/muster")
def get_digital_tag_board_muster(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return Digital Tag-Board underground headcount, RSSI tunnel zones, and evacuation accountability."""
    return compute_digital_tag_board(db, org_id=current_user.org_id)


@router.get("/incident-blackbox")
def get_incident_blackbox(
    alert_id: int | None = Query(default=None, ge=1),
    node_id: str | None = Query(default=None, min_length=2, max_length=32, pattern=r"^[a-zA-Z0-9_-]+$"),
    minutes: int = Query(default=10, ge=1, le=60),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the 10-minute pre-incident black-box sensor/vitals timeline leading up to a CRITICAL alarm."""
    return build_incident_blackbox(
        db,
        org_id=current_user.org_id,
        alert_id=alert_id,
        node_id=node_id,
        minutes=minutes,
    )
