"""Telemetry ingestion, fleet KPIs, history, streaming, and simulator control (tenant-isolated)."""

import csv
from datetime import datetime, timedelta, timezone
import io
import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AlertRecord, NodeConfig, Site, TelemetryRecord, User
from ..notifier import dispatch_webhook, get_webhook_config
from ..pipeline import (
    _primary_metric_key,
    process_telemetry_packet,
    record_audit,
    serialize_alert,
    serialize_telemetry,
    simulator,
    ws_manager,
)
from ..schemas import (
    SimulatorControlRequest,
    SimulatorStatusOut,
    TelemetryIngestRequest,
    TelemetryOut,
)
from ..security import DeviceKeyContext, get_current_user, require_roles, verify_device_key
from ..simulator import SCENARIO_DESCRIPTIONS

router = APIRouter(prefix="/api/v1/telemetry", tags=["Telemetry"])


@router.post("/ingest", response_model=TelemetryOut, status_code=status.HTTP_201_CREATED)
async def ingest_hardware_telemetry(
    payload: TelemetryIngestRequest,
    key_ctx: DeviceKeyContext = Depends(verify_device_key),
    db: Session = Depends(get_db),
):
    """Ingest live or explicitly tagged simulated ESP32 / Raspberry Pi 5 telemetry."""
    if key_ctx.org_id is not None:
        node = (
            db.query(NodeConfig)
            .filter(
                NodeConfig.node_id == payload.node_id,
                NodeConfig.org_id == key_ctx.org_id,
            )
            .first()
        )
        if node is None or (key_ctx.site_id is not None and node.site_id != key_ctx.site_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Device API key is not authorized for this node or site.",
            )

    record, alert = process_telemetry_packet(
        db=db,
        node_id=payload.node_id,
        readings=payload.readings,
        timestamp=payload.timestamp,
        is_simulated=payload.is_simulated,
        scenario=payload.scenario,
        packet_seq=payload.packet_seq,
        firmware_version=payload.firmware_version,
        org_id_override=key_ctx.org_id,
    )
    out = serialize_telemetry(record)
    await ws_manager.broadcast({"type": "telemetry", "data": out}, org_id=record.org_id)
    if alert is not None:
        await ws_manager.broadcast({"type": "alert", "data": serialize_alert(alert)}, org_id=record.org_id)
        wh_cfg = get_webhook_config(db, org_id=record.org_id)
        await dispatch_webhook(
            wh_cfg,
            title=alert.title,
            message=alert.message,
            severity=alert.severity,
            node_id=alert.node_id,
            is_simulated=alert.is_simulated,
            org_id=record.org_id,
            metric_key=_primary_metric_key(out.get("explainability", {})),
        )
    return out


@router.get("/fleet")
def get_fleet_summary(
    mode: Literal["all", "simulated", "live"] = "all",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return latest packet for every provisioned node in the user's organization plus KPIs."""
    org_id = current_user.org_id
    nodes = db.query(NodeConfig).filter(NodeConfig.org_id == org_id).order_by(NodeConfig.node_id.asc()).all()
    total_sites = db.query(func.count(Site.id)).filter(Site.org_id == org_id).scalar() or 0
    latest_by_node: dict[str, dict | None] = {}
    peak_score = 0.0
    reporting_nodes = 0

    for n in nodes:
        q = db.query(TelemetryRecord).filter(
            TelemetryRecord.org_id == org_id,
            TelemetryRecord.node_id == n.node_id,
        )
        if mode == "simulated":
            q = q.filter(TelemetryRecord.is_simulated.is_(True))
        elif mode == "live":
            q = q.filter(TelemetryRecord.is_simulated.is_(False))
        row = q.order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc()).first()
        if row is not None:
            reporting_nodes += 1
            if row.anomaly_score is not None:
                peak_score = max(peak_score, float(row.anomaly_score))
            latest_by_node[n.node_id] = serialize_telemetry(row)
        else:
            latest_by_node[n.node_id] = None

    total_packets = (
        db.query(func.count(TelemetryRecord.id)).filter(TelemetryRecord.org_id == org_id).scalar() or 0
    )
    sim_packets = (
        db.query(func.count(TelemetryRecord.id))
        .filter(TelemetryRecord.org_id == org_id, TelemetryRecord.is_simulated.is_(True))
        .scalar()
        or 0
    )
    open_alerts = (
        db.query(func.count(AlertRecord.id))
        .filter(AlertRecord.org_id == org_id, AlertRecord.status == "OPEN")
        .scalar()
        or 0
    )
    return {
        "latest": latest_by_node,
        "kpis": {
            "total_sites": total_sites,
            "total_nodes": len(nodes),
            "reporting_nodes": reporting_nodes,
            "open_alerts": open_alerts,
            "total_packets": total_packets,
            "live_packets": total_packets - sim_packets,
            "sim_packets": sim_packets,
            "peak_anomaly_score": round(peak_score, 1),
        },
    }


