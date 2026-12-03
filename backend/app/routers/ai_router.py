"""AI Safety Diagnostic Advisor endpoint (tenant-isolated)."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..ai_advisor import generate_ai_advisory
from ..database import get_db
from ..models import TelemetryRecord, User
from ..pipeline import serialize_telemetry
from ..security import get_current_user

router = APIRouter(prefix="/api/v1/ai", tags=["AI Advisor"])


class AiAnalyzeRequest(BaseModel):
    node_id: str = Field(default="node_1", min_length=2, max_length=32)
    question: str | None = Field(default=None, max_length=400)


@router.post("/analyze")
async def analyze_with_ai(
    payload: AiAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = (
        db.query(TelemetryRecord)
        .filter(
            TelemetryRecord.org_id == current_user.org_id,
            TelemetryRecord.node_id == payload.node_id,
        )
        .order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc())
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No telemetry recorded yet for {payload.node_id}.",
        )
    packet = serialize_telemetry(row)
    return await generate_ai_advisory(payload.node_id, packet, payload.question)
