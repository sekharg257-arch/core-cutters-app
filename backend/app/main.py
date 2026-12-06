"""FastAPI application entry point for CORE CUTTERS."""

from datetime import datetime, timezone
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .database import Base, SessionLocal, engine, get_db
from .migrations import run_schema_migrations
from .models import User, WsTicket
from .pipeline import run_simulator_loop, seed_database, ws_manager
from .routers import (
    ai_router,
    alerts,
    audit,
    auth,
    config_router,
    devices,
    environment_router,
    gmail_router,
    knowledge,
    ml_router,
    notifications_router,
    ops_router,
    sites,
    telemetry,
)
from .routers.auth import issue_ws_ticket
from .schemas import WsTicketOut
from .security import get_current_user, hash_reset_token

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_runtime_configuration()
    Base.metadata.create_all(bind=engine)
    run_schema_migrations(engine)
    is_prod = settings.environment.lower() == "production"
    db = SessionLocal()
    try:
        seed_database(
            db,
            seed_sim_baseline=settings.sim_enabled_on_start,
            seed_demo_users=not is_prod,
            bootstrap_admin=settings.bootstrap_admin_credentials(),
        )
    finally:
        db.close()

    sim_task = None
    if settings.sim_enabled_on_start:
        sim_task = asyncio.create_task(run_simulator_loop(SessionLocal))
    try:
        yield
    finally:
        if sim_task is not None:
            sim_task.cancel()
            try:
                await sim_task
            except asyncio.CancelledError:
                pass


def create_app(runtime_settings: Settings | None = None) -> FastAPI:
    cfg = runtime_settings or settings
    is_prod = cfg.environment.lower() == "production"
    application = FastAPI(
        title=cfg.app_name,
        version="2.1.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Device-Key", "X-Gateway-Key"],
    )

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException):
        msg = exc.detail if isinstance(exc.detail, str) else "Request error."
        return JSONResponse(
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
            content={
                "detail": exc.detail,
                "error": msg,
                "code": f"HTTP_{exc.status_code}",
            },
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError):
        errs = exc.errors()
        summary = "; ".join(
            f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg', 'invalid')}"
            for e in errs[:5]
        ) or "Request validation failed."
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "detail": jsonable_encoder(errs),
                "error": summary,
                "code": "VALIDATION_ERROR",
            },
        )

    @application.exception_handler(ValueError)
    async def value_error_handler(_: Request, exc: ValueError):
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "detail": str(exc),
                "error": str(exc),
                "code": "VALUE_ERROR",
            },
        )

    application.include_router(auth.router)
    application.include_router(sites.router)
    application.include_router(telemetry.router)
    application.include_router(alerts.router)
    application.include_router(config_router.router)
    application.include_router(devices.router)
    application.include_router(audit.router)
    application.include_router(ai_router.router)
    application.include_router(ml_router.router)
    application.include_router(knowledge.router)
    application.include_router(notifications_router.router)
    application.include_router(environment_router.router)
    application.include_router(gmail_router.router)
    application.include_router(ops_router.router)

    @application.get("/health")
    def root_healthcheck(response: Response):
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            return {
                "status": "ok",
                "database": "connected",
                "service": cfg.app_name,
                "environment": cfg.environment,
            }
        except Exception as exc:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {
                "status": "error",
                "database": "unavailable",
                "detail": str(exc),
            }
        finally:
            db.close()

    @application.get("/api/v1/health")
    def healthcheck():
        return {"status": "ok", "service": cfg.app_name, "environment": cfg.environment}

    @application.post("/api/auth/ws-ticket", response_model=WsTicketOut, tags=["Authentication"])
    def create_ws_ticket(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ):
        return issue_ws_ticket(current_user, db)

    @application.websocket("/ws/telemetry")
    async def telemetry_websocket(websocket: WebSocket, ticket: str = Query(default="")):
        if not ticket:
            await websocket.close(code=4401)
            return

        ticket_hash = hash_reset_token(ticket)
        now = datetime.now(timezone.utc)
        db = SessionLocal()
        try:
            updated = (
                db.query(WsTicket)
                .filter(WsTicket.ticket_hash == ticket_hash, WsTicket.used.is_(False))
                .update({"used": True}, synchronize_session=False)
            )
            db.commit()
            if updated != 1:
                await websocket.close(code=4401)
                return

            ticket_row = db.query(WsTicket).filter(WsTicket.ticket_hash == ticket_hash).first()
            if ticket_row is None:
                await websocket.close(code=4401)
                return
            exp = (
                ticket_row.expires_at
                if ticket_row.expires_at.tzinfo
                else ticket_row.expires_at.replace(tzinfo=timezone.utc)
            )
            if exp < now:
                await websocket.close(code=4401)
                return

            user = (
                db.query(User)
                .filter(User.id == ticket_row.user_id, User.is_active.is_(True))
                .first()
            )
            if user is None:
                await websocket.close(code=4401)
                return
            org_id = user.org_id
        finally:
            db.close()

        await ws_manager.connect(websocket, org_id=org_id)
        try:
            while True:
                msg = await websocket.receive_text()
                if msg == "ping":
                    await websocket.send_text("pong")
        except WebSocketDisconnect:
            ws_manager.disconnect(websocket)
        except Exception:
            ws_manager.disconnect(websocket)

    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist_dir.exists():
        dist_resolved = dist_dir.resolve()
        assets_dir = dist_resolved / "assets"
        if assets_dir.exists():
            application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @application.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            clean = full_path.lstrip("/")
            if (
                clean in {"api", "ws", "health"}
                or clean.startswith("api/")
                or clean.startswith("ws/")
                or clean in {"docs", "docs/", "redoc", "redoc/", "openapi.json"}
            ):
                raise HTTPException(status_code=404, detail="Not found")
            target = (dist_resolved / clean).resolve()
            if clean and target.is_relative_to(dist_resolved) and target.is_file():
                return FileResponse(str(target))
            return FileResponse(str(dist_resolved / "index.html"))

    return application


app = create_app(settings)
