"""五十音図 — mora list, bank bake, and a tiny phrase renderer."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .analyze import Voiceprint
from .synth import synthesize_mora


@dataclass(frozen=True)
class Mora:
    kana: str
    romaji: str
    cons: str | None
    vowel: str  # a i u e o | n
    row: str
    palatal: bool = False  # 拗音 しゃ/きゃ…


# Traditional chart order. を is realized as [o]; ん is the nasal mora.
GOJUON: list[Mora] = [
    Mora("あ", "a", None, "a", "あ"),
    Mora("い", "i", None, "i", "あ"),
    Mora("う", "u", None, "u", "あ"),
    Mora("え", "e", None, "e", "あ"),
    Mora("お", "o", None, "o", "あ"),
    Mora("か", "ka", "k", "a", "か"),
    Mora("き", "ki", "k", "i", "か"),
    Mora("く", "ku", "k", "u", "か"),
    Mora("け", "ke", "k", "e", "か"),
    Mora("こ", "ko", "k", "o", "か"),
    Mora("さ", "sa", "s", "a", "さ"),
    Mora("し", "shi", "sh", "i", "さ"),
    Mora("す", "su", "s", "u", "さ"),
    Mora("せ", "se", "s", "e", "さ"),
    Mora("そ", "so", "s", "o", "さ"),
    Mora("た", "ta", "t", "a", "た"),
    Mora("ち", "chi", "ch", "i", "た"),
    Mora("つ", "tsu", "ts", "u", "た"),
    Mora("て", "te", "t", "e", "た"),
    Mora("と", "to", "t", "o", "た"),
    Mora("な", "na", "n", "a", "な"),
    Mora("に", "ni", "n", "i", "な"),
    Mora("ぬ", "nu", "n", "u", "な"),
    Mora("ね", "ne", "n", "e", "な"),
    Mora("の", "no", "n", "o", "な"),
    Mora("は", "ha", "h", "a", "は"),
    Mora("ひ", "hi", "h", "i", "は"),
    Mora("ふ", "fu", "f", "u", "は"),
    Mora("へ", "he", "h", "e", "は"),
    Mora("ほ", "ho", "h", "o", "は"),
    Mora("ま", "ma", "m", "a", "ま"),
    Mora("み", "mi", "m", "i", "ま"),
    Mora("む", "mu", "m", "u", "ま"),
    Mora("め", "me", "m", "e", "ま"),
    Mora("も", "mo", "m", "o", "ま"),
    Mora("や", "ya", "y", "a", "や"),
    Mora("ゆ", "yu", "y", "u", "や"),
    Mora("よ", "yo", "y", "o", "や"),
    Mora("ら", "ra", "r", "a", "ら"),
    Mora("り", "ri", "r", "i", "ら"),
    Mora("る", "ru", "r", "u", "ら"),
    Mora("れ", "re", "r", "e", "ら"),
    Mora("ろ", "ro", "r", "o", "ら"),
    Mora("わ", "wa", "w", "a", "わ"),
    Mora("を", "wo", None, "o", "わ"),
    Mora("ん", "n", None, "n", "わ"),
]

DAKUTEN: list[Mora] = [
    Mora("が", "ga", "g", "a", "が"),
    Mora("ぎ", "gi", "g", "i", "が"),
    Mora("ぐ", "gu", "g", "u", "が"),
    Mora("げ", "ge", "g", "e", "が"),
    Mora("ご", "go", "g", "o", "が"),
    Mora("ざ", "za", "z", "a", "ざ"),
    Mora("じ", "ji", "j", "i", "ざ"),
    Mora("ず", "zu", "z", "u", "ざ"),
    Mora("ぜ", "ze", "z", "e", "ざ"),
    Mora("ぞ", "zo", "z", "o", "ざ"),
    Mora("だ", "da", "d", "a", "だ"),
    Mora("で", "de", "d", "e", "だ"),
    Mora("ど", "do", "d", "o", "だ"),
    Mora("ば", "ba", "b", "a", "ば"),
    Mora("び", "bi", "b", "i", "ば"),
    Mora("ぶ", "bu", "b", "u", "ば"),
    Mora("べ", "be", "b", "e", "ば"),
    Mora("ぼ", "bo", "b", "o", "ば"),
    Mora("ぱ", "pa", "p", "a", "ぱ"),
    Mora("ぴ", "pi", "p", "i", "ぱ"),
    Mora("ぷ", "pu", "p", "u", "ぱ"),
    Mora("ぺ", "pe", "p", "e", "ぱ"),
    Mora("ぽ", "po", "p", "o", "ぱ"),
]

# 拗音: same consonant recipes + palatal glide into あ/う/お
YOUON: list[Mora] = [
    Mora("きゃ", "kya", "k", "a", "きゃ", True),
    Mora("きゅ", "kyu", "k", "u", "きゃ", True),
    Mora("きょ", "kyo", "k", "o", "きゃ", True),
    Mora("しゃ", "sha", "sh", "a", "しゃ", True),
    Mora("しゅ", "shu", "sh", "u", "しゃ", True),
    Mora("しょ", "sho", "sh", "o", "しゃ", True),
    Mora("ちゃ", "cha", "ch", "a", "ちゃ", True),
    Mora("ちゅ", "chu", "ch", "u", "ちゃ", True),
    Mora("ちょ", "cho", "ch", "o", "ちゃ", True),
    Mora("にゃ", "nya", "n", "a", "にゃ", True),
    Mora("にゅ", "nyu", "n", "u", "にゃ", True),
    Mora("にょ", "nyo", "n", "o", "にゃ", True),
    Mora("ひゃ", "hya", "h", "a", "ひゃ", True),
    Mora("ひゅ", "hyu", "h", "u", "ひゃ", True),
    Mora("ひょ", "hyo", "h", "o", "ひゃ", True),
    Mora("みゃ", "mya", "m", "a", "みゃ", True),
    Mora("みゅ", "myu", "m", "u", "みゃ", True),
    Mora("みょ", "myo", "m", "o", "みゃ", True),
    Mora("りゃ", "rya", "r", "a", "りゃ", True),
    Mora("りゅ", "ryu", "r", "u", "りゃ", True),
    Mora("りょ", "ryo", "r", "o", "りゃ", True),
    Mora("ぎゃ", "gya", "g", "a", "ぎゃ", True),
    Mora("ぎゅ", "gyu", "g", "u", "ぎゃ", True),
    Mora("ぎょ", "gyo", "g", "o", "ぎゃ", True),
    Mora("じゃ", "ja", "j", "a", "じゃ", True),
    Mora("じゅ", "ju", "j", "u", "じゃ", True),
    Mora("じょ", "jo", "j", "o", "じゃ", True),
    Mora("びゃ", "bya", "b", "a", "びゃ", True),
    Mora("びゅ", "byu", "b", "u", "びゃ", True),
    Mora("びょ", "byo", "b", "o", "びゃ", True),
    Mora("ぴゃ", "pya", "p", "a", "ぴゃ", True),
    Mora("ぴゅ", "pyu", "p", "u", "ぴゃ", True),
    Mora("ぴょ", "pyo", "p", "o", "ぴゃ", True),
]

ALL_MORA = GOJUON + DAKUTEN + YOUON
_BY_KANA = {m.kana: m for m in ALL_MORA}
_BY_ROMAJI = {m.romaji: m for m in ALL_MORA}


def bake_bank(
    vp: Voiceprint,
    include_dakuten: bool = True,
    duration: float = 0.44,
    glide: float = 0.28,
) -> dict[str, np.ndarray]:
    items = ALL_MORA if include_dakuten else GOJUON
    rng = np.random.default_rng(int(vp.f0 * 100) % (2**31))
    bank: dict[str, np.ndarray] = {}
    for mora in items:
        bank[mora.romaji] = synthesize_mora(
            vp,
            mora.cons,
            mora.vowel,
            duration=duration,
            glide=glide,
            rng=rng,
            palatal=mora.palatal,
        )
    return bank


def concat_aiueo(bank: dict[str, np.ndarray], sr: int) -> np.ndarray:
    gap = np.zeros(int(0.06 * sr))
    parts = []
    for r in ("a", "i", "u", "e", "o"):
        parts.append(bank[r])
        parts.append(gap)
    return np.concatenate(parts)


_ROMAJI_KEYS = sorted(_BY_ROMAJI.keys(), key=len, reverse=True)


def _to_hira(text: str) -> str:
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        else:
            out.append(ch)
    return "".join(out)


def parse_phrase(text: str) -> list[Mora]:
    text = _to_hira(text.strip().lower().replace(" ", "").replace("　", ""))
    out: list[Mora] = []
    i = 0
    while i < len(text):
        two = text[i : i + 2]
        if len(two) == 2 and two in _BY_KANA:
            out.append(_BY_KANA[two])
            i += 2
            continue
        ch = text[i]
        if ch in _BY_KANA:
            out.append(_BY_KANA[ch])
            i += 1
            continue
        matched = None
        for key in _ROMAJI_KEYS:
            if text.startswith(key, i):
                matched = _BY_ROMAJI[key]
                i += len(key)
                break
        if matched:
            out.append(matched)
        else:
            i += 1
    return out


def render_phrase(
    bank: dict[str, np.ndarray],
    text: str,
    sr: int,
    gap_sec: float = 0.02,
) -> np.ndarray:
    morae = parse_phrase(text)
    if not morae:
        return np.zeros(int(0.2 * sr))
    gap = np.zeros(int(gap_sec * sr))
    parts = []
    for m in morae:
        wave = bank.get(m.romaji)
        if wave is None:
            continue
        parts.append(wave)
        parts.append(gap)
    return np.concatenate(parts) if parts else np.zeros(int(0.2 * sr))
