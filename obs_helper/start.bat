@echo off
title OBS Config Helper Server
echo Starting OBS Config Helper...

:: Check if Python is installed
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Error: Python is not installed or not in your PATH.
    echo Please install Python 3 from https://www.python.org/downloads/
    pause
    exit /b 1
)

:: Check if virtual environment exists, if not create it
if not exist "venv" (
    echo Creating virtual environment...
    python -m venv venv
)

:: Activate virtual environment
call venv\Scripts\activate.bat

:: Install requirements
echo Checking dependencies...
pip install -r requirements.txt >nul 2>&1

:: Start the application
echo.
echo ========================================================
echo   OBS Config Helper is starting!
echo   Leave this window open to keep the server running.
echo   You can access the UI at: http://localhost:8081
echo ========================================================
echo.

python app.py

pause