@router.get("/latest")
def get_latest_telemetry(
    mode: Literal["all", "simulated", "live"] = "all",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_id = current_user.org_id
    result: dict[str, dict | None] = {"node_1": None, "node_2": None}
    for nid in ("node_1", "node_2"):
        q = db.query(TelemetryRecord).filter(
            TelemetryRecord.org_id == org_id,
            TelemetryRecord.node_id == nid,
        )
        if mode == "simulated":
            q = q.filter(TelemetryRecord.is_simulated.is_(True))
        elif mode == "live":
            q = q.filter(TelemetryRecord.is_simulated.is_(False))
        row = q.order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc()).first()
        result[nid] = serialize_telemetry(row) if row else None
    return result


_BUCKET_SECONDS = {"1m": 60, "5m": 300, "1h": 3600}
_RISK_RANK = {"INSUFFICIENT_DATA": 0, "SAFE": 1, "WARNING": 2, "CRITICAL": 3}


def _resolve_bucket_seconds(
    bucket: str,
    hours: float | None,
    rows: list[TelemetryRecord],
) -> tuple[int, str | None]:
    if bucket == "raw":
        return 0, None
    if bucket in _BUCKET_SECONDS:
        return _BUCKET_SECONDS[bucket], bucket

    span_seconds = (hours * 3600.0) if hours is not None else 0.0
    if len(rows) >= 2:
        t0 = rows[-1].timestamp
        t1 = rows[0].timestamp
        t0 = t0 if t0.tzinfo else t0.replace(tzinfo=timezone.utc)
        t1 = t1 if t1.tzinfo else t1.replace(tzinfo=timezone.utc)
        span_seconds = max(span_seconds, abs((t1 - t0).total_seconds()))

    if span_seconds <= 3600.0:
        return 0, None
    if span_seconds <= 6 * 3600.0:
        return 60, "1m"
    if span_seconds <= 48 * 3600.0:
        return 300, "5m"
    return 3600, "1h"


