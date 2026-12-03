# CORE CUTTERS — Feature Status Baseline

| Feature Area | Baseline Status | Notes |
|---|---|---|
| FastAPI + SQLite / PostgreSQL + WebSocket Streaming | COMPLETE | `DATABASE_URL` (`postgresql+psycopg://` or SQLite fallback) |
| WebSocket Ticket Auth & Resilient Reconnect | COMPLETE | Single-use 30s `POST /api/auth/ws-ticket` + backoff + `LIVE (WS)` pill |
| Auth (JWT + bcrypt) & Backend RBAC | COMPLETE | Email, username, 8-char ID, reset, and `ADMIN_INITIAL_PASSWORD` bootstrap |
| Role-Separated Frontend Navigation | COMPLETE | Viewer (3 links), Operator (5 links), Admin (6 links) |
| Multi-Organization Tenant Isolation | COMPLETE | `organizations`, `sites`, `org_id` scoped queries, API keys & WebSockets |
| Scoped Device API Keys (`X-Device-Key`) | COMPLETE | `DeviceApiKey` CRUD per org/site; rejects human JWTs on `/telemetry/ingest` |
| Node 1 & Node 2 Hardware Schema & Calibration | COMPLETE | Zero/tare baseline offsets applied during preprocessing (`calibration_json`) |
| ML Ensemble (Isolation Forest + PCA + Temporal Z) | COMPLETE | Pure NumPy; surfaces `model_name`, `model_version`, and `confidence` |
| Alert Hysteresis, Cooldown & Downsampling | COMPLETE | 2-frame consecutive hysteresis, 60s cooldown, `1m`/`5m`/`1h` history buckets |
| Critical Alarm Audio + PWA Service Worker | COMPLETE | Web Audio chime + Mute/Acknowledge banner + `sw.js` offline shell |
| AI Diagnostic Advisor | COMPLETE | Local deterministic fallback + optional Gemini/OpenRouter/OpenAI |
| Public Landing Page & Knowledge Hub | COMPLETE | Landing website, curated docs, official MediaWiki REST lookup |
| Outbound Alert Webhooks (`ntfy`, Slack, Discord) | COMPLETE | Configurable per org in DB or `ALERT_WEBHOOK_URL` with 60s cooldown |
| Raspberry Pi 5 Offline Store-and-Forward Bridge | COMPLETE | `CORE_CUTTERS_DEVICE_KEY` (`X-Device-Key`) + `CORE_CUTTERS_API_URL` + SQLite outbox |
| Production Packaging & CI (Docker / Render / GHA) | COMPLETE | Multi-stage `Dockerfile` (gunicorn), `render.yaml` (+ Postgres), `.github/workflows/ci.yml` |
| Physical ESP32 Hardware Field Test | BLOCKED | Requires physical hardware connection & calibration |
