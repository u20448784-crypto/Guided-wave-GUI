#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Enhanced Signal Processing Module for PiSonicRod
Contains all DSP functions and signal processing algorithms
"""

import os
import json
import math
from dataclasses import dataclass
from typing import Dict, Any, Tuple, Optional
import numpy as np

# Optional SciPy imports
try:
    from scipy.signal import hilbert as sp_hilbert
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False

# Configuration paths
CALIB_PATH = os.path.join(os.path.abspath(os.path.dirname(__file__)), "calibration.json")

# ============================= Utility Functions ====================================

def db20(x: float) -> float:
    """Convert linear amplitude to dB (20*log10)"""
    x = max(x, 1e-20)
    return 20.0 * math.log10(x)

def rms(x: np.ndarray) -> float:
    """Calculate RMS value of array"""
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(x.astype(np.float64)))))

def detrend(x: np.ndarray) -> np.ndarray:
    """Remove DC component via mean subtraction (robust & fast)"""
    return x - np.mean(x)

# ============================= DSP Functions ==========================================

def windowed_sinc_bandpass(f1: float, f2: float, fs: float, numtaps: int = 401) -> np.ndarray:
    """
    Create a Hamming-windowed band-pass FIR filter kernel.
    
    Args:
        f1: Lower cutoff frequency (Hz)
        f2: Upper cutoff frequency (Hz)
        fs: Sample rate (Hz)
        numtaps: Number of filter taps (should be odd)
    
    Returns:
        FIR filter coefficients
    """
    if numtaps % 2 == 0:
        numtaps += 1
    
    nyq = fs / 2.0
    f1 = max(1.0, min(abs(f1), nyq * 0.99))
    f2 = max(f1 * 1.05, min(abs(f2), nyq * 0.99))
    
    m = numtaps - 1
    n = np.arange(numtaps) - m / 2.0
    
    # Ideal low-pass filters for f2 and f1
    def sinc_lp(fc: float) -> np.ndarray:
        x = 2 * fc / fs
        h = np.sinc(x * n)
        return x * h
    
    h2 = sinc_lp(f2)
    h1 = sinc_lp(f1)
    h = h2 - h1
    
    # Apply Hamming window
    w = 0.54 - 0.46 * np.cos(2 * np.pi * np.arange(numtaps) / m)
    h *= w
    
    # Normalize gain at passband
    h /= np.sum(h)
    
    return h.astype(np.float32)

def fir_filter(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    """Apply FIR filter using convolution"""
    return np.convolve(x.astype(np.float32), h.astype(np.float32), mode='same')

def analytic_envelope(x: np.ndarray) -> np.ndarray:
    """
    Calculate analytic envelope of signal.
    Uses SciPy if available, otherwise implements Hilbert transform via FFT.
    
    Args:
        x: Input signal
        
    Returns:
        Envelope (magnitude of analytic signal)
    """
    if SCIPY_AVAILABLE:
        return np.abs(sp_hilbert(x))
    
    # Hilbert transform via FFT (no SciPy required)
    N = int(1 << (x.size - 1).bit_length())  # Next power of 2 >= len(x)
    Xf = np.fft.rfft(x, n=N)
    H = np.zeros_like(Xf)
    
    # Create Hilbert transform multiplier
    H[0] = 1.0  # DC component
    if N % 2 == 0:
        H[-1] = 1.0  # Nyquist frequency
        H[1:-1] = 2.0  # Positive frequencies
    else:
        H[1:] = 2.0
    
    xa = np.fft.irfft(Xf * H, n=N)
    xa = xa[:x.size]
    
    return np.abs(xa)

def make_burst(fc: float, cycles: int, fs: float, window: str = 'hann') -> np.ndarray:
    """
    Generate windowed tone burst signal.
    
    Args:
        fc: Center frequency (Hz)
        cycles: Number of cycles
        fs: Sample rate (Hz)
        window: Window type ('hann', 'tukey', 'rect')
        
    Returns:
        Windowed tone burst
    """
    t = np.arange(int(cycles * fs / fc)) / fs
    burst = np.sin(2 * np.pi * fc * t)
    
    if window == 'hann':
        w = np.hanning(burst.size)
    elif window == 'tukey':
        alpha = 0.5
        w = np.ones_like(burst)
        edge = int(alpha * (burst.size - 1) / 2)
        if edge > 0:
            ramp = np.hanning(2 * edge + 2)
            w[:edge + 1] = ramp[:edge + 1]
            w[-(edge + 1):] = ramp[-(edge + 1):]
    else:
        w = np.ones_like(burst)
    
    return (burst * w).astype(np.float32)

def xcorr_fft(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """
    Fast cross-correlation using FFT.
    
    Args:
        x: First signal
        y: Second signal (template)
        
    Returns:
        Cross-correlation result
    """
    n = int(1 << (int(len(x) + len(y) - 1)).bit_length())
    X = np.fft.rfft(x, n=n)
    Y = np.fft.rfft(y, n=n)
    r = np.fft.irfft(X * np.conj(Y), n=n)
    
    # Arrange output like numpy.correlate(mode='full')
    r = np.concatenate((r[-(len(y) - 1):], r[:len(x)]))
    
    return r.astype(np.float32)

def parabolic_refine(y: np.ndarray, i: int) -> float:
    """
    Sub-sample peak refinement using parabolic interpolation.
    
    Args:
        y: Signal array
        i: Peak index
        
    Returns:
        Refined peak position (fractional index)
    """
    i = int(i)
    if i <= 0 or i >= y.size - 1:
        return float(i)
    
    a, b, c = float(y[i - 1]), float(y[i]), float(y[i + 1])
    denom = (a - 2 * b + c)
    
    if denom == 0.0:
        return float(i)
    
    delta = 0.5 * (a - c) / denom
    return float(i) + delta

# ============================= Processing Parameters ==================================

@dataclass
class ProcParams:
    """Signal processing parameters"""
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

# ============================= Signal Processor Class =============================

class SignalProcessor:
    """
    Enhanced signal processor with caching and calibration management
    """
    
    def __init__(self):
        self.template_cache: Dict[Tuple[float, int, float], np.ndarray] = {}
        self.calibration: Dict[str, float] = self._load_calibration()
    
    # ----- Calibration Management -----
    
    def _load_calibration(self) -> Dict[str, float]:
        """Load calibration data from file"""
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
        """Save calibration data to file"""
        self.calibration = {'v_g': float(v_g), 't_sys_ns': float(t_sys_ns)}
        try:
            with open(CALIB_PATH, 'w') as f:
                json.dump(self.calibration, f, indent=2)
        except Exception:
            pass
    
    # ----- Template Management -----
    
    def _get_template(self, fc: float, cycles: int, fs: float) -> np.ndarray:
        """Get cached template or create new one"""
        key = (float(fc), int(cycles), float(fs))
        template = self.template_cache.get(key)
        
        if template is None:
            template = make_burst(fc, cycles, fs, window='hann')
            # Zero-mean template for correlation stability
            template = detrend(template)
            self.template_cache[key] = template
        
        return template
    
    # ----- Core Processing -----
    
    def process(self, raw: np.ndarray, params: ProcParams) -> Dict[str, Any]:
        """
        Process ultrasonic signal and extract ToF measurement.
        
        Args:
            raw: Raw signal data
            params: Processing parameters
            
        Returns:
            Dictionary containing processing results
        """
        result: Dict[str, Any] = {
            'ok': False,
            'error': '',
            'fs': params.sample_rate,
            'mode': params.mode,
            'v_g': params.wave_speed,
            'system_delay_ns': params.system_delay_ns,
        }
        
        fs = float(params.sample_rate)
        
        if raw.size < 32:
            result['error'] = 'Signal too short'
            return result
        
        try:
            # Step 1: Detrend and band-pass filter
            x = detrend(raw.astype(np.float32))
            
            # Auto band limits from center frequency
            f1 = max(1000.0, 0.6 * params.center_freq)
            f2 = min(0.49 * fs, 1.6 * params.center_freq)
            h = windowed_sinc_bandpass(f1, f2, fs, numtaps=401)
            xf = fir_filter(x, h)
            
            # Step 2: Calculate envelope for visualization
            env = analytic_envelope(xf)
            
            # Step 3: Cross-correlation based ToF picking
            template = self._get_template(params.center_freq, params.cycles, fs)
            r_full = xcorr_fft(xf, template)
            
            # Step 4: Find transmit pulse location
            pre_N = max(0, int(params.pretrigger_s * fs))
            tx_left = max(0, int(0.10 * pre_N))
            tx_right = min(x.size - 1, int(1.60 * pre_N) + 3 * template.size)
            
            if tx_right <= tx_left:
                result['error'] = 'Invalid transmit window'
                return result
            
            r_tx = r_full[tx_left:tx_right]
            if r_tx.size < 3:
                result['error'] = 'Pretrigger too small'
                return result
            
            tx_rel = np.argmax(r_tx)
            tx_idx_f = parabolic_refine(r_tx, int(tx_rel)) + tx_left
            
            # Step 5: Physical ToF gating
            v = float(params.wave_speed)
            L_min, L_max = float(params.expected_len_min_m), float(params.expected_len_max_m)
            
            if params.mode == 'pulse_echo':
                tof_min = 2.0 * L_min / v
                tof_max = 2.0 * L_max / v
            else:  # pitch_catch
                tof_min = L_min / v
                tof_max = L_max / v
            
            # Map to sample indices relative to transmit
            rx_left = int(max(0, tx_idx_f + tof_min * fs))
            rx_right = int(min(x.size - 1, tx_idx_f + tof_max * fs))
            
            if rx_right - rx_left < 3:
                result['error'] = 'Invalid gate; adjust expected length or sample rate'
                return result
            
            # Step 6: Find receive echo within gate
            r_rx = r_full[rx_left:rx_right]
            rx_rel = np.argmax(r_rx)
            rx_idx_f = parabolic_refine(r_rx, int(rx_rel)) + rx_left
            
            # Step 7: Calculate timing
            t_tx = tx_idx_f / fs
            t_rx = rx_idx_f / fs
            tof = max(0.0, t_rx - t_tx)
            
            # System delay correction
            t_sys = params.system_delay_ns * 1e-9
            tof_corr = max(0.0, tof - t_sys)
            
            # Step 8: Calculate length
            if params.mode == 'pulse_echo':
                length_m = 0.5 * v * tof_corr
            else:  # pitch_catch
                length_m = v * tof_corr
            
            # Step 9: Quality metrics
            
            # SNR calculation
            noise_seg = xf[:max(1, pre_N)]
            sig_seg = xf[int(rx_idx_f) - template.size: int(rx_idx_f) + template.size]
            snr_db = db20(rms(sig_seg) / max(1e-12, rms(noise_seg)))
            
            # Peak ratio (main vs next highest)
            r_sorted = np.partition(np.abs(r_rx), -2)
            main_peak = float(r_sorted[-1])
            next_peak = float(r_sorted[-2]) if r_sorted.size >= 2 else 1e-12
            peak_ratio = main_peak / max(next_peak, 1e-12)
            
            # Margin: how centered the pick is in the gate (0..1)
            margin = 0.0
            if rx_right > rx_left:
                gate_center = (rx_left + rx_right) / 2.0
                gate_half_width = (rx_right - rx_left) / 2.0
                margin = 1.0 - abs((rx_idx_f - gate_center) / gate_half_width)
                margin = max(0.0, min(1.0, margin))
            
            # Overall confidence score (0..100)
            confidence = (
                max(0.0, min(40.0, snr_db)) / 40.0 * 45.0 +
                max(0.0, min(40.0, 20.0 * math.log10(max(1.0, peak_ratio)))) / 40.0 * 35.0 +
                margin * 20.0
            )
            
            # Step 10: Package results
            result.update({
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
                'length_m': float(length_m),
                'snr_db': float(snr_db),
                'peak_ratio': float(peak_ratio),
                'confidence': float(confidence),
                'gate_samples': (int(rx_left), int(rx_right)),
            })
            
        except Exception as e:
            result['error'] = f'Processing error: {str(e)}'
        
        return result