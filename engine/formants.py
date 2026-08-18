"""Japanese + IPA formant recipes.

Values follow the same idea as the cat-meow tuning tutorials:
reshape the source overtone series toward F1/F2 (and a weak F3).
"""

from __future__ import annotations

# Hz. Female-ish defaults; scaled at runtime from detected F0.
# (F1, F2, F3)
VOWELS = {
    "a": (900, 1380, 2500),   # あ  [a] — more open than [e] / [æ]
    "i": (270, 2550, 3200),   # い  [i]
    "u": (300, 850, 2400),    # う  Japanese [ɯ̟]
    "e": (470, 2200, 2850),   # え  [e] — F1 mid, F2 stays high (not あ)
    "o": (500, 900, 2500),    # お  [o]
    "n": (250, 1200, 2200),   # ん  nasal murmur
}

# Extra IPA used for glides / coloring
IPA = {
    "j": (280, 2200, 3000),
    "w": (300, 610, 2200),
    "y": (235, 2100, 2600),
    "ɯ": (300, 800, 2300),
}

BANDWIDTHS = (90, 120, 180)

# Consonant filter recipes. type: plosive | fricative | affricate | nasal | tap | glide | breath
CONSONANTS = {
    "k":  {"type": "plosive", "center": 1800, "bw": 900, "dur": 0.022, "gap": 0.038, "voice": False, "locus_f2": 1800},
    "g":  {"type": "plosive", "center": 1600, "bw": 900, "dur": 0.028, "gap": 0.022, "voice": True,  "locus_f2": 1700},
    "s":  {"type": "fricative", "center": 6200, "bw": 2200, "dur": 0.090, "gap": 0.0, "voice": False, "locus_f2": 1800},
    "sh": {"type": "fricative", "center": 3400, "bw": 1600, "dur": 0.095, "gap": 0.0, "voice": False, "locus_f2": 2100},
    "t":  {"type": "plosive", "center": 4200, "bw": 1600, "dur": 0.016, "gap": 0.028, "voice": False, "locus_f2": 1800},
    "d":  {"type": "plosive", "center": 3800, "bw": 1500, "dur": 0.020, "gap": 0.016, "voice": True,  "locus_f2": 1700},
    "ch": {"type": "affricate", "center": 3200, "bw": 1400, "dur": 0.070, "gap": 0.012, "voice": False, "locus_f2": 2100},
    "ts": {"type": "affricate", "center": 5200, "bw": 1800, "dur": 0.065, "gap": 0.012, "voice": False, "locus_f2": 1800},
    "n":  {"type": "nasal", "center": 1400, "bw": 400, "dur": 0.025, "gap": 0.0, "voice": True, "locus_f2": 1400},
    "h":  {"type": "breath", "center": 1800, "bw": 2400, "dur": 0.070, "gap": 0.0, "voice": False, "locus_f2": None},
    "f":  {"type": "fricative", "center": 1400, "bw": 1200, "dur": 0.075, "gap": 0.0, "voice": False, "locus_f2": 800},
    "m":  {"type": "nasal", "center": 1100, "bw": 350, "dur": 0.025, "gap": 0.0, "voice": True, "locus_f2": 1100},
    "y":  {"type": "glide", "center": 2200, "bw": 400, "dur": 0.024, "gap": 0.0, "voice": True, "locus_f2": 2400, "locus_f1": "i"},
    "r":  {"type": "tap", "center": 1600, "bw": 700, "dur": 0.022, "gap": 0.0, "voice": True, "locus_f2": 1600},
    "w":  {"type": "glide", "center": 700, "bw": 400, "dur": 0.024, "gap": 0.0, "voice": True, "locus_f2": 700, "locus_f1": "u"},
    "p":  {"type": "plosive", "center": 700, "bw": 600, "dur": 0.014, "gap": 0.030, "voice": False, "locus_f2": 800},
    "b":  {"type": "plosive", "center": 800, "bw": 600, "dur": 0.020, "gap": 0.016, "voice": True,  "locus_f2": 800},
    "z":  {"type": "fricative", "center": 5000, "bw": 2000, "dur": 0.070, "gap": 0.0, "voice": True, "locus_f2": 1800},
    "j":  {"type": "affricate", "center": 3000, "bw": 1400, "dur": 0.060, "gap": 0.0, "voice": True, "locus_f2": 2100},
}

# Front-vowel velar locus: き/ぎ need a higher burst.
FRONT_VOWELS = {"i", "e"}


def vowel_formants(name: str, f0: float) -> tuple[float, float, float]:
    f1, f2, f3 = VOWELS[name]
    # Keep formants in a singable place when the source is very high/low.
    ref = 220.0
    scale = max(0.82, min(1.22, (f0 / ref) ** 0.18))
    return f1 * scale, f2 * scale, f3 * scale


def cons_center(key: str, vowel: str) -> float:
    spec = CONSONANTS[key]
    center = float(spec["center"])
    if key in {"k", "g"} and vowel in FRONT_VOWELS:
        return center + 900
    if spec["type"] == "breath":
        f1, f2, _ = VOWELS[vowel]
        return 0.35 * f1 + 0.65 * f2
    if spec["type"] == "nasal":
        f1, f2, _ = VOWELS[vowel]
        # Labial/alveolar murmur still follows the coming vowel's F2.
        return 0.3 * center + 0.7 * f2
    return center


def nasal_locus(cons: str, vowel: str, f0: float) -> tuple[float, float, float]:
    """F1, F2, transition_ms. Front vowels must not start at ま's F2."""
    f1, f2, _ = vowel_formants(vowel, f0)
    base = float(CONSONANTS[cons]["locus_f2"])
    if vowel in FRONT_VOWELS:
        loc_f1 = min(f1, 420.0)
        loc_f2 = 0.2 * base + 0.8 * f2
        return loc_f1, loc_f2, 28.0
    loc_f1 = f1 * 0.9
    loc_f2 = 0.45 * base + 0.55 * f2
    return loc_f1, loc_f2, 36.0
