---
trigger: always_on
description: CORE CUTTERS TypeScript, Pydantic, security, UI state, and verification standards
---

# CORE CUTTERS Engineering Standards

1. **TypeScript & Frontend Quality:**
   - Maintain strict TypeScript compilation (`tsc && vite build` must pass with zero errors).
   - Never remove `"rollup": "npm:@rollup/wasm-node@^4.24.0"` from `frontend/package.json`.
   - Every interactive UI component must handle loading, empty, and error states cleanly, and sensor/status badges must combine text + icons (never color alone).
   - Always clear stale auth tokens immediately on `401 Unauthorized` and stop polling/WebSocket retry loops.

2. **Backend Validation & Security:**
   - Validate all API payloads with Pydantic v2 models and explicit bounds/patterns.
   - Never hardcode secrets, API keys, passwords, or device keys in source code or commit `.env`, `*.db`, `.venv/`, or `node_modules/`.
   - Enforce tenant isolation (`org_id`) and RBAC (`admin`, `operator`, `viewer`) or `X-Device-Key` scoping on every endpoint.
   - Preserve raw sensor ADC readings alongside calibrated values and reject malformed timestamps.

3. **Mandatory Verification Before Completion:**
   - After any code change, execute:
     - `.\.venv\Scripts\python.exe -m pytest .\tests ..\RASPBERRY_PI_GATEWAY\test_gateway_service.py -v` (in `backend/`)
     - `npm run build` (in `frontend/`)
   - Never claim tests pass without observing the full run after the final edit.