def _downsample_rows(
    rows_chrono: list[TelemetryRecord],
    bucket_seconds: int,
    bucket_label: str,
) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, bool, int], list[TelemetryRecord]] = {}
    for row in rows_chrono:
        ts = row.timestamp if row.timestamp.tzinfo else row.timestamp.replace(tzinfo=timezone.utc)
        epoch_bucket = int(ts.timestamp() // bucket_seconds)
        buckets.setdefault((row.node_id, bool(row.is_simulated), epoch_bucket), []).append(row)

    results: list[dict[str, Any]] = []
    for (node_id, is_sim, epoch_bucket), group in sorted(
        buckets.items(), key=lambda item: (item[0][2], item[0][0], item[0][1])
    ):
        if len(group) == 1:
            item = serialize_telemetry(group[0])
            item["explainability"]["downsampled_bucket"] = bucket_label
            item["explainability"]["sample_count"] = 1
            results.append(item)
            continue

        numeric_sums: dict[str, float] = {}
        numeric_counts: dict[str, int] = {}
        tilt_any = False
        has_tilt = False
        scores: list[float] = []
        worst_row = group[-1]
        worst_rank = -1

        for r in group:
            rank = _RISK_RANK.get(r.risk_level, 0)
            if rank >= worst_rank:
                worst_rank = rank
                worst_row = r
            if r.anomaly_score is not None:
                scores.append(float(r.anomaly_score))
            rd = json.loads(r.readings_json)
            for k, v in rd.items():
                if k == "tilt_detected":
                    has_tilt = True
                    tilt_any = tilt_any or bool(v)
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    numeric_sums[k] = numeric_sums.get(k, 0.0) + float(v)
                    numeric_counts[k] = numeric_counts.get(k, 0) + 1

        avg_readings: dict[str, Any] = {
            k: round(numeric_sums[k] / numeric_counts[k], 3) for k in numeric_sums
        }
        if has_tilt:
            avg_readings["tilt_detected"] = tilt_any

        bucket_ts = datetime.fromtimestamp(epoch_bucket * bucket_seconds, tz=timezone.utc)
        exp = json.loads(worst_row.explainability_json)
        exp["downsampled_bucket"] = bucket_label
        exp["sample_count"] = len(group)

        results.append(
            {
                "id": worst_row.id,
                "org_id": worst_row.org_id,
                "node_id": node_id,
                "packet_seq": worst_row.packet_seq,
                "message_id": worst_row.message_id,
                "gateway_id": worst_row.gateway_id,
                "timestamp": bucket_ts.isoformat(),
                "is_simulated": is_sim,
                "scenario": worst_row.scenario,
                "readings": avg_readings,
                "health": json.loads(worst_row.health_json),
                "anomaly_score": round(sum(scores) / len(scores), 2) if scores else None,
                "risk_level": worst_row.risk_level,
                "explainability": exp,
            }
        )
    return results


@router.get("/history", response_model=list[TelemetryOut])
def get_telemetry_history(
    node_id: str = "all",
    mode: Literal["all", "simulated", "live"] = "all",
    limit: int = Query(default=60, ge=1, le=5000),
    hours: float | None = Query(default=None, gt=0, le=720),
    bucket: Literal["auto", "raw", "1m", "5m", "1h"] = "auto",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(TelemetryRecord).filter(TelemetryRecord.org_id == current_user.org_id)
    if node_id != "all":
        q = q.filter(TelemetryRecord.node_id == node_id)
    if mode == "simulated":
        q = q.filter(TelemetryRecord.is_simulated.is_(True))
    elif mode == "live":
        q = q.filter(TelemetryRecord.is_simulated.is_(False))
    if hours is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        q = q.filter(TelemetryRecord.timestamp >= cutoff)

    rows = q.order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc()).limit(limit).all()
    bucket_seconds, bucket_label = _resolve_bucket_seconds(bucket, hours, rows)
    rows_chrono = list(reversed(rows))
    if bucket_seconds > 0 and bucket_label is not None and rows_chrono:
        return _downsample_rows(rows_chrono, bucket_seconds, bucket_label)
    return [serialize_telemetry(r) for r in rows_chrono]


@router.get("/simulator/status")
def get_simulator_status(_: User = Depends(get_current_user)):
    return {
        "running": simulator.running,
        "scenario": simulator.scenario,
        "interval_seconds": simulator.interval_seconds,
        "ticks_generated": simulator.ticks_generated,
        "scenarios": SCENARIO_DESCRIPTIONS,
    }


@router.post("/simulator/control", response_model=SimulatorStatusOut)
def control_simulator(
    payload: SimulatorControlRequest,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    simulator.running = payload.running
    simulator.scenario = payload.scenario
    simulator.interval_seconds = payload.interval_seconds
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="SIMULATOR_UPDATED",
        target="simulator",
        details=f"running={payload.running}, scenario={payload.scenario}, interval={payload.interval_seconds}s",
        org_id=current_user.org_id,
    )
    return SimulatorStatusOut(
        running=simulator.running,
        scenario=simulator.scenario,
        interval_seconds=simulator.interval_seconds,
        ticks_generated=simulator.ticks_generated,
    )


@router.get("/export.csv")
def export_telemetry_csv(
    node_id: str = "all",
    mode: Literal["all", "simulated", "live"] = "all",
    limit: int = Query(default=300, ge=1, le=2000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(TelemetryRecord).filter(TelemetryRecord.org_id == current_user.org_id)
    if node_id != "all":
        q = q.filter(TelemetryRecord.node_id == node_id)
    if mode == "simulated":
        q = q.filter(TelemetryRecord.is_simulated.is_(True))
    elif mode == "live":
        q = q.filter(TelemetryRecord.is_simulated.is_(False))
    rows = q.order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc()).limit(limit).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id",
        "org_id",
        "node_id",
        "timestamp",
        "is_simulated",
        "scenario",
        "risk_level",
        "anomaly_score",
        "mq4_adc",
        "mq135_adc",
        "mq2_adc",
        "temp_c",
        "humidity_pct",
        "piezo_adc",
        "hx711_raw",
        "distance_cm",
        "tilt_detected",
        "summary",
    ])
    for r in reversed(rows):
        rd = json.loads(r.readings_json)
        exp = json.loads(r.explainability_json)
        writer.writerow([
            r.id,
            r.org_id,
            r.node_id,
            r.timestamp.isoformat() if r.timestamp else "",
            r.is_simulated,
            r.scenario or "",
            r.risk_level,
            r.anomaly_score if r.anomaly_score is not None else "",
            rd.get("mq4_adc", ""),
            rd.get("mq135_adc", ""),
            rd.get("mq2_adc", ""),
            rd.get("temp_c", ""),
            rd.get("humidity_pct", ""),
            rd.get("piezo_adc", ""),
            rd.get("hx711_raw", ""),
            rd.get("distance_cm", ""),
            rd.get("tilt_detected", ""),
            exp.get("summary", ""),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=core_cutters_telemetry.csv"},
    )


@router.post("/simulator/pulse")
async def trigger_simulator_pulse(
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
):
    """Generate a single immediate simulated tick for both baseline nodes."""
    n2_cfg = (
        db.query(NodeConfig)
        .filter(NodeConfig.node_id == "node_2", NodeConfig.org_id == current_user.org_id)
        .first()
    )
    n2_sensors = json.loads(n2_cfg.sensors_json) if n2_cfg else {}
    dht11_active = n2_sensors.get("dht11") == "ACTIVE"

    created = []
    for pkt in simulator.generate_pair(dht11_node2_active=dht11_active):
        rec, alert = process_telemetry_packet(
            db=db,
            node_id=pkt["node_id"],
            readings=pkt["readings"],
            timestamp=pkt["timestamp"],
            is_simulated=True,
            scenario=pkt["scenario"],
        )
        out = serialize_telemetry(rec)
        created.append(out)
        await ws_manager.broadcast({"type": "telemetry", "data": out}, org_id=rec.org_id)
        if alert is not None:
            await ws_manager.broadcast({"type": "alert", "data": serialize_alert(alert)}, org_id=rec.org_id)
    return {"generated": created}
