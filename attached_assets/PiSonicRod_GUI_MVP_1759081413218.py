#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PiSonicRod — Touch-friendly Ultrasonic NDT GUI (MVP)
Target: Raspberry Pi 4, Raspberry Pi OS 32‑bit, 3.5″ SPI touch display

Features (single-file MVP, no cloud):
- Live acquisition from a Simulator driver (AD2 placeholder included)
- Real-time DSP: detrend → auto band-pass (FIR) → analytic envelope → correlation ToF pick
- Physical ToF gating from expected length range
- Sub-sample parabolic peak refinement
- System delay subtraction and Length computation for Pulse‑Echo / Pitch‑Catch
- Operator vs Expert modes; large on-screen widgets for 3.5″ touch
- Calibration flows (Two-rod fit, Single-rod, System delay)
- Save runs to CSV/JSON/PNG; simple local HTTP server for downloads
- Dark theme, kiosk option, on-screen numeric keypad

Dependencies: PyQt5, pyqtgraph, numpy (scipy optional; not required)

Run:
  python3 PiSonicRod_GUI_MVP.py --fullscreen
  python3 PiSonicRod_GUI_MVP.py --windowed

Notes:
- This is an MVP: the DSP and UI are production-lean but focused on correctness and responsiveness on the Pi.
- AD2 integration is stubbed via AD2Driver; wire your actual capture in acquire_once().

Systemd (optional; paste into /etc/systemd/system/pisonicrod.service):
-------------------------------------------------------------
[Unit]
Description=PiSonicRod NDT GUI
After=network-online.target

[Service]
User=pi
WorkingDirectory=/home/pi/PiSonicRod
ExecStart=/usr/bin/python3 /home/pi/PiSonicRod/PiSonicRod_GUI_MVP.py --fullscreen
Restart=on-failure
Environment=QT_QPA_FB_TSLIB=1

[Install]
WantedBy=multi-user.target
-------------------------------------------------------------
Enable: sudo systemctl enable --now pisonicrod
"""
import os
import sys
import json
import math
import time
import socket
import threading
import datetime as dt
from dataclasses import dataclass
from typing import Optional, Tuple, Dict, Any

import numpy as np
try:
    import sip
    def _is_deleted(w):
        try:
            return sip.isdeleted(w)
        except Exception:
            return False
except Exception:
    sip = None
    def _is_deleted(w):
        return False

try:
    from PyQt5 import QtCore, QtGui, QtWidgets
except Exception as e:
    print("PyQt5 required:", e)
    raise

try:
    import pyqtgraph as pg
    import pyqtgraph.exporters as pg_exporters
except Exception as e:
    print("pyqtgraph required:", e)
    raise

# --- Optional SciPy (not required) --------------------------------------------------
try:
    from scipy.signal import hilbert as sp_hilbert
    SCIPY_AVAILABLE = True
except Exception:
    SCIPY_AVAILABLE = False

# ------------------------------------------------------------------------------------
APP_NAME = "PiSonicRod"
DATA_DIR = os.path.join(os.path.abspath(os.path.dirname(__file__)), "runs")
CALIB_PATH = os.path.join(os.path.abspath(os.path.dirname(__file__)), "calibration.json")

os.makedirs(DATA_DIR, exist_ok=True)

# ============================= Utility & DSP ========================================

def db20(x: float) -> float:
    x = max(x, 1e-20)
    return 20.0 * math.log10(x)


def rms(x: np.ndarray) -> float:
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(x.astype(np.float64)))))


def detrend(x: np.ndarray) -> np.ndarray:
    # Remove DC via simple mean subtraction (robust & fast)
    return x - np.mean(x)


def windowed_sinc_bandpass(f1: float, f2: float, fs: float, numtaps: int = 401) -> np.ndarray:
    """Return a Hamming-windowed band-pass FIR kernel (odd numtaps). No SciPy required."""
    if numtaps % 2 == 0:
        numtaps += 1
    nyq = fs / 2.0
    f1 = max(1.0, min(abs(f1), nyq * 0.99))
    f2 = max(f1 * 1.05, min(abs(f2), nyq * 0.99))
    m = numtaps - 1
    n = np.arange(numtaps) - m / 2.0
    # Ideal low-pass for f2 and f1
    def sinc_lp(fc):
        # normalised to fs
        x = 2 * fc / fs
        # handle n=0 safely
        h = np.sinc(x * n)
        return x * h
    h2 = sinc_lp(f2)
    h1 = sinc_lp(f1)
    h = h2 - h1
    # Hamming window
    w = 0.54 - 0.46 * np.cos(2 * np.pi * np.arange(numtaps) / m)
    h *= w
    # Normalise gain at passband approx (prevent attenuation drift)
    h /= np.sum(h)
    return h.astype(np.float32)


def fir_filter(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    # Same-length output using 'same' mode
    return np.convolve(x.astype(np.float32), h.astype(np.float32), mode='same')


def analytic_envelope(x: np.ndarray) -> np.ndarray:
    if SCIPY_AVAILABLE:
        return np.abs(sp_hilbert(x))
    # Hilbert via FFT (simple, no SciPy). Create analytic signal.
    N = int(1 << (x.size - 1).bit_length())  # next pow2 >= len(x)
    Xf = np.fft.rfft(x, n=N)
    H = np.zeros_like(Xf)
    # Double positive freqs (excluding DC & Nyquist), keep DC & Nyquist as-is
    H[0] = 1.0
    if N % 2 == 0:
        H[-1] = 1.0  # Nyquist
        H[1:-1] = 2.0
    else:
        H[1:] = 2.0
    xa = np.fft.irfft(Xf * H, n=N)
    xa = xa[:x.size]
    return np.abs(xa)


def make_burst(fc: float, cycles: int, fs: float, window: str = 'hann') -> np.ndarray:
    t = np.arange(int(cycles * fs / fc)) / fs
    burst = np.sin(2 * np.pi * fc * t)
    if window == 'hann':
        w = np.hanning(burst.size)
    elif window == 'tukey':
        alpha = 0.5
        w = np.ones_like(burst)
        edge = int(alpha * (burst.size - 1) / 2)
        ramp = np.hanning(2 * edge + 2)  # approximate
        w[:edge + 1] = ramp[:edge + 1]
        w[-(edge + 1):] = ramp[-(edge + 1):]
    else:
        w = np.ones_like(burst)
    return (burst * w).astype(np.float32)


def xcorr_fft(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Cross-correlation r_xy (len = len(x)+len(y)-1) using FFT. Returns full correlation."""
    n = int(1 << (int(len(x) + len(y) - 1)).bit_length())
    X = np.fft.rfft(x, n=n)
    Y = np.fft.rfft(y, n=n)
    r = np.fft.irfft(X * np.conj(Y), n=n)
    # roll to centre like numpy.correlate(full) with xcorr convention
    r = np.concatenate((r[-(len(y) - 1):], r[:len(x)]))
    return r.astype(np.float32)


