@echo off
echo BioResearch Assistant - Installer
echo Synaptic Four
echo.

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo Python nicht gefunden.
    echo Bitte installieren: https://python.org
    pause
    exit /b 1
)

python install.py %*
pause
