---
name: add-feature
description: Safe feature development workflow for CORE CUTTERS across FastAPI, SQLAlchemy, React, and RPi5 gateway.
---

# CORE CUTTERS Add-Feature Workflow

Follow this exact sequence whenever implementing a new feature or fix:

1. **Read Project Brain:** Review `AGENTS.md` and `.agents/rules/core-cutters-standards.md` to confirm hardware, simulation-isolation, raw ADC, and security invariants.
2. **Plan Affected Layers:** Identify all impacted files across:
   - Database / Migrations (`backend/app/models.py`, `backend/app/migrations.py`)
   - API / Validation (`backend/app/schemas.py`, `backend/app/routers/*.py`, `backend/app/security.py`)
   - Frontend UI (`frontend/src/types.ts`, `frontend/src/api/client.ts`, components/pages)
   - Edge Gateway (`RASPBERRY_PI_GATEWAY/`) if ingestion or actuation changes
3. **Implement Minimal Working Version:** Keep changes scoped, preserve raw sensor values/units, enforce RBAC/tenant checks, and include loading/empty/error UI states.
4. **Add Automated Tests:** Add targeted unit and API integration tests under `backend/tests/` covering both happy paths and failure/authorization cases.
5. **Verify End-to-End:**
   - Run `.\.venv\Scripts\python.exe -m pytest .\tests ..\RASPBERRY_PI_GATEWAY\test_gateway_service.py -v` from `backend/`.
   - Run `npm run build` from `frontend/`.
6. **Summarize:** Report exact files modified, verified test/build results, and any remaining operational risks.
