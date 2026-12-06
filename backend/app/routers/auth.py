"""Authentication, self-service registration, 8-char credential generator, and user management."""

from datetime import datetime, timedelta, timezone
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
import httpx
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Organization, PasswordResetToken, Site, User, WsTicket
from ..notifier import build_otp_email, send_gmail_message
from ..pipeline import record_audit
from ..schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    GeneratedCredentialsOut,
    GenerateUserRequest,
    GoogleAuthLoginPayload,
    LoginRequest,
    OrganizationOut,
    OtpRequestPayload,
    OtpVerifyPayload,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserCreate,
    UserOut,
    UserUpdate,
    WsTicketOut,
)
from ..security import (
    create_access_token,
    generate_8char_code,
    generate_8char_password,
    get_current_user,
    hash_password,
    hash_reset_token,
    login_rate_limiter,
    require_roles,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "org"
    return f"{base[:40]}-{secrets.token_hex(3)}"


def _unique_8char_code(db: Session) -> str:
    for _ in range(20):
        code = generate_8char_code("CC")
        if db.query(User).filter(User.user_code == code).first() is None:
            return code
    return generate_8char_code("U")


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check(client_ip)

    ident = payload.username.strip()
    user = (
        db.query(User)
        .filter(
            or_(
                User.username == ident,
                User.email == ident.lower(),
                User.user_code == ident.upper(),
            )
        )
        .first()
    )
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email, username, user ID, or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled.",
        )

    org = db.query(Organization).filter(Organization.id == user.org_id).first()
    token = create_access_token(user)
    return TokenResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        organization=OrganizationOut.model_validate(org) if org else None,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_organization(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Self-service SaaS registration creating an isolated Organization, initial Site, and Admin."""
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check(client_ip)

    email_norm = payload.email.strip().lower()
    if db.query(User).filter(User.email == email_norm).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")

    username = (payload.username or email_norm.split("@")[0]).strip()
    username = re.sub(r"[^a-zA-Z0-9_.-]+", "_", username)[:48] or "user"
    if db.query(User).filter(User.username == username).first() is not None:
        username = f"{username[:36]}_{secrets.token_hex(2)}"

    org = Organization(
        name=payload.organization_name.strip(),
        slug=_slugify(payload.organization_name),
        plan="starter",
        max_nodes=5,
    )
    db.add(org)
    db.flush()

    site = Site(
        org_id=org.id,
        name=f"{org.name} — Primary Site",
        location="Unassigned Location",
        description="Default monitoring site created during onboarding.",
    )
    db.add(site)
    db.flush()

    user_code = _unique_8char_code(db)
    user = User(
        org_id=org.id,
        username=username,
        email=email_norm,
        user_code=user_code,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role="admin",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    db.refresh(org)

    record_audit(
        db,
        actor_username=user.username,
        actor_role=user.role,
        action="ORG_REGISTERED",
        target=org.slug,
        details=f"Registered organization '{org.name}' with admin '{user.email}'",
        org_id=org.id,
    )
    token = create_access_token(user)
    return TokenResponse(
        access_token=token,
        user=UserOut.model_validate(user),
        organization=OrganizationOut.model_validate(org),
    )


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    current_user.hashed_password = hash_password(payload.new_password)
    db.commit()
    record_audit(
        db,
        actor_username=current_user.username,
        actor_role=current_user.role,
        action="PASSWORD_CHANGED",
        target=current_user.username,
        details="User updated password",
        org_id=current_user.org_id,
    )
    return {"status": "ok", "message": "Password updated successfully."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    """Initiate password recovery without enumerating accounts."""
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check(client_ip)

    ident = payload.identifier.strip()
    user = (
        db.query(User)
        .filter(
            or_(
                User.username == ident,
                User.email == ident.lower(),
                User.user_code == ident.upper(),
            )
        )
        .first()
    )
    resp: dict[str, str | bool] = {
        "accepted": True,
        "message": "If an account matches that identifier, recovery instructions have been prepared.",
        "email_delivery_configured": False,
    }
    if user is not None:
        raw_token = secrets.token_urlsafe(24)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_reset_token(raw_token),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
                used=False,
            )
        )
        db.commit()
        # Only reveal recovery token in local development mode when SMTP is unconfigured
        if get_settings().environment.lower() == "development":
            resp["dev_reset_token"] = raw_token
    return resp


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    token_hash = hash_reset_token(payload.token.strip())
    rec = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash, PasswordResetToken.used.is_(False))
        .first()
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or used reset token.")
    exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token expired.")

    user = db.query(User).filter(User.id == rec.user_id).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    user.hashed_password = hash_password(payload.new_password)
    rec.used = True
    db.commit()
    return {"status": "ok", "message": "Password has been reset. You can now sign in."}


def _mask_email(email: str | None) -> str | None:
    if not email or "@" not in email:
        return None
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        return f"{local[0]}***@{domain}"
    return f"{local[:2]}***@{domain}"


@router.get("/google/config")
def google_oauth_config():
    """Report whether Google / Gmail OAuth2 sign-in is configured in backend environment."""
    settings = get_settings()
    cid = settings.google_client_id.strip()
    return {
        "enabled": bool(cid),
        "client_id": cid,
        "provider": "google_oauth2",
        "message": (
            "Google OAuth2 sign-in is active."
            if cid
            else "Set GOOGLE_CLIENT_ID in backend .env to enable live Google / Gmail SSO."
        ),
    }


@router.post("/google/callback", response_model=TokenResponse)
async def google_oauth_callback(
    payload: GoogleAuthLoginPayload,
    request: Request,
    db: Session = Depends(get_db),
):
    """Verify Google ID token via Google tokeninfo when GOOGLE_CLIENT_ID is configured."""
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check(client_ip)
    cid = get_settings().google_client_id.strip()
    if not cid:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google OAuth2 is not configured yet (missing GOOGLE_CLIENT_ID).",
        )
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                "https://oauth2.googleapis.com/tokeninfo",
                params={"id_token": payload.id_token},
            )
        if resp.status_code != 200:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Google ID token.")
        info = resp.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Google verification error: {exc}") from exc

    if info.get("aud") != cid or str(info.get("email_verified", "")).lower() != "true":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google token audience or email unverified.")

    email = str(info.get("email", "")).strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No CORE CUTTERS workspace account matches that Gmail address yet.",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled.")
    org = db.query(Organization).filter(Organization.id == user.org_id).first()
    return TokenResponse(
        access_token=create_access_token(user),
        user=UserOut.model_validate(user),
        organization=OrganizationOut.model_validate(org) if org else None,
    )


@router.post("/recover/request-otp")
async def request_recovery_otp(
    payload: OtpRequestPayload,
    request: Request,
    db: Session = Depends(get_db),
):
    """Send a 6-digit password recovery OTP to the account's Gmail (or demo fallback)."""
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check(client_ip)

    ident = payload.identifier.strip()
    user = (
        db.query(User)
        .filter(
            or_(
                User.username == ident,
                User.email == ident.lower(),
                User.user_code == ident.upper(),
            )
        )
        .first()
    )

    result: dict[str, object] = {
        "accepted": True,
        "email_sent": False,
        "delivery_mode": "no_match",
        "masked_email": None,
        "message": "If an account matches that identifier, a 6-digit recovery OTP has been dispatched.",
    }
    if user is None:
        return result

    otp = f"{secrets.randbelow(1_000_000):06d}"
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_reset_token(f"otp:{user.id}:{otp}"),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
            used=False,
        )
    )
    db.commit()

    settings = get_settings()
    target_email = user.email or settings.admin_alert_gmail.split(",")[0].strip()
    subject, text_body, html_body = build_otp_email(
        otp_code=otp,
        recipient_email=target_email or user.username,
        expires_minutes=15,
    )
    send_res = await send_gmail_message(
        recipients=[target_email] if target_email else [],
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )

    result["email_sent"] = bool(send_res.get("delivered"))
    result["delivery_mode"] = send_res.get("mode", "fallback_unconfigured")
    result["masked_email"] = _mask_email(target_email)
    if send_res.get("delivered"):
        result["message"] = f"Sent 6-digit verification OTP to {result['masked_email']}."
    elif settings.environment.lower() == "development":
        result["demo_otp"] = otp
        result["message"] = (
            "Gmail SMTP is not configured in .env; generated development OTP fallback."
        )
    return result


