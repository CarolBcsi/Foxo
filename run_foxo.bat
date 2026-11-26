@echo off
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m foxo
    exit /b 0
)

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m foxo
    exit /b %errorlevel%
)

python -m foxo
if errorlevel 1 (
    echo.
    echo [Foxo] Failed to start. Please run: pip install -r requirements.txt
    pause
)