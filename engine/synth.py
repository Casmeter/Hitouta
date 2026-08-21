"""Turn one cry into vowels (overtone reshape) and consonants (noise / burst)."""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, filtfilt, iirpeak, lfilter

from .analyze import Voiceprint
from .formants import BANDWIDTHS, CONSONANTS, FRONT_VOWELS, cons_center, vowel_formants

ENGINE_REV = "youon-material-v2"


def _fade(n: int, a: int, b: int) -> np.ndarray:
    env = np.ones(n, dtype=np.float64)
    a = min(a, n // 3)
    b = min(b, n // 3)
    if a:
        env[:a] *= np.linspace(0, 1, a)
    if b:
        env[-b:] *= np.linspace(1, 0, b)
    return env


def _source_contour(vp: Voiceprint, n: int, glide: float) -> np.ndarray:
    track = vp.f0_track.copy()
    if len(track) < 2:
        return np.full(n, vp.f0)
    src = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(track)), track)
    stable = np.full(n, vp.f0)
    return stable * (1.0 - glide) + src * glide


def _color_noise(n: int, vp: Voiceprint, rng: np.random.Generator) -> np.ndarray:
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1.0 / vp.sr)
    profile = np.interp(freqs, vp.noise_freqs, vp.noise_spectrum, left=vp.noise_spectrum[0], right=0)
    spec *= np.sqrt(np.clip(profile, 1e-4, None))
    out = np.fft.irfft(spec, n=n)
    peak = np.max(np.abs(out)) + 1e-12
    return out / peak


def _band(sig: np.ndarray, sr: int, center: float, bw: float) -> np.ndarray:
    ny = sr / 2
    lo = max(40.0, center - bw / 2) / ny
    hi = min(ny - 100.0, center + bw / 2) / ny
    if hi <= lo + 0.02:
        return sig
    b, a = butter(2, [lo, hi], btype="band")
    try:
        return filtfilt(b, a, sig)
    except ValueError:
        return lfilter(b, a, sig)


def _parallel_formants(sig: np.ndarray, sr: int, formants: tuple[float, float, float]) -> np.ndarray:
    """Peak resonators at F1/F2/F3 — the 'boost those overtones' step."""
    out = np.zeros_like(sig)
    ny = sr / 2
    f1, f2, f3 = formants
    if f2 >= 2000:
        gains = (0.65, 1.35, 0.55)
        bws = (80.0, 100.0, 160.0)
    elif f1 >= 700:
        gains = (1.25, 0.85, 0.28)
        bws = (110.0, 140.0, 180.0)
    else:
        gains = (1.0, 0.9, 0.35)
        bws = BANDWIDTHS
    for F, B, g in zip(formants, bws, gains):
        F = float(np.clip(F, 80.0, ny - 80.0))
        Q = float(np.clip(F / B, 2.5, 14.0))
        try:
            b, a = iirpeak(F, Q, fs=sr)
            out += g * lfilter(b, a, sig)
        except ValueError:
            out += g * _band(sig, sr, F, B)
    return out


