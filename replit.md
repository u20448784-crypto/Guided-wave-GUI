# PiSonicRod Enhanced

## Overview

PiSonicRod Enhanced is a professional-grade desktop application for ultrasonic non-destructive testing (NDT) designed for cross-platform compatibility. The application runs on both Raspberry Pi 4 (with Raspberry Pi OS) and Windows 10/11, featuring a touch-friendly interface optimized for small screens (800×480 displays). It provides real-time signal processing, hardware driver support, comprehensive calibration workflows, and multi-format data export capabilities for industrial NDT applications.

## User Preferences

Preferred communication style: Simple, everyday language.

## System Architecture

### GUI Framework Architecture
The application uses a dual Qt binding strategy with automatic fallback from PySide6 to PyQt5 for maximum compatibility. The GUI is modular with separate components for status display, parameter input, results visualization, and plotting. A custom numeric keypad provides touch-friendly input for small screen devices.

### Signal Processing Engine
Built around a dedicated SignalProcessor class that handles real-time DSP operations including detrending, band-pass filtering using windowed sinc FIR filters, envelope detection via Hilbert transform, and correlation-based time-of-flight (ToF) picking. The system supports both pulse-echo and pitch-catch measurement modes with sub-sample parabolic peak refinement for enhanced accuracy.

### Hardware Driver System
Implements a modular driver architecture with a BaseDriver abstract class. Currently includes a comprehensive SimulatorDriver for testing and development, with placeholder integration for Analogue Discovery 2 (AD2) hardware. The simulator generates realistic ultrasonic pulse-echo signals with configurable parameters for rod length, material properties, and noise characteristics.

### Calibration System
Features a step-by-step calibration wizard supporting three calibration modes: two-rod fitting (linear velocity calibration), single-rod calibration, and system delay calibration. Calibration data is persisted in JSON format for session consistency.

### Data Export Architecture
Comprehensive export system supporting multiple formats (CSV, JSON, Excel, PNG) with automatic USB device detection for portable data transfer. The system organizes data in timestamped run directories and provides both local storage and removable media export options.

### Cross-Platform Compatibility
Handles platform-specific differences through conditional imports and environment detection. Includes headless operation support and automatic display configuration for various deployment scenarios.

## External Dependencies

### Core GUI Libraries
- **PySide6/PyQt5**: Primary GUI framework with automatic fallback mechanism
- **pyqtgraph**: Real-time plotting and data visualization
- **numpy**: Core numerical computing and signal processing
- **scipy**: Advanced signal processing functions (optional, with fallback implementations)

### Data Processing and Export
- **pandas**: Data manipulation and Excel export functionality
- **openpyxl**: Excel file format support
- **xlsxwriter**: Enhanced Excel export capabilities

### System Integration
- **psutil**: System monitoring and USB device detection for cross-platform hardware interaction

### Development and Optional Dependencies
- **typing-extensions**: Enhanced type hints for better code maintainability
- **matplotlib**: Additional plotting capabilities for data export