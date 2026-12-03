# CORE CUTTERS — Phase 0 Security Audit

## Verified Controls
- Passwords hashed with `bcrypt` (`security.py`).
- JWT Bearer authentication on APIs and WebSocket (`/ws/telemetry?token=...`).
- Rate limiting on `/api/v1/auth/login` and `/api/v1/telemetry/ingest`.
- Production runtime validator (`config.py`) blocks weak secrets, default `DEVICE_API_KEY`, and `SIM_ENABLED_ON_START=true` when `ENVIRONMENT=production`.
- AI & Device keys stored strictly on backend `.env`.

## Security Gaps to Address in Upgrade
1. **Multi-Tenant Authorization:** Add `org_id` isolation checks across every query and endpoint so different customer organizations cannot read/write each other's nodes, telemetry, alerts, or users.
2. **Account Recovery & Password Change:** Add authenticated password change and reset token flow without leaking tokens in logs or public responses.
3. **Production Database Guidance:** Keep SQLite for local/edge Raspberry Pi 5 single-node use, and support `DATABASE_URL` with PostgreSQL (`psycopg`) for multi-instance cloud hosting.
4. **Demo Credentials Guard:** Ensure demo quick-fill buttons only appear when `demo_mode === true` and never in production.
