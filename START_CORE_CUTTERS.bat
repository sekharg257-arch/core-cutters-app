@echo off
title CORE CUTTERS Server (Port 8000)
cd /d "%~dp0backend"
echo Starting CORE CUTTERS on http://localhost:8000 ...
echo Keep this window open while using the app. Press Ctrl+C to stop.
".venv\Scripts\uvicorn.exe" app.main:app --host 0.0.0.0 --port 8000
pause
