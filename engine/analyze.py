"""Pull a 'voiceprint' out of one cry: F0, overtones, noise, transients."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, filtfilt, get_window, stft


@dataclass
class Voiceprint:
    sr: int
    audio: np.ndarray
    f0: float
    f0_track: np.ndarray
    hop: int
    harmonics: np.ndarray
    residual: np.ndarray
    noise_spectrum: np.ndarray
    noise_freqs: np.ndarray
    attack: np.ndarray
    voiced: np.ndarray
    harmonicity: float
    duration: float
    transients: list[tuple[int, int]] = field(default_factory=list)


def _to_mono(audio: np.ndarray) -> np.ndarray:
    if audio.ndim == 2:
        audio = audio.mean(axis=1)
    audio = audio.astype(np.float64)
    peak = np.max(np.abs(audio)) + 1e-12
    return audio / peak * 0.89


def _frame_f0(frame: np.ndarray, sr: int, fmin: float = 70.0, fmax: float = 900.0) -> float:
    x = frame - frame.mean()
    if np.max(np.abs(x)) < 1e-5:
        return 0.0
    corr = np.correlate(x, x, mode="full")
    corr = corr[len(corr) // 2 :]
    corr0 = corr[0] + 1e-12
    min_lag = max(1, int(sr / fmax))
    max_lag = min(len(corr) - 1, int(sr / fmin))
    if max_lag <= min_lag:
        return 0.0
    seg = corr[min_lag:max_lag]
    lag = min_lag + int(np.argmax(seg))
    if corr[lag] / corr0 < 0.28:
        return 0.0
    # parabolic interpolation
    if 1 <= lag < len(corr) - 1:
        a, b, c = corr[lag - 1], corr[lag], corr[lag + 1]
        denom = a - 2 * b + c
        if abs(denom) > 1e-12:
            lag = lag + 0.5 * (a - c) / denom
    return sr / lag


def _f0_track(audio: np.ndarray, sr: int, hop: int = 256) -> np.ndarray:
    win = int(sr * 0.04)
    win = max(win, hop * 2)
    n = 1 + max(0, (len(audio) - win) // hop)
    track = np.zeros(n)
    window = get_window("hann", win)
    for i in range(n):
        start = i * hop
        frame = audio[start : start + win]
        if len(frame) < win:
            frame = np.pad(frame, (0, win - len(frame)))
        track[i] = _frame_f0(frame * window, sr)
    # median fill
    voiced = track[track > 0]
    if len(voiced) == 0:
        return track
    med = float(np.median(voiced))
    for i in range(n):
        if track[i] == 0:
            track[i] = med
        elif abs(track[i] - med) / med > 0.65:
            track[i] = med
    # light smooth
    if n >= 5:
        k = np.ones(5) / 5
        track = np.convolve(track, k, mode="same")
    return track


def _harmonic_amps(audio: np.ndarray, sr: int, f0: float, n_harm: int = 48) -> np.ndarray:
    # Short window so a pitch glide does not smear the overtone ladder.
    win = min(len(audio), int(sr * 0.09))
    start = max(0, (len(audio) - win) // 2)
    audio = audio[start : start + win]
    n = len(audio)
    spec = np.fft.rfft(audio * np.hanning(n))
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    amps = []
    for k in range(1, n_harm + 1):
        target = k * f0
        if target >= sr / 2 - 20:
            break
        idx = int(np.argmin(np.abs(freqs - target)))
        lo = max(0, idx - 3)
        hi = min(len(spec), idx + 4)
        amps.append(float(np.max(np.abs(spec[lo:hi])) / (n / 4)))
    return np.array(amps, dtype=np.float64)


def _residual(audio: np.ndarray, sr: int, f0: float) -> np.ndarray:
    """High-pass + notch the first harmonics → noise texture of the cry."""
    ny = sr / 2
    b, a = butter(3, min(0.92, 1800 / ny), btype="high")
    noisy = filtfilt(b, a, audio)
    # keep original high-frequency hash
    mix = 0.55 * noisy + 0.45 * audio
    peak = np.max(np.abs(mix)) + 1e-12
    return mix / peak * 0.5


def _noise_profile(residual: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    n = min(len(residual), sr)
    spec = np.abs(np.fft.rfft(residual[:n] * np.hanning(n)))
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    spec = spec / (np.max(spec) + 1e-12)
    return spec, freqs


def _transients(audio: np.ndarray, sr: int, hop: int = 128) -> list[tuple[int, int]]:
    win = 256
    n = 1 + max(0, (len(audio) - win) // hop)
    flux = np.zeros(n)
    prev = None
    for i in range(n):
        frame = audio[i * hop : i * hop + win]
        if len(frame) < win:
            frame = np.pad(frame, (0, win - len(frame)))
        mag = np.abs(np.fft.rfft(frame * np.hanning(win)))
        if prev is not None:
            flux[i] = np.sum(np.clip(mag - prev, 0, None))
        prev = mag
    if np.max(flux) < 1e-9:
        return [(0, min(len(audio), int(0.04 * sr)))]
    thr = np.median(flux) + 0.55 * (np.max(flux) - np.median(flux))
    peaks = np.where(flux > thr)[0]
    spans: list[tuple[int, int]] = []
    burst = int(0.035 * sr)
    for p in peaks:
        start = max(0, p * hop - int(0.005 * sr))
        end = min(len(audio), start + burst)
        if spans and start - spans[-1][0] < burst:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end))
        else:
            spans.append((start, end))
    return spans[:8] or [(0, min(len(audio), burst))]


def _best_voiced(audio: np.ndarray, sr: int, f0_track: np.ndarray, hop: int) -> np.ndarray:
    """Take the most harmonic stretch — the 'vowel' part of a meow."""
    if len(audio) < int(0.12 * sr):
        return audio
    start = int(len(audio) * 0.18)
    end = int(len(audio) * 0.82)
    chunk = audio[start:end]
    if len(chunk) < int(0.08 * sr):
        return audio
    return chunk


def analyze_source(audio: np.ndarray, sr: int) -> Voiceprint:
    audio = _to_mono(np.asarray(audio, dtype=np.float64))
    if sr != 44100:
        # resample with Fourier method
        n_out = int(round(len(audio) * 44100 / sr))
        audio = np.interp(
            np.linspace(0, 1, n_out, endpoint=False),
            np.linspace(0, 1, len(audio), endpoint=False),
            audio,
        )
        sr = 44100
    hop = 256
    f0_track = _f0_track(audio, sr, hop=hop)
    voiced = f0_track[f0_track > 0]
    f0 = float(np.median(voiced)) if len(voiced) else 220.0
    f0 = float(np.clip(f0, 80.0, 800.0))
    donor = _best_voiced(audio, sr, f0_track, hop)
    harmonics = _harmonic_amps(donor, sr, f0)
    residual = _residual(audio, sr, f0)
    noise_spectrum, noise_freqs = _noise_profile(residual, sr)
    attack_n = min(len(audio), int(0.06 * sr))
    attack = audio[:attack_n]
    # harmonicity: energy near harmonics vs total (short window, stable F0)
    probe_n = min(len(donor), int(sr * 0.09))
    probe_s = max(0, (len(donor) - probe_n) // 2)
    probe = donor[probe_s : probe_s + probe_n]
    spec = np.abs(np.fft.rfft(probe * np.hanning(len(probe))))
    freqs = np.fft.rfftfreq(len(probe), 1.0 / sr)
    total = np.sum(spec**2) + 1e-12
    harm_e = 0.0
    for k in range(1, min(24, int((sr / 2) / f0))):
        idx = int(np.argmin(np.abs(freqs - k * f0)))
        lo, hi = max(0, idx - 2), min(len(spec), idx + 3)
        harm_e += np.sum(spec[lo:hi] ** 2)
    harmonicity = float(np.clip(harm_e / total, 0, 1))
    return Voiceprint(
        sr=sr,
        audio=audio,
        f0=f0,
        f0_track=f0_track,
        hop=hop,
        harmonics=harmonics,
        residual=residual,
        noise_spectrum=noise_spectrum,
        noise_freqs=noise_freqs,
        attack=attack,
        voiced=donor,
        harmonicity=harmonicity,
        duration=len(audio) / sr,
        transients=_transients(audio, sr),
    )


def spectrogram_image(audio: np.ndarray, sr: int, width: int = 720, height: int = 160):
    from PIL import Image

    nperseg = 512
    _, _, zxx = stft(audio, fs=sr, nperseg=nperseg, noverlap=nperseg - 64)
    mag = np.abs(zxx)
    mag = np.log1p(mag * 40)
    mag = mag / (np.max(mag) + 1e-12)
    # crop to 8 kHz
    max_bin = int(8000 / (sr / nperseg))
    mag = mag[:max_bin]
    mag = np.flipud(mag)
    img = np.zeros((mag.shape[0], mag.shape[1], 3), dtype=np.float64)
    # phosphor: ink → orange → gold
    t = mag
    img[..., 0] = 0.11 + 0.89 * np.clip(t * 1.35, 0, 1)
    img[..., 1] = 0.07 + 0.48 * np.clip(t * t * 1.6, 0, 1)
    img[..., 2] = 0.13 + 0.18 * np.clip(t, 0, 1)
    pil = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGB")
    pil = pil.resize((width, height), Image.Resampling.BILINEAR)
    return pil