def parabolic_refine(y: np.ndarray, i: int) -> float:
    i = int(i)
    if i <= 0 or i >= y.size - 1:
        return float(i)
    a, b, c = float(y[i - 1]), float(y[i]), float(y[i + 1])
    denom = (a - 2 * b + c)
    if denom == 0.0:
        return float(i)
    delta = 0.5 * (a - c) / denom
    return float(i) + delta

# ============================= Drivers ==============================================

class BaseDriver(QtCore.QObject):
    acquired = QtCore.pyqtSignal(np.ndarray, float)  # signal, fs

    def __init__(self, parent=None):
        super().__init__(parent)

    def acquire_once(self) -> Tuple[np.ndarray, float]:
        raise NotImplementedError


class SimulatorDriver(BaseDriver):
    """Generate realistic pulse-echo signals for a steel rod.
    Parameters are set via public attributes.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        # Defaults aligned with ~1 MHz probe and 30 mm rod use-case
        self.fs = 10e6  # 10 MS/s
        self.record_ms = 2.0  # total record length in ms
        self.pretrigger_ms = 0.2
        self.center_freq = 1.0e6
        self.cycles = 8
        self.v_g = 5900.0  # m/s (longitudinal) – can be modified in UI
        self.length_m = 1.0
        self.mode = 'pulse_echo'  # or 'pitch_catch'
        self.system_delay_ns = 0.0
        self.noise_rms = 0.01
        self.echo_decay = 0.45  # amplitude decay per round trip
        self.extra_defect = False
        self.seed = None

    def acquire_once(self) -> Tuple[np.ndarray, float]:
        rng = np.random.default_rng(self.seed)
        fs = float(self.fs)
        N = int(self.record_ms * 1e-3 * fs)
        N = max(N, 2048)
        t = np.arange(N) / fs
        pre_N = int(self.pretrigger_ms * 1e-3 * fs)
        pre_N = min(max(pre_N, 10), N // 2)

        x = np.zeros(N, dtype=np.float32)
        # Transmit burst starting just after pretrigger (include system delay)
        tx = make_burst(self.center_freq, self.cycles, fs)
        sys_s = self.system_delay_ns * 1e-9
        tx_start = int(pre_N + sys_s * fs)
        tx_end = tx_start + tx.size
        if tx_end < N:
            x[tx_start:tx_end] += tx

        # Echo generation
        if self.mode == 'pulse_echo':
            T = 2.0 * self.length_m / self.v_g  # round-trip
        else:  # pitch-catch
            T = self.length_m / self.v_g

        # Primary echo
        echo_start = int(tx_start + T * fs)
        echo_end = echo_start + tx.size
        if 0 <= echo_start < N:
            amp = 0.8
            x[echo_start:echo_end] += amp * tx[:max(0, min(tx.size, N - echo_start))]

        # Secondary weaker echoes (for realism)
        k = 2
        while True:
            echo_k = int(tx_start + k * T * fs)
            if echo_k >= N:
                break
            amp *= self.echo_decay
            if amp < 0.05:
                break
            ek_end = echo_k + tx.size
            x[echo_k:ek_end] += amp * tx[:max(0, min(tx.size, N - echo_k))]
            k += 1

        # Optional mid-path defect echo (weak)
        if self.extra_defect:
            dT = 0.55 * T
            d_start = int(tx_start + dT * fs)
            d_end = d_start + tx.size
            if 0 <= d_start < N:
                x[d_start:d_end] += 0.25 * tx[:max(0, min(tx.size, N - d_start))]

        # Additive white noise
        x += rng.normal(0.0, self.noise_rms, size=N).astype(np.float32)
        return x, fs


class AD2Driver(BaseDriver):
    """Placeholder for Digilent Analog Discovery 2 integration.
    Implement acquire_once() with your dwf.dll / ctypes capture pipeline.
    The GUI will automatically use this if enabled and available.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.available = False  # flip true once hardware is initialised OK

    def acquire_once(self) -> Tuple[np.ndarray, float]:
        raise RuntimeError("AD2 driver not yet implemented. Use Simulator in Parameters.")

# ============================= Signal Processor =====================================

@dataclass
class ProcParams:
    mode: str  # 'pulse_echo' or 'pitch_catch'
    center_freq: float
    cycles: int
    sample_rate: float
    expected_len_min_m: float
    expected_len_max_m: float
    wave_speed: float
    system_delay_ns: float
    pick_method: str  # 'xcorr'|'first_threshold'|'envelope_peak'
    pretrigger_s: float


