@echo off
title Heavenhive - Automated Tests
cd /d "%~dp0"
echo Running Heavenhive pytest suite...
echo.
python -m pytest -v
echo.
pause
