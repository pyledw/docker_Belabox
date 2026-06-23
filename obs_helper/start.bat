@echo off
setlocal enabledelayedexpansion

:: Ensure the script runs in its own directory even if run as Administrator
cd /d "%~dp0"

title OBS Config Helper Server
echo Starting OBS Config Helper...

:: Check if Python is installed
python --version >nul 2>&1
if !errorlevel! neq 0 (
    echo Python was not found on your system.
    echo Downloading Python 3.11 installer automatically...
    curl -o python-installer.exe https://www.python.org/ftp/python/3.11.8/python-3.11.8-amd64.exe
    
    echo Installing Python silently... Please wait, this may take a minute and a UAC prompt may appear.
    start /wait python-installer.exe /quiet InstallAllUsers=0 PrependPath=1 Include_test=0
    
    echo Python installation complete.
    del python-installer.exe
    
    :: After install, PATH isn't updated in the current window, so we point directly to the default install location
    set "PYTHON_CMD=%USERPROFILE%\AppData\Local\Programs\Python\Python311\python.exe"
    if not exist "!PYTHON_CMD!" (
        echo Setup requires a quick refresh. Please close this window and double-click start.bat again!
        pause
        exit /b 0
    )
) else (
    set "PYTHON_CMD=python"
)

:: Check if virtual environment exists, if not create it
if not exist "venv" (
    echo Creating virtual environment...
    "!PYTHON_CMD!" -m venv venv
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