class SignalProcessor:
    def __init__(self):
        self.template_cache: Dict[Tuple[float, int, float], np.ndarray] = {}
        self.calibration: Dict[str, float] = self._load_calibration()

    # ----- Calibration persistence -----
    def _load_calibration(self) -> Dict[str, float]:
        if os.path.exists(CALIB_PATH):
            try:
                with open(CALIB_PATH, 'r') as f:
                    data = json.load(f)
                    return {
                        'v_g': float(data.get('v_g', 5900.0)),
                        't_sys_ns': float(data.get('t_sys_ns', 0.0)),
                    }
            except Exception:
                pass
        return {'v_g': 5900.0, 't_sys_ns': 0.0}

    def save_calibration(self, v_g: float, t_sys_ns: float) -> None:
        self.calibration = {'v_g': float(v_g), 't_sys_ns': float(t_sys_ns)}
        try:
            with open(CALIB_PATH, 'w') as f:
                json.dump(self.calibration, f, indent=2)
        except Exception:
            pass

    # ----- Core processing -----
    def _get_template(self, fc: float, cycles: int, fs: float) -> np.ndarray:
        key = (float(fc), int(cycles), float(fs))
        t = self.template_cache.get(key)
        if t is None:
            t = make_burst(fc, cycles, fs, window='hann')
            # Zero-mean template for correlation stability
            t = detrend(t)
            self.template_cache[key] = t
        return t

    def process(self, raw: np.ndarray, par: ProcParams) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            'ok': False,
            'error': '',
            'fs': par.sample_rate,
            'mode': par.mode,
            'v_g': par.wave_speed,
            'system_delay_ns': par.system_delay_ns,
        }
        fs = float(par.sample_rate)
        if raw.size < 32:
            out['error'] = 'signal too short'
            return out

        # Detrend and band-pass
        x = detrend(raw.astype(np.float32))
        # Auto band limits from centre frequency
        f1 = max(1000.0, 0.6 * par.center_freq)
        f2 = min(0.49 * fs, 1.6 * par.center_freq)
        h = windowed_sinc_bandpass(f1, f2, fs, numtaps=401)
        xf = fir_filter(x, h)

        # Envelope (for plotting)
        env = analytic_envelope(xf)

        # Correlation-based pick
        template = self._get_template(par.center_freq, par.cycles, fs)
        r_full = xcorr_fft(xf, template)
        # Convert to correlation indexed like numpy.correlate(full)
        # Find Tx near pretrigger window
        pre_N = max(0, int(par.pretrigger_s * fs))
        tx_left = max(0, int(0.10 * pre_N))
        tx_right = min(x.size - 1, int(1.60 * pre_N) + 3 * template.size)
        r_tx = r_full[tx_left:tx_right]
        if r_tx.size < 3:
            out['error'] = 'pretrigger too small'
            return out
        tx_rel = np.argmax(r_tx)
        tx_idx_f = parabolic_refine(r_tx, int(tx_rel)) + tx_left

        # Physical ToF gate
        v = float(par.wave_speed)
        Lmin, Lmax = float(par.expected_len_min_m), float(par.expected_len_max_m)
        if par.mode == 'pulse_echo':
            tof_min = 2.0 * Lmin / v
            tof_max = 2.0 * Lmax / v
        else:
            tof_min = Lmin / v
            tof_max = Lmax / v
        # Map to sample indices relative to tx
        rx_left = int(max(0, tx_idx_f + tof_min * fs))
        rx_right = int(min(x.size - 1, tx_idx_f + tof_max * fs))
        if rx_right - rx_left < 3:
            out['error'] = 'invalid gate; adjust expected length or sample rate'
            return out
        r_rx = r_full[rx_left:rx_right]
        rx_rel = np.argmax(r_rx)
        rx_idx_f = parabolic_refine(r_rx, int(rx_rel)) + rx_left

        # Times
        t_tx = tx_idx_f / fs
        t_rx = rx_idx_f / fs
        tof = max(0.0, t_rx - t_tx)
        t_sys = par.system_delay_ns * 1e-9
        tof_corr = max(0.0, tof - t_sys)

        # Length
        if par.mode == 'pulse_echo':
            L = 0.5 * v * tof_corr
        else:
            L = v * tof_corr

        # Noise & SNR (use pretrigger for noise)
        noise_seg = xf[:max(1, pre_N)]
        sig_seg = xf[int(rx_idx_f) - template.size: int(rx_idx_f) + template.size]
        snr_db = db20(rms(sig_seg) / max(1e-12, rms(noise_seg)))

        # Peak ratio (main vs next) within gate as a confidence term
        r_sorted = np.partition(np.abs(r_rx), -2)
        main = float(r_sorted[-1])
        nextp = float(r_sorted[-2]) if r_sorted.size >= 2 else 1e-12
        peak_ratio = (main / max(nextp, 1e-12))

        # Margin: how central the pick is in the gate (0..1)
        margin = 0.0
        if rx_right > rx_left:
            margin = 1.0 - abs((rx_idx_f - (rx_left + rx_right) / 2.0) / ((rx_right - rx_left) / 2.0))
            margin = max(0.0, min(1.0, margin))

        # Confidence 0..100
        conf = (
            max(0.0, min(40.0, snr_db)) / 40.0 * 45.0 +
            max(0.0, min(40.0, 20.0 * math.log10(max(1.0, peak_ratio)))) / 40.0 * 35.0 +
            margin * 20.0
        )

        out.update({
            'ok': True,
            'raw': x,
            'xf': xf,
            'env': env,
            'template': template,
            'corr': r_full,
            'tx_idx': float(tx_idx_f),
            'rx_idx': float(rx_idx_f),
            't_tx': float(t_tx),
            't_rx': float(t_rx),
            'tof': float(tof),
            'tof_corr': float(tof_corr),
            'length_m': float(L),
            'snr_db': float(snr_db),
            'peak_ratio': float(peak_ratio),
            'confidence': float(conf),
            'gate_samples': (int(rx_left), int(rx_right)),
        })
        return out

# ============================= UI Widgets ===========================================

