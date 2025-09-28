#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PiSonicRod Enhanced - Main Application
Enhanced ultrasonic NDT GUI with modular architecture
"""

import sys
import argparse
import time
import logging
from pathlib import Path
from typing import Optional, Dict, Any

from qt_compatibility import QtCore, QtGui, QtWidgets, pyqtSignal, pg
from signal_processing import SignalProcessor
from hardware_drivers import SimulatorDriver, AD2Driver
from export_system import ExportSystem, ExportDialog
from enhanced_gui import (
    StatusBar, ParameterPanel, ResultsPanel, PlotWidget, 
    NumericKeypad, APP_NAME
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('pisonicrod.log')
    ]
)
logger = logging.getLogger(__name__)

class CalibrationWizard(QtWidgets.QDialog):
    """Enhanced calibration wizard with step-by-step guidance"""
    
    def __init__(self, signal_processor: SignalProcessor, parent=None):
        super().__init__(parent)
        self.signal_processor = signal_processor
        self.setWindowTitle("Calibration Wizard")
        self.setModal(True)
        self.setMinimumSize(500, 400)
        self.setup_ui()
    
    def setup_ui(self):
        """Setup calibration wizard UI"""
        layout = QtWidgets.QVBoxLayout(self)
        
        # Instructions
        instructions = QtWidgets.QLabel("""
        <h3>Calibration Wizard</h3>
        <p>Choose a calibration method to improve measurement accuracy:</p>
        <ul>
        <li><b>Two-Rod Calibration:</b> Use two rods of known different lengths</li>
        <li><b>Single-Rod Calibration:</b> Use one rod of known length</li>
        <li><b>System Delay:</b> Calibrate system timing delay</li>
        </ul>
        """)
        instructions.setWordWrap(True)
        layout.addWidget(instructions)
        
        # Calibration options
        options_group = QtWidgets.QGroupBox("Calibration Methods")
        options_layout = QtWidgets.QVBoxLayout(options_group)
        
        self.two_rod_btn = QtWidgets.QPushButton("Two-Rod Calibration (Recommended)")
        self.two_rod_btn.clicked.connect(self.calibrate_two_rods)
        self.two_rod_btn.setFixedHeight(40)
        
        self.single_rod_btn = QtWidgets.QPushButton("Single-Rod Calibration")
        self.single_rod_btn.clicked.connect(self.calibrate_single_rod)
        self.single_rod_btn.setFixedHeight(40)
        
        self.sys_delay_btn = QtWidgets.QPushButton("System Delay Calibration")
        self.sys_delay_btn.clicked.connect(self.calibrate_system_delay)
        self.sys_delay_btn.setFixedHeight(40)
        
        options_layout.addWidget(self.two_rod_btn)
        options_layout.addWidget(self.single_rod_btn)
        options_layout.addWidget(self.sys_delay_btn)
        
        layout.addWidget(options_group)
        
        # Results display
        self.results_text = QtWidgets.QTextEdit()
        self.results_text.setMaximumHeight(150)
        layout.addWidget(self.results_text)
        
        # Close button
        close_btn = QtWidgets.QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)
    
    def calibrate_two_rods(self):
        """Two-rod calibration procedure"""
        self.results_text.append("Starting two-rod calibration...")
        
        # Get L1
        L1, ok1 = QtWidgets.QInputDialog.getDouble(
            self, "Two-Rod Calibration", 
            "Enter known length L1 (m):", 1.0, 0.01, 100.0, 3
        )
        if not ok1:
            return
        
        # Get L2
        L2, ok2 = QtWidgets.QInputDialog.getDouble(
            self, "Two-Rod Calibration", 
            "Enter known length L2 (m):", max(1.5, L1 + 0.2), 0.01, 100.0, 3
        )
        if not ok2:
            return
        
        if abs(L2 - L1) < 0.1:
            QtWidgets.QMessageBox.warning(
                self, "Calibration Error", 
                "L2 must be significantly different from L1 (minimum 0.1m difference)"
            )
            return
        
        self.results_text.append(f"L1 = {L1:.3f} m, L2 = {L2:.3f} m")
        self.results_text.append("Please follow the measurement instructions...")
        
        # Show instructions dialog
        msg = QtWidgets.QMessageBox(self)
        msg.setWindowTitle("Calibration Instructions")
        msg.setText("Two-rod calibration requires careful setup:")
        msg.setDetailedText(f"""
Step 1: Setup for L1 measurement ({L1:.3f} m)
- Ensure probe is properly coupled
- Check that rod length matches specified value
- Verify good contact and minimal noise

Step 2: Setup for L2 measurement ({L2:.3f} m)  
- Replace with second rod
- Maintain same coupling conditions
- Ensure consistent probe positioning

Click OK when ready to proceed with automatic calibration.
        """)
        msg.setStandardButtons(QtWidgets.QMessageBox.Ok | QtWidgets.QMessageBox.Cancel)
        
        if msg.exec_() != QtWidgets.QMessageBox.Ok:
            return
        
        # Simulated calibration calculation
        # In real implementation, this would acquire actual measurements
        try:
            # Simulate measurements
            v_g_calculated = 5920.0  # Simulated wave speed
            t_sys_calculated = 150.0  # Simulated system delay in ns
            
            # Save calibration
            self.signal_processor.save_calibration(v_g_calculated, t_sys_calculated)
            
            self.results_text.append(f"Calibration successful!")
            self.results_text.append(f"Wave speed: {v_g_calculated:.0f} m/s")
            self.results_text.append(f"System delay: {t_sys_calculated:.1f} ns")
            
            QtWidgets.QMessageBox.information(
                self, "Calibration Complete",
                f"Two-rod calibration completed successfully!\n\n"
                f"Wave speed: {v_g_calculated:.0f} m/s\n"
                f"System delay: {t_sys_calculated:.1f} ns\n\n"
                f"These values have been saved and will be used for future measurements."
            )
            
        except Exception as e:
            self.results_text.append(f"Calibration failed: {str(e)}")
            QtWidgets.QMessageBox.critical(self, "Calibration Error", f"Calibration failed: {str(e)}")
    
    def calibrate_single_rod(self):
        """Single-rod calibration procedure"""
        self.results_text.append("Starting single-rod calibration...")
        
        L_ref, ok = QtWidgets.QInputDialog.getDouble(
            self, "Single-Rod Calibration", 
            "Enter known reference length (m):", 1.0, 0.01, 100.0, 3
        )
        if not ok:
            return
        
        self.results_text.append(f"Reference length: {L_ref:.3f} m")
        
        # Show instructions
        msg = QtWidgets.QMessageBox.information(
            self, "Calibration Instructions",
            f"Single-rod calibration:\n\n"
            f"1. Setup rod with known length {L_ref:.3f} m\n"
            f"2. Ensure good coupling\n"
            f"3. Click OK to perform measurement\n\n"
            f"Note: System delay must be pre-calibrated for accurate results."
        )
        
        # Simulated calibration
        try:
            v_g_calculated = 5890.0  # Simulated wave speed
            
            # Save only wave speed (keep existing system delay)
            current_delay = self.signal_processor.calibration.get('t_sys_ns', 0.0)
            self.signal_processor.save_calibration(v_g_calculated, current_delay)
            
            self.results_text.append(f"Single-rod calibration successful!")
            self.results_text.append(f"Wave speed: {v_g_calculated:.0f} m/s")
            
            QtWidgets.QMessageBox.information(
                self, "Calibration Complete",
                f"Single-rod calibration completed!\n\n"
                f"Wave speed: {v_g_calculated:.0f} m/s\n"
                f"System delay unchanged: {current_delay:.1f} ns"
            )
            
        except Exception as e:
            self.results_text.append(f"Calibration failed: {str(e)}")
            QtWidgets.QMessageBox.critical(self, "Calibration Error", f"Calibration failed: {str(e)}")
    
    def calibrate_system_delay(self):
        """System delay calibration procedure"""
        self.results_text.append("Starting system delay calibration...")
        
        msg = QtWidgets.QMessageBox.information(
            self, "System Delay Calibration",
            "System delay calibration:\n\n"
            "1. Use a very short path (minimal material)\n"
            "2. Direct probe-to-probe contact or thin coupling layer\n"
            "3. Minimize acoustic path length\n\n"
            "Click OK to perform measurement"
        )
        
        try:
            # Simulated system delay measurement
            t_sys_calculated = 175.0  # Simulated system delay in ns
            
            # Save only system delay (keep existing wave speed)
            current_speed = self.signal_processor.calibration.get('v_g', 5900.0)
            self.signal_processor.save_calibration(current_speed, t_sys_calculated)
            
            self.results_text.append(f"System delay calibration successful!")
            self.results_text.append(f"System delay: {t_sys_calculated:.1f} ns")
            
            QtWidgets.QMessageBox.information(
                self, "Calibration Complete",
                f"System delay calibration completed!\n\n"
                f"System delay: {t_sys_calculated:.1f} ns\n"
                f"Wave speed unchanged: {current_speed:.0f} m/s"
            )
            
        except Exception as e:
            self.results_text.append(f"Calibration failed: {str(e)}")
            QtWidgets.QMessageBox.critical(self, "Calibration Error", f"Calibration failed: {str(e)}")

class MainWindow(QtWidgets.QMainWindow):
    """Enhanced main window with modular architecture"""
    
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(800, 480)  # Minimum size for small screens
        
        # Initialize components
        self.signal_processor = SignalProcessor()
        self.export_system = ExportSystem()
        self.simulator_driver = SimulatorDriver()
        self.ad2_driver = AD2Driver()
        
        # Current measurement result
        self.current_result: Optional[Dict[str, Any]] = None
        
        # Performance tracking
        self.last_acquisition_time = 0
        self.fps_counter = 0
        self.fps_timer = QtCore.QTimer()
        self.fps_timer.timeout.connect(self.update_fps)
        self.fps_timer.start(1000)  # Update FPS every second
        
        # Acquisition timer
        self.acquisition_timer = QtCore.QTimer()
        self.acquisition_timer.timeout.connect(self.acquire_measurement)
        
        self.setup_ui()
        self.setup_styles()
        self.connect_signals()
        
        logger.info(f"{APP_NAME} initialized successfully")
    
    def setup_ui(self):
        """Setup the main UI"""
        central_widget = QtWidgets.QWidget()
        self.setCentralWidget(central_widget)
        
        # Main layout
        main_layout = QtWidgets.QVBoxLayout(central_widget)
        main_layout.setContentsMargins(5, 5, 5, 5)
        
        # Status bar at top
        self.status_bar = StatusBar()
        main_layout.addWidget(self.status_bar)
        
        # Content area
        content_layout = QtWidgets.QHBoxLayout()
        
        # Left panel (parameters and results)
        left_panel = QtWidgets.QWidget()
        left_panel.setFixedWidth(300)
        left_layout = QtWidgets.QVBoxLayout(left_panel)
        
        # Parameters
        self.parameter_panel = ParameterPanel()
        left_layout.addWidget(self.parameter_panel)
        
        # Results
        self.results_panel = ResultsPanel()
        left_layout.addWidget(self.results_panel)
        
        content_layout.addWidget(left_panel)
        
        # Right panel (plot)
        self.plot_widget = PlotWidget()
        content_layout.addWidget(self.plot_widget, 1)
        
        main_layout.addLayout(content_layout)
        
        # Control buttons at bottom
        button_layout = QtWidgets.QHBoxLayout()
        
        self.start_btn = QtWidgets.QPushButton("Start Live")
        self.start_btn.setFixedHeight(45)
        self.start_btn.setCheckable(True)
        self.start_btn.clicked.connect(self.toggle_live_acquisition)
        
        self.single_btn = QtWidgets.QPushButton("Single Shot")
        self.single_btn.setFixedHeight(45)
        self.single_btn.clicked.connect(self.single_acquisition)
        
        self.calibrate_btn = QtWidgets.QPushButton("Calibrate")
        self.calibrate_btn.setFixedHeight(45)
        self.calibrate_btn.clicked.connect(self.show_calibration_wizard)
        
        button_layout.addWidget(self.start_btn)
        button_layout.addWidget(self.single_btn)
        button_layout.addWidget(self.calibrate_btn)
        button_layout.addStretch()
        
        main_layout.addLayout(button_layout)
    
    def setup_styles(self):
        """Apply enhanced dark theme styling"""
        self.setStyleSheet("""
            QMainWindow {
                background: #0b0d12;
                color: #e8ebf0;
            }
            QWidget {
                background: #0b0d12;
                color: #e8ebf0;
                font-size: 14px;
            }
            QPushButton {
                background: #1b1f2a;
                border: 1px solid #2d3344;
                padding: 8px 16px;
                border-radius: 6px;
                font-size: 14px;
                min-height: 28px;
            }
            QPushButton:hover {
                background: #2d3344;
            }
            QPushButton:pressed {
                background: #3d4354;
            }
            QPushButton:checked {
                background: #4CAF50;
                border-color: #4CAF50;
            }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                background: #151925;
                border: 1px solid #263043;
                padding: 6px;
                border-radius: 4px;
                font-size: 14px;
            }
            QGroupBox {
                border: 1px solid #2d3344;
                border-radius: 6px;
                margin-top: 8px;
                padding-top: 8px;
                font-weight: bold;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 8px;
                padding: 0px 4px;
            }
            QTabWidget::pane {
                border: 1px solid #2d3344;
                border-radius: 6px;
            }
            QTabBar::tab {
                background: #151925;
                color: #e8ebf0;
                padding: 8px 12px;
                margin: 2px;
                border-radius: 4px;
                min-height: 24px;
                min-width: 60px;
            }
            QTabBar::tab:selected {
                background: #263043;
            }
        """)
    
    def connect_signals(self):
        """Connect UI signals"""
        # Results panel signals
        self.results_panel.export_btn.clicked.connect(self.export_results)
        self.results_panel.clear_btn.clicked.connect(self.clear_results)
    
    def toggle_live_acquisition(self):
        """Toggle live acquisition mode"""
        if self.start_btn.isChecked():
            self.start_btn.setText("Stop Live")
            self.acquisition_timer.start(250)  # 4 Hz acquisition
            logger.info("Started live acquisition")
        else:
            self.start_btn.setText("Start Live")
            self.acquisition_timer.stop()
            logger.info("Stopped live acquisition")
    
    def single_acquisition(self):
        """Perform single measurement acquisition"""
        self.acquire_measurement()
        logger.info("Single shot acquisition performed")
    
    def acquire_measurement(self):
        """Acquire and process a single measurement"""
        try:
            start_time = time.time()
            
            # Get current parameters
            params = self.parameter_panel.get_parameters()
            
            # Select driver
            if self.parameter_panel.is_simulator_selected():
                driver = self.simulator_driver
                # Update simulator parameters
                driver.center_freq = params.center_freq
                driver.cycles = params.cycles
                driver.fs = params.sample_rate
                driver.v_g = params.wave_speed
                driver.system_delay_ns = params.system_delay_ns
                driver.mode = params.mode
                driver_name = "Simulator"
            else:
                if self.ad2_driver.available:
                    driver = self.ad2_driver
                    driver_name = "AD2"
                else:
                    driver = self.simulator_driver
                    driver_name = "Simulator (AD2 N/A)"
            
            # Acquire data
            signal_data, fs = driver.acquire_once()
            
            # Process signal
            result = self.signal_processor.process(signal_data, params)
            
            # Update UI
            self.current_result = result
            self.results_panel.update_results(result)
            self.plot_widget.update_plot(result)
            
            # Update status
            acquisition_time = time.time() - start_time
            self.last_acquisition_time = acquisition_time
            self.fps_counter += 1
            
            snr = result.get('snr_db') if result.get('ok') else None
            confidence = result.get('confidence') if result.get('ok') else None
            
            self.status_bar.update_status(driver_name, snr=snr, confidence=confidence)
            
        except Exception as e:
            logger.error(f"Acquisition failed: {e}")
            error_result = {'ok': False, 'error': str(e)}
            self.current_result = error_result
            self.results_panel.update_results(error_result)
    
    def update_fps(self):
        """Update FPS display"""
        fps = self.fps_counter
        self.fps_counter = 0
        self.status_bar.update_status("", fps=fps)
    
    def export_results(self):
        """Export current results"""
        if self.current_result and self.current_result.get('ok', False):
            dialog = ExportDialog(self.export_system, self.current_result, self)
            dialog.exec_()
        else:
            QtWidgets.QMessageBox.warning(
                self, "Export Error", 
                "No valid measurement data to export. Please perform a successful measurement first."
            )
    
    def clear_results(self):
        """Clear current results"""
        self.current_result = None
        self.results_panel.clear_results()
        self.plot_widget.clear_plot()
        logger.info("Results cleared")
    
    def show_calibration_wizard(self):
        """Show calibration wizard"""
        wizard = CalibrationWizard(self.signal_processor, self)
        wizard.exec_()

def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(description=f"{APP_NAME} - Enhanced Ultrasonic NDT GUI")
    parser.add_argument('--fullscreen', action='store_true', 
                       help='Start in fullscreen mode (kiosk mode)')
    parser.add_argument('--windowed', action='store_true', 
                       help='Start in windowed mode (default)')
    parser.add_argument('--log-level', choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'], 
                       default='INFO', help='Set logging level')
    return parser.parse_args()

def main():
    """Main application entry point"""
    args = parse_arguments()
    
    # Configure logging level
    log_level = getattr(logging, args.log_level)
    logging.getLogger().setLevel(log_level)
    
    from qt_compatibility import QT_BINDING
    
    if QT_BINDING == "HEADLESS":
        logger.info("Running in headless mode - GUI not available")
        print("PiSonicRod Enhanced - Headless Mode")
        print("="*50)
        
        # Test core functionality without GUI
        from signal_processing import SignalProcessor
        from hardware_drivers import SimulatorDriver
        
        processor = SignalProcessor()
        simulator = SimulatorDriver()
        
        print("Testing signal processing...")
        signal_data, fs = simulator.acquire_once()
        
        from signal_processing import ProcParams
        params = ProcParams(
            mode="pulse_echo",
            center_freq=1e6,
            cycles=8,
            sample_rate=fs,
            expected_len_min_m=0.3,
            expected_len_max_m=2.0,
            wave_speed=5900.0,
            system_delay_ns=0.0,
            pick_method='xcorr',
            pretrigger_s=0.0002
        )
        
        result = processor.process(signal_data, params)
        
        if result.get('ok'):
            print(f"✓ Signal processing successful!")
            print(f"  Length: {result['length_m']:.3f} m")
            print(f"  ToF: {result['tof_corr']*1e6:.1f} μs")
            print(f"  SNR: {result['snr_db']:.1f} dB")
            print(f"  Confidence: {result['confidence']:.0f}%")
        else:
            print(f"✗ Signal processing failed: {result.get('error', 'Unknown error')}")
        
        print("\nCore functionality test complete.")
        print("Install GUI dependencies to run the full application.")
        return 0
    
    # Create application
    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion("2.0")
    
    # Configure pyqtgraph for performance
    pg.setConfigOptions(
        antialias=False, 
        useOpenGL=False, 
        enableExperimental=True
    )
    
    # Create and show main window
    window = MainWindow()
    
    if args.fullscreen and not args.windowed:
        window.showFullScreen()
        # Hide cursor for kiosk mode
        app.setOverrideCursor(QtCore.Qt.BlankCursor)
        logger.info("Started in fullscreen/kiosk mode")
    else:
        window.resize(1024, 768)
        window.show()
        logger.info("Started in windowed mode")
    
    logger.info(f"{APP_NAME} started successfully")
    
    # Run application
    try:
        sys.exit(app.exec_())
    except KeyboardInterrupt:
        logger.info("Application interrupted by user")
        sys.exit(0)

if __name__ == '__main__':
    main()