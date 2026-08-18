"""HITOKOE desktop factory — no browser."""

from __future__ import annotations

import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np
import soundfile as sf

from engine.analyze import analyze_source
from engine.demo import make_demo_meow
from engine.edit import MoraEdit, apply_edit
from engine.kana import ALL_MORA, GOJUON, Mora
from engine.kana import bake_bank
from engine.synth import ENGINE_REV
from engine.utau import write_utau_dir

NIGHT = "#22182c"
STRIP = "#140e18"
PANEL = "#2f253c"
PHOSPHOR = "#ff7540"
GOLD = "#d9b56a"
WASHI = "#ead9bc"
INK = "#3a2a22"
MINT = "#6eb8ad"
MUTED = "#9a8ca6"

CHART = [
    ["あ", "か", "さ", "た", "な", "は", "ま", "や", "ら", "わ", "ん"],
    ["い", "き", "し", "ち", "に", "ひ", "み", "", "り", "", ""],
    ["う", "く", "す", "つ", "ぬ", "ふ", "む", "ゆ", "る", "", ""],
    ["え", "け", "せ", "て", "ね", "へ", "め", "", "れ", "", ""],
    ["お", "こ", "そ", "と", "の", "ほ", "も", "よ", "ろ", "を", ""],
]


class HitokoeApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("hitouta")
        self.geometry("1180x720")
        self.minsize(980, 640)
        self.configure(bg=NIGHT)
        self._style()

        self.sr = 44100
        self.originals: dict[str, np.ndarray] = {}
        self.edits: dict[str, MoraEdit] = {}
        self.selected: Mora | None = None
        self.kana_btns: dict[str, tk.Button] = {}
        self._busy = False

        self._build()
        self._set_status("给出一段声音材料，生成日语五十音utau样本")

    def _style(self) -> None:
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("TFrame", background=NIGHT)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("TLabel", background=NIGHT, foreground=WASHI, font=("Yu Gothic UI", 10))
        s.configure("Gold.TLabel", background=NIGHT, foreground=GOLD, font=("Consolas", 9))
        s.configure("Title.TLabel", background=NIGHT, foreground=PHOSPHOR, font=("Yu Gothic UI", 22, "bold"))
        s.configure("Head.TLabel", background=PANEL, foreground=GOLD, font=("Yu Gothic UI", 12, "bold"))
        s.configure("Panel.TLabel", background=PANEL, foreground=WASHI, font=("Yu Gothic UI", 10))
        s.configure("Mint.TLabel", background=PANEL, foreground=MINT, font=("Consolas", 12))
        s.configure("TButton", background=PANEL, foreground=WASHI, font=("Yu Gothic UI", 10))
        s.configure("Accent.TButton", background=PHOSPHOR, foreground=STRIP, font=("Yu Gothic UI", 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#ff8d5a")])
        s.configure("Horizontal.TScale", background=PANEL, troughcolor=STRIP)

    def _build(self) -> None:
        top = ttk.Frame(self)
        top.pack(fill="x", padx=18, pady=(14, 8))
        ttk.Label(top, text="hitouta", style="Title.TLabel").pack(side="left")
        ttk.Label(top, text="  给出一段声音材料，生成日语五十音utau样本", style="Gold.TLabel").pack(side="left", padx=(4, 18))
        ttk.Button(top, text="打开音频", command=self.open_audio).pack(side="left", padx=4)
        ttk.Button(top, text="用示例喵叫生成", style="Accent.TButton", command=self.bake_demo).pack(side="left", padx=4)
        ttk.Button(top, text="导出 UTAU 声库", command=self.export_utau).pack(side="left", padx=4)
        self.status = ttk.Label(self, style="Gold.TLabel")
        self.status.pack(fill="x", padx=18)
        ttk.Label(self, text="代码由cursorAI生成", style="Gold.TLabel").pack(fill="x", padx=18, pady=(0, 4))

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=18, pady=10)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        left = ttk.Frame(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        ttk.Label(left, text="喵？（把喵叫、打击音、或者任何音色拖到这里）").pack(anchor="w")
        ttk.Label(left, text="五十音図 · 点一个音进工厂").pack(anchor="w")
        grid = ttk.Frame(left)
        grid.pack(fill="both", expand=True, pady=(8, 0))
        lookup = {m.kana: m for m in GOJUON}
        for r, row in enumerate(CHART):
            for c, kana in enumerate(row):
                if not kana:
                    tk.Frame(grid, bg=NIGHT, width=52, height=52).grid(row=r, column=c, padx=3, pady=3)
                    continue
                mora = lookup[kana]
                btn = tk.Button(
                    grid,
                    text=f"{kana}\n{mora.romaji}",
                    font=("Yu Gothic UI", 11, "bold"),
                    bg=WASHI,
                    fg=INK,
                    activebackground=PHOSPHOR,
                    activeforeground=STRIP,
                    relief="flat",
                    width=5,
                    height=2,
                    command=lambda m=mora: self.select_mora(m),
                )
                btn.grid(row=r, column=c, padx=3, pady=3, sticky="nsew")
                grid.columnconfigure(c, weight=1)
                grid.rowconfigure(r, weight=1)
                self.kana_btns[mora.romaji] = btn

        right = tk.Frame(body, bg=PANEL, highlightbackground=GOLD, highlightthickness=1)
        right.grid(row=0, column=1, sticky="nsew")
        ttk.Label(right, text="单音工厂", style="Head.TLabel").pack(anchor="w", padx=14, pady=(12, 4))
        self.factory_title = ttk.Label(right, text="还没选音", style="Mint.TLabel")
        self.factory_title.pack(anchor="w", padx=14)

        self.wave_canvas = tk.Canvas(right, height=120, bg=STRIP, highlightthickness=0)
        self.wave_canvas.pack(fill="x", padx=14, pady=10)
        self.wave_canvas.bind("<Configure>", lambda _e: self._draw_wave())

        sliders = tk.Frame(right, bg=PANEL)
        sliders.pack(fill="x", padx=14, pady=4)
        self.start_var = tk.DoubleVar(value=0.0)
        self.end_var = tk.DoubleVar(value=1.0)
        self.pitch_var = tk.DoubleVar(value=0.0)
        self._slider(sliders, "剪裁起点", self.start_var, 0.0, 0.9, self._on_slider)
        self._slider(sliders, "剪裁终点", self.end_var, 0.1, 1.0, self._on_slider)
        self._slider(sliders, "音高（半音）", self.pitch_var, -12.0, 12.0, self._on_slider)

        self.meta = ttk.Label(right, text="", style="Panel.TLabel")
        self.meta.pack(anchor="w", padx=14, pady=6)

        acts = tk.Frame(right, bg=PANEL)
        acts.pack(fill="x", padx=14, pady=(4, 16))
        ttk.Button(acts, text="试听", command=self.preview).pack(side="left", padx=3)
        ttk.Button(acts, text="应用这一个音", style="Accent.TButton", command=self.apply_current).pack(side="left", padx=3)
        ttk.Button(acts, text="还原", command=self.reset_current).pack(side="left", padx=3)

    def _slider(self, parent, label, var, lo, hi, cmd) -> None:
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=label, style="Panel.TLabel").pack(anchor="w")
        ttk.Scale(row, from_=lo, to=hi, variable=var, command=lambda _e: cmd()).pack(fill="x")

    def _set_status(self, text: str) -> None:
        self.status.config(text=text)

    def _mark_edited(self, romaji: str) -> None:
        btn = self.kana_btns.get(romaji)
        if not btn:
            return
        edit = self.edits.get(romaji)
        if edit and not edit.is_identity():
            btn.configure(bg=PHOSPHOR, fg=STRIP)
        else:
            btn.configure(bg=WASHI, fg=INK)

    def open_audio(self) -> None:
        path = filedialog.askopenfilename(
            title="选择声音材料",
            filetypes=[("音频", "*.wav *.flac *.ogg *.mp3"), ("全部", "*.*")],
        )
        if path:
            self._bake_path(Path(path))

    def bake_demo(self) -> None:
        self._run_bake(lambda: analyze_source(make_demo_meow(), 44100))

    def _bake_path(self, path: Path) -> None:
        def job():
            audio, sr = sf.read(str(path), always_2d=False)
            return analyze_source(np.asarray(audio, dtype=np.float64), int(sr))

        self._run_bake(job)

    def _run_bake(self, make_vp) -> None:
        if self._busy:
            return
        self._busy = True
        self._set_status("正在改泛音，请稍候…")

        def work():
            try:
                vp = make_vp()
                bank = bake_bank(vp, include_dakuten=True)
                self.after(0, lambda: self._bake_done(vp, bank, None))
            except Exception as exc:  # noqa: BLE001
                self.after(0, lambda: self._bake_done(None, None, str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _bake_done(self, vp, bank, err: str | None) -> None:
        self._busy = False
        if err:
            messagebox.showerror("生成失败", err)
            self._set_status("生成失败")
            return
        self.sr = vp.sr
        self.originals = {k: v.copy() for k, v in bank.items()}
        self.edits = {k: MoraEdit() for k in bank}
        self._set_status(f"{ENGINE_REV} · F0 {vp.f0:.1f} Hz · {len(bank)} 个音 · 点格子进工厂")
        if self.selected and self.selected.romaji in self.originals:
            self.select_mora(self.selected)

    def select_mora(self, mora: Mora) -> None:
        if mora.romaji not in self.originals:
            self._set_status("先生成五十音，再进工厂")
            return
        self.selected = mora
        edit = self.edits[mora.romaji]
        self.factory_title.config(text=f"{mora.kana}  {mora.romaji}")
        self.start_var.set(edit.start)
        self.end_var.set(edit.end)
        self.pitch_var.set(edit.semitones)
        self._draw_wave()
        self._refresh_meta()

    def _current_edit(self) -> MoraEdit:
        start = float(self.start_var.get())
        end = float(self.end_var.get())
        if end - start < 0.05:
            end = min(1.0, start + 0.05)
            self.end_var.set(end)
        return MoraEdit(start=start, end=end, semitones=float(self.pitch_var.get()))

    def _on_slider(self) -> None:
        if not self.selected:
            return
        self._draw_wave()
        self._refresh_meta()

    def _working_wave(self) -> np.ndarray | None:
        if not self.selected:
            return None
        src = self.originals[self.selected.romaji]
        return apply_edit(src, self._current_edit())

    def _draw_wave(self) -> None:
        cv = self.wave_canvas
        cv.delete("all")
        w = max(cv.winfo_width(), 200)
        h = int(cv.cget("height"))
        cv.create_rectangle(0, 0, w, h, fill=STRIP, outline="")
        if not self.selected:
            return
        wave = self.originals[self.selected.romaji]
        n = len(wave)
        step = max(1, n // w)
        mid = h / 2
        pts = []
        for x in range(w):
            i = min(n - 1, x * step)
            y = mid - float(wave[i]) * (h * 0.42)
            pts.extend([x, y])
        if len(pts) >= 4:
            cv.create_line(*pts, fill=PHOSPHOR, width=1)
        start = float(self.start_var.get())
        end = float(self.end_var.get())
        cv.create_line(start * w, 0, start * w, h, fill=GOLD, width=2)
        cv.create_line(end * w, 0, end * w, h, fill=MINT, width=2)
        cv.create_rectangle(0, 0, start * w, h, fill="#000000", stipple="gray50", outline="")
        cv.create_rectangle(end * w, 0, w, h, fill="#000000", stipple="gray50", outline="")

    def _refresh_meta(self) -> None:
        if not self.selected:
            self.meta.config(text="")
            return
        src = self.originals[self.selected.romaji]
        edit = self._current_edit()
        out = apply_edit(src, edit)
        self.meta.config(
            text=f"原长 {len(src)/self.sr*1000:.0f} ms → 现在 {len(out)/self.sr*1000:.0f} ms · 音高 {edit.semitones:+.1f} st"
        )

    def preview(self) -> None:
        wave = self._working_wave()
        if wave is None:
            return
        self._play(wave)

    def apply_current(self) -> None:
        if not self.selected:
            return
        self.edits[self.selected.romaji] = self._current_edit()
        self._mark_edited(self.selected.romaji)
        self._set_status(f"已记下 {self.selected.kana} 的剪裁/音高")

    def reset_current(self) -> None:
        if not self.selected:
            return
        self.edits[self.selected.romaji] = MoraEdit()
        self.start_var.set(0.0)
        self.end_var.set(1.0)
        self.pitch_var.set(0.0)
        self._mark_edited(self.selected.romaji)
        self._draw_wave()
        self._refresh_meta()

    def export_utau(self) -> None:
        if not self.originals:
            messagebox.showinfo("还没有声库", "先生成五十音。")
            return
        folder = filedialog.askdirectory(title="选择导出文件夹（会写入 hitouta 子目录）")
        if not folder:
            return
        bank = {}
        for mora in ALL_MORA:
            src = self.originals.get(mora.romaji)
            if src is None:
                continue
            bank[mora.romaji] = apply_edit(src, self.edits.get(mora.romaji, MoraEdit()))
        out = Path(folder) / "hitouta"
        write_utau_dir(out, bank, self.sr)
        self._set_status(f"已导出 {out}")
        messagebox.showinfo("导出完成", str(out))

    def _play(self, wave: np.ndarray) -> None:
        path = Path(tempfile.gettempdir()) / "hitokoe_preview.wav"
        peak = float(np.max(np.abs(wave))) + 1e-12
        pcm = np.clip(wave / peak * 0.89, -1.0, 1.0)
        sf.write(path, pcm.astype(np.float32), self.sr, subtype="PCM_16")
        try:
            import winsound

            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("无法播放", str(exc))


def main() -> None:
    app = HitokoeApp()
    if len(sys.argv) > 1:
        dropped = Path(sys.argv[1])
        if dropped.is_file():
            app.after(200, lambda: app._bake_path(dropped))
    app.mainloop()


if __name__ == "__main__":
    main()
