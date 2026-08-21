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


def _pv_stretch(wave: np.ndarray, stretch: float, n_fft: int = 2048, hop_a: int = 512) -> np.ndarray:
    """stretch > 1 makes it longer; pitch stays."""
    x = np.asarray(wave, dtype=np.float64)
    if stretch <= 0.0 or abs(stretch - 1.0) < 0.002:
        return x.copy()
    n = len(x)
    n_fft = min(n_fft, 1 << int(np.floor(np.log2(max(n, 64)))))
    n_fft = int(max(256, n_fft))
    hop_a = min(hop_a, n_fft // 4)
    hop_s = max(1, int(round(hop_a * stretch)))
    window = np.hanning(n_fft)
    pad = n_fft
    xp = np.pad(x, (pad, pad))
    n_frames = max(2, 1 + (len(xp) - n_fft) // hop_a)
    bins = n_fft // 2 + 1
    omega = hop_a * 2.0 * np.pi * np.arange(bins) / n_fft
    ph_prev = np.zeros(bins)
    ph_acc = np.zeros(bins)
    y = np.zeros(n_frames * hop_s + n_fft + 16)
    dest = 0
    first = True
    for i in range(n_frames):
        a = i * hop_a
        frame = xp[a : a + n_fft] * window
        spec = np.fft.rfft(frame, n=n_fft)
        mag = np.abs(spec)
        ph = np.angle(spec)
        if first:
            ph_acc = ph.copy()
            ph_prev = ph.copy()
            first = False
        else:
            delta = ph - ph_prev - omega
            delta = (delta + np.pi) % (2.0 * np.pi) - np.pi
            ph_prev = ph
            ph_acc = ph_acc + (omega + delta) * (hop_s / float(hop_a))
        rec = np.fft.irfft(mag * np.exp(1j * ph_acc), n=n_fft).real
        y[dest : dest + n_fft] += rec * window
        dest += hop_s
    expected = max(32, int(round(n * stretch)))
    start = int(round(pad * hop_s / float(hop_a)))
    out = y[start : start + expected]
    if len(out) < 32:
        return time_scale(x, expected)
    src_peak = float(np.max(np.abs(x))) + 1e-12
    out_peak = float(np.max(np.abs(out))) + 1e-12
    return out / out_peak * src_peak


def pitch_shift(wave: np.ndarray, semitones: float, keep_length: bool = True) -> np.ndarray:
    if abs(semitones) < 0.05 or len(wave) < 32:
        return wave.copy()
    factor = float(2 ** (semitones / 12.0))
    if not keep_length:
        return time_scale(wave, max(32, int(round(len(wave) / factor))))
    stretched = _pv_stretch(wave, factor)
    return time_scale(stretched, len(wave))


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