class NumericKeypad(QtWidgets.QDialog):
    valueCommitted = QtCore.pyqtSignal(float)
    def __init__(self, start_value: float = 0.0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Numeric Input")
        self.setModal(True)
        self.setStyleSheet("background:#111;color:#eee;font-size:20px;")
        layout = QtWidgets.QVBoxLayout(self)
        self.edit = QtWidgets.QLineEdit(self)
        self.edit.setAlignment(QtCore.Qt.AlignRight)
        self.edit.setText(f"{start_value}")
        self.edit.setFixedHeight(48)
        layout.addWidget(self.edit)
        grid = QtWidgets.QGridLayout()
        btns = [
            '7','8','9','\u232B',
            '4','5','6','C',
            '1','2','3','\u00B1',
            '0','.','e','OK',
        ]
        positions = [(i,j) for i in range(4) for j in range(4)]
        for (i,j), text in zip(positions, btns):
            b = QtWidgets.QPushButton(text)
            b.setFixedSize(64,64)
            b.clicked.connect(lambda _, t=text: self._press(t))
            grid.addWidget(b, i, j)
        layout.addLayout(grid)

    def _press(self, t: str):
        if t == 'OK':
            try:
                v = float(self.edit.text())
            except Exception:
                v = 0.0
            self.valueCommitted.emit(v)
            self.accept()
        elif t == 'C':
            self.edit.clear()
        elif t == '\u232B':
            self.edit.backspace()
        elif t == '\u00B1':
            s = self.edit.text()
            if s.startswith('-'):
                self.edit.setText(s[1:])
            else:
                self.edit.setText('-' + s)
        else:
            self.edit.insert(t)


def big_label(text: str, px: int = 42, bold=True) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    f = lab.font(); f.setPointSize(px); f.setBold(bold)
    lab.setFont(f)
    lab.setAlignment(QtCore.Qt.AlignCenter)
    return lab


class Parameters:
    def __init__(self):
        # Defaults
        self.mode = 'pulse_echo'
        self.center_freq = 1.0e6
        self.cycles = 8
        self.sample_rate = 10e6
        self.record_ms = 2.0
        self.pretrigger_ms = 0.2
        self.expected_len_min_m = 0.3
        self.expected_len_max_m = 2.0
        self.wave_speed = 5900.0
        self.system_delay_ns = 0.0
        self.pick_method = 'xcorr'
        self.operator_mode = True
        self.use_simulator = True

    def to_proc(self) -> ProcParams:
        return ProcParams(
            mode=self.mode,
            center_freq=self.center_freq,
            cycles=int(self.cycles),
            sample_rate=float(self.sample_rate),
            expected_len_min_m=float(self.expected_len_min_m),
            expected_len_max_m=float(self.expected_len_max_m),
            wave_speed=float(self.wave_speed),
            system_delay_ns=float(self.system_delay_ns),
            pick_method=self.pick_method,
            pretrigger_s=float(self.pretrigger_ms) * 1e-3,
        )

# ============================= Main Window ==========================================

class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setStyleSheet("""
            QWidget { background: #0b0d12; color: #f4f6f8; font-size:20px; }
            QPushButton { background:#1b1f2a; border:1px solid #2d3344; padding:16px; border-radius:14px; font-size:22px; }
            QPushButton:pressed { background:#273043; }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background:#151925; border:1px solid #263043; padding:12px; border-radius:12px; font-size:22px; }
            QGroupBox { border:1px solid #2d3344; border-radius:14px; margin-top:14px; }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0px 8px; }
            QTabBar::tab { background:#151925; color:#e8ebf0; padding:12px 18px; margin:4px; border-radius:12px; min-height:58px; min-width:90px; font-size:20px; }
            QTabBar::tab:selected { background:#263043; }
            QTabWidget::pane { border-top:1px solid #2d3344; }
        """)
        self.params = Parameters()
        self.proc = SignalProcessor()
        # apply persisted calibration
        self.params.wave_speed = float(self.proc.calibration.get('v_g', 5900.0))
        self.params.system_delay_ns = float(self.proc.calibration.get('t_sys_ns', 0.0))

        # Drivers
        self.sim = SimulatorDriver()
        self.ad2 = AD2Driver()

        self.last_result: Optional[Dict[str, Any]] = None

        self._build_ui()
        self._apply_params_to_sim()

    # ----- UI construction -----
    def _build_ui(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        vbox = QtWidgets.QVBoxLayout(central)

        # Header status bar (compact)
        self.status_lbl = QtWidgets.QLabel("Driver: Simulator | FPS: – | SNR: – dB")
        vbox.addWidget(self.status_lbl)

        # Tabs
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setTabPosition(QtWidgets.QTabWidget.South)
        vbox.addWidget(self.tabs, 1)

        self._build_home_tab()
        # Timers (must exist before building Live tab)
        self.live_timer = QtCore.QTimer(self)
        self.live_timer.setInterval(250)  # 4 Hz acquisition in MVP
        self.live_timer.timeout.connect(self.acquire_and_process)
        self._build_live_tab()
        self._build_params_tab()
        self._build_results_tab()
        self._build_files_tab()

        # Footer buttons
        footer = QtWidgets.QHBoxLayout()
        self.btn_full = QtWidgets.QPushButton("Fullscreen")
        self.btn_full.clicked.connect(lambda: self.showFullScreen())
        self.btn_win = QtWidgets.QPushButton("Windowed")
        self.btn_win.clicked.connect(lambda: self.showNormal())
        footer.addWidget(self.btn_full)
        footer.addWidget(self.btn_win)
        footer.addStretch(1)
        vbox.addLayout(footer)

        # (timer moved earlier to ensure it exists before Live tab wiring)

    def _build_home_tab(self):
        w = QtWidgets.QWidget(); lay = QtWidgets.QVBoxLayout(w)
        title = big_label("PiSonicRod", 32)
        lay.addWidget(title)
        self.last_len_lbl = big_label("Last: –", 28)
        lay.addWidget(self.last_len_lbl)
        self.btn_new = QtWidgets.QPushButton("New Length Test")
        self.btn_new.setFixedHeight(56)
        self.btn_new.clicked.connect(lambda: self.tabs.setCurrentWidget(self.live_tab))
        lay.addWidget(self.btn_new)
        self.tabs.addTab(w, "Home")

    def _build_live_tab(self):
        self.live_tab = QtWidgets.QWidget(); lay = QtWidgets.QVBoxLayout(self.live_tab)
        # Big Length display
        self.len_lbl = big_label("Length = – m", 52)
        lay.addWidget(self.len_lbl)

        # Plot
        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.plot.setLabel('bottom', 'Time', units='µs')
        self.plot.setLabel('left', 'Amplitude', units='arb')
        self.curve = self.plot.plot(pen=pg.mkPen(width=2))
        self.env_curve = self.plot.plot(pen=pg.mkPen((150, 150, 255), width=2))
        self.tx_line = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen((0,200,0), style=QtCore.Qt.DashLine))
        self.rx_line = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen((200,0,0), style=QtCore.Qt.DashLine))
        self.plot.addItem(self.tx_line); self.plot.addItem(self.rx_line)
        lay.addWidget(self.plot, 1)

        # Controls
        h = QtWidgets.QHBoxLayout()
        self.btn_start = QtWidgets.QPushButton("Start Live")
        self.btn_stop = QtWidgets.QPushButton("Stop")
        self.btn_capture = QtWidgets.QPushButton("Single Capture")
        self.btn_save = QtWidgets.QPushButton("Save Result")
        for b in (self.btn_start, self.btn_stop, self.btn_capture, self.btn_save):
            b.setFixedHeight(72)
            h.addWidget(b)
        lay.addLayout(h)

        self.btn_start.clicked.connect(self.live_timer.start)
        self.btn_stop.clicked.connect(self.live_timer.stop)
        self.btn_capture.clicked.connect(self.acquire_and_process)
        self.btn_save.clicked.connect(self.save_current_result)

        self.tabs.addTab(self.live_tab, "Live")

    def _build_params_tab(self):
        w = QtWidgets.QScrollArea(); w.setWidgetResizable(True)
        cont = QtWidgets.QWidget(); form = QtWidgets.QFormLayout(cont)
        w.setWidget(cont)

        # Operator / Expert toggle
        self.chk_operator = QtWidgets.QCheckBox("Operator mode (simple)")
        self.chk_operator.setChecked(True)
        self.chk_operator.toggled.connect(self._update_param_visibility)
        form.addRow(self.chk_operator)

        # Mode
        self.cmb_mode = QtWidgets.QComboBox(); self.cmb_mode.addItems(["pulse_echo", "pitch_catch"])
        form.addRow("Test mode", self.cmb_mode)

        # Velocity & system delay
        self.spin_v = QtWidgets.QDoubleSpinBox(); self.spin_v.setRange(100.0, 10000.0); self.spin_v.setValue(self.params.wave_speed); self.spin_v.setSuffix(" m/s")
        self.spin_tsys = QtWidgets.QDoubleSpinBox(); self.spin_tsys.setRange(0.0, 50000.0); self.spin_tsys.setDecimals(1); self.spin_tsys.setValue(self.params.system_delay_ns); self.spin_tsys.setSuffix(" ns")
        form.addRow("Wave speed v_g", self.spin_v)
        form.addRow("System delay", self.spin_tsys)

        # Expected length range
        self.spin_Lmin = QtWidgets.QDoubleSpinBox(); self.spin_Lmin.setRange(0.05, 10.0); self.spin_Lmin.setValue(self.params.expected_len_min_m); self.spin_Lmin.setSuffix(" m")
        self.spin_Lmax = QtWidgets.QDoubleSpinBox(); self.spin_Lmax.setRange(0.05, 10.0); self.spin_Lmax.setValue(self.params.expected_len_max_m); self.spin_Lmax.setSuffix(" m")
        form.addRow("Expected L min", self.spin_Lmin)
        form.addRow("Expected L max", self.spin_Lmax)

        # Presets (T1–T4)
        preset_box = QtWidgets.QHBoxLayout()
        for name, fc, cyc in [("T1",0.5e6,10),("T2",1.0e6,8),("T3",2.0e6,6),("T4",0.25e6,12)]:
            b = QtWidgets.QPushButton(name); b.setCheckable(False); b.clicked.connect(lambda _, f=fc, c=cyc: self._apply_preset(f,c))
            preset_box.addWidget(b)
        form.addRow(QtWidgets.QLabel("Presets"), self._wrap(preset_box))

        # Advanced (expert)
        self.spin_fc = QtWidgets.QDoubleSpinBox(); self.spin_fc.setRange(1e3, 5e6); self.spin_fc.setDecimals(0); self.spin_fc.setValue(self.params.center_freq); self.spin_fc.setSuffix(" Hz")
        self.spin_cycles = QtWidgets.QSpinBox(); self.spin_cycles.setRange(1, 64); self.spin_cycles.setValue(self.params.cycles)
        self.spin_fs = QtWidgets.QDoubleSpinBox(); self.spin_fs.setRange(100e3, 50e6); self.spin_fs.setDecimals(0); self.spin_fs.setValue(self.params.sample_rate); self.spin_fs.setSuffix(" Hz")
        self.spin_rec = QtWidgets.QDoubleSpinBox(); self.spin_rec.setRange(0.2, 20.0); self.spin_rec.setDecimals(2); self.spin_rec.setValue(self.params.record_ms); self.spin_rec.setSuffix(" ms")
        self.spin_pre = QtWidgets.QDoubleSpinBox(); self.spin_pre.setRange(0.01, 10.0); self.spin_pre.setDecimals(2); self.spin_pre.setValue(self.params.pretrigger_ms); self.spin_pre.setSuffix(" ms")
        self.cmb_pick = QtWidgets.QComboBox(); self.cmb_pick.addItems(["xcorr","first_threshold","envelope_peak"])
        form.addRow("Centre freq", self.spin_fc)
        form.addRow("Cycles", self.spin_cycles)
        form.addRow("Sample rate", self.spin_fs)
        form.addRow("Record length", self.spin_rec)
        form.addRow("Pre-trigger", self.spin_pre)
        form.addRow("Pick method", self.cmb_pick)

        # Attach touch keypad to numeric fields
        for w in [self.spin_v, self.spin_tsys, self.spin_Lmin, self.spin_Lmax, self.spin_fc, self.spin_cycles, self.spin_fs, self.spin_rec, self.spin_pre]:
            w.installEventFilter(self)

        # Driver selection
        self.cmb_driver = QtWidgets.QComboBox(); self.cmb_driver.addItems(["Simulator","AD2 (placeholder)"])
        form.addRow("Driver", self.cmb_driver)

        # Calibration buttons
        cal_box = QtWidgets.QHBoxLayout()
        b1 = QtWidgets.QPushButton("Calibrate: Two rods")
        b2 = QtWidgets.QPushButton("Calibrate: Single rod")
        b3 = QtWidgets.QPushButton("Estimate system delay")
        for b in (b1,b2,b3): b.setFixedHeight(40); cal_box.addWidget(b)
        b1.clicked.connect(self.calibrate_two_rods)
        b2.clicked.connect(self.calibrate_single_rod)
        b3.clicked.connect(self.calibrate_sys_delay)
        form.addRow(self._wrap(cal_box))

        # Apply button
        self.btn_apply = QtWidgets.QPushButton("Apply Parameters")
        self.btn_apply.clicked.connect(self._apply_params_from_ui)
        form.addRow(self.btn_apply)

        self.params_tab = w
        self.tabs.addTab(self.params_tab, "Parameters")
        self._update_param_visibility()

    def _wrap(self, layout: QtWidgets.QLayout) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget(); w.setLayout(layout); return w

    def _build_results_tab(self):
        self.results_tab = QtWidgets.QWidget(); lay = QtWidgets.QVBoxLayout(self.results_tab)
        self.result_len = big_label("Length = – m", 56)
        lay.addWidget(self.result_len)
        self.meta_lbl = QtWidgets.QLabel("ToF=– µs | v_g=– m/s | SNR=– dB | Conf=–")
        lay.addWidget(self.meta_lbl)
        self.btn_save2 = QtWidgets.QPushButton("Save Result")
        self.btn_save2.setFixedHeight(64)
        self.btn_save2.clicked.connect(self.save_current_result)
        lay.addWidget(self.btn_save2)
        lay.addStretch(1)
        self.tabs.addTab(self.results_tab, "Results")

    def _build_files_tab(self):
        self.files_tab = QtWidgets.QWidget(); lay = QtWidgets.QVBoxLayout(self.files_tab)
        self.run_list = QtWidgets.QListWidget()
        lay.addWidget(self.run_list, 1)
        h = QtWidgets.QHBoxLayout()
        self.btn_refresh = QtWidgets.QPushButton("Refresh")
        self.btn_open_http = QtWidgets.QPushButton("Start HTTP (8000)")
        h.addWidget(self.btn_refresh); h.addWidget(self.btn_open_http); h.addStretch(1)
        lay.addLayout(h)
        self.http_thread: Optional[threading.Thread] = None
        self.http_running = False
        self.btn_refresh.clicked.connect(self.refresh_runs)
        self.btn_open_http.clicked.connect(self.toggle_http)
        self.tabs.addTab(self.files_tab, "Files")
        self.refresh_runs()

    # ----- Actions -----
    def _apply_preset(self, fc: float, cycles: int):
        self.spin_fc.setValue(fc)
        self.spin_cycles.setValue(cycles)

    def _update_param_visibility(self):
        op = self.chk_operator.isChecked()
        for w in [self.spin_fc, self.spin_cycles, self.spin_fs, self.spin_rec, self.spin_pre, self.cmb_pick]:
            w.setVisible(not op)
        self.params.operator_mode = op

    # Touch keypad for 3.5" use — open keypad on focus/tap
    def eventFilter(self, obj, event):
        spin_types = (QtWidgets.QDoubleSpinBox, QtWidgets.QSpinBox)
        if isinstance(obj, spin_types) and event.type() in (QtCore.QEvent.MouseButtonPress, QtCore.QEvent.FocusIn):
            try:
                start_val = float(obj.value())
            except Exception:
                start_val = 0.0
            dlg = NumericKeypad(start_val, self)
            def commit(v):
                if isinstance(obj, QtWidgets.QSpinBox):
                    obj.setValue(int(round(v)))
                else:
                    obj.setValue(v)
            dlg.valueCommitted.connect(commit)
            dlg.exec_()
            return True
        return super().eventFilter(obj, event)

    def _apply_params_from_ui(self):
        self.params.mode = self.cmb_mode.currentText()
        self.params.wave_speed = self.spin_v.value()
        self.params.system_delay_ns = self.spin_tsys.value()
        self.params.expected_len_min_m = self.spin_Lmin.value()
        self.params.expected_len_max_m = self.spin_Lmax.value()
        self.params.center_freq = self.spin_fc.value()
        self.params.cycles = self.spin_cycles.value()
        self.params.sample_rate = self.spin_fs.value()
        self.params.record_ms = self.spin_rec.value()
        self.params.pretrigger_ms = self.spin_pre.value()
        self.params.pick_method = self.cmb_pick.currentText()
        self.params.use_simulator = (self.cmb_driver.currentText() == "Simulator")
        # persist calibration if changed
        self.proc.save_calibration(self.params.wave_speed, self.params.system_delay_ns)
        self._apply_params_to_sim()

    def _apply_params_to_sim(self):
        self.sim.fs = self.params.sample_rate
        self.sim.record_ms = self.params.record_ms
        self.sim.pretrigger_ms = self.params.pretrigger_ms
        self.sim.center_freq = self.params.center_freq
        self.sim.cycles = self.params.cycles
        self.sim.v_g = self.params.wave_speed
        self.sim.mode = self.params.mode
        self.sim.system_delay_ns = self.params.system_delay_ns
        # keep length in sim for quick checks
        # (adjust self.sim.length_m with keypad in Home if desired)

    def _choose_driver(self) -> BaseDriver:
        if self.params.use_simulator:
            return self.sim
        if getattr(self.ad2, 'available', False):
            return self.ad2
        # Fallback to simulator with banner
        self.params.use_simulator = True
        self.statusBar().showMessage("AD2 not available — using Simulator")
        return self.sim

    def acquire_and_process(self):
        t0 = time.time()
        drv = self._choose_driver()
        raw, fs = drv.acquire_once()
        par = self.params.to_proc()
        par.sample_rate = fs
        res = self.proc.process(raw, par)
        t1 = time.time()
        fps = 1.0 / max(1e-6, (t1 - t0))

        # Update status
        # Always keep last_result (even on failure) so calibration can read the error cause
        self.last_result = res
        snr_text = f"{res['snr_db']:.1f} dB" if res.get('ok') else "– dB"
        driver_name = 'Simulator' if self.params.use_simulator else 'AD2'
        self.status_lbl.setText(f"Driver: {driver_name} | FPS: {fps:.1f} | SNR: {snr_text}")

        # Update plot & length label
        t_us = np.arange(raw.size) / fs * 1e6
        self.curve.setData(t_us, res.get('xf', raw))
        self.env_curve.setData(t_us, res.get('env', np.zeros_like(raw)))
        # Markers
        if res.get('ok'):
            self.tx_line.setPos(res['t_tx'] * 1e6)
            self.rx_line.setPos(res['t_rx'] * 1e6)
            Lm = res['length_m']
            self.len_lbl.setText(f"Length = {Lm:0.3f} m")
            self.result_len.setText(f"Length = {Lm:0.3f} m")
            self.meta_lbl.setText(
                f"ToF_corr={res['tof_corr']*1e6:0.2f} µs | v_g={res['v_g']:0.1f} m/s | SNR={res['snr_db']:0.1f} dB | Conf={res['confidence']:0.0f}"
            )
            self.last_result = res
            self.last_len_lbl.setText(f"Last: {Lm:0.3f} m")
        else:
            self.tx_line.setPos(-1e9)
            self.rx_line.setPos(-1e9)
            self.len_lbl.setText("Length = – m")

    # ----- Save / Files -----
    def save_current_result(self):
        if not self.last_result or not self.last_result.get('ok'):
            QtWidgets.QMessageBox.warning(self, APP_NAME, "No valid result to save.")
            return
        ts = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
        mode = self.params.mode
        Lm = self.last_result['length_m']
        base = f"{ts}_{mode}_{Lm:0.3f}m"
        # JSON summary
        summary = {
            'timestamp': ts,
            'mode': mode,
            'length_m': float(Lm),
            'tof_s': float(self.last_result['tof']),
            'tof_corr_s': float(self.last_result['tof_corr']),
            'v_g': float(self.params.wave_speed),
            'system_delay_ns': float(self.params.system_delay_ns),
            'center_freq': float(self.params.center_freq),
            'cycles': int(self.params.cycles),
            'fs': float(self.params.sample_rate),
            'pretrigger_ms': float(self.params.pretrigger_ms),
            'expected_length_range_m': [float(self.params.expected_len_min_m), float(self.params.expected_len_max_m)],
            'snr_db': float(self.last_result['snr_db']),
            'confidence': float(self.last_result['confidence']),
        }
        json_path = os.path.join(DATA_DIR, base + '.json')
        with open(json_path, 'w') as f:
            json.dump(summary, f, indent=2)
        # CSV raw + processed
        csv_path = os.path.join(DATA_DIR, base + '.csv')
        raw = self.last_result.get('raw')
        xf = self.last_result.get('xf')
        env = self.last_result.get('env')
        fs = float(self.last_result.get('fs', self.params.sample_rate))
        t_us = np.arange(raw.size) / fs * 1e6
        with open(csv_path, 'w') as f:
            f.write('t_us,raw,filtered,env\n')
            for i in range(raw.size):
                f.write(f"{t_us[i]:.6f},{raw[i]:.6f},{xf[i]:.6f},{env[i]:.6f}\n")
        # PNG plot
        png_path = os.path.join(DATA_DIR, base + '.png')
        exporter = pg_exporters.ImageExporter(self.plot.plotItem)
        exporter.parameters()['width'] = 1200
        exporter.export(png_path)
        QtWidgets.QMessageBox.information(self, APP_NAME, f"Saved:\n{os.path.basename(json_path)}\n{os.path.basename(csv_path)}\n{os.path.basename(png_path)}")
        self.refresh_runs()

    def refresh_runs(self):
        self.run_list.clear()
        files = sorted([f for f in os.listdir(DATA_DIR) if f.endswith('.json')])
        for f in files:
            self.run_list.addItem(f)

    def toggle_http(self):
        if self.http_running:
            self.http_running = False
            self.btn_open_http.setText("Start HTTP (8000)")
            QtWidgets.QMessageBox.information(self, APP_NAME, "HTTP server stop requested. If still serving, it will stop on next request.")
            return
        # Start
        self.http_running = True
        self.btn_open_http.setText("Stop HTTP")
        def serve():
            import http.server, socketserver
            os.chdir(DATA_DIR)
            Handler = http.server.SimpleHTTPRequestHandler
            with socketserver.TCPServer(("", 8000), Handler) as httpd:
                httpd.timeout = 1.0
                while self.http_running:
                    httpd.handle_request()
        t = threading.Thread(target=serve, daemon=True)
        t.start()
        ip = self._get_ip() or "<pi-ip>"
        QtWidgets.QMessageBox.information(self, APP_NAME, f"Download runs at: http://{ip}:8000/")

    def _get_ip(self) -> Optional[str]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return None

    # ----- Calibration flows -----
    def calibrate_two_rods(self):
        # Robust two‑rod calibration with automatic gating and record‑length adjustment
        v = self.params.wave_speed
        mode = self.params.mode
        # Get L1
        L1, ok1 = QtWidgets.QInputDialog.getDouble(self, APP_NAME, "Enter known length L1 (m):", 1.0, 0.05, 20.0, 3)
        if not ok1:
            return
        # Get L2
        L2, ok2 = QtWidgets.QInputDialog.getDouble(self, APP_NAME, "Enter known length L2 (m):", max(1.5, L1+0.2), 0.05, 20.0, 3)
        if not ok2:
            return
        Lmin = min(L1, L2) * 0.8
        Lmax = max(L1, L2) * 1.2
        # Temporarily widen expected gate and ensure record length
        old_Lmin, old_Lmax = self.params.expected_len_min_m, self.params.expected_len_max_m
        old_rec = self.params.record_ms
        self.params.expected_len_min_m, self.params.expected_len_max_m = Lmin, Lmax
        # Compute min record time needed
        tof_max = (2.0 * Lmax / v) if (mode == 'pulse_echo') else (Lmax / v)
        margin_s = max(0.0002, 5.0 * (self.params.cycles / max(1.0, self.params.center_freq)))
        need_ms = (self.params.pretrigger_ms * 1e-3 + self.params.system_delay_ns * 1e-9 + tof_max + margin_s) * 1e3
        if self.params.record_ms < need_ms:
            self.params.record_ms = float(min(20.0, need_ms))
        # Push to widgets & driver
        self.spin_Lmin.setValue(self.params.expected_len_min_m)
        self.spin_Lmax.setValue(self.params.expected_len_max_m)
        self.spin_rec.setValue(self.params.record_ms)
        self._apply_params_from_ui()

        # Helper to capture with retries
        def capture_with_retries(set_sim_length: Optional[float] = None) -> Optional[dict]:
            last_err = ""
            if self.params.use_simulator and set_sim_length is not None:
                self.sim.length_m = float(set_sim_length)
            for k in range(3):
                self.acquire_and_process()
                r = self.last_result
                if r and r.get('ok'):
                    return r
                if r and isinstance(r.get('error'), str):
                    last_err = r.get('error')
                # Widen gate and record length for next attempt (update model first)
                self.params.expected_len_min_m *= 0.9
                self.params.expected_len_max_m *= 1.1
                self.params.record_ms = min(20.0, self.params.record_ms * 1.5)
                # Reflect into UI only if widgets still exist
                try:
                    if hasattr(self, 'spin_Lmin') and not _is_deleted(self.spin_Lmin):
                        self.spin_Lmin.setValue(self.params.expected_len_min_m)
                    if hasattr(self, 'spin_Lmax') and not _is_deleted(self.spin_Lmax):
                        self.spin_Lmax.setValue(self.params.expected_len_max_m)
                    if hasattr(self, 'spin_rec') and not _is_deleted(self.spin_rec):
                        self.spin_rec.setValue(self.params.record_ms)
                except Exception:
                    pass
                self._apply_params_from_ui()
            if last_err:
                self.status_lbl.setText(self.status_lbl.text() + f" | Last error: {last_err}")
            return None

        QtWidgets.QMessageBox.information(self, APP_NAME, "Capturing for L1…")
        r1 = capture_with_retries(L1)
        if not r1:
            QtWidgets.QMessageBox.warning(self, APP_NAME, f"Invalid capture for L1. Reason: {self.last_result.get('error','unknown')}. Try increasing record length / adjusting coupling.")
            # restore and exit
            self.params.expected_len_min_m, self.params.expected_len_max_m = old_Lmin, old_Lmax
            self.params.record_ms = old_rec
            self._apply_params_from_ui()
            return

        QtWidgets.QMessageBox.information(self, APP_NAME, "Capturing for L2…")
        r2 = capture_with_retries(L2)
        if not r2:
            QtWidgets.QMessageBox.warning(self, APP_NAME, "Invalid capture for L2.")
            self.params.expected_len_min_m, self.params.expected_len_max_m = old_Lmin, old_Lmax
            self.params.record_ms = old_rec
            self._apply_params_from_ui()
            return

        t1, t2 = r1['tof'], r2['tof']
        if mode == 'pulse_echo':
            vg = 2.0 * (L2 - L1) / max(1e-12, (t2 - t1))
            tsys = t1 - 2.0 * L1 / max(1e-12, vg)
        else:
            vg = (L2 - L1) / max(1e-12, (t2 - t1))
            tsys = t1 - L1 / max(1e-12, vg)
        tsys_ns = max(0.0, tsys * 1e9)

        # Apply calibration and keep a sensible default gate around [L1, L2]
        self.spin_v.setValue(vg)
        self.spin_tsys.setValue(tsys_ns)
        self.params.expected_len_min_m, self.params.expected_len_max_m = min(L1, L2) * 0.9, max(L1, L2) * 1.1
        self.spin_Lmin.setValue(self.params.expected_len_min_m)
        self.spin_Lmax.setValue(self.params.expected_len_max_m)
        self._apply_params_from_ui()
        QtWidgets.QMessageBox.information(self, APP_NAME, f"Calibrated:
v_g = {vg:0.2f} m/s
 t_sys = {tsys_ns:0.1f} ns")

    def calibrate_single_rod(self):
        Lref, ok = QtWidgets.QInputDialog.getDouble(self, APP_NAME, "Enter known length L_ref (m):", 1.0, 0.01, 100.0, 3)
        if not ok: return
        self.acquire_and_process(); r = self.last_result
        if not r or not r.get('ok'):
            QtWidgets.QMessageBox.warning(self, APP_NAME, "Invalid capture.")
            return
        t_sys = self.params.system_delay_ns * 1e-9
        tof_meas = r['tof']
        if self.params.mode == 'pulse_echo':
            vg = 2.0 * Lref / max(1e-12, (tof_meas - t_sys))
        else:
            vg = Lref / max(1e-12, (tof_meas - t_sys))
        self.spin_v.setValue(vg)
        self._apply_params_from_ui()
        QtWidgets.QMessageBox.information(self, APP_NAME, f"Calibrated v_g = {vg:0.2f} m/s")

    def calibrate_sys_delay(self):
        QtWidgets.QMessageBox.information(self, APP_NAME, "Place probe for minimal path (thick block). Running capture…")
        self.acquire_and_process(); r = self.last_result
        if not r or not r.get('ok'):
            QtWidgets.QMessageBox.warning(self, APP_NAME, "Invalid capture.")
            return
        tsys_ns = r['tof'] * 1e9
        self.spin_tsys.setValue(tsys_ns)
        self._apply_params_from_ui()
        QtWidgets.QMessageBox.information(self, APP_NAME, f"Estimated system delay = {tsys_ns:0.1f} ns")

# ============================= Main ==================================================

def parse_args():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--fullscreen', action='store_true', help='Start in fullscreen kiosk mode')
    ap.add_argument('--windowed', action='store_true', help='Start windowed (default)')
    return ap.parse_args()


def main():
    args = parse_args()
    app = QtWidgets.QApplication(sys.argv)

    # Enable fast drawing
    pg.setConfigOptions(antialias=False, useOpenGL=False, enableExperimental=True)
    # export requires this
    try:
        import pyqtgraph.exporters  # noqa: F401
    except Exception:
        pass

    win = MainWindow()
    if args.fullscreen and not args.windowed:
        win.showFullScreen()
        # hide mouse cursor for kiosk feel
        app.setOverrideCursor(QtCore.Qt.BlankCursor)
    else:
        win.resize(1024, 600)
        win.show()

    sys.exit(app.exec_())


if __name__ == '__main__':
    main()