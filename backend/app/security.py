"""Authentication, password hashing, RBAC dependencies, and rate limiting."""

from dataclasses import dataclass
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import time
from typing import Callable

import bcrypt
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import DeviceApiKey, User

bearer_scheme = HTTPBearer(auto_error=False)


class SimpleRateLimiter:
    """Sliding-window in-memory rate limiter keyed by client identifier."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait before retrying.",
            )
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


login_rate_limiter = SimpleRateLimiter(max_requests=10, window_seconds=60)
ingest_rate_limiter = SimpleRateLimiter(max_requests=240, window_seconds=60)


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def generate_8char_code(prefix: str = "") -> str:
    """Generate an unambiguous 8-character alphanumeric user ID or password."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    body_len = max(1, 8 - len(prefix))
    return prefix + "".join(secrets.choice(alphabet) for _ in range(body_len))


def generate_8char_password() -> str:
    """Generate an 8-character mixed-case + digit password."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {
        "sub": user.username,
        "role": user.role,
        "org_id": user.org_id,
        "exp": expire,
    }
    return jwt.encode(payload, settings.resolved_jwt_secret(), algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.resolved_jwt_secret(), algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    payload = decode_token(credentials.credentials)
    username = payload.get("sub")
    if not username:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token.")
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account disabled or not found.")
    return user


def require_roles(*allowed_roles: str) -> Callable:
    """Dependency enforcing that the authenticated user holds one of allowed_roles."""

    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role: {', '.join(allowed_roles)}.",
            )
        return user

    return _checker


@dataclass(frozen=True)
class DeviceKeyContext:
    org_id: int | None
    site_id: int | None
    key_id: int | None


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def verify_device_key(
    request: Request,
    x_device_key: str | None = Header(default=None, alias="X-Device-Key"),
    db: Session = Depends(get_db),
) -> DeviceKeyContext:
    """Authenticate hardware ESP32 / Raspberry Pi gateway ingestion requests via X-Device-Key only."""
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"key:{hash_api_key(x_device_key)[:16]}" if x_device_key else f"ip:{client_ip}"
    ingest_rate_limiter.check(rate_key)
    if not x_device_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Device-Key header.",
        )

    supplied_hash = hash_api_key(x_device_key)
    key_row = (
        db.query(DeviceApiKey)
        .filter(DeviceApiKey.key_hash == supplied_hash, DeviceApiKey.is_active.is_(True))
        .first()
    )
    if key_row is not None and hmac.compare_digest(key_row.key_hash, supplied_hash):
        key_row.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return DeviceKeyContext(org_id=key_row.org_id, site_id=key_row.site_id, key_id=key_row.id)

    settings = get_settings()
    if settings.device_api_key or settings.environment.lower() != "production":
        expected = settings.resolved_device_key()
        if hmac.compare_digest(x_device_key, expected):
            return DeviceKeyContext(org_id=None, site_id=None, key_id=None)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing X-Device-Key header.",
    )
