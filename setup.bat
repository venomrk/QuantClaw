@echo off
setlocal enabledelayedexpansion
title QuantClaw Setup

echo ===================================================
echo   ⚛️  QuantClaw - Setup ^& Installation
echo ===================================================
echo.

:: 1. Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH.
    echo Please install Python 3.10+ from python.org
    pause
    exit /b 1
)

:: 2. Setup Virtual Environment
echo [1/4] Creating virtual environment...
if not exist "venv" (
    python -m venv venv
)
call venv\Scripts\activate.bat

:: 3. Install Dependencies
echo [2/4] Installing dependencies...
python -m pip install --upgrade pip -q
python -m pip install -r requirements.txt python-dotenv -q

:: 4. Setup API Key
echo [3/4] API Key Setup
if not exist ".env" (
    echo No .env file found. Let's create one.
    set /p "API_KEY=Enter your OpenRouter API Key (or press Enter to skip): "
    if not "!API_KEY!"=="" (
        echo OPENROUTER_API_KEY=!API_KEY!> .env
        echo ✅ Key saved to .env
    ) else (
        echo ⚠️ Skipped API key. You will need to add it later.
        copy .env.template .env >nul
    )
) else (
    echo ✅ .env file already exists.
)

:: 5. Success
echo [4/4] Setup Complete!
echo.
echo ===================================================
echo   How to run QuantClaw:
echo   1. Activate env:   venv\Scripts\activate
echo   2. Run CLI:        python cli.py
echo   3. Run Web:        python web_app.py
echo ===================================================
echo.
pause
