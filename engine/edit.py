"""Per-mora crop and pitch for the factory bench."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class MoraEdit:
    start: float = 0.0  # 0–1 of original
    end: float = 1.0
    semitones: float = 0.0

    def is_identity(self) -> bool:
        return self.start <= 0.001 and self.end >= 0.999 and abs(self.semitones) < 0.05


def crop(wave: np.ndarray, start: float, end: float) -> np.ndarray:
    n = len(wave)
    a = int(np.clip(start, 0.0, 0.95) * n)
    b = int(np.clip(end, 0.05, 1.0) * n)
    if b - a < 32:
        b = min(n, a + 32)
    return wave[a:b].copy()


def pitch_shift(wave: np.ndarray, semitones: float, keep_length: bool = True) -> np.ndarray:
    if abs(semitones) < 0.05 or len(wave) < 32:
        return wave.copy()
    factor = float(2 ** (semitones / 12.0))
    n_mid = max(32, int(round(len(wave) / factor)))
    x_old = np.linspace(0.0, 1.0, len(wave), endpoint=False)
    x_mid = np.linspace(0.0, 1.0, n_mid, endpoint=False)
    shifted = np.interp(x_mid, x_old, wave)
    if not keep_length:
        return shifted
    x_new = np.linspace(0.0, 1.0, len(wave), endpoint=False)
    x_src = np.linspace(0.0, 1.0, len(shifted), endpoint=False)
    return np.interp(x_new, x_src, shifted)


def apply_edit(wave: np.ndarray, edit: MoraEdit, keep_length: bool = True) -> np.ndarray:
    out = crop(wave, edit.start, edit.end)
    out = pitch_shift(out, edit.semitones, keep_length=keep_length)
    peak = float(np.max(np.abs(out))) + 1e-12
    return out / peak * 0.75
