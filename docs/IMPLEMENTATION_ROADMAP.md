# CORE CUTTERS — Upgrade Implementation Roadmap

1. **Phase 1–2 (Multi-Tenant Schema + Migration + Auth Upgrade):**
   - Add `Organization`, `Site`, and `PasswordResetToken` models + idempotent SQLite/PostgreSQL schema migration preserving existing `core_cutters.db` data.
   - Add `email` + 8-char `user_code` on `User`; login via email, username, or 8-char user ID; self-service registration; password change/reset; Admin **8-char ID & 8-char Password Generator**.
2. **Phase 3 (Strict Organization Isolation & Site Management):**
   - Scope `Site`, `NodeConfig`, `TelemetryRecord`, `AlertRecord`, `AuditLog`, and `User` to `org_id`.
   - Add Site CRUD endpoints (`GET/POST /api/v1/sites`) and explicit cross-organization isolation tests.
3. **Phase 4 (Role-Specific UI + Public Landing + Auth UX):**
   - Public Landing Page (Home, Architecture, Hardware, Pricing tiers preview, Contact/Docs) with Sign In / Register CTA.
   - Branded Login / Register / Forgot Password screens (email/username/ID, show/hide password, remember me).
   - **Distinct Role Dashboards & Navigation Links** for **Viewer**, **Operator**, and **Admin** showing explicit role capabilities and live resource counts (Sites, Nodes, Sensors, Alerts, Links).
4. **Phase 5–6 (Knowledge Hub, Offline Edge Buffer, Exports & Verification):**
   - Knowledge Hub (`/api/v1/knowledge`) with sensor docs + live Wikipedia MediaWiki summary search + GitHub release/repo links.
   - Upgrade `gateway/rpi5_serial_bridge.py` with SQLite offline queue + retry + sequence deduplication.
   - Run full `pytest` suite (including tenant isolation, email login, 8-char generator, registration) + `tsc && vite build` + live server smoke test.
