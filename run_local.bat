@echo off
title Heavenhive - Local Server
cd /d "%~dp0"
echo Starting Heavenhive - Blissful Abodes on http://127.0.0.1:5000 ...
echo Press CTRL+C to stop the server.
echo.
python app.py
pause
