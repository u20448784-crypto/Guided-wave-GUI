#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Qt Compatibility Layer for PiSonicRod
Provides automatic fallback from PySide6 to PyQt5

This module attempts to import PySide6 first, then falls back to PyQt5 if unavailable.
All Qt imports should go through this module for cross-platform compatibility.
"""

import sys
from typing import Any, Optional

# Global flag to track which Qt binding is being used
QT_BINDING: Optional[str] = None

# Set display environment for headless operation
import os
import sys
if 'DISPLAY' not in os.environ:
    os.environ['DISPLAY'] = ':0'

# Configure Qt platform for headless environments (but don't force it)
# Let the application decide based on display availability
if '--headless' in sys.argv:
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
elif not os.environ.get('DISPLAY') and not os.environ.get('WAYLAND_DISPLAY'):
    # Only force offscreen if no display is available at all
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    # Attempt PySide6 first (preferred)
    from PySide6 import QtCore, QtGui, QtWidgets
    from PySide6.QtCore import Signal as pyqtSignal, Slot as pyqtSlot
    
    # Import pyqtgraph with PySide6 backend
    import pyqtgraph as pg
    pg.setConfigOption('useOpenGL', False)
    pg.setConfigOption('antialias', False)
    pg.setConfigOption('imageFormat', 'ARGB32_Premultiplied')
    
    import pyqtgraph.exporters as pg_exporters
    
    QT_BINDING = "PySide6"
    print(f"Using Qt binding: {QT_BINDING}")
    
except ImportError as e:
    try:
        # Fallback to PyQt5
        from PyQt5 import QtCore, QtGui, QtWidgets
        from PyQt5.QtCore import pyqtSignal, pyqtSlot
        
        # Import pyqtgraph with PyQt5 backend
        import pyqtgraph as pg
        pg.setConfigOption('useOpenGL', False)
        pg.setConfigOption('antialias', False)
        pg.setConfigOption('imageFormat', 'ARGB32_Premultiplied')
        
        import pyqtgraph.exporters as pg_exporters
        
        QT_BINDING = "PyQt5"
        print(f"Using Qt binding: {QT_BINDING}")
        
    except ImportError as e_qt5:
        print(f"Failed to import PySide6: {e}")
        print(f"Failed to import PyQt5: {e_qt5}")
        print("WARNING: GUI not available, running in headless mode")
        
        # Create minimal fallback implementations
        QT_BINDING = "HEADLESS"
        
        class MockQtCore:
            class QObject:
                def __init__(self, parent=None): pass
            class QTimer:
                def __init__(self): 
                    self.timeout = lambda: None
                def start(self, ms): pass
                def stop(self): pass
            class Qt:
                AlignCenter = 0
                AlignRight = 1
                DashLine = 2
                BlankCursor = 3
            
            def pyqtSignal(*args): 
                return lambda: None
            def pyqtSlot(*args):
                return lambda f: f
        
        class MockQtWidgets:
            class QApplication:
                def __init__(self, args): pass
                @staticmethod
                def instance(): return None
                def exec_(self): return 0
                def setOverrideCursor(self, cursor): pass
                def setApplicationName(self, name): pass
                def setApplicationVersion(self, version): pass
                @staticmethod
                def setAttribute(attr, value): pass
            class QMainWindow:
                def __init__(self): pass
                def setWindowTitle(self, title): pass
                def setMinimumSize(self, w, h): pass
                def setCentralWidget(self, widget): pass
                def setStyleSheet(self, style): pass
                def showFullScreen(self): pass
                def show(self): pass
                def resize(self, w, h): pass
            class QWidget:
                def __init__(self, parent=None): pass
                def setFixedWidth(self, w): pass
                def setFixedHeight(self, h): pass
                def setFixedSize(self, w, h): pass
            class QVBoxLayout:
                def __init__(self, parent=None): pass
                def addWidget(self, widget, stretch=0): pass
                def addLayout(self, layout): pass
                def addStretch(self, stretch=1): pass
                def setContentsMargins(self, *args): pass
            class QHBoxLayout:
                def __init__(self, parent=None): pass
                def addWidget(self, widget, stretch=0): pass
                def addLayout(self, layout): pass
                def addStretch(self, stretch=1): pass
            class QLabel:
                def __init__(self, text="", parent=None): pass
                def setText(self, text): pass
                def setStyleSheet(self, style): pass
                def setAlignment(self, align): pass
                def setWordWrap(self, wrap): pass
            class QPushButton:
                def __init__(self, text="", parent=None): 
                    self.clicked = lambda: None
                def setCheckable(self, checkable): pass
                def isChecked(self): return False
                def setText(self, text): pass
                def setEnabled(self, enabled): pass
                def setFixedHeight(self, h): pass
            class QMessageBox:
                @staticmethod
                def information(parent, title, text): print(f"INFO: {title}: {text}")
                @staticmethod
                def warning(parent, title, text): print(f"WARNING: {title}: {text}")
                @staticmethod
                def critical(parent, title, text): print(f"ERROR: {title}: {text}")
            class QDialog:
                def __init__(self, parent=None): pass
                def exec_(self): return 0
                def accept(self): pass
                def reject(self): pass
        
        class MockPG:
            @staticmethod
            def setConfigOptions(**kwargs): pass
            @staticmethod
            def setConfigOption(key, value): pass
            @staticmethod
            def mkPen(color, style=None): return None
            class PlotWidget:
                def __init__(self): pass
                def setBackground(self, color): pass
                def setLabel(self, pos, text): pass
                def showGrid(self, **kwargs): pass
                def getPlotItem(self): 
                    class PlotItem:
                        def getAxis(self, pos):
                            class Axis:
                                def setTextPen(self, pen): pass
                            return Axis()
                    return PlotItem()
                def clear(self): pass
                def plot(self, *args, **kwargs): pass
                def addLine(self, **kwargs): pass
        
        # Mock implementations
        QtCore = MockQtCore()
        QtGui = object()
        QtWidgets = MockQtWidgets()
        pyqtSignal = QtCore.pyqtSignal
        pyqtSlot = QtCore.pyqtSlot
        pg = MockPG()
        
        class MockExporters:
            pass
        pg_exporters = MockExporters()

# Handle sip compatibility for PyQt5
sip = None
if QT_BINDING == "PyQt5":
    try:
        import sip
        def _is_deleted(widget: Any) -> bool:
            """Check if a Qt widget has been deleted (PyQt5 specific)"""
            try:
                return sip.isdeleted(widget)
            except Exception:
                return False
    except ImportError:
        sip = None
        def _is_deleted(widget: Any) -> bool:
            return False
else:
    # PySide6 doesn't need sip checking
    def _is_deleted(widget: Any) -> bool:
        """Placeholder for PySide6 - no equivalent to sip.isdeleted()"""
        return False

# Export all necessary Qt components
__all__ = [
    'QtCore', 'QtGui', 'QtWidgets',
    'pyqtSignal', 'pyqtSlot',
    'pg', 'pg_exporters',
    'QT_BINDING', '_is_deleted', 'sip'
]