def _loop_material(wave: np.ndarray, n: int) -> np.ndarray:
    wave = np.asarray(wave, dtype=np.float64)
    if len(wave) < 8:
        return np.zeros(n)
    if len(wave) >= n:
        start = max(0, (len(wave) - n) // 2)
        return wave[start : start + n].copy()
    reps = int(np.ceil(n / max(len(wave), 1)))
    return np.tile(wave, reps)[:n]


def synthesize_vowel(
    vp: Voiceprint,
    vowel: str,
    duration: float = 0.42,
    glide: float = 0.35,
    mix: float = 0.82,
    locus: tuple[float, float] | None = None,
    trans_ms: float = 40.0,
) -> np.ndarray:
    """Reshape the source overtone series toward F1/F2 — the tutorial method."""
    sr = vp.sr
    n = int(duration * sr)
    f0_curve = _source_contour(vp, n, glide)
    phase = np.cumsum(2 * np.pi * f0_curve / sr)
    target = vowel_formants(vowel, vp.f0)
    n_harm = min(56, max(12, int((sr / 2 - 200) / max(vp.f0, 80.0))))
    src = vp.harmonics
    if len(src) < 1:
        src = np.ones(n_harm)
    src = src / (np.max(src) + 1e-12)

    source = np.zeros(n)
    for k in range(1, n_harm + 1):
        if k - 1 < len(src):
            timbre = 0.35 + 0.65 * (src[k - 1] ** 0.4)
        else:
            timbre = 0.35 * (0.85 ** (k - len(src)))
        source += (timbre / (k ** 0.18)) * np.sin(k * phase)
    # pre-emphasis so F2/F3 have something to grab
    source = np.concatenate([[source[0]], source[1:] - 0.72 * source[:-1]])

    filtered = _parallel_formants(source, sr, target)
    donor = vp.voiced if len(vp.voiced) > 64 else vp.audio
    material = _loop_material(donor, n)
    peak_m = float(np.max(np.abs(material))) + 1e-12
    material = material / peak_m
    material = np.concatenate([[material[0]], material[1:] - 0.55 * material[:-1]])
    from_mat = _parallel_formants(material, sr, target)
    trans_n = int(trans_ms * 0.001 * sr) if locus else 0
    if locus and trans_n > 1:
        loc_form = (float(locus[0]), float(locus[1]), target[2])
        loc_wave = _parallel_formants(source, sr, loc_form)
        loc_mat = _parallel_formants(material, sr, loc_form)
        # 1 = palatal/consonant locus, 0 = target vowel. Must stay 0 after the glide.
        blend = np.zeros(n)
        blend[:trans_n] = np.linspace(1.0, 0.0, trans_n)
        filtered = blend * loc_wave + (1.0 - blend) * filtered
        from_mat = blend * loc_mat + (1.0 - blend) * from_mat

    # Inanimate / noisy sources: keep the recording's grain, don't replace it with sines.
    h = float(np.clip(vp.harmonicity, 0.04, 0.98))
    sine_w = mix * (0.36 + 0.64 * h)
    mat_w = 0.20 + 0.58 * (1.0 - h)
    dry = source * (1.0 - mix) * (0.08 + 0.14 * (1.0 - h))
    out = filtered * sine_w + from_mat * mat_w + dry
    grain = vp.residual
    if len(grain) >= n:
        start = (len(grain) - n) // 2
        grain = grain[start : start + n]
    else:
        reps = int(np.ceil(n / max(len(grain), 1)))
        grain = np.tile(grain, reps)[:n]
    grain_amt = 0.07 + 0.34 * (1.0 - h)
    grain = grain * _fade(n, int(0.01 * sr), int(0.04 * sr)) * grain_amt
    out = out / (np.max(np.abs(out)) + 1e-12)
    out = out * _fade(n, int(0.012 * sr), int(0.06 * sr)) + grain
    src_env = np.abs(vp.voiced)
    if len(src_env) > 32:
        src_env = np.convolve(src_env, np.ones(64) / 64, mode="same")
        env = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(src_env)), src_env)
        env = env / (np.max(env) + 1e-12)
        out *= 0.55 + 0.45 * env
    return out / (np.max(np.abs(out)) + 1e-12) * 0.72


def depop(wave: np.ndarray, sr: int) -> np.ndarray:
    """Tame splice clicks / one-sample spikes. Not a denoiser — grain stays."""
    x = np.asarray(wave, dtype=np.float64)
    if len(x) < 32:
        return x.copy()
    x = x - float(np.mean(x))
    # isolated spikes: a sample far from both neighbors
    left, right = x[:-2], x[2:]
    mid = x[1:-1]
    neigh = 0.5 * (left + right)
    jump = np.abs(mid - neigh)
    thr = max(0.22, float(np.median(jump) * 14.0))
    spike = (jump > thr) & (np.abs(mid) > 0.28)
    mid = mid.copy()
    mid[spike] = neigh[spike]
    x[1:-1] = mid
    # don't let a burst dominate the whole mora after peak-normalize
    body = x[int(0.08 * len(x)) : int(0.88 * len(x))]
    if len(body) < 16:
        body = x
    rms = float(np.sqrt(np.mean(body * body))) + 1e-12
    ceiling = min(0.92, rms * 7.5)
    peak = float(np.max(np.abs(x))) + 1e-12
    if peak > ceiling:
        x = np.tanh(x / ceiling) * ceiling
    fade = max(6, int(0.0012 * sr))
    x[:fade] *= np.linspace(0.0, 1.0, fade)
    peak = float(np.max(np.abs(x))) + 1e-12
    return x / peak * 0.72


def _finish(wave: np.ndarray, sr: int) -> np.ndarray:
    out = np.asarray(wave, dtype=np.float64)
    peak = float(np.max(np.abs(out))) + 1e-12
    return out / peak * 0.72


def _buzz(vp: Voiceprint, n: int, amp: float = 0.18) -> np.ndarray:
    t_phase = np.cumsum(2 * np.pi * np.full(n, vp.f0) / vp.sr)
    buzz = np.zeros(n)
    for k in range(1, 8):
        buzz += (1.0 / k) * np.sin(k * t_phase)
    return buzz / (np.max(np.abs(buzz)) + 1e-12) * amp


def _pick_transient(vp: Voiceprint, n: int) -> np.ndarray:
    if not vp.transients:
        src = vp.attack
    else:
        s, e = vp.transients[0]
        src = vp.audio[s:e]
    if len(src) < 16:
        src = vp.attack
    if len(src) >= n:
        return src[:n]
    out = np.zeros(n)
    out[: len(src)] = src
    return out


