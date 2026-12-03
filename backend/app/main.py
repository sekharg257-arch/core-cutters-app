"""FastAPI application entry point for CORE CUTTERS."""

from datetime import datetime, timezone
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Response, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from .config import get_settings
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
    knowledge,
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


app = FastAPI(
    title=settings.app_name,
    version="2.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(sites.router)
app.include_router(telemetry.router)
app.include_router(alerts.router)
app.include_router(config_router.router)
app.include_router(devices.router)
app.include_router(audit.router)
app.include_router(ai_router.router)
app.include_router(knowledge.router)


@app.get("/health")
def root_healthcheck(response: Response):
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "database": "connected",
            "service": settings.app_name,
            "environment": settings.environment,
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


@app.get("/api/v1/health")
def healthcheck():
    return {"status": "ok", "service": settings.app_name, "environment": settings.environment}


@app.post("/api/auth/ws-ticket", response_model=WsTicketOut, tags=["Authentication"])
def create_ws_ticket(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return issue_ws_ticket(current_user, db)


@app.websocket("/ws/telemetry")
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


# Serve production React build when present
DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST_DIR.exists():
    assets_dir = DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found")
        target = DIST_DIR / full_path
        if target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(DIST_DIR / "index.html"))
