"""HITOKOE — one cry in, Japanese mora out."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import soundfile as sf

from engine.analyze import analyze_source
from engine.demo import make_demo_meow
from engine.kana import bake_bank, render_phrase
from engine.utau import write_utau_dir


def _load(path: Path | None) -> tuple[np.ndarray, int]:
    if path is None:
        return make_demo_meow(), 44100
    audio, sr = sf.read(str(path), always_2d=False)
    return np.asarray(audio, dtype=np.float64), int(sr)


def cmd_bake(args: argparse.Namespace) -> None:
    audio, sr = _load(Path(args.source) if args.source else None)
    vp = analyze_source(audio, sr)
    print(f"F0 ≈ {vp.f0:.1f} Hz  harmonicity {vp.harmonicity:.2f}  {vp.duration:.2f}s")
    bank = bake_bank(vp, include_dakuten=not args.plain, duration=args.duration, glide=args.glide)
    out = Path(args.out)
    write_utau_dir(out, bank, vp.sr, include_dakuten=not args.plain, name=args.name, include_oto=args.oto)
    print(f"wrote WAV pack ({len(bank)} mora, name={args.name}, oto={args.oto}) → {out.resolve()}")


def cmd_say(args: argparse.Namespace) -> None:
    audio, sr = _load(Path(args.source) if args.source else None)
    vp = analyze_source(audio, sr)
    bank = bake_bank(vp, duration=args.duration, glide=args.glide)
    wave = render_phrase(bank, args.text, vp.sr)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sf.write(out, wave, vp.sr)
    print(f"said {args.text!r} → {out}")


def main() -> None:
    p = argparse.ArgumentParser(description="hitouta：给出一段声音材料，生成日语五十音utau样本")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("bake", help="导出五十音 WAV")
    b.add_argument("source", nargs="?", help="输入音频；省略则用内置电子猫叫")
    b.add_argument("--out", default="bank")
    b.add_argument("--duration", type=float, default=0.44)
    b.add_argument("--glide", type=float, default=0.28, help="0=稳音高（歌），1=保留原叫声滑音")
    b.add_argument("--plain", action="store_true", help="只出清音五十音，不含浊音/半浊音")
    b.add_argument("--name", default="hitouta", help="歌手名 / 声库文件夹名")
    b.add_argument("--oto", action="store_true", help="顺便写一份粗估的 oto.ini（效果不一定好）")
    b.set_defaults(func=cmd_bake)

    s = sub.add_parser("say", help="用这段音色念一句假名/罗马音")
    s.add_argument("text")
    s.add_argument("source", nargs="?")
    s.add_argument("--out", default="phrase.wav")
    s.add_argument("--duration", type=float, default=0.32)
    s.add_argument("--glide", type=float, default=0.22)
    s.set_defaults(func=cmd_say)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
