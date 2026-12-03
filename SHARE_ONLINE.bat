@echo off
title CORE CUTTERS Public Tunnel (Share Link)
echo Creating public HTTPS link to http://127.0.0.1:8000 ...
echo Make sure START_CORE_CUTTERS.bat is ALSO running in another window!
echo.
cloudflared tunnel --url http://127.0.0.1:8000
pause
