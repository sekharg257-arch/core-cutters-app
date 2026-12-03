"""AI Safety Diagnostic Advisor endpoint (tenant-isolated)."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..ai_advisor import generate_ai_advisory, generate_copilot_chat
from ..database import get_db
from ..models import AlertRecord, TelemetryRecord, User
from ..pipeline import serialize_telemetry
from ..security import get_current_user

router = APIRouter(prefix="/api/v1/ai", tags=["AI Advisor"])


class AiAnalyzeRequest(BaseModel):
    node_id: str = Field(default="node_1", min_length=2, max_length=32)
    question: str | None = Field(default=None, max_length=400)
    force_refresh: bool = False


class AiChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=600)
    node_id: str = Field(default="node_1", min_length=2, max_length=32)


async def _run_diagnosis(
    payload: AiAnalyzeRequest,
    current_user: User,
    db: Session,
) -> dict:
    rows = (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.org_id == current_user.org_id,
            TelemetryRecord.node_id == payload.node_id,
        )
        .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
        .limit(10)
        .all()
    )
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No telemetry recorded yet for {payload.node_id}.",
        )
    recent_packets = [serialize_telemetry(r) for r in reversed(rows)]
    latest_packet = recent_packets[-1]
    return await generate_ai_advisory(
        node_id=payload.node_id,
        packet=latest_packet,
        question=payload.question,
        recent_packets=recent_packets,
        org_id=current_user.org_id,
        force_refresh=payload.force_refresh,
    )


@router.post("/analyze")
async def analyze_with_ai(
    payload: AiAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await _run_diagnosis(payload, current_user, db)


@router.post("/diagnose")
async def diagnose_with_ai(
    payload: AiAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await _run_diagnosis(payload, current_user, db)


@router.post("/chat")
async def chat_with_copilot(
    payload: AiChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.org_id == current_user.org_id,
            TelemetryRecord.node_id == payload.node_id,
        )
        .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
        .limit(10)
        .all()
    )
    recent_packets = [serialize_telemetry(r) for r in reversed(rows)]
    latest_packet = recent_packets[-1] if recent_packets else None
    open_alerts = (
        db.query(AlertRecord)
        .filter(AlertRecord.org_id == current_user.org_id, AlertRecord.status == "OPEN")
        .count()
    )
    return await generate_copilot_chat(
        question=payload.question.strip(),
        node_id=payload.node_id,
        latest_packet=latest_packet,
        recent_packets=recent_packets,
        open_alerts_count=open_alerts,
    )
