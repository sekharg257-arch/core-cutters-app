# CORE CUTTERS Cloud Deployment Guide

## Current delivery
- This project is a responsive web app that can be used in desktop and phone browsers. An installable PWA and Android APK are not part of this delivery.
- The application uses local statistical anomaly detection. No external generative-AI API is configured, and no telemetry is sent to an AI provider.
- Cloud deployment is prepared but has not been run. No cloud account, service, or paid plan has been used.

Optional outbound alert webhooks are disabled by default. If enabled, alert titles/messages, severity, and node identifiers are sent to the endpoint configured by an administrator. Only configure a destination you trust; this notification feature is separate from the local ML processing.

## Local demo
From the project root, run `docker compose up --build` and open `http://127.0.0.1:8000`. The demo is bound to the local computer and uses explicitly marked simulated data. Do not expose this development setup through a public tunnel or use it for real mine telemetry.

## Hosted deployment
`Dockerfile` builds the React frontend and FastAPI backend into one container. The included `render.yaml` is an optional Render blueprint configured for production mode, a persistent volume at `/data`, and simulation disabled. It uses a paid service plan and storage; check the provider's current prices before deploying. Other Docker hosts can use the same image if they support durable persistent storage.

1. Store the project in a private source repository. Never commit `.env`, JWT secrets, device keys, or bootstrap passwords.
2. Before creating a hosted service, review the provider's costs, persistent-volume policy, backup features, and HTTPS setup.
3. Configure `ENVIRONMENT=production`, `SIM_ENABLED_ON_START=false`, `DATABASE_URL=sqlite:////data/core_cutters.db`, and `CORS_ORIGINS` for the actual HTTPS origin.
4. Set unique `JWT_SECRET_KEY` and `DEVICE_API_KEY` values, each at least 32 characters. Use a unique bootstrap admin username and password (at least 12 characters) on the first startup if the database has no active administrator.
5. Attach persistent storage at `/data`; without it, SQLite data may disappear after a restart. Back up the database before upgrades or migrations.
6. Confirm the deployment health endpoint at `/api/v1/health`, then sign in with the bootstrap administrator. Remove the bootstrap credentials from the host configuration once the account is created.
7. Create a separate `Viewer` account for a friend. Do not share administrator credentials.

The Render template's `starter` plan and persistent disk can incur charges. This repository does not establish that any provider is free, and this guide does not deploy the service.

## Remote sensor gateway
For remote telemetry, the Raspberry Pi gateway should initiate outbound HTTPS requests to the deployed service. Avoid exposing the mine network or FastAPI directly to the internet. Install gateway dependencies (`pyserial` and `httpx`), set `DEVICE_API_KEY` in the gateway environment, then point it at the service:

```powershell
python gateway\rpi5_serial_bridge.py --port COM14 --url https://your-service.example
```

On Raspberry Pi, use the appropriate serial device (for example `/dev/ttyUSB0`). Confirm the ESP32 sends newline-delimited JSON matching the API schema. The example firmware's direct HTTP transport is intended for local testing; do not send real sensor data over unencrypted public HTTP.

## Safety and ML limitations
The live API and simulator are different data sources and are labeled separately. The current model detects statistical deviations from recent sensor baselines; it has not been trained or validated on mine-specific subsidence labels. The UCI gas-classification experiment in the academic report classifies methane versus carbon monoxide and is not a subsidence model. These risk labels are not a certified safety system or a substitute for calibrated instruments, mine procedures, and underground field validation.