def synthesize_consonant(
    vp: Voiceprint,
    key: str,
    vowel: str,
    rng: np.random.Generator | None = None,
) -> np.ndarray:
    """Voiceless: similar noise spliced onto the vowel.
    Voiced: same, plus a vocal-fold buzz (the tutorial's step 2).
    Prefer a burst/noise snippet from the source when it exists.
    """
    rng = rng or np.random.default_rng(7)
    spec = CONSONANTS[key]
    sr = vp.sr
    n = max(8, int(spec["dur"] * sr))
    center = cons_center(key, vowel)
    bw = float(spec["bw"])
    kind = spec["type"]

    if kind == "plosive":
        burst = _pick_transient(vp, n)
        burst *= _fade(n, max(4, int(0.0008 * sr)), max(8, n // 5))
        bpeak = float(np.max(np.abs(burst))) + 1e-12
        burst = burst / bpeak * 0.55
        noise = _color_noise(n, vp, rng)
        raw = 0.42 * burst + 0.58 * noise
        raw = _band(raw, sr, center, bw)
        raw *= _fade(n, max(3, int(0.0006 * sr)), max(6, n - 2))
        click_n = min(n, int(0.0009 * sr))
        win = np.hanning(max(4, click_n * 2))[:click_n]
        raw[:click_n] += 0.10 * win * rng.standard_normal(click_n)
    elif kind == "tap":
        raw = _pick_transient(vp, n)
        raw = _band(raw + 0.4 * _color_noise(n, vp, rng), sr, center, bw)
        raw *= np.hanning(n)
    elif kind == "nasal":
        # Color the murmur with the upcoming vowel so み/め don't start as ま.
        murmur = synthesize_vowel(vp, vowel, duration=n / sr, glide=0.08, mix=0.9)
        murmur = murmur[:n] if len(murmur) >= n else np.pad(murmur, (0, n - len(murmur)))
        raw = _band(murmur, sr, 280, 160) * 1.2
        raw = raw + 0.55 * _band(murmur, sr, center, 500)
        if vowel in FRONT_VOWELS:
            _, f2, _ = vowel_formants(vowel, vp.f0)
            raw = raw + 0.5 * _band(murmur, sr, f2, 550)
        raw *= _fade(n, 3, max(6, n // 4))
    elif kind == "glide":
        # Short [j]/[w] hook only — the vowel must carry the あ/う/お.
        vowel_name = "i" if key == "y" else "u"
        hook_ms = min(22.0, 1000.0 * n / sr)
        raw = synthesize_vowel(vp, vowel_name, duration=hook_ms / 1000.0, glide=0.12, mix=0.88)
        raw = raw[:n] if len(raw) >= n else np.pad(raw, (0, n - len(raw)))
        raw *= _fade(n, 2, max(4, n // 3))
    elif kind == "breath":
        raw = _color_noise(n, vp, rng) * 0.7 + 0.3 * vp.residual[:n] if len(vp.residual) >= n else _color_noise(n, vp, rng)
        # h is vowel-colored noise
        f1, f2, f3 = vowel_formants(vowel, vp.f0)
        raw = _band(raw, sr, f2, 1400) + 0.4 * _band(raw, sr, f1, 400)
    else:
        # fricative / affricate
        raw = _color_noise(n, vp, rng)
        keep = 0.28 + 0.52 * (1.0 - float(np.clip(vp.harmonicity, 0.0, 1.0)))
        if len(vp.residual) >= n:
            raw = (1.0 - keep) * raw + keep * vp.residual[:n]
        elif len(vp.audio) >= n:
            raw = (1.0 - keep) * raw + keep * vp.audio[:n]
        raw = _band(raw, sr, center, bw)
        if kind == "affricate":
            burst_n = max(4, int(0.010 * sr))
            burst = _pick_transient(vp, burst_n)
            burst = _band(burst, sr, center * 0.7, bw)
            burst *= _fade(burst_n, 3, max(4, burst_n // 3))
            mix_n = min(burst_n, len(burst), len(raw))
            raw[:mix_n] = 0.78 * raw[:mix_n] + 0.45 * burst[:mix_n]
        raw *= _fade(n, int(0.004 * sr), int(0.01 * sr))

    raw = raw / (np.max(np.abs(raw)) + 1e-12)
    if spec["voice"]:
        raw = raw * 0.72 + _buzz(vp, n, 0.28)
    gap_n = int(spec["gap"] * sr)
    if gap_n:
        raw = np.concatenate([raw, np.zeros(gap_n)])
    return raw * 0.85


def _splice(left: np.ndarray, right: np.ndarray, sr: int, overlap_ms: float = 12.0) -> np.ndarray:
    overlap = min(len(left), len(right), max(2, int(overlap_ms * 0.001 * sr)))
    out = np.zeros(len(left) + len(right) - overlap)
    fade = np.linspace(1.0, 0.0, overlap)
    out[: len(left) - overlap] = left[: len(left) - overlap]
    out[len(left) - overlap : len(left)] = left[-overlap:] * fade + right[:overlap] * (1.0 - fade)
    out[len(left) :] = right[overlap:]
    peak = np.max(np.abs(out)) + 1e-12
    return out / peak * 0.75


def _nasal_onset(vowel_wave: np.ndarray, sr: int, cons: str) -> np.ndarray:
    """Short [m]/[n] closure, then the unchanged oral vowel (み ≈ い)."""
    n = min(len(vowel_wave), int(0.02 * sr))
    if n < 8:
        return vowel_wave
    oral = vowel_wave[:n]
    hum_hz = 220.0 if cons == "m" else 320.0
    hum = _band(oral, sr, hum_hz, 140)
    head = 0.55 * oral + 0.45 * hum
    head *= np.linspace(0.35, 1.0, n)
    out = vowel_wave.copy()
    out[:n] = head
    return out


def _synthesize_youon(
    vp: Voiceprint,
    cons: str,
    vowel: str,
    duration: float,
    glide: float,
    rng: np.random.Generator | None,
) -> np.ndarray:
    """Palatal CV: しゃ = sh+a, きゃ = k + short i + a."""
    i_f1, i_f2, _ = vowel_formants("i", vp.f0)
    already = cons in {"sh", "ch", "j"}
    cons_wave = synthesize_consonant(vp, cons, "i", rng=rng)
    v_wave = synthesize_vowel(
        vp,
        vowel,
        duration=duration,
        glide=glide,
        mix=0.82,
        locus=(float(i_f1), float(i_f2)),
        trans_ms=42.0 if already else 55.0,
    )
    if not already:
        i_hook = synthesize_vowel(vp, "i", duration=0.036, glide=min(glide, 0.12), mix=0.86)
        v_wave = _splice(i_hook, v_wave, vp.sr, overlap_ms=8.0)
    return _finish(_splice(cons_wave, v_wave, vp.sr, overlap_ms=10.0), vp.sr)


def synthesize_mora(
    vp: Voiceprint,
    cons: str | None,
    vowel: str,
    duration: float = 0.44,
    glide: float = 0.28,
    rng: np.random.Generator | None = None,
    palatal: bool = False,
) -> np.ndarray:
    if palatal and cons:
        return _synthesize_youon(vp, cons, vowel, duration, glide, rng)
    # やゆよ: い + あ/う/お. い要短，后面元音必须是纯 a/u/o，不能再往え靠。
    if cons == "y":
        i_wave = synthesize_vowel(vp, "i", duration=0.055, glide=min(glide, 0.15), mix=0.88)
        v_wave = synthesize_vowel(vp, vowel, duration=duration, glide=glide, mix=0.82, locus=None)
        return _finish(_splice(i_wave, v_wave, vp.sr, overlap_ms=10.0), vp.sr)
    # わ: う + あ
    if cons == "w":
        u_wave = synthesize_vowel(vp, "u", duration=0.045, glide=min(glide, 0.15), mix=0.88)
        v_wave = synthesize_vowel(vp, vowel, duration=duration, glide=glide, mix=0.82, locus=None)
        return _finish(_splice(u_wave, v_wave, vp.sr, overlap_ms=10.0), vp.sr)
    # ま行/な行: 主体就是对应的 あいうえお，只在最前面加一点鼻音闭塞
    if cons in {"m", "n"}:
        v_wave = synthesize_vowel(vp, vowel, duration=duration, glide=glide, mix=0.82, locus=None)
        return _finish(_nasal_onset(v_wave, vp.sr, cons), vp.sr)

    locus = None
    trans_ms = 40.0
    if cons:
        spec = CONSONANTS[cons]
        loc_f2 = spec.get("locus_f2")
        if loc_f2:
            f1, _, _ = vowel_formants(vowel, vp.f0)
            loc_f1 = f1 * 0.85
            locus = (float(loc_f1), float(loc_f2))
            if spec["type"] in {"fricative", "affricate"}:
                trans_ms = 35.0
    vowel_wave = synthesize_vowel(
        vp, vowel, duration=duration, glide=glide, locus=locus, trans_ms=trans_ms
    )
    if not cons:
        return _finish(vowel_wave, vp.sr)
    cons_wave = synthesize_consonant(vp, cons, vowel, rng=rng)
    return _finish(_splice(cons_wave, vowel_wave, vp.sr, overlap_ms=10.0), vp.sr)