@router.post("/recover/verify-otp")
def verify_recovery_otp(
    payload: OtpVerifyPayload,
    request: Request,
    db: Session = Depends(get_db),
):
    """Verify the 6-digit OTP and update the user's password cleanly."""
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check(client_ip)

    ident = payload.identifier.strip()
    user = (
        db.query(User)
        .filter(
            or_(
                User.username == ident,
                User.email == ident.lower(),
                User.user_code == ident.upper(),
            )
        )
        .first()
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OTP or identifier.")

    otp_hash = hash_reset_token(f"otp:{user.id}:{payload.otp.strip()}")
    rec = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.token_hash == otp_hash,
            PasswordResetToken.used.is_(False),
        )
        .order_by(PasswordResetToken.id.desc())
        .first()
    )
    if rec is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or already used OTP code.")
    exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP code expired.")

    user.hashed_password = hash_password(payload.new_password)
    rec.used = True
    db.commit()
    record_audit(
        db,
        actor_username=user.username,
        actor_role=user.role,
        action="PASSWORD_RESET_OTP",
        target=user.username,
        details="Password reset via 6-digit Gmail OTP verification",
        org_id=user.org_id,
    )
    return {"status": "ok", "message": "Password reset via OTP verified. You can now sign in."}


@router.get("/users", response_model=list[UserOut])
def list_users(
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    users = db.query(User).filter(User.org_id == admin_user.org_id).order_by(User.id.asc()).all()
    return [UserOut.model_validate(u) for u in users]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    if db.query(User).filter(User.username == payload.username).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists.")
    email_norm = payload.email.strip().lower() if payload.email else None
    if email_norm and db.query(User).filter(User.email == email_norm).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists.")

    user = User(
        org_id=admin_user.org_id,
        username=payload.username,
        email=email_norm,
        user_code=_unique_8char_code(db),
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    record_audit(
        db,
        actor_username=admin_user.username,
        actor_role=admin_user.role,
        action="USER_CREATED",
        target=user.username,
        details=f"Created user with role={user.role}, code={user.user_code}",
        org_id=admin_user.org_id,
    )
    return UserOut.model_validate(user)


@router.post("/users/generate", response_model=GeneratedCredentialsOut, status_code=status.HTTP_201_CREATED)
def generate_user_credentials(
    payload: GenerateUserRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    """Create a user with an auto-generated 8-character User ID and 8-character password."""
    email_norm = payload.email.strip().lower() if payload.email else None
    if email_norm and db.query(User).filter(User.email == email_norm).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists.")

    user_code = _unique_8char_code(db)
    raw_password = generate_8char_password()
    user = User(
        org_id=admin_user.org_id,
        username=user_code.lower(),
        email=email_norm,
        user_code=user_code,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(raw_password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    record_audit(
        db,
        actor_username=admin_user.username,
        actor_role=admin_user.role,
        action="CREDENTIALS_GENERATED",
        target=user_code,
        details=f"Generated 8-char credentials for '{user.full_name}' (role={user.role})",
        org_id=admin_user.org_id,
    )
    return GeneratedCredentialsOut(
        user=UserOut.model_validate(user),
        generated_user_id=user_code,
        generated_password=raw_password,
    )


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    target = (
        db.query(User)
        .filter(User.id == user_id, User.org_id == admin_user.org_id)
        .first()
    )
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if target.id == admin_user.id and payload.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot disable their own active account.",
        )
    if target.id == admin_user.id and payload.role is not None and payload.role != admin_user.role:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot change their own role.",
        )
    if payload.role is not None:
        target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
    if payload.full_name is not None:
        target.full_name = payload.full_name
    db.commit()
    db.refresh(target)
    record_audit(
        db,
        actor_username=admin_user.username,
        actor_role=admin_user.role,
        action="USER_UPDATED",
        target=target.username,
        details=f"role={target.role}, active={target.is_active}",
        org_id=admin_user.org_id,
    )
    return UserOut.model_validate(target)


def issue_ws_ticket(current_user: User, db: Session) -> WsTicketOut:
    """Issue a short-lived, single-use WebSocket ticket for the authenticated user."""
    settings = get_settings()
    ttl = max(5, int(settings.ws_ticket_ttl_seconds))
    now = datetime.now(timezone.utc)
    # Opportunistic cleanup of expired tickets
    db.query(WsTicket).filter(WsTicket.expires_at < now).delete(synchronize_session=False)

    raw_ticket = secrets.token_urlsafe(32)
    ticket_row = WsTicket(
        ticket_hash=hash_reset_token(raw_ticket),
        user_id=current_user.id,
        org_id=current_user.org_id,
        expires_at=now + timedelta(seconds=ttl),
        used=False,
    )
    db.add(ticket_row)
    db.commit()
    return WsTicketOut(ticket=raw_ticket, expires_in_seconds=ttl)


@router.post("/ws-ticket", response_model=WsTicketOut)
def create_v1_ws_ticket(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return issue_ws_ticket(current_user, db)
