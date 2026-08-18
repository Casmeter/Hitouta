"""Per-mora crop, pitch, and optional onset splice for the factory bench."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


PURE_VOWELS = frozenset({"a", "i", "u", "e", "o"})


@dataclass
class MoraEdit:
    start: float = 0.0  # 0–1 of original
    end: float = 1.0
    semitones: float = 0.0
    overlay_romaji: str | None = None  # another gojuon mora used as onset
    overlay_start: float = 0.0
    overlay_end: float = 1.0
    cons_ms: float = 60.0
    trans_ms: float = 18.0

    def is_identity(self) -> bool:
        return (
            self.overlay_romaji is None
            and self.start <= 0.001
            and self.end >= 0.999
            and abs(self.semitones) < 0.05
        )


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


def time_scale(wave: np.ndarray, n_out: int) -> np.ndarray:
    n_out = max(8, int(n_out))
    if len(wave) == n_out:
        return wave.copy()
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    x_old = np.linspace(0.0, 1.0, max(len(wave), 1), endpoint=False)
    return np.interp(x_new, x_old, wave)


def to_mono(audio: np.ndarray) -> np.ndarray:
    wave = np.asarray(audio, dtype=np.float64)
    if wave.ndim == 2:
        wave = wave.mean(axis=1)
    peak = float(np.max(np.abs(wave))) + 1e-12
    return wave / peak * 0.89


def resample_to(wave: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or len(wave) < 2:
        return wave.copy()
    n = max(8, int(round(len(wave) * dst_sr / src_sr)))
    return time_scale(wave, n)


def _splice(left: np.ndarray, right: np.ndarray, overlap: int) -> np.ndarray:
    overlap = int(np.clip(overlap, 2, min(len(left), len(right))))
    out = np.zeros(len(left) + len(right) - overlap)
    fade = np.linspace(1.0, 0.0, overlap)
    out[: len(left) - overlap] = left[: len(left) - overlap]
    out[len(left) - overlap : len(left)] = left[-overlap:] * fade + right[:overlap] * (1.0 - fade)
    out[len(left) :] = right[overlap:]
    return out


def splice_onset(
    base: np.ndarray,
    overlay: np.ndarray,
    sr: int,
    cons_ms: float,
    trans_ms: float,
    overlay_start: float = 0.0,
    overlay_end: float = 1.0,
) -> np.ndarray:
    """Put cropped overlay at the front, then crossfade into the baked mora."""
    clip = crop(overlay, overlay_start, overlay_end)
    n_cons = max(16, int(cons_ms * 0.001 * sr))
    n_trans = max(4, int(trans_ms * 0.001 * sr))
    head = time_scale(clip, n_cons)
    return _splice(head, base, n_trans)


def apply_edit(
    wave: np.ndarray,
    edit: MoraEdit,
    sr: int = 44100,
    overlay: np.ndarray | None = None,
    keep_length: bool = True,
) -> np.ndarray:
    out = crop(wave, edit.start, edit.end)
    out = pitch_shift(out, edit.semitones, keep_length=keep_length)
    if overlay is not None and len(overlay) > 16:
        out = splice_onset(
            out,
            overlay,
            sr,
            cons_ms=edit.cons_ms,
            trans_ms=edit.trans_ms,
            overlay_start=edit.overlay_start,
            overlay_end=edit.overlay_end,
        )
    peak = float(np.max(np.abs(out))) + 1e-12
    return out / peak * 0.75
