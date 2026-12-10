#!/usr/bin/env python3
"""EBU R128 integrated-loudness measurement and normalisation for dry voice takes.

K-weighting follows ITU-R BS.1770-4 (high shelf, then high-pass). Blocks are 400 ms
with a 100 ms hop. The absolute gate is −70 LUFS and the relative gate is −10 LU.
Short calls under one block are measured as a single block.

The result is a gain change only. Bandwidth, compression, noise and key clicks stay
out of the file so the same take can be coloured live for the deck or underwater.
"""
from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

TARGET_LUFS = -18.0
TRUE_PEAK_DB = -1.5
SAMPLE_RATE = 48000


def _k_coefficients(rate: int):
    """Biquad pairs (b, a) for the R128 pre-filter and the R128 high-pass."""
    def shelf():
        f0 = 1681.974450955533
        gain = 3.999843853973347
        quality = 0.7071752369554196
        k = math.tan(math.pi * f0 / rate)
        vh = 10 ** (gain / 20.0)
        vb = vh ** 0.4996667741545416
        a0 = 1.0 + k / quality + k * k
        b0 = (vh + vb * k / quality + k * k) / a0
        b1 = 2.0 * (k * k - vh) / a0
        b2 = (vh - vb * k / quality + k * k) / a0
        a1 = 2.0 * (k * k - 1.0) / a0
        a2 = (1.0 - k / quality + k * k) / a0
        return (b0, b1, b2), (1.0, a1, a2)

    def highpass():
        f0 = 38.13547087602444
        quality = 0.5003270373238773
        k = math.tan(math.pi * f0 / rate)
        a0 = 1.0 + k / quality + k * k
        b0 = 1.0 / a0
        b1 = -2.0 / a0
        b2 = 1.0 / a0
        a1 = 2.0 * (k * k - 1.0) / a0
        a2 = (1.0 - k / quality + k * k) / a0
        return (b0, b1, b2), (1.0, a1, a2)

    return shelf(), highpass()


def _filter(samples: np.ndarray, b, a) -> np.ndarray:
    try:
        from scipy.signal import lfilter
    except ImportError:
        return _filter_python(samples, b, a)
    return lfilter(b, a, samples).astype(np.float64)


def _filter_python(samples: np.ndarray, b, a) -> np.ndarray:
    output = np.zeros(len(samples), dtype=np.float64)
    b0, b1, b2 = b
    a1 = a[1]
    a2 = a[2]
    x1 = 0.0
    x2 = 0.0
    y1 = 0.0
    y2 = 0.0
    for index, sample in enumerate(samples):
        value = float(sample)
        current = b0 * value + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = value
        y2 = y1
        y1 = current
        output[index] = current
    return output


def _block_powers(weighted: np.ndarray, rate: int) -> np.ndarray:
    window = int(round(0.4 * rate))
    hop = int(round(0.1 * rate))
    if len(weighted) < window:
        if len(weighted) == 0:
            return np.array([0.0])
        return np.array([float(np.mean(weighted * weighted))])
    powers = []
    start = 0
    while start + window <= len(weighted):
        block = weighted[start:start + window]
        powers.append(float(np.mean(block * block)))
        start += hop
    return np.array(powers, dtype=np.float64)


def _power_to_lufs(power: float) -> float:
    if power <= 1e-12:
        return -120.0
    return -0.691 + 10.0 * math.log10(power)


def integrated_lufs(samples: np.ndarray, rate: int = SAMPLE_RATE) -> float:
    """Integrated loudness of a mono float signal in LUFS."""
    if len(samples) == 0:
        return -120.0
    shelf, highpass = _k_coefficients(rate)
    weighted = _filter(_filter(np.asarray(samples, dtype=np.float64), *shelf), *highpass)
    powers = _block_powers(weighted, rate)
    loudness = np.array([_power_to_lufs(power) for power in powers])
    absolute = powers[loudness >= -70.0]
    if len(absolute) == 0:
        return -120.0
    ungated = _power_to_lufs(float(np.mean(absolute)))
    relative = ungated - 10.0
    gated = absolute[np.array([_power_to_lufs(power) for power in absolute]) >= relative]
    if len(gated) == 0:
        return ungated
    return _power_to_lufs(float(np.mean(gated)))


def true_peak(samples: np.ndarray) -> float:
    """Approximate true peak with 4× linear oversampling."""
    if len(samples) == 0:
        return 0.0
    if len(samples) == 1:
        return float(abs(samples[0]))
    source = np.arange(len(samples))
    grid = np.linspace(0, len(samples) - 1, (len(samples) - 1) * 4 + 1)
    return float(np.max(np.abs(np.interp(grid, source, samples))))


def normalize(samples: np.ndarray, rate: int = SAMPLE_RATE,
              target: float = TARGET_LUFS, peak_db: float = TRUE_PEAK_DB):
    """Return (audio, measured_lufs, limited) at the target loudness, mono float."""
    measured = integrated_lufs(samples, rate)
    gain_db = target - measured
    scaled = np.asarray(samples, dtype=np.float64) * (10 ** (gain_db / 20.0))
    limit = 10 ** (peak_db / 20.0)
    peak = true_peak(scaled)
    limited = False
    if peak > limit and peak > 0:
        scaled *= limit / peak
        limited = True
    return np.clip(scaled, -1.0, 1.0), measured, limited


def read_wav(path: Path):
    """Read a PCM wav as mono float64 in −1..1 and its sample rate."""
    with wave.open(str(path), 'rb') as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    if width == 2:
        data = np.frombuffer(frames, dtype='<i2').astype(np.float64) / 32768.0
    elif width == 4:
        data = np.frombuffer(frames, dtype='<i4').astype(np.float64) / 2147483648.0
    elif width == 1:
        data = (np.frombuffer(frames, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    else:
        raise RuntimeError(f'{path} uses {width * 8}-bit samples; expected 16-bit wav')
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def write_wav(path: Path, samples: np.ndarray, rate: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(np.asarray(samples, dtype=np.float64), -1.0, 1.0)
    pcm = (clipped * 32767.0).astype('<i2')
    with wave.open(str(path), 'wb') as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def resample(samples: np.ndarray, source_rate: int, target_rate: int = SAMPLE_RATE) -> np.ndarray:
    if source_rate == target_rate or len(samples) == 0:
        return np.asarray(samples, dtype=np.float64)
    duration = len(samples) / source_rate
    count = max(1, int(round(duration * target_rate)))
    source = np.linspace(0.0, duration, num=len(samples), endpoint=False)
    target = np.linspace(0.0, duration, num=count, endpoint=False)
    return np.interp(target, source, samples).astype(np.float64)
