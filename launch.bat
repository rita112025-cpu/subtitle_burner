@echo off
cd /d "%~dp0"
python run.py
if errorlevel 1 (
    echo.
    echo Failed to start. Please verify Python is installed and run:
    echo   pip install -r requirements.txt
    pause
)
