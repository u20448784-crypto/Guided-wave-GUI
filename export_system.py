#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Enhanced Export System for PiSonicRod
Handles data export to local storage, USB devices, and multiple formats
"""

import os
import json
import csv
import datetime as dt
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import psutil
import pandas as pd
import numpy as np
from qt_compatibility import QtWidgets, QtCore

class ExportSystem:
    """
    Comprehensive data export system with USB detection and multiple format support
    """
    
    def __init__(self, base_dir: str = "runs"):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(exist_ok=True)
        
        # Supported export formats
        self.supported_formats = {
            'csv': 'CSV files (*.csv)',
            'json': 'JSON files (*.json)',
            'xlsx': 'Excel files (*.xlsx)',
            'png': 'PNG images (*.png)'
        }
    
    def detect_usb_devices(self) -> List[Dict[str, str]]:
        """
        Detect connected USB storage devices
        
        Returns:
            List of dictionaries containing USB device information
        """
        usb_devices = []
        
        try:
            # Get all mounted partitions
            partitions = psutil.disk_partitions()
            
            for partition in partitions:
                # Filter for removable devices (USB drives)
                if 'removable' in partition.opts or any(usb_indicator in partition.device.lower() 
                                                       for usb_indicator in ['usb', 'removable']):
                    try:
                        # Get disk usage information
                        usage = psutil.disk_usage(partition.mountpoint)
                        
                        device_info = {
                            'device': partition.device,
                            'mountpoint': partition.mountpoint,
                            'fstype': partition.fstype,
                            'total_gb': round(usage.total / (1024**3), 2),
                            'free_gb': round(usage.free / (1024**3), 2),
                            'used_gb': round(usage.used / (1024**3), 2),
                            'label': self._get_device_label(partition.mountpoint)
                        }
                        usb_devices.append(device_info)
                        
                    except (PermissionError, OSError):
                        # Skip devices we can't access
                        continue
                        
        except Exception as e:
            print(f"Error detecting USB devices: {e}")
        
        return usb_devices
    
    def _get_device_label(self, mountpoint: str) -> str:
        """Get human-readable label for storage device"""
        try:
            # Try to get volume label
            if os.name == 'nt':  # Windows
                import ctypes
                volume_name_buffer = ctypes.create_unicode_buffer(1024)
                ctypes.windll.kernel32.GetVolumeInformationW(
                    ctypes.c_wchar_p(mountpoint),
                    volume_name_buffer,
                    ctypes.sizeof(volume_name_buffer),
                    None, None, None, None, 0
                )
                label = volume_name_buffer.value
                return label if label else os.path.basename(mountpoint)
            else:  # Linux/Pi
                # Check for label file
                device_name = os.path.basename(mountpoint)
                return device_name
                
        except Exception:
            return os.path.basename(mountpoint)
    
    def get_export_destinations(self) -> Dict[str, str]:
        """
        Get available export destinations
        
        Returns:
            Dictionary mapping destination names to paths
        """
        destinations = {
            'Local Storage': str(self.base_dir.absolute())
        }
        
        # Add USB devices
        usb_devices = self.detect_usb_devices()
        for device in usb_devices:
            label = device['label'] or f"USB ({device['free_gb']:.1f}GB free)"
            destinations[f"USB: {label}"] = device['mountpoint']
        
        return destinations
    
    def create_export_filename(self, base_name: str, format_ext: str, 
                              timestamp: Optional[dt.datetime] = None) -> str:
        """
        Create standardized export filename
        
        Args:
            base_name: Base name for file
            format_ext: File extension (without dot)
            timestamp: Optional timestamp (uses current time if None)
            
        Returns:
            Formatted filename
        """
        if timestamp is None:
            timestamp = dt.datetime.now()
        
        timestamp_str = timestamp.strftime("%Y%m%d_%H%M%S")
        return f"{base_name}_{timestamp_str}.{format_ext}"
    
    def export_measurement_csv(self, result: Dict[str, Any], 
                              destination_path: str,
                              filename: Optional[str] = None) -> str:
        """
        Export measurement results to CSV format
        
        Args:
            result: Processing result dictionary
            destination_path: Destination directory path
            filename: Optional filename (auto-generated if None)
            
        Returns:
            Full path to exported file
        """
        if filename is None:
            filename = self.create_export_filename("measurement", "csv")
        
        export_path = Path(destination_path) / filename
        
        # Prepare data for CSV export
        metadata = {
            'timestamp': dt.datetime.now().isoformat(),
            'mode': result.get('mode', 'unknown'),
            'sample_rate_hz': result.get('fs', 0),
            'wave_speed_m_s': result.get('v_g', 0),
            'system_delay_ns': result.get('system_delay_ns', 0),
            'length_m': result.get('length_m', 0),
            'tof_s': result.get('tof', 0),
            'tof_corrected_s': result.get('tof_corr', 0),
            'snr_db': result.get('snr_db', 0),
            'confidence_percent': result.get('confidence', 0),
            'peak_ratio': result.get('peak_ratio', 0),
            'tx_index': result.get('tx_idx', 0),
            'rx_index': result.get('rx_idx', 0),
            'ok': result.get('ok', False),
            'error': result.get('error', '')
        }
        
        # Write metadata and signal data
        with open(export_path, 'w', newline='') as csvfile:
            writer = csv.writer(csvfile)
            
            # Write metadata section
            writer.writerow(['# Measurement Metadata'])
            for key, value in metadata.items():
                writer.writerow([key, value])
            
            writer.writerow([])  # Empty row separator
            
            # Write signal data if available
            if 'raw' in result and result['raw'] is not None:
                writer.writerow(['# Raw Signal Data'])
                writer.writerow(['sample_index', 'raw_amplitude', 'filtered_amplitude', 'envelope'])
                
                raw = result['raw']
                filtered = result.get('xf', raw)
                envelope = result.get('env', np.zeros_like(raw))
                
                for i, (r, f, e) in enumerate(zip(raw, filtered, envelope)):
                    writer.writerow([i, float(r), float(f), float(e)])
        
        return str(export_path)
    
    def export_measurement_json(self, result: Dict[str, Any], 
                               destination_path: str,
                               filename: Optional[str] = None) -> str:
        """
        Export measurement results to JSON format
        
        Args:
            result: Processing result dictionary
            destination_path: Destination directory path
            filename: Optional filename (auto-generated if None)
            
        Returns:
            Full path to exported file
        """
        if filename is None:
            filename = self.create_export_filename("measurement", "json")
        
        export_path = Path(destination_path) / filename
        
        # Prepare data for JSON export (convert numpy arrays to lists)
        export_data = {
            'metadata': {
                'timestamp': dt.datetime.now().isoformat(),
                'mode': result.get('mode', 'unknown'),
                'sample_rate_hz': result.get('fs', 0),
                'wave_speed_m_s': result.get('v_g', 0),
                'system_delay_ns': result.get('system_delay_ns', 0),
                'length_m': result.get('length_m', 0),
                'tof_s': result.get('tof', 0),
                'tof_corrected_s': result.get('tof_corr', 0),
                'snr_db': result.get('snr_db', 0),
                'confidence_percent': result.get('confidence', 0),
                'peak_ratio': result.get('peak_ratio', 0),
                'tx_index': result.get('tx_idx', 0),
                'rx_index': result.get('rx_idx', 0),
                'gate_samples': result.get('gate_samples', [0, 0]),
                'ok': result.get('ok', False),
                'error': result.get('error', '')
            },
            'signal_data': {}
        }
        
        # Add signal arrays if available
        for key in ['raw', 'xf', 'env', 'template', 'corr']:
            if key in result and result[key] is not None:
                array_data = result[key]
                if isinstance(array_data, np.ndarray):
                    export_data['signal_data'][key] = array_data.tolist()
                else:
                    export_data['signal_data'][key] = array_data
        
        # Write JSON file
        with open(export_path, 'w') as jsonfile:
            json.dump(export_data, jsonfile, indent=2)
        
        return str(export_path)
    
    def export_measurement_excel(self, result: Dict[str, Any], 
                                destination_path: str,
                                filename: Optional[str] = None) -> str:
        """
        Export measurement results to Excel format
        
        Args:
            result: Processing result dictionary
            destination_path: Destination directory path
            filename: Optional filename (auto-generated if None)
            
        Returns:
            Full path to exported file
        """
        if filename is None:
            filename = self.create_export_filename("measurement", "xlsx")
        
        export_path = Path(destination_path) / filename
        
        # Create Excel writer
        with pd.ExcelWriter(export_path, engine='openpyxl') as writer:
            # Metadata sheet
            metadata = {
                'Parameter': [
                    'Timestamp', 'Mode', 'Sample Rate (Hz)', 'Wave Speed (m/s)',
                    'System Delay (ns)', 'Length (m)', 'ToF (s)', 'ToF Corrected (s)',
                    'SNR (dB)', 'Confidence (%)', 'Peak Ratio', 'TX Index', 'RX Index',
                    'Status', 'Error'
                ],
                'Value': [
                    dt.datetime.now().isoformat(),
                    result.get('mode', 'unknown'),
                    result.get('fs', 0),
                    result.get('v_g', 0),
                    result.get('system_delay_ns', 0),
                    result.get('length_m', 0),
                    result.get('tof', 0),
                    result.get('tof_corr', 0),
                    result.get('snr_db', 0),
                    result.get('confidence', 0),
                    result.get('peak_ratio', 0),
                    result.get('tx_idx', 0),
                    result.get('rx_idx', 0),
                    'OK' if result.get('ok', False) else 'ERROR',
                    result.get('error', '')
                ]
            }
            
            metadata_df = pd.DataFrame(metadata)
            metadata_df.to_excel(writer, sheet_name='Metadata', index=False)
            
            # Signal data sheet
            if 'raw' in result and result['raw'] is not None:
                signal_data = {
                    'Sample_Index': list(range(len(result['raw']))),
                    'Raw_Signal': result['raw'].tolist(),
                    'Filtered_Signal': result.get('xf', result['raw']).tolist(),
                    'Envelope': result.get('env', np.zeros_like(result['raw'])).tolist()
                }
                
                signal_df = pd.DataFrame(signal_data)
                signal_df.to_excel(writer, sheet_name='Signal_Data', index=False)
        
        return str(export_path)
    
    def batch_export(self, results: List[Dict[str, Any]], 
                    destination_path: str,
                    formats: List[str],
                    base_filename: str = "batch_measurements") -> List[str]:
        """
        Export multiple measurements in batch
        
        Args:
            results: List of processing result dictionaries
            destination_path: Destination directory path
            formats: List of formats to export ('csv', 'json', 'xlsx')
            base_filename: Base filename for batch export
            
        Returns:
            List of exported file paths
        """
        exported_files = []
        
        for fmt in formats:
            if fmt == 'csv':
                # Create combined CSV for batch
                filename = self.create_export_filename(f"{base_filename}_batch", "csv")
                export_path = Path(destination_path) / filename
                
                with open(export_path, 'w', newline='') as csvfile:
                    writer = csv.writer(csvfile)
                    
                    # Write header
                    header = [
                        'measurement_id', 'timestamp', 'mode', 'sample_rate_hz',
                        'wave_speed_m_s', 'system_delay_ns', 'length_m', 'tof_s',
                        'tof_corrected_s', 'snr_db', 'confidence_percent',
                        'peak_ratio', 'ok', 'error'
                    ]
                    writer.writerow(header)
                    
                    # Write data rows
                    for i, result in enumerate(results):
                        row = [
                            i + 1,
                            dt.datetime.now().isoformat(),
                            result.get('mode', 'unknown'),
                            result.get('fs', 0),
                            result.get('v_g', 0),
                            result.get('system_delay_ns', 0),
                            result.get('length_m', 0),
                            result.get('tof', 0),
                            result.get('tof_corr', 0),
                            result.get('snr_db', 0),
                            result.get('confidence', 0),
                            result.get('peak_ratio', 0),
                            result.get('ok', False),
                            result.get('error', '')
                        ]
                        writer.writerow(row)
                
                exported_files.append(str(export_path))
            
            elif fmt == 'json':
                # Create combined JSON for batch
                filename = self.create_export_filename(f"{base_filename}_batch", "json")
                export_path = Path(destination_path) / filename
                
                batch_data = {
                    'batch_info': {
                        'timestamp': dt.datetime.now().isoformat(),
                        'total_measurements': len(results)
                    },
                    'measurements': []
                }
                
                for i, result in enumerate(results):
                    measurement = {
                        'id': i + 1,
                        'metadata': {
                            'mode': result.get('mode', 'unknown'),
                            'sample_rate_hz': result.get('fs', 0),
                            'wave_speed_m_s': result.get('v_g', 0),
                            'system_delay_ns': result.get('system_delay_ns', 0),
                            'length_m': result.get('length_m', 0),
                            'tof_s': result.get('tof', 0),
                            'tof_corrected_s': result.get('tof_corr', 0),
                            'snr_db': result.get('snr_db', 0),
                            'confidence_percent': result.get('confidence', 0),
                            'peak_ratio': result.get('peak_ratio', 0),
                            'ok': result.get('ok', False),
                            'error': result.get('error', '')
                        }
                    }
                    batch_data['measurements'].append(measurement)
                
                with open(export_path, 'w') as jsonfile:
                    json.dump(batch_data, jsonfile, indent=2)
                
                exported_files.append(str(export_path))
        
        return exported_files

class ExportDialog(QtWidgets.QDialog):
    """
    Enhanced export dialog with USB detection and format selection
    """
    
    def __init__(self, export_system: ExportSystem, result: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.export_system = export_system
        self.result = result
        self.setWindowTitle("Export Measurement")
        self.setModal(True)
        self.setMinimumSize(400, 300)
        
        self.setup_ui()
    
    def setup_ui(self):
        """Setup the export dialog UI"""
        layout = QtWidgets.QVBoxLayout(self)
        
        # Destination selection
        dest_group = QtWidgets.QGroupBox("Export Destination")
        dest_layout = QtWidgets.QVBoxLayout(dest_group)
        
        self.dest_combo = QtWidgets.QComboBox()
        destinations = self.export_system.get_export_destinations()
        for name, path in destinations.items():
            self.dest_combo.addItem(name, path)
        
        dest_layout.addWidget(self.dest_combo)
        
        # Refresh USB devices button
        refresh_btn = QtWidgets.QPushButton("Refresh USB Devices")
        refresh_btn.clicked.connect(self.refresh_destinations)
        dest_layout.addWidget(refresh_btn)
        
        layout.addWidget(dest_group)
        
        # Format selection
        format_group = QtWidgets.QGroupBox("Export Formats")
        format_layout = QtWidgets.QVBoxLayout(format_group)
        
        self.format_checkboxes = {}
        for fmt, description in self.export_system.supported_formats.items():
            if fmt != 'png':  # PNG export handled separately for plots
                checkbox = QtWidgets.QCheckBox(description)
                checkbox.setChecked(fmt == 'csv')  # Default to CSV
                self.format_checkboxes[fmt] = checkbox
                format_layout.addWidget(checkbox)
        
        layout.addWidget(format_group)
        
        # Filename
        filename_group = QtWidgets.QGroupBox("Filename")
        filename_layout = QtWidgets.QHBoxLayout(filename_group)
        
        self.filename_edit = QtWidgets.QLineEdit()
        self.filename_edit.setText("measurement")
        filename_layout.addWidget(self.filename_edit)
        
        layout.addWidget(filename_group)
        
        # Buttons
        button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        button_box.accepted.connect(self.export_data)
        button_box.rejected.connect(self.reject)
        
        layout.addWidget(button_box)
    
    def refresh_destinations(self):
        """Refresh the list of available export destinations"""
        current_text = self.dest_combo.currentText()
        self.dest_combo.clear()
        
        destinations = self.export_system.get_export_destinations()
        for name, path in destinations.items():
            self.dest_combo.addItem(name, path)
        
        # Try to restore previous selection
        index = self.dest_combo.findText(current_text)
        if index >= 0:
            self.dest_combo.setCurrentIndex(index)
    
    def export_data(self):
        """Perform the actual export operation"""
        try:
            destination_path = self.dest_combo.currentData()
            base_filename = self.filename_edit.text() or "measurement"
            
            exported_files = []
            
            # Export in selected formats
            for fmt, checkbox in self.format_checkboxes.items():
                if checkbox.isChecked():
                    if fmt == 'csv':
                        filepath = self.export_system.export_measurement_csv(
                            self.result, destination_path, 
                            self.export_system.create_export_filename(base_filename, "csv")
                        )
                    elif fmt == 'json':
                        filepath = self.export_system.export_measurement_json(
                            self.result, destination_path,
                            self.export_system.create_export_filename(base_filename, "json")
                        )
                    elif fmt == 'xlsx':
                        filepath = self.export_system.export_measurement_excel(
                            self.result, destination_path,
                            self.export_system.create_export_filename(base_filename, "xlsx")
                        )
                    
                    exported_files.append(filepath)
            
            if exported_files:
                message = f"Successfully exported {len(exported_files)} file(s):\n\n"
                message += "\n".join([Path(f).name for f in exported_files])
                QtWidgets.QMessageBox.information(self, "Export Complete", message)
                self.accept()
            else:
                QtWidgets.QMessageBox.warning(self, "No Export", "Please select at least one format to export.")
        
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Export Error", f"Export failed: {str(e)}")