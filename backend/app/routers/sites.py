"""Organization and mine/site management routes (strictly tenant-isolated)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import NodeConfig, Organization, Site, TelemetryRecord, User
from ..pipeline import record_audit
from ..schemas import OrganizationOut, SiteCreateRequest, SiteOut
from ..security import get_current_user, require_roles
from ..spatial_engine import compute_evacuation_route, evaluate_spatial_correlation

router = APIRouter(prefix="/api/v1/sites", tags=["Sites & Organizations"])


@router.get("/organization", response_model=OrganizationOut)
def get_my_organization(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org = db.query(Organization).filter(Organization.id == current_user.org_id).first()
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    return OrganizationOut.model_validate(org)


@router.get("", response_model=list[SiteOut])
def list_sites(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(Site).filter(Site.org_id == current_user.org_id).order_by(Site.id.asc()).all()
    return [SiteOut.model_validate(r) for r in rows]


@router.post("", response_model=SiteOut, status_code=status.HTTP_201_CREATED)
def create_site(
    payload: SiteCreateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    site = Site(
        org_id=admin_user.org_id,
        name=payload.name.strip(),
        location=payload.location.strip(),
        description=payload.description.strip(),
    )
    db.add(site)
    db.commit()
    db.refresh(site)
    record_audit(
        db,
        actor_username=admin_user.username,
        actor_role=admin_user.role,
        action="SITE_CREATED",
        target=f"site#{site.id}",
        details=f"Created site '{site.name}' at {site.location}",
        org_id=admin_user.org_id,
    )
    return SiteOut.model_validate(site)


@router.get("/evacuation-route")
def get_evacuation_route(
    start_node: str = Query(default="node_1", min_length=2, max_length=32),
    is_simulated: bool | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Compute Dijkstra safest evacuation route weighted by live node risk levels."""
    nodes = (
        db.query(NodeConfig)
        .filter(NodeConfig.org_id == current_user.org_id)
        .all()
    )
    node_risks: dict[str, str] = {}
    node_scores: dict[str, float] = {}
    latest_packets: list[dict] = []

    for n in nodes:
        q = db.query(TelemetryRecord).filter(
            TelemetryRecord.org_id == current_user.org_id,
            TelemetryRecord.node_id == n.node_id,
        )
        if is_simulated is not None:
            q = q.filter(TelemetryRecord.is_simulated == is_simulated)
        latest = q.order_by(TelemetryRecord.timestamp.desc(), TelemetryRecord.id.desc()).first()
        if latest is not None:
            node_risks[n.node_id] = latest.risk_level
            if latest.anomaly_score is not None:
                node_scores[n.node_id] = float(latest.anomaly_score)
            latest_packets.append(
                {
                    "node_id": latest.node_id,
                    "risk_level": latest.risk_level,
                    "timestamp": latest.timestamp,
                }
            )
        else:
            node_risks[n.node_id] = "SAFE"

    route = compute_evacuation_route(
        start_node=start_node,
        node_risks=node_risks,
        node_scores=node_scores,
    )
    anchor_pkt = latest_packets[0] if latest_packets else {"node_id": start_node, "risk_level": "SAFE", "timestamp": datetime.now(timezone.utc)}
    correlation = evaluate_spatial_correlation(
        current_node_id=anchor_pkt["node_id"],
        current_risk_level=anchor_pkt["risk_level"],
        current_ts=anchor_pkt["timestamp"],
        peer_packets=latest_packets[1:],
        window_seconds=60,
    )
    return {
        **route,
        "spatial_correlation": correlation,
    }
