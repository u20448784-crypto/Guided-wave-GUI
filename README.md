# PiSonicRod Enhanced

**Enhanced Ultrasonic NDT GUI for Raspberry Pi and Windows**

A professional-grade desktop application for ultrasonic non-destructive testing (NDT) with modular architecture, cross-platform compatibility, and comprehensive data export capabilities.

## Features

- **Cross-Platform Compatibility**: Runs on Raspberry Pi 4 (Raspberry Pi OS) and Windows 10/11
- **Small-Screen Optimized**: Touch-friendly interface designed for 800×480 displays (3.5" LCD compatible)
- **Dual GUI Support**: Automatic fallback from PySide6 to PyQt5 
- **Advanced Signal Processing**: Real-time DSP with band-pass filtering, envelope detection, and correlation-based ToF picking
- **Hardware Drivers**: Simulator driver and AD2 (Analogue Discovery 2) integration ready
- **Calibration Wizard**: Step-by-step guidance for two-rod, single-rod, and system delay calibration
- **Comprehensive Export**: Save results to local storage or USB drives in CSV, JSON, Excel, and PNG formats
- **Professional UI**: Dark theme with touch-friendly controls and real-time visualization

## System Requirements

### Raspberry Pi 4
- Raspberry Pi OS (32-bit or 64-bit)
- Python 3.10 or newer
- 3.5" LCD touchscreen (optional, supports larger displays)
- USB port for data export

### Windows 10/11
- Windows 10 version 1909 or newer
- Python 3.10 or newer
- Visual C++ Redistributable (usually pre-installed)

## Installation

### Raspberry Pi Installation

1. **Update system packages:**
   ```bash
   sudo apt update && sudo apt upgrade -y
   sudo apt install -y python3-pyqt5 python3-pip python3-venv libatlas-base-dev
   ```

2. **Clone/download project:**
   ```bash
   # If using git:
   git clone <repository-url> PiSonicRod
   cd PiSonicRod
   
   # Or extract from zip file to PiSonicRod directory
   ```

3. **Create virtual environment:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

4. **Install Python dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

5. **Run the application:**
   ```bash
   python app.py --windowed
   # Or for fullscreen mode:
   python app.py --fullscreen
   ```

### Windows Installation

1. **Install Python 3.10+:**
   - Download from https://python.org
   - **Important**: Check "Add Python to PATH" during installation

2. **Open Command Prompt (cmd) and navigate to project directory:**
   ```cmd
   cd C:\\path\\to\\PiSonicRod
   ```

3. **Create virtual environment:**
   ```cmd
   python -m venv venv
   venv\\Scripts\\activate
   ```

4. **Install dependencies:**
   ```cmd
   pip install -r requirements.txt
   ```

5. **Run the application:**
   ```cmd
   python app.py --windowed
   # Or for fullscreen mode:
   python app.py --fullscreen
   ```

## Quick Start Launchers

### Raspberry Pi
Use the provided launcher script:
```bash
chmod +x run_pi.sh
./run_pi.sh
```

### Windows
Double-click the provided launcher:
```
run_desktop.bat
```

## LCD Setup Notes for Raspberry Pi

For 3.5" SPI touchscreens:

1. **Enable SPI and configure display:**
   ```bash
   sudo raspi-config
   # Navigate to Interface Options > SPI > Enable
   ```

2. **Add to `/boot/config.txt`:**
   ```
   dtparam=spi=on
   dtoverlay=ads7846,cs=1,penirq=25,penirq_pull=2,speed=50000,keep_vref_on=0,swapxy=0,pmax=255,xohms=150,xmin=200,xmax=3900,ymin=200,ymax=3900
   ```

3. **Calibrate touchscreen:**
   ```bash
   sudo apt install xinput-calibrator
   xinput_calibrator
   ```

## Usage Guide

### Basic Operation

1. **Start Application**: Use launchers or run `python app.py --windowed`
2. **Select Mode**: Choose Pulse-Echo or Pitch-Catch measurement mode
3. **Set Parameters**: Configure excitation frequency, cycles, sample rate, and material properties
4. **Calibrate** (Recommended): Use the Calibration Wizard for accurate measurements
5. **Measure**: Click "Single Shot" for one measurement or "Start Live" for continuous acquisition
6. **Export Results**: Save measurements to local storage or USB drives

### Calibration Process

1. **Two-Rod Calibration (Recommended):**
   - Requires two rods of known, different lengths
   - Automatically calculates wave speed and system delay
   - Most accurate method

2. **Single-Rod Calibration:**
   - Uses one rod of known length
   - Calculates wave speed only
   - Requires pre-calibrated system delay

3. **System Delay Calibration:**
   - Measures timing delays in the system
   - Use minimal acoustic path or direct probe contact

### Data Export

- **Local Storage**: Saves to `runs/` directory in project folder
- **USB Export**: Automatically detects connected USB drives
- **Multiple Formats**: CSV (recommended), JSON, Excel (.xlsx)
- **Batch Export**: Export multiple measurements at once

## Measurement Modes

### Pulse-Echo Mode
- Single probe transmits and receives
- Measures round-trip time through material
- Length = (Wave Speed × ToF) ÷ 2

### Pitch-Catch Mode
- Separate transmit and receive probes
- Measures one-way transmission time
- Length = Wave Speed × ToF

## Architecture & Next Steps

### Current Architecture

```
PiSonicRod Enhanced/
├── app.py                 # Main application entry point
├── qt_compatibility.py    # PySide6/PyQt5 compatibility layer
├── signal_processing.py   # DSP algorithms and processing
├── hardware_drivers.py    # Simulator and AD2 drivers
├── export_system.py       # Data export and USB detection
├── enhanced_gui.py        # GUI components and widgets
├── requirements.txt       # Python dependencies
├── run_pi.sh             # Raspberry Pi launcher
├── run_desktop.bat       # Windows launcher
└── README.md             # This file
```

### Adding Analogue Discovery 2 (AD2) Integration

The application is structured for easy AD2 integration:

1. **Locate AD2Driver class** in `hardware_drivers.py`
2. **Implement these methods:**
   - `initialize_hardware()`: Connect to AD2 device
   - `configure_acquisition()`: Set up sampling parameters  
   - `acquire_once()`: Capture data from AD2
   - `close()`: Clean up device connection

3. **Add dwf library support:**
   ```python
   import ctypes
   from ctypes import cdll, c_int, c_double, byref
   
   # Load Digilent Waveforms library
   dwf = cdll.LoadLibrary("dwf")  # Windows: "dwf.dll"
   ```

4. **Update GUI**: AD2 driver will automatically appear in hardware selection once `available = True`

### Development Roadmap

**Phase 1 - Current (Complete):**
- ✅ Modular architecture with type hints
- ✅ Cross-platform GUI compatibility
- ✅ Enhanced signal processing
- ✅ Comprehensive export system
- ✅ Calibration wizard
- ✅ Touch-optimized interface

**Phase 2 - Hardware Integration:**
- [ ] Complete AD2 driver implementation
- [ ] Hardware configuration UI
- [ ] Real-time hardware monitoring
- [ ] Multiple device support

**Phase 3 - Advanced Features:**
- [ ] Advanced signal analysis (frequency domain, spectrograms)
- [ ] Machine learning defect detection
- [ ] Cloud synchronization and remote access
- [ ] Multi-language support
- [ ] Plugin architecture for custom drivers

## Troubleshooting

### Common Issues

**"No Qt platform plugin" error:**
- Ensure GUI dependencies are installed
- Application will run in headless mode for core functionality testing

**USB device not detected:**
- Check USB permissions on Linux: `sudo usermod -a -G plugdev $USER`
- Restart application after connecting USB device

**Calibration failed:**
- Ensure good acoustic coupling
- Check probe positioning and contact
- Verify rod lengths are significantly different for two-rod calibration

**Poor signal quality:**
- Check probe coupling gel/contact
- Adjust excitation frequency to match material
- Increase gain or reduce noise sources

### Getting Help

For technical support:
1. Check logs in `pisonicrod.log`
2. Verify system requirements
3. Test with simulator mode first
4. Check hardware connections

## Technical Specifications

- **Sample Rates**: Up to 100 MS/s (hardware dependent)
- **Frequency Range**: 0.1 - 20 MHz
- **Length Range**: 0.01 - 50 meters
- **Signal Processing**: Real-time band-pass filtering, Hilbert transform, cross-correlation
- **Export Formats**: CSV, JSON, Excel (.xlsx), PNG plots
- **Calibration Accuracy**: Sub-sample peak refinement with parabolic interpolation

## License

This software is provided for educational and research purposes. Please ensure compliance with applicable regulations for commercial use.

---

**Version**: 2.0 Enhanced  
**Last Updated**: September 2025  
**Platform**: Cross-platform (Raspberry Pi, Windows)  
**Python**: 3.10+ required