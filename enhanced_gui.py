#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Enhanced GUI Module for PiSonicRod
Touch-friendly interface optimized for 800×480 displays
"""

import os
import time
import threading
import datetime as dt
from typing import Optional, Dict, Any
import numpy as np

from qt_compatibility import QtCore, QtGui, QtWidgets, pyqtSignal, pg, _is_deleted
from signal_processing import SignalProcessor, ProcParams
from hardware_drivers import SimulatorDriver, AD2Driver
from export_system import ExportSystem, ExportDialog

# Application constants
APP_NAME = "PiSonicRod Enhanced"

class NumericKeypad(QtWidgets.QDialog):
    """Touch-friendly numeric keypad for parameter input"""
    valueCommitted = pyqtSignal(float)
    
    def __init__(self, start_value: float = 0.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Numeric Input")
        self.setModal(True)
        self.setStyleSheet("""
            QDialog { background: #1a1d23; color: #e8ebf0; font-size: 18px; }
            QPushButton { 
                background: #2d3344; 
                border: 1px solid #3d4354; 
                padding: 12px; 
                border-radius: 8px; 
                font-size: 16px; 
                min-width: 50px;
                min-height: 50px;
            }
            QPushButton:pressed { background: #3d4354; }
            QLineEdit { 
                background: #151925; 
                border: 1px solid #263043; 
                padding: 8px; 
                border-radius: 6px; 
                font-size: 18px; 
            }
        """)
        
        self.setup_ui(start_value)
    
    def setup_ui(self, start_value: float):
        """Setup the keypad UI"""
        layout = QtWidgets.QVBoxLayout(self)
        
        # Display
        self.edit = QtWidgets.QLineEdit(self)
        self.edit.setAlignment(QtCore.Qt.AlignRight)
        self.edit.setText(f"{start_value}")
        self.edit.setFixedHeight(48)
        layout.addWidget(self.edit)
        
        # Keypad grid
        grid = QtWidgets.QGridLayout()
        buttons = [
            '7', '8', '9', '⌫',
            '4', '5', '6', 'C',
            '1', '2', '3', '±',
            '0', '.', 'E', 'OK',
        ]
        
        positions = [(i, j) for i in range(4) for j in range(4)]
        for (i, j), text in zip(positions, buttons):
            btn = QtWidgets.QPushButton(text)
            btn.setFixedSize(60, 60)
            btn.clicked.connect(lambda _, t=text: self._button_pressed(t))
            grid.addWidget(btn, i, j)
        
        layout.addLayout(grid)
        
        # Make dialog compact
        self.setFixedSize(280, 320)
    
    def _button_pressed(self, text: str):
        """Handle keypad button presses"""
        if text == 'OK':
            try:
                value = float(self.edit.text())
                self.valueCommitted.emit(value)
                self.accept()
            except ValueError:
                self.edit.setText("0")
        elif text == 'C':
            self.edit.clear()
        elif text == '⌫':
            self.edit.backspace()
        elif text == '±':
            current = self.edit.text()
            if current.startswith('-'):
                self.edit.setText(current[1:])
            else:
                self.edit.setText('-' + current)
        else:
            self.edit.insert(text)

class StatusBar(QtWidgets.QWidget):
    """Enhanced status bar with connection and performance info"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
    
    def setup_ui(self):
        """Setup status bar UI"""
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(5, 2, 5, 2)
        
        self.driver_label = QtWidgets.QLabel("Driver: Simulator")
        self.fps_label = QtWidgets.QLabel("FPS: --")
        self.snr_label = QtWidgets.QLabel("SNR: -- dB")
        self.confidence_label = QtWidgets.QLabel("Conf: --%")
        
        # Style labels
        for label in [self.driver_label, self.fps_label, self.snr_label, self.confidence_label]:
            label.setStyleSheet("color: #a0a3a7; font-size: 14px;")
        
        layout.addWidget(self.driver_label)
        layout.addStretch()
        layout.addWidget(self.fps_label)
        layout.addWidget(QtWidgets.QLabel("|"))
        layout.addWidget(self.snr_label)
        layout.addWidget(QtWidgets.QLabel("|"))
        layout.addWidget(self.confidence_label)
    
    def update_status(self, driver: str, fps: Optional[float] = None, 
                     snr: Optional[float] = None, confidence: Optional[float] = None):
        """Update status information"""
        self.driver_label.setText(f"Driver: {driver}")
        
        if fps is not None:
            self.fps_label.setText(f"FPS: {fps:.1f}")
        
        if snr is not None:
            self.snr_label.setText(f"SNR: {snr:.1f} dB")
        
        if confidence is not None:
            self.confidence_label.setText(f"Conf: {confidence:.0f}%")

class ParameterPanel(QtWidgets.QWidget):
    """Enhanced parameter control panel with touch-friendly controls"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
        self.setup_defaults()
    
    def setup_ui(self):
        """Setup parameter panel UI"""
        layout = QtWidgets.QVBoxLayout(self)
        
        # Mode selection
        mode_group = QtWidgets.QGroupBox("Measurement Mode")
        mode_layout = QtWidgets.QHBoxLayout(mode_group)
        
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItems(["Pulse-Echo", "Pitch-Catch"])
        self.mode_combo.setFixedHeight(40)
        mode_layout.addWidget(self.mode_combo)
        
        layout.addWidget(mode_group)
        
        # Excitation parameters
        excite_group = QtWidgets.QGroupBox("Excitation Parameters")
        excite_layout = QtWidgets.QGridLayout(excite_group)
        
        # Center frequency
        excite_layout.addWidget(QtWidgets.QLabel("Center Freq (MHz):"), 0, 0)
        self.freq_spin = QtWidgets.QDoubleSpinBox()
        self.freq_spin.setRange(0.1, 20.0)
        self.freq_spin.setDecimals(2)
        self.freq_spin.setSuffix(" MHz")
        self.freq_spin.setFixedHeight(36)
        excite_layout.addWidget(self.freq_spin, 0, 1)
        
        # Cycles
        excite_layout.addWidget(QtWidgets.QLabel("Cycles:"), 1, 0)
        self.cycles_spin = QtWidgets.QSpinBox()
        self.cycles_spin.setRange(1, 50)
        self.cycles_spin.setFixedHeight(36)
        excite_layout.addWidget(self.cycles_spin, 1, 1)
        
        # Sample rate
        excite_layout.addWidget(QtWidgets.QLabel("Sample Rate (MS/s):"), 2, 0)
        self.fs_spin = QtWidgets.QDoubleSpinBox()
        self.fs_spin.setRange(1, 100)
        self.fs_spin.setDecimals(1)
        self.fs_spin.setSuffix(" MS/s")
        self.fs_spin.setFixedHeight(36)
        excite_layout.addWidget(self.fs_spin, 2, 1)
        
        layout.addWidget(excite_group)
        
        # Material parameters
        material_group = QtWidgets.QGroupBox("Material Parameters")
        material_layout = QtWidgets.QGridLayout(material_group)
        
        # Wave speed
        material_layout.addWidget(QtWidgets.QLabel("Wave Speed (m/s):"), 0, 0)
        self.speed_spin = QtWidgets.QDoubleSpinBox()
        self.speed_spin.setRange(1000, 10000)
        self.speed_spin.setDecimals(0)
        self.speed_spin.setSuffix(" m/s")
        self.speed_spin.setFixedHeight(36)
        material_layout.addWidget(self.speed_spin, 0, 1)
        
        # Expected length range
        material_layout.addWidget(QtWidgets.QLabel("Length Min (m):"), 1, 0)
        self.len_min_spin = QtWidgets.QDoubleSpinBox()
        self.len_min_spin.setRange(0.01, 50.0)
        self.len_min_spin.setDecimals(3)
        self.len_min_spin.setSuffix(" m")
        self.len_min_spin.setFixedHeight(36)
        material_layout.addWidget(self.len_min_spin, 1, 1)
        
        material_layout.addWidget(QtWidgets.QLabel("Length Max (m):"), 2, 0)
        self.len_max_spin = QtWidgets.QDoubleSpinBox()
        self.len_max_spin.setRange(0.01, 50.0)
        self.len_max_spin.setDecimals(3)
        self.len_max_spin.setSuffix(" m")
        self.len_max_spin.setFixedHeight(36)
        material_layout.addWidget(self.len_max_spin, 2, 1)
        
        layout.addWidget(material_group)
        
        # System parameters
        system_group = QtWidgets.QGroupBox("System Parameters")
        system_layout = QtWidgets.QGridLayout(system_group)
        
        # System delay
        system_layout.addWidget(QtWidgets.QLabel("System Delay (ns):"), 0, 0)
        self.delay_spin = QtWidgets.QDoubleSpinBox()
        self.delay_spin.setRange(0, 10000)
        self.delay_spin.setDecimals(1)
        self.delay_spin.setSuffix(" ns")
        self.delay_spin.setFixedHeight(36)
        system_layout.addWidget(self.delay_spin, 0, 1)
        
        # Record length
        system_layout.addWidget(QtWidgets.QLabel("Record (ms):"), 1, 0)
        self.record_spin = QtWidgets.QDoubleSpinBox()
        self.record_spin.setRange(0.1, 20.0)
        self.record_spin.setDecimals(1)
        self.record_spin.setSuffix(" ms")
        self.record_spin.setFixedHeight(36)
        system_layout.addWidget(self.record_spin, 1, 1)
        
        layout.addWidget(system_group)
        
        # Driver selection
        driver_group = QtWidgets.QGroupBox("Hardware Driver")
        driver_layout = QtWidgets.QVBoxLayout(driver_group)
        
        self.driver_combo = QtWidgets.QComboBox()
        self.driver_combo.addItems(["Simulator", "AD2 (when available)"])
        self.driver_combo.setFixedHeight(40)
        driver_layout.addWidget(self.driver_combo)
        
        layout.addWidget(driver_group)
        
        layout.addStretch()
    
    def setup_defaults(self):
        """Set default parameter values"""
        self.freq_spin.setValue(1.0)  # 1 MHz
        self.cycles_spin.setValue(8)
        self.fs_spin.setValue(10.0)  # 10 MS/s
        self.speed_spin.setValue(5900)  # Steel longitudinal
        self.len_min_spin.setValue(0.3)
        self.len_max_spin.setValue(2.0)
        self.delay_spin.setValue(0.0)
        self.record_spin.setValue(2.0)
    
    def get_parameters(self) -> ProcParams:
        """Get current parameters as ProcParams object"""
        mode = "pulse_echo" if self.mode_combo.currentText() == "Pulse-Echo" else "pitch_catch"
        
        return ProcParams(
            mode=mode,
            center_freq=self.freq_spin.value() * 1e6,  # Convert MHz to Hz
            cycles=self.cycles_spin.value(),
            sample_rate=self.fs_spin.value() * 1e6,  # Convert MS/s to samples/s
            expected_len_min_m=self.len_min_spin.value(),
            expected_len_max_m=self.len_max_spin.value(),
            wave_speed=self.speed_spin.value(),
            system_delay_ns=self.delay_spin.value(),
            pick_method='xcorr',
            pretrigger_s=0.0002  # 200 μs pretrigger
        )
    
    def is_simulator_selected(self) -> bool:
        """Check if simulator driver is selected"""
        return self.driver_combo.currentText() == "Simulator"

class ResultsPanel(QtWidgets.QWidget):
    """Enhanced results display panel"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
    
    def setup_ui(self):
        """Setup results panel UI"""
        layout = QtWidgets.QVBoxLayout(self)
        
        # Main measurement result
        self.length_label = QtWidgets.QLabel("Length: -- m")
        self.length_label.setStyleSheet("""
            QLabel { 
                background: #1a1d23; 
                color: #4CAF50; 
                font-size: 32px; 
                font-weight: bold; 
                padding: 20px; 
                border: 2px solid #2d3344; 
                border-radius: 12px; 
                text-align: center; 
            }
        """)
        self.length_label.setAlignment(QtCore.Qt.AlignCenter)
        layout.addWidget(self.length_label)
        
        # Quality metrics
        metrics_group = QtWidgets.QGroupBox("Quality Metrics")
        metrics_layout = QtWidgets.QGridLayout(metrics_group)
        
        self.tof_label = QtWidgets.QLabel("ToF: -- μs")
        self.snr_label = QtWidgets.QLabel("SNR: -- dB")
        self.conf_label = QtWidgets.QLabel("Confidence: --%")
        self.peak_ratio_label = QtWidgets.QLabel("Peak Ratio: --")
        
        metrics_layout.addWidget(self.tof_label, 0, 0)
        metrics_layout.addWidget(self.snr_label, 0, 1)
        metrics_layout.addWidget(self.conf_label, 1, 0)
        metrics_layout.addWidget(self.peak_ratio_label, 1, 1)
        
        layout.addWidget(metrics_group)
        
        # Control buttons
        button_layout = QtWidgets.QHBoxLayout()
        
        self.export_btn = QtWidgets.QPushButton("Export Results")
        self.export_btn.setFixedHeight(40)
        self.export_btn.setEnabled(False)
        
        self.clear_btn = QtWidgets.QPushButton("Clear")
        self.clear_btn.setFixedHeight(40)
        
        button_layout.addWidget(self.export_btn)
        button_layout.addWidget(self.clear_btn)
        
        layout.addLayout(button_layout)
        layout.addStretch()
    
    def update_results(self, result: Dict[str, Any]):
        """Update results display"""
        if result.get('ok', False):
            length = result.get('length_m', 0)
            self.length_label.setText(f"Length: {length:.3f} m")
            self.length_label.setStyleSheet("""
                QLabel { 
                    background: #1a1d23; 
                    color: #4CAF50; 
                    font-size: 32px; 
                    font-weight: bold; 
                    padding: 20px; 
                    border: 2px solid #4CAF50; 
                    border-radius: 12px; 
                    text-align: center; 
                }
            """)
            
            tof_us = result.get('tof_corr', 0) * 1e6
            snr = result.get('snr_db', 0)
            conf = result.get('confidence', 0)
            peak_ratio = result.get('peak_ratio', 0)
            
            self.tof_label.setText(f"ToF: {tof_us:.1f} μs")
            self.snr_label.setText(f"SNR: {snr:.1f} dB")
            self.conf_label.setText(f"Confidence: {conf:.0f}%")
            self.peak_ratio_label.setText(f"Peak Ratio: {peak_ratio:.1f}")
            
            self.export_btn.setEnabled(True)
        else:
            error = result.get('error', 'Unknown error')
            self.length_label.setText(f"Error: {error}")
            self.length_label.setStyleSheet("""
                QLabel { 
                    background: #1a1d23; 
                    color: #f44336; 
                    font-size: 24px; 
                    font-weight: bold; 
                    padding: 20px; 
                    border: 2px solid #f44336; 
                    border-radius: 12px; 
                    text-align: center; 
                }
            """)
            
            self.tof_label.setText("ToF: -- μs")
            self.snr_label.setText("SNR: -- dB")
            self.conf_label.setText("Confidence: --%")
            self.peak_ratio_label.setText("Peak Ratio: --")
            
            self.export_btn.setEnabled(False)
    
    def clear_results(self):
        """Clear all results"""
        self.length_label.setText("Length: -- m")
        self.length_label.setStyleSheet("""
            QLabel { 
                background: #1a1d23; 
                color: #a0a3a7; 
                font-size: 32px; 
                font-weight: bold; 
                padding: 20px; 
                border: 2px solid #2d3344; 
                border-radius: 12px; 
                text-align: center; 
            }
        """)
        
        self.tof_label.setText("ToF: -- μs")
        self.snr_label.setText("SNR: -- dB")
        self.conf_label.setText("Confidence: --%")
        self.peak_ratio_label.setText("Peak Ratio: --")
        self.export_btn.setEnabled(False)

class PlotWidget(QtWidgets.QWidget):
    """Enhanced plot widget for signal visualization"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setup_ui()
    
    def setup_ui(self):
        """Setup plot widget UI"""
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        # Create plot widget
        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setBackground('#0b0d12')
        self.plot_widget.setLabel('left', 'Amplitude')
        self.plot_widget.setLabel('bottom', 'Time (μs)')
        self.plot_widget.showGrid(x=True, y=True, alpha=0.3)
        
        # Configure plot appearance
        self.plot_widget.getPlotItem().getAxis('left').setTextPen('#e8ebf0')
        self.plot_widget.getPlotItem().getAxis('bottom').setTextPen('#e8ebf0')
        
        layout.addWidget(self.plot_widget)
        
        # Plot mode selector
        mode_layout = QtWidgets.QHBoxLayout()
        
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItems(["Raw Signal", "Filtered Signal", "Envelope", "Correlation"])
        self.mode_combo.currentTextChanged.connect(self.update_plot_mode)
        mode_layout.addWidget(QtWidgets.QLabel("Display:"))
        mode_layout.addWidget(self.mode_combo)
        mode_layout.addStretch()
        
        layout.addLayout(mode_layout)
        
        # Initialize plot data storage
        self.current_result = None
        self.time_axis = None
    
    def update_plot(self, result: Dict[str, Any]):
        """Update plot with new measurement result"""
        self.current_result = result
        
        if result.get('ok', False) and 'raw' in result:
            # Create time axis
            fs = result.get('fs', 1.0)
            N = len(result['raw'])
            self.time_axis = np.arange(N) / fs * 1e6  # Convert to μs
            
            # Update plot based on current mode
            self.update_plot_mode()
    
    def update_plot_mode(self):
        """Update plot based on selected display mode"""
        if self.current_result is None or not self.current_result.get('ok', False):
            self.plot_widget.clear()
            return
        
        self.plot_widget.clear()
        mode = self.mode_combo.currentText()
        
        if mode == "Raw Signal" and 'raw' in self.current_result:
            data = self.current_result['raw']
            self.plot_widget.plot(self.time_axis, data, pen='#2196F3', name='Raw')
            
        elif mode == "Filtered Signal" and 'xf' in self.current_result:
            data = self.current_result['xf']
            self.plot_widget.plot(self.time_axis, data, pen='#4CAF50', name='Filtered')
            
        elif mode == "Envelope" and 'env' in self.current_result:
            data = self.current_result['env']
            self.plot_widget.plot(self.time_axis, data, pen='#FF9800', name='Envelope')
            
        elif mode == "Correlation" and 'corr' in self.current_result:
            corr = self.current_result['corr']
            # Create correlation time axis
            corr_time = np.arange(len(corr)) / self.current_result.get('fs', 1.0) * 1e6
            self.plot_widget.plot(corr_time, corr, pen='#9C27B0', name='Correlation')
        
        # Add markers for TX and RX if available
        if 'tx_idx' in self.current_result and 'rx_idx' in self.current_result:
            fs = self.current_result.get('fs', 1.0)
            tx_time = self.current_result['tx_idx'] / fs * 1e6
            rx_time = self.current_result['rx_idx'] / fs * 1e6
            
            # Add vertical lines for TX and RX
            self.plot_widget.addLine(x=tx_time, pen=pg.mkPen('#f44336', style=QtCore.Qt.DashLine))
            self.plot_widget.addLine(x=rx_time, pen=pg.mkPen('#4CAF50', style=QtCore.Qt.DashLine))
    
    def clear_plot(self):
        """Clear the plot"""
        self.plot_widget.clear()
        self.current_result = None
        self.time_axis = None