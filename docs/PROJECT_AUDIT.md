# CORE CUTTERS — Phase 0 Project Audit

**Audit Date:** 2026-12-01  
**Workspace:** `core-cutters-app/`  
**Method:** Direct inspection of source files, SQLite database (`core_cutters.db`), and automated test/build execution.

---

## 1. Existing Inventory Verified on Disk
- **Backend (`backend/app/`):** FastAPI (`main.py`), SQLAlchemy (`database.py`, `models.py`), `config.py`, `schemas.py`, `security.py`, `sensor_health.py`, `ml_engine.py`, `simulator.py`, `pipeline.py`, `ai_advisor.py`, `notifier.py`, and routers (`auth.py`, `telemetry.py`, `alerts.py`, `config_router.py`, `audit.py`, `ai_router.py`).
- **Database (`backend/core_cutters.db`):** Existing SQLite DB with tables `users` (3 seeded accounts: `admin`, `operator`, `viewer`), `node_configs` (`node_1`, `node_2`), `telemetry_records`, `alert_records`, `audit_logs`, `system_settings`.
- **Frontend (`frontend/src/`):** React 18 + TypeScript + Vite + Tailwind CSS + Recharts (`App.tsx`, `LoginPage.tsx`, `OverviewPage.tsx`, `AnalyticsPage.tsx`, `AlertsPage.tsx`, `SettingsPage.tsx`, `MineMapPanel.tsx`, `NodeCard.tsx`, `ExplainabilityPanel.tsx`, `AiAdvisorCard.tsx`, `TelemetryCharts.tsx`).
- **Firmware & Gateway:** `firmware/node1_esp32/node1_esp32.ino`, `firmware/node2_esp32/node2_esp32.ino`, `gateway/rpi5_serial_bridge.py`.
- **Deployment:** `Dockerfile`, `docker-compose.yml`, `render.yaml`, `START_CORE_CUTTERS.bat`, `SHARE_ONLINE.bat`, `frontend/public/manifest.webmanifest`, `frontend/capacitor.config.ts`.

---

## 2. Observed Gaps Blocking Commercial SaaS Readiness
1. **Identical UI Across Roles:** `Layout.tsx` renders the exact same 4 tabs (`Overview`, `Analytics`, `Alerts`, `Hardware & Config`) to `viewer`, `operator`, and `admin`, causing confusion even though backend RBAC enforces `403`.
2. **Incomplete Authentication & Onboarding:**
   - No email field, no self-service organization registration, no password reset flow, and no 8-character credential generator for onboarding friends/customers.
   - Login page lacked show/hide password, remember-me, public product landing page, and registration tab.
3. **Single-Tenant Database Schema:** No `organizations` or `sites` tables or `org_id` isolation across `users`, `node_configs`, `telemetry_records`, `alert_records`, and `audit_logs`.
4. **No Dedicated Knowledge Hub / Docs Portal:** No in-app documentation/sensor reference hub or official MediaWiki API lookup.
5. **Gateway Offline Buffering:** `rpi5_serial_bridge.py` forwards packets directly without local SQLite store-and-forward buffering during internet outages or packet deduplication.
6. **Hardware Validation:** ESP32 firmware and Raspberry Pi bridge exist as source code only; physical hardware transmission has not been tested in this workspace.
