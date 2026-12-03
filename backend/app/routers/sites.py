"""Organization and mine/site management routes (strictly tenant-isolated)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Organization, Site, User
from ..pipeline import record_audit
from ..schemas import OrganizationOut, SiteCreateRequest, SiteOut
from ..security import get_current_user, require_roles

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
