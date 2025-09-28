#!/bin/bash
# PiSonicRod Enhanced - Raspberry Pi Launcher
# Launcher script for Raspberry Pi with automatic environment setup

echo "Starting PiSonicRod Enhanced for Raspberry Pi..."
echo "=============================================="

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" &> /dev/null && pwd)"
cd "$SCRIPT_DIR"

# Check if Python 3 is available
if ! command -v python3 &> /dev/null; then
    echo "ERROR: Python 3 is not installed!"
    echo "Please install Python 3:"
    echo "  sudo apt update"
    echo "  sudo apt install python3 python3-pip python3-venv"
    exit 1
fi

# Check Python version
PYTHON_VERSION=$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')
REQUIRED_VERSION="3.10"

if ! python3 -c "import sys; exit(0 if sys.version_info >= (3, 10) else 1)"; then
    echo "WARNING: Python version $PYTHON_VERSION detected."
    echo "Python 3.10+ is recommended for best compatibility."
    echo "You can continue, but some features may not work properly."
    echo ""
fi

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
    if [ $? -ne 0 ]; then
        echo "ERROR: Failed to create virtual environment!"
        echo "Please ensure python3-venv is installed:"
        echo "  sudo apt install python3-venv"
        exit 1
    fi
fi

# Activate virtual environment
echo "Activating virtual environment..."
source venv/bin/activate

# Check if requirements are installed
if [ ! -f "venv/lib/python*/site-packages/numpy/__init__.py" ]; then
    echo "Installing Python dependencies..."
    echo "This may take a few minutes on Raspberry Pi..."
    
    # Update pip first
    pip install --upgrade pip
    
    # Install requirements
    pip install -r requirements.txt
    
    if [ $? -ne 0 ]; then
        echo "ERROR: Failed to install Python dependencies!"
        echo "Please check your internet connection and try again."
        echo "You can also install manually:"
        echo "  source venv/bin/activate"
        echo "  pip install -r requirements.txt"
        exit 1
    fi
fi

# Check for system dependencies
echo "Checking system dependencies..."

# Check for PyQt5 system packages
if ! python3 -c "from PyQt5 import QtCore" 2>/dev/null; then
    echo "WARNING: PyQt5 system packages not found."
    echo "Installing PyQt5 system dependencies..."
    sudo apt update
    sudo apt install -y python3-pyqt5 libatlas-base-dev
fi

# Set environment variables for better Raspberry Pi performance
export QT_SCALE_FACTOR=1.0
export QT_AUTO_SCREEN_SCALE_FACTOR=0

# Detect if we're running on a 3.5" display
DISPLAY_SIZE=$(tvservice -s 2>/dev/null | grep -o '[0-9]*x[0-9]*' | head -1)
if [[ "$DISPLAY_SIZE" == "480x320" ]] || [[ "$DISPLAY_SIZE" == "320x480" ]]; then
    echo "Detected 3.5\" display - using fullscreen mode"
    FULLSCREEN_ARG="--fullscreen"
else
    echo "Using windowed mode (add --fullscreen to override)"
    FULLSCREEN_ARG="--windowed"
fi

# Check if GUI is available
if [ -z "$DISPLAY" ] && [ -z "$WAYLAND_DISPLAY" ]; then
    echo "WARNING: No display detected - running in headless mode"
    echo "GUI features will not be available"
fi

# Create runs directory if it doesn't exist
mkdir -p runs

echo ""
echo "Launching PiSonicRod Enhanced..."
echo "Press Ctrl+C to stop the application"
echo ""

# Launch the application
python app.py $FULLSCREEN_ARG "$@"

EXIT_CODE=$?

if [ $EXIT_CODE -eq 0 ]; then
    echo ""
    echo "PiSonicRod Enhanced closed successfully."
else
    echo ""
    echo "PiSonicRod Enhanced exited with error code: $EXIT_CODE"
    echo "Check pisonicrod.log for details."
fi

# Deactivate virtual environment
deactivate

exit $EXIT_CODE