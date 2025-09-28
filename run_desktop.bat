@echo off
REM PiSonicRod Enhanced - Windows Desktop Launcher
REM Launcher script for Windows with automatic environment setup

echo Starting PiSonicRod Enhanced for Windows...
echo =============================================

REM Get the directory where this batch file is located
set SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%"

REM Check if Python is available
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH!
    echo.
    echo Please install Python 3.10+ from https://python.org
    echo Make sure to check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)

REM Check Python version
for /f "tokens=2" %%a in ('python --version 2^>^&1') do set PYTHON_VERSION=%%a
echo Detected Python version: %PYTHON_VERSION%

REM Check if it's Python 3.10+
python -c "import sys; exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
    echo WARNING: Python 3.10+ is recommended for best compatibility.
    echo Current version: %PYTHON_VERSION%
    echo You can continue, but some features may not work properly.
    echo.
)

REM Check if virtual environment exists
if not exist "venv\" (
    echo Creating virtual environment...
    python -m venv venv
    if errorlevel 1 (
        echo ERROR: Failed to create virtual environment!
        echo Please ensure Python was installed correctly.
        pause
        exit /b 1
    )
)

REM Activate virtual environment
echo Activating virtual environment...
call venv\Scripts\activate.bat

REM Check if requirements are installed
if not exist "venv\Lib\site-packages\numpy\__init__.py" (
    echo Installing Python dependencies...
    echo This may take a few minutes...
    
    REM Update pip first
    python -m pip install --upgrade pip
    
    REM Install requirements
    pip install -r requirements.txt
    
    if errorlevel 1 (
        echo ERROR: Failed to install Python dependencies!
        echo Please check your internet connection and try again.
        echo.
        echo You can also install manually:
        echo   venv\Scripts\activate.bat
        echo   pip install -r requirements.txt
        echo.
        pause
        exit /b 1
    )
)

REM Set environment variables for better Windows performance
set QT_SCALE_FACTOR=1.0
set QT_AUTO_SCREEN_SCALE_FACTOR=0

REM Detect screen resolution for optimal display mode
for /f "tokens=2 delims=x" %%a in ('wmic desktopmonitor get screenwidth /value 2^>nul ^| find "="') do set SCREEN_WIDTH=%%a
for /f "tokens=2 delims=x" %%a in ('wmic desktopmonitor get screenheight /value 2^>nul ^| find "="') do set SCREEN_HEIGHT=%%a

if "%SCREEN_WIDTH%"=="800" if "%SCREEN_HEIGHT%"=="480" (
    echo Detected 800x480 display - using fullscreen mode
    set FULLSCREEN_ARG=--fullscreen
) else (
    echo Using windowed mode ^(add --fullscreen to override^)
    set FULLSCREEN_ARG=--windowed
)

REM Create runs directory if it doesn't exist
if not exist "runs" mkdir runs

echo.
echo Launching PiSonicRod Enhanced...
echo Press Ctrl+C to stop the application
echo.

REM Launch the application
python app.py %FULLSCREEN_ARG% %*

set EXIT_CODE=%ERRORLEVEL%

if %EXIT_CODE%==0 (
    echo.
    echo PiSonicRod Enhanced closed successfully.
) else (
    echo.
    echo PiSonicRod Enhanced exited with error code: %EXIT_CODE%
    echo Check pisonicrod.log for details.
)

REM Deactivate virtual environment
call venv\Scripts\deactivate.bat

if %EXIT_CODE% neq 0 (
    echo.
    pause
)

exit /b %EXIT_CODE%