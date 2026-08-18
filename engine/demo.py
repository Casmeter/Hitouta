"""Built-in electronic meow so the lab can run with no file."""

from __future__ import annotations

import numpy as np


def make_demo_meow(sr: int = 44100, duration: float = 0.72) -> np.ndarray:
    n = int(duration * sr)
    t = np.arange(n) / sr
    # cat-ish glide: 520 → 260 Hz
    f0 = 520 * (260 / 520) ** (t / duration)
    phase = np.cumsum(2 * np.pi * f0 / sr)
    # meow formants: [i] → [a] → [u]
    f1 = np.interp(t, [0, 0.18, 0.45, duration], [280, 820, 860, 420])
    f2 = np.interp(t, [0, 0.18, 0.45, duration], [2300, 1550, 1480, 900])
    f3 = np.full(n, 2600.0)
    out = np.zeros(n)
    for k in range(1, 28):
        freq = f0 * k
        env = (
            _peak(freq, f1, 90, 16)
            + _peak(freq, f2, 120, 14)
            + _peak(freq, f3, 180, 8)
        )
        out += (env / (k ** 0.4)) * np.sin(k * phase)
    noise = np.random.default_rng(3).standard_normal(n)
    onset = np.exp(-t * 18) * 0.12
    out = out / (np.max(np.abs(out)) + 1e-12)
    env = np.sin(np.pi * np.clip(t / duration, 0, 1)) ** 0.7
    out = out * env + noise * onset
    return out / (np.max(np.abs(out)) + 1e-12) * 0.8


def _peak(freq: np.ndarray, center: np.ndarray, bw: float, gain_db: float) -> np.ndarray:
    w = (freq - center) / (bw / 2.0)
    return 10 ** ((gain_db / 20.0) / (1.0 + w * w))
