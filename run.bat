@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment and installing dependencies...
    python -m venv .venv
    if errorlevel 1 (
        echo Failed to create virtual environment. Make sure Python 3.10+ is installed.
        pause
        exit /b 1
    )
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

start "" ".venv\Scripts\pythonw.exe" bloxbar\roblox_launcher_daemon.py
start "" ".venv\Scripts\pythonw.exe" main.py
