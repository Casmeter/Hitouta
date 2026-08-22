"""hitouta desktop factory — spectrogram bench, no browser."""

from __future__ import annotations

import ctypes
import sys
import tempfile
import threading
import tkinter as tk
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np
import soundfile as sf
from PIL import ImageTk

from engine.analyze import analyze_source, spectrogram_image
from engine.demo import make_demo_meow
from engine.edit import PURE_VOWELS, MoraEdit, apply_edit, resample_to, to_mono
from engine.kana import ALL_MORA, DAKUTEN, GOJUON, YOUON, Mora, bake_bank
from engine.synth import ENGINE_REV, depop
from engine.utau import sanitize_singer_name, write_utau_dir

NIGHT = "#22182c"
STRIP = "#140e18"
PANEL = "#2f253c"
PHOSPHOR = "#ff7540"
GOLD = "#d9b56a"
WASHI = "#ead9bc"
INK = "#3a2a22"
MINT = "#6eb8ad"
MUTED = "#9a8ca6"
LINE = "#4a3b2a"

CHART = [
    ["あ", "か", "さ", "た", "な", "は", "ま", "や", "ら", "わ", "ん"],
    ["い", "き", "し", "ち", "に", "ひ", "み", "", "り", "", ""],
    ["う", "く", "す", "つ", "ぬ", "ふ", "む", "ゆ", "る", "", ""],
    ["え", "け", "せ", "て", "ね", "へ", "め", "", "れ", "", ""],
    ["お", "こ", "そ", "と", "の", "ほ", "も", "よ", "ろ", "を", ""],
]


class VScroll(tk.Frame):
    """Vertical mouse-wheel + scrollbar pane."""

    def __init__(self, master, bg: str, **kw) -> None:
        super().__init__(master, bg=bg, **kw)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.bar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._stretch)

    def _stretch(self, event) -> None:
        self.canvas.itemconfigure(self._win, width=event.width)

    def contains(self, x_root: int, y_root: int) -> bool:
        try:
            x0, y0 = self.winfo_rootx(), self.winfo_rooty()
            return x0 <= x_root <= x0 + self.winfo_width() and y0 <= y_root <= y0 + self.winfo_height()
        except tk.TclError:
            return False

    def wheel(self, delta: int) -> None:
        self.canvas.yview_scroll(int(-delta / 120), "units")


def _enable_win_drop(widget: tk.Misc, callback) -> object | None:
    """Accept Explorer file drops on a Tk window (Windows)."""
    if sys.platform != "win32":
        return None
    try:
        widget.update_idletasks()
        hwnd = int(widget.wm_frame(), 16)
        WM_DROPFILES = 0x0233
        GWL_WNDPROC = -4
        LRESULT = ctypes.c_longlong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM)
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        shell32.DragAcceptFiles(wintypes.HWND(hwnd), True)
        get_long = user32.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.GetWindowLongW
        set_long = user32.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.SetWindowLongW
        call_proc = user32.CallWindowProcW
        old = get_long(wintypes.HWND(hwnd), GWL_WNDPROC)

        def proc(h, msg, wparam, lparam):
            if msg == WM_DROPFILES:
                count = shell32.DragQueryFileW(wparam, 0xFFFFFFFF, None, 0)
                paths = []
                for i in range(count):
                    n = shell32.DragQueryFileW(wparam, i, None, 0) + 1
                    buf = ctypes.create_unicode_buffer(n)
                    shell32.DragQueryFileW(wparam, i, buf, n)
                    paths.append(buf.value)
                shell32.DragFinish(wparam)
                widget.after(0, lambda p=paths: callback(p))
                return 0
            return call_proc(ctypes.c_void_p(old), h, msg, wparam, lparam)

        new_proc = WNDPROC(proc)
        set_long(wintypes.HWND(hwnd), GWL_WNDPROC, ctypes.cast(new_proc, ctypes.c_void_p).value)
        return new_proc
    except Exception:
        return None


class HitokoeApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("hitouta")
        self.geometry("1280x840")
        self.minsize(1080, 720)
        self.configure(bg=NIGHT)
        self._style()

        self.sr = 44100
        self.originals: dict[str, np.ndarray] = {}
        self.edits: dict[str, MoraEdit] = {}
        self.selected: Mora | None = None
        self.kana_btns: dict[str, tk.Button] = {}
        self._busy = False
        self._source_audio: np.ndarray | None = None
        self._drop_hook = None
        self._photos: dict[str, object] = {}
        self._redraw_job: str | None = None

        self._build()
        self._drop_hook = _enable_win_drop(self, self._on_files_dropped)
        self._set_status("给出一段声音材料，生成日语五十音utau样本")

    def _style(self) -> None:
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("TFrame", background=NIGHT)
        s.configure("TLabel", background=NIGHT, foreground=WASHI, font=("Yu Gothic UI", 10))
        s.configure("Gold.TLabel", background=NIGHT, foreground=GOLD, font=("Consolas", 9))
        s.configure("Title.TLabel", background=NIGHT, foreground=PHOSPHOR, font=("Yu Mincho", 28, "bold"))
        s.configure("Lede.TLabel", background=NIGHT, foreground=MUTED, font=("Yu Gothic UI", 11))
        s.configure("Head.TLabel", background=PANEL, foreground=GOLD, font=("Yu Gothic UI", 12, "bold"))
        s.configure("Panel.TLabel", background=PANEL, foreground=WASHI, font=("Yu Gothic UI", 10))
        s.configure("Mint.TLabel", background=PANEL, foreground=MINT, font=("Consolas", 13))
        s.configure("Mute.TLabel", background=PANEL, foreground=MUTED, font=("Yu Gothic UI", 9))
        s.configure("MeterK.TLabel", background=NIGHT, foreground=GOLD, font=("Consolas", 9))
        s.configure("MeterV.TLabel", background=NIGHT, foreground=MINT, font=("Consolas", 16))
        s.configure("TButton", background=PANEL, foreground=WASHI, font=("Yu Gothic UI", 10))
        s.configure("Accent.TButton", background=PHOSPHOR, foreground=STRIP, font=("Yu Gothic UI", 10, "bold"))
        s.map("Accent.TButton", background=[("active", "#ff8d5a")])
        s.configure("Horizontal.TScale", background=PANEL, troughcolor=STRIP)
        s.configure("Vertical.TScrollbar", background=PANEL, troughcolor=STRIP, arrowcolor=GOLD)

    def _build(self) -> None:
        mast = tk.Frame(self, bg=NIGHT)
        mast.pack(fill="x", padx=22, pady=(14, 6))
        left_m = tk.Frame(mast, bg=NIGHT)
        left_m.pack(side="left", fill="x", expand=True)
        tk.Label(left_m, text="HITOUTA", bg=NIGHT, fg=GOLD, font=("Consolas", 10)).pack(anchor="w")
        ttk.Label(left_m, text="hitouta", style="Title.TLabel").pack(anchor="w")
        ttk.Label(left_m, text="给出一段声音材料，生成日语五十音utau样本", style="Lede.TLabel").pack(anchor="w")

        meters = tk.Frame(mast, bg=NIGHT)
        meters.pack(side="right")
        self.m_f0, self.m_harm, self.m_rev, self.m_count = (
            self._meter(meters, "F0", "— Hz"),
            self._meter(meters, "谐波", "—"),
            self._meter(meters, "引擎", "—"),
            self._meter(meters, "假名", "0"),
        )

        rib_lab = tk.Frame(self, bg=NIGHT)
        rib_lab.pack(fill="x", padx=22)
        tk.Label(rib_lab, text="VOICEPRINT  声纹 / 频谱", bg=NIGHT, fg=GOLD, font=("Consolas", 9)).pack(side="left")
        self.ribbon_status = tk.Label(rib_lab, text="喵？", bg=NIGHT, fg=MUTED, font=("Yu Gothic UI", 9))
        self.ribbon_status.pack(side="right")
        self.ribbon = tk.Canvas(self, height=118, bg=STRIP, highlightthickness=1, highlightbackground=GOLD)
        self.ribbon.pack(fill="x", padx=22, pady=(4, 10))
        self.ribbon.bind("<Configure>", lambda _e: self._schedule_redraw())

        bench = tk.Frame(self, bg=NIGHT)
        bench.pack(fill="x", padx=22, pady=(0, 8))
        self.drop = tk.Frame(bench, bg="#2a1c28", highlightbackground=PHOSPHOR, highlightthickness=1, cursor="hand2")
        self.drop.pack(side="left", fill="both", expand=True, padx=(0, 12))
        self.drop.bind("<Button-1>", lambda _e: self.open_audio())
        self.drop_kana = tk.Label(self.drop, text="喵？", bg="#2a1c28", fg=PHOSPHOR, font=("Yu Mincho", 28))
        self.drop_kana.pack(anchor="w", padx=16, pady=(12, 0))
        self.drop_title = tk.Label(
            self.drop,
            text="（把喵叫、打击音、或者任何音色拖到这里）",
            bg="#2a1c28",
            fg=WASHI,
            font=("Yu Gothic UI", 11),
        )
        self.drop_title.pack(anchor="w", padx=16)
        tk.Label(self.drop, text="点这里选文件，或直接把音频拖进窗口", bg="#2a1c28", fg=MUTED, font=("Yu Gothic UI", 9)).pack(
            anchor="w", padx=16, pady=(4, 14)
        )
        for w in (self.drop, self.drop_kana, self.drop_title):
            w.bind("<Button-1>", lambda _e: self.open_audio())

        dials = tk.Frame(bench, bg=PANEL, highlightbackground=GOLD, highlightthickness=1)
        dials.pack(side="right", fill="y")
        inner = tk.Frame(dials, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=12, pady=10)
        self.glide_var = tk.DoubleVar(value=0.28)
        self.dur_var = tk.DoubleVar(value=0.44)
        self.global_pitch_var = tk.DoubleVar(value=0.0)
        self._slider(inner, "滑音 ←→ 稳音", self.glide_var, 0.0, 1.0, self._sync_dials, fmt=lambda v: f"保留 {v*100:.0f}% 原滑音")
        self._slider(inner, "每拍长度", self.dur_var, 0.22, 0.70, self._sync_dials, fmt=lambda v: f"{v:.2f} s")
        self._slider(
            inner,
            "整库降调 ←→ 升调",
            self.global_pitch_var,
            -12.0,
            12.0,
            self._on_global_pitch,
            fmt=lambda v: "不升不降" if abs(v) < 0.05 else (f"降 {-v:.1f} 半音" if v < 0 else f"升 {v:.1f} 半音"),
        )
        self.depop_var = tk.BooleanVar(value=False)
        depop_row = tk.Frame(inner, bg=PANEL)
        depop_row.pack(fill="x", pady=(8, 0))
        tk.Label(depop_row, text="去掉爆音", bg=PANEL, fg=GOLD, font=("Yu Gothic UI", 9)).pack(anchor="w")
        tk.Checkbutton(
            depop_row,
            text="开（关=原样，开=试听/导出时再处理，不改已生成的底）",
            variable=self.depop_var,
            command=self._on_global_pitch,
            bg=PANEL,
            fg=WASHI,
            selectcolor=STRIP,
            activebackground=PANEL,
            activeforeground=WASHI,
            font=("Yu Gothic UI", 9),
        ).pack(anchor="w")
        self.depop_help_on = False
        self.depop_help = tk.Label(
            depop_row,
            text=(
                "爆音不是日语か/た本身的送气，而是波形里突然的尖刺，听起来像「啪」「咔」一下。\n"
                "来源：辅音接到元音时接口没对齐；合成清辅音时加的短点击；"
                "素材开头的打击被套到每个音上；峰值拉齐时把那一下放大。\n"
                "打开后只在试听和导出时压这些尖刺，不洗底噪。"
            ),
            bg="#261c30",
            fg=WASHI,
            font=("Yu Gothic UI", 8),
            wraplength=280,
            justify="left",
            padx=8,
            pady=8,
        )

        def _toggle_depop_help() -> None:
            self.depop_help_on = not self.depop_help_on
            if self.depop_help_on:
                self.depop_help.pack(fill="x", pady=(6, 0))
                help_btn.config(text="收起：爆音是什么、从哪来")
            else:
                self.depop_help.pack_forget()
                help_btn.config(text="展开：爆音是什么、从哪来")

        help_btn = tk.Button(
            depop_row,
            text="展开：爆音是什么、从哪来",
            command=_toggle_depop_help,
            bg=PANEL,
            fg=GOLD,
            activebackground=PANEL,
            activeforeground=PHOSPHOR,
            relief="flat",
            font=("Yu Gothic UI", 8),
            cursor="hand2",
            anchor="w",
        )
        help_btn.pack(fill="x", pady=(4, 0))
        name_row = tk.Frame(inner, bg=PANEL)
        name_row.pack(fill="x", pady=(8, 0))
        tk.Label(name_row, text="歌手名（声库名）", bg=PANEL, fg=GOLD, font=("Yu Gothic UI", 9)).pack(anchor="w")
        self.singer_var = tk.StringVar(value="hitouta")
        tk.Entry(name_row, textvariable=self.singer_var, bg=STRIP, fg=WASHI, insertbackground=WASHI, relief="flat").pack(
            fill="x", pady=(4, 0), ipady=3
        )
        self.include_oto_var = tk.BooleanVar(value=False)
        oto_row = tk.Frame(name_row, bg=PANEL)
        oto_row.pack(fill="x", pady=(6, 0))
        tk.Checkbutton(
            oto_row,
            text="是否生成 oto 文件",
            variable=self.include_oto_var,
            bg=PANEL,
            fg=WASHI,
            selectcolor=STRIP,
            activebackground=PANEL,
            activeforeground=WASHI,
            font=("Yu Gothic UI", 9),
        ).pack(anchor="w")
        tk.Label(
            oto_row,
            text="效果不一定好，可能需要去 UTAU 手动生成",
            bg="#d9b56a",
            fg="#2a1c10",
            font=("Yu Gothic UI", 8),
            padx=6,
            pady=2,
        ).pack(anchor="w", pady=(4, 0))
        acts = tk.Frame(inner, bg=PANEL)
        acts.pack(fill="x", pady=(8, 0))
        ttk.Button(acts, text="调出五十音", style="Accent.TButton", command=self.bake_from_drop).pack(side="left", padx=3)
        ttk.Button(acts, text="用示例喵叫生成", command=self.bake_demo).pack(side="left", padx=3)
        ttk.Button(acts, text="导出样本包", command=self.export_utau).pack(side="left", padx=3)

        self.status = ttk.Label(self, style="Gold.TLabel")
        self.status.pack(fill="x", padx=22)

        body = tk.Frame(self, bg=NIGHT)
        body.pack(fill="both", expand=True, padx=22, pady=8)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        self._scrolls: list[VScroll] = []
        left_sc = VScroll(body, NIGHT)
        left_sc.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self._scrolls.append(left_sc)
        left = left_sc.inner
        tk.Label(left, text="五十音図  ·  点一个音，右边改它", bg=NIGHT, fg=GOLD, font=("Yu Gothic UI", 11)).pack(anchor="w")
        grid = tk.Frame(left, bg=NIGHT)
        grid.pack(fill="both", expand=True, pady=(8, 0))
        lookup = {m.kana: m for m in GOJUON}
        for r, row in enumerate(CHART):
            for c, kana in enumerate(row):
                if not kana:
                    tk.Frame(grid, bg=NIGHT, width=48, height=48).grid(row=r, column=c, padx=3, pady=3)
                    continue
                mora = lookup[kana]
                btn = self._kana_button(grid, mora, big=True)
                btn.grid(row=r, column=c, padx=3, pady=3, sticky="nsew")
                grid.columnconfigure(c, weight=1)
                grid.rowconfigure(r, weight=1)
                self.kana_btns[mora.romaji] = btn
        tk.Label(left, text="浊音 · 半浊音", bg=NIGHT, fg=GOLD, font=("Yu Gothic UI", 10)).pack(anchor="w", pady=(10, 4))
        daku = tk.Frame(left, bg=NIGHT)
        daku.pack(fill="x")
        for i, mora in enumerate(DAKUTEN):
            btn = self._kana_button(daku, mora, big=False)
            btn.grid(row=i // 10, column=i % 10, padx=2, pady=2, sticky="nsew")
            daku.columnconfigure(i % 10, weight=1)
            self.kana_btns[mora.romaji] = btn
        tk.Label(left, text="拗音  ·  しゃ きゃ ちゃ", bg=NIGHT, fg=GOLD, font=("Yu Gothic UI", 10)).pack(anchor="w", pady=(10, 4))
        youon = tk.Frame(left, bg=NIGHT)
        youon.pack(fill="x")
        for i, mora in enumerate(YOUON):
            btn = self._kana_button(youon, mora, big=False)
            btn.grid(row=i // 9, column=i % 9, padx=2, pady=2, sticky="nsew")
            youon.columnconfigure(i % 9, weight=1)
            self.kana_btns[mora.romaji] = btn

        right_sc = VScroll(body, PANEL, highlightbackground=GOLD, highlightthickness=1)
        right_sc.grid(row=0, column=1, sticky="nsew")
        self._scrolls.append(right_sc)
        right = right_sc.inner
        ttk.Label(right, text="这个音", style="Head.TLabel").pack(anchor="w", padx=14, pady=(12, 0))
        self.factory_title = ttk.Label(right, text="先点左边一个假名", style="Mint.TLabel")
        self.factory_title.pack(anchor="w", padx=14)
        ttk.Label(right, text="频谱图（亮的地方是这个音的能量）", style="Mute.TLabel").pack(anchor="w", padx=14, pady=(8, 0))
        self.spec_canvas = tk.Canvas(right, height=92, bg=STRIP, highlightthickness=0)
        self.spec_canvas.pack(fill="x", padx=14, pady=(4, 6))
        self.spec_canvas.bind("<Configure>", lambda _e: self._schedule_redraw())
        ttk.Label(right, text="波形 · 金线/绿线是剪裁", style="Mute.TLabel").pack(anchor="w", padx=14)
        self.wave_canvas = tk.Canvas(right, height=72, bg=STRIP, highlightthickness=0)
        self.wave_canvas.pack(fill="x", padx=14, pady=(4, 8))
        self.wave_canvas.bind("<Configure>", lambda _e: self._draw_wave())

        sliders = tk.Frame(right, bg=PANEL)
        sliders.pack(fill="x", padx=14)
        self.start_var = tk.DoubleVar(value=0.0)
        self.end_var = tk.DoubleVar(value=1.0)
        self.pitch_var = tk.DoubleVar(value=0.0)
        self.ov_start_var = tk.DoubleVar(value=0.0)
        self.ov_end_var = tk.DoubleVar(value=1.0)
        self.cons_ms_var = tk.DoubleVar(value=60.0)
        self.trans_ms_var = tk.DoubleVar(value=18.0)
        self._slider(sliders, "剪裁起点", self.start_var, 0.0, 0.9, self._on_slider)
        self._slider(sliders, "剪裁终点", self.end_var, 0.1, 1.0, self._on_slider)
        self._slider(sliders, "这个音 · 降调 ←→ 升调", self.pitch_var, -12.0, 12.0, self._on_slider, fmt=lambda v: f"{v:+.1f} st")

        self.onset_holder = tk.Frame(right, bg=PANEL)
        self.onset_holder.pack(fill="x", padx=14, pady=(10, 4))
        self.onset_box = tk.Frame(self.onset_holder, bg="#261c30", highlightbackground=PHOSPHOR, highlightthickness=1)
        ttk.Label(self.onset_box, text="辅音素材（あいうえお以外）", style="Head.TLabel").pack(anchor="w", padx=10, pady=(8, 0))
        self.onset_hint = ttk.Label(
            self.onset_box,
            text="从下面已生成的五十音里点一个，当作这段的辅音",
            style="Mute.TLabel",
        )
        self.onset_hint.pack(anchor="w", padx=10)
        pick = tk.Frame(self.onset_box, bg="#261c30")
        pick.pack(fill="x", padx=8, pady=8)
        self.donor_btns: dict[str, tk.Button] = {}
        lookup = {m.kana: m for m in GOJUON}
        for r, row in enumerate(CHART):
            for c, kana in enumerate(row):
                if not kana:
                    tk.Frame(pick, bg="#261c30", width=22, height=22).grid(row=r, column=c, padx=1, pady=1)
                    continue
                mora = lookup[kana]
                btn = tk.Button(
                    pick,
                    text=mora.kana,
                    font=("Yu Mincho", 10, "bold"),
                    bg=WASHI,
                    fg=INK,
                    activebackground=PHOSPHOR,
                    relief="flat",
                    width=2,
                    command=lambda m=mora: self.set_donor(m),
                )
                btn.grid(row=r, column=c, padx=1, pady=1, sticky="nsew")
                pick.columnconfigure(c, weight=1)
                self.donor_btns[mora.romaji] = btn
        daku_pick = tk.Frame(self.onset_box, bg="#261c30")
        daku_pick.pack(fill="x", padx=8, pady=(0, 6))
        for i, mora in enumerate(DAKUTEN):
            btn = tk.Button(
                daku_pick,
                text=mora.kana,
                font=("Yu Mincho", 9, "bold"),
                bg=WASHI,
                fg=INK,
                activebackground=PHOSPHOR,
                relief="flat",
                width=2,
                command=lambda m=mora: self.set_donor(m),
            )
            btn.grid(row=i // 10, column=i % 10, padx=1, pady=1, sticky="nsew")
            daku_pick.columnconfigure(i % 10, weight=1)
            self.donor_btns[mora.romaji] = btn
        youon_pick = tk.Frame(self.onset_box, bg="#261c30")
        youon_pick.pack(fill="x", padx=8, pady=(0, 6))
        for i, mora in enumerate(YOUON):
            btn = tk.Button(
                youon_pick,
                text=mora.kana,
                font=("Yu Mincho", 9, "bold"),
                bg=WASHI,
                fg=INK,
                activebackground=PHOSPHOR,
                relief="flat",
                width=2,
                command=lambda m=mora: self.set_donor(m),
            )
            btn.grid(row=i // 9, column=i % 9, padx=1, pady=1, sticky="nsew")
            youon_pick.columnconfigure(i % 9, weight=1)
            self.donor_btns[mora.romaji] = btn
        onset_sl = tk.Frame(self.onset_box, bg="#261c30")
        onset_sl.pack(fill="x", padx=10, pady=(0, 4))
        self._slider(onset_sl, "从那个音里剪 · 起点", self.ov_start_var, 0.0, 0.9, self._on_slider, bg="#261c30")
        self._slider(onset_sl, "从那个音里剪 · 终点", self.ov_end_var, 0.1, 1.0, self._on_slider, bg="#261c30")
        self._slider(onset_sl, "辅音长度", self.cons_ms_var, 20.0, 180.0, self._on_slider, fmt=lambda v: f"{v:.0f} ms", bg="#261c30")
        self._slider(onset_sl, "过渡", self.trans_ms_var, 4.0, 70.0, self._on_slider, fmt=lambda v: f"{v:.0f} ms", bg="#261c30")
        ttk.Button(self.onset_box, text="不用别的音当辅音", command=self.clear_overlay).pack(anchor="w", padx=10, pady=(0, 10))

        self.meta = ttk.Label(right, text="", style="Panel.TLabel")
        self.meta.pack(anchor="w", padx=14, pady=6)
        acts2 = tk.Frame(right, bg=PANEL)
        acts2.pack(fill="x", padx=14, pady=(0, 12))
        ttk.Button(acts2, text="试听", command=self.preview).pack(side="left", padx=3)
        ttk.Button(acts2, text="应用这一个音", style="Accent.TButton", command=self.apply_current).pack(side="left", padx=3)
        ttk.Button(acts2, text="还原", command=self.reset_current).pack(side="left", padx=3)

        tk.Label(self, text="代码由cursorAI生成", bg=NIGHT, fg=MUTED, font=("Yu Gothic UI", 9)).pack(
            anchor="w", padx=22, pady=(0, 8)
        )
        self._sync_dials()
        self._show_onset(False)
        self.bind_all("<MouseWheel>", self._on_mousewheel)

    def _meter(self, parent, key: str, val: str) -> tk.Label:
        box = tk.Frame(parent, bg=NIGHT)
        box.pack(side="left", padx=14)
        ttk.Label(box, text=key, style="MeterK.TLabel").pack(anchor="w")
        lab = ttk.Label(box, text=val, style="MeterV.TLabel")
        lab.pack(anchor="w")
        return lab

    def _kana_button(self, parent, mora: Mora, big: bool) -> tk.Button:
        return tk.Button(
            parent,
            text=f"{mora.kana}\n{mora.romaji}",
            font=("Yu Mincho", 12 if big else 10, "bold"),
            bg=WASHI,
            fg=INK,
            activebackground=PHOSPHOR,
            activeforeground=STRIP,
            relief="flat",
            width=5 if big else 4,
            height=2 if big else 2,
            command=lambda m=mora: self.select_mora(m),
        )

    def _slider(self, parent, label, var, lo, hi, cmd, fmt=None, bg=PANEL) -> None:
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=3)
        head = tk.Frame(row, bg=bg)
        head.pack(fill="x")
        ttk.Label(head, text=label, style="Panel.TLabel").pack(side="left")
        read = tk.Label(head, text="", bg=bg, fg=MINT, font=("Consolas", 9))
        read.pack(side="right")

        def wrapped(_e=None):
            if fmt:
                read.config(text=fmt(float(var.get())))
            cmd()

        ttk.Scale(row, from_=lo, to=hi, variable=var, command=lambda _e: wrapped()).pack(fill="x")
        wrapped()

    def _sync_dials(self) -> None:
        pass

    def _on_global_pitch(self) -> None:
        if self.selected:
            self._on_slider()

    def _edit_with_global(self, edit: MoraEdit) -> MoraEdit:
        return replace(edit, semitones=edit.semitones + float(self.global_pitch_var.get()))

    def _show_onset(self, on: bool) -> None:
        if on:
            self.onset_box.pack(fill="x")
        else:
            self.onset_box.pack_forget()
        self.update_idletasks()

    def _on_mousewheel(self, event) -> str | None:
        for sc in getattr(self, "_scrolls", []):
            if sc.contains(event.x_root, event.y_root):
                sc.wheel(event.delta)
                return "break"
        return None

    def _set_status(self, text: str) -> None:
        self.status.config(text=text)
        self.ribbon_status.config(text=text)

    def _schedule_redraw(self) -> None:
        if self._redraw_job:
            self.after_cancel(self._redraw_job)
        self._redraw_job = self.after(90, self._redraw_specs)

    def _redraw_specs(self) -> None:
        self._redraw_job = None
        self._paint_spec(self.ribbon, self._source_audio, "ribbon")
        wave = self._working_wave()
        self._paint_spec(self.spec_canvas, wave, "mora")
        self._draw_wave()

    def _paint_spec(self, canvas: tk.Canvas, wave: np.ndarray | None, key: str) -> None:
        w = max(canvas.winfo_width(), 40)
        h = int(canvas.cget("height") or 90)
        canvas.delete("all")
        canvas.create_rectangle(0, 0, w, h, fill=STRIP, outline="")
        if wave is None or len(wave) < 64:
            canvas.create_text(12, h // 2, anchor="w", fill=MUTED, font=("Consolas", 10), text="还没有声纹")
            return
        pil = spectrogram_image(wave, self.sr, width=max(w, 80), height=max(h, 40))
        photo = ImageTk.PhotoImage(pil)
        self._photos[key] = photo
        canvas.create_image(0, 0, anchor="nw", image=photo)

    def _mark_edited(self, romaji: str) -> None:
        btn = self.kana_btns.get(romaji)
        if not btn:
            return
        edit = self.edits.get(romaji)
        if edit and not edit.is_identity():
            btn.configure(bg=PHOSPHOR, fg=STRIP)
        else:
            btn.configure(bg=WASHI, fg=INK)

    def _on_files_dropped(self, paths: list[str]) -> None:
        files = [Path(p) for p in paths if Path(p).is_file()]
        if not files:
            return
        path = files[0]
        self.drop_title.config(text=path.name)
        self._bake_path(path)

    def open_audio(self) -> None:
        path = filedialog.askopenfilename(
            title="选择声音材料",
            filetypes=[("音频", "*.wav *.flac *.ogg *.mp3"), ("全部", "*.*")],
        )
        if path:
            self.drop_title.config(text=Path(path).name)
            self._bake_path(Path(path))

    def bake_from_drop(self) -> None:
        if self._source_audio is None:
            self.open_audio()
            return
        self._run_bake(lambda: analyze_source(self._source_audio, self.sr))

    def bake_demo(self) -> None:
        self.drop_title.config(text="内置电子猫叫")
        self._run_bake(lambda: analyze_source(make_demo_meow(), 44100))

    def _bake_path(self, path: Path) -> None:
        def job():
            audio, sr = sf.read(str(path), always_2d=False)
            audio = to_mono(np.asarray(audio, dtype=np.float64))
            audio = resample_to(audio, int(sr), 44100)
            return analyze_source(audio, 44100)

        self._run_bake(job)

    def _run_bake(self, make_vp) -> None:
        if self._busy:
            return
        self._busy = True
        self._set_status("正在改泛音，请稍候…")

        def work():
            try:
                vp = make_vp()
                bank = bake_bank(
                    vp,
                    include_dakuten=True,
                    duration=float(self.dur_var.get()),
                    glide=float(self.glide_var.get()),
                )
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
        self._source_audio = vp.audio
        self.originals = {k: v.copy() for k, v in bank.items()}
        self.edits = {k: MoraEdit() for k in bank}
        self.m_f0.config(text=f"{vp.f0:.1f} Hz")
        self.m_harm.config(text=f"{vp.harmonicity:.2f}")
        self.m_rev.config(text=ENGINE_REV)
        self.m_count.config(text=str(len(bank)))
        self._set_status(f"已生成 {ENGINE_REV} · 点假名听，再在右边改")
        for romaji in self.kana_btns:
            self._mark_edited(romaji)
        self._schedule_redraw()
        if self.selected and self.selected.romaji in self.originals:
            self.select_mora(self.selected)

    def select_mora(self, mora: Mora) -> None:
        if mora.romaji not in self.originals:
            self._set_status("先把声音放进来，点「调出五十音」")
            return
        self.selected = mora
        edit = self.edits[mora.romaji]
        extra = mora.romaji not in PURE_VOWELS
        self.factory_title.config(text=f"{mora.kana}   {mora.romaji}")
        self.start_var.set(edit.start)
        self.end_var.set(edit.end)
        self.pitch_var.set(edit.semitones)
        self.ov_start_var.set(edit.overlay_start)
        self.ov_end_var.set(edit.overlay_end)
        self.cons_ms_var.set(edit.cons_ms)
        self.trans_ms_var.set(edit.trans_ms)
        self._show_onset(extra)
        if extra:
            self._refresh_donor_ui(edit)
        self._on_slider()

    def _current_edit(self) -> MoraEdit:
        start = float(self.start_var.get())
        end = float(self.end_var.get())
        if end - start < 0.05:
            end = min(1.0, start + 0.05)
            self.end_var.set(end)
        ov_s = float(self.ov_start_var.get())
        ov_e = float(self.ov_end_var.get())
        if ov_e - ov_s < 0.05:
            ov_e = min(1.0, ov_s + 0.05)
            self.ov_end_var.set(ov_e)
        prev = self.edits.get(self.selected.romaji, MoraEdit()) if self.selected else MoraEdit()
        return MoraEdit(
            start=start,
            end=end,
            semitones=float(self.pitch_var.get()),
            overlay_romaji=prev.overlay_romaji,
            overlay_start=ov_s,
            overlay_end=ov_e,
            cons_ms=float(self.cons_ms_var.get()),
            trans_ms=float(self.trans_ms_var.get()),
        )

    def _on_slider(self) -> None:
        if not self.selected:
            return
        self._draw_wave()
        self._refresh_meta()
        wave = self._working_wave()
        self._paint_spec(self.spec_canvas, wave, "mora")

    def _working_wave(self) -> np.ndarray | None:
        if not self.selected or self.selected.romaji not in self.originals:
            return None
        src = self.originals[self.selected.romaji]
        edit = self._current_edit()
        out = apply_edit(src, self._edit_with_global(edit), sr=self.sr, overlay=self._overlay_wave(edit))
        if self.depop_var.get():
            out = depop(out, self.sr)
        return out

    def _draw_wave(self) -> None:
        cv = self.wave_canvas
        cv.delete("all")
        w = max(cv.winfo_width(), 200)
        h = int(cv.cget("height") or 72)
        cv.create_rectangle(0, 0, w, h, fill=STRIP, outline="")
        if not self.selected or self.selected.romaji not in self.originals:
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
        edit = self._current_edit()
        if edit.overlay_romaji:
            frac = min(0.45, (edit.cons_ms * 0.001) / max(n / self.sr, 0.05))
            cv.create_rectangle(start * w, 0, start * w + frac * (end - start) * w, h, outline=MINT)

    def _refresh_meta(self) -> None:
        if not self.selected:
            self.meta.config(text="")
            return
        src = self.originals[self.selected.romaji]
        edit = self._current_edit()
        out = apply_edit(src, self._edit_with_global(edit), sr=self.sr, overlay=self._overlay_wave(edit))
        extra = ""
        if edit.overlay_romaji:
            donor = next((m.kana for m in ALL_MORA if m.romaji == edit.overlay_romaji), edit.overlay_romaji)
            extra = f" · 辅音来自 {donor} {edit.cons_ms:.0f} ms · 过渡 {edit.trans_ms:.0f} ms"
        g = float(self.global_pitch_var.get())
        self.meta.config(
            text=f"原长 {len(src)/self.sr*1000:.0f} ms → 现在 {len(out)/self.sr*1000:.0f} ms · 这个音 {edit.semitones:+.1f} st · 整库 {g:+.1f} st{extra}"
        )

    def _overlay_wave(self, edit: MoraEdit) -> np.ndarray | None:
        if not edit.overlay_romaji:
            return None
        return self.originals.get(edit.overlay_romaji)

    def _refresh_donor_ui(self, edit: MoraEdit) -> None:
        chosen = edit.overlay_romaji
        for romaji, btn in self.donor_btns.items():
            if romaji == chosen:
                btn.configure(bg=PHOSPHOR, fg=STRIP)
            else:
                btn.configure(bg=WASHI, fg=INK)
        if chosen:
            kana = next((m.kana for m in ALL_MORA if m.romaji == chosen), chosen)
            self.onset_hint.config(text=f"辅音来自 {kana}，再调长度和过渡")
        else:
            self.onset_hint.config(text="从下面已生成的五十音里点一个，当作这段的辅音")

    def set_donor(self, mora: Mora) -> None:
        if not self.selected or self.selected.romaji in PURE_VOWELS:
            return
        if mora.romaji not in self.originals:
            self._set_status("先调出五十音，再选辅音")
            return
        self.edits[self.selected.romaji].overlay_romaji = mora.romaji
        self._refresh_donor_ui(self.edits[self.selected.romaji])
        self._on_slider()
        self._set_status(f"{self.selected.kana} 的辅音改用 {mora.kana}，调长度和过渡后点「应用这一个音」")

    def clear_overlay(self) -> None:
        if not self.selected:
            return
        self.edits[self.selected.romaji].overlay_romaji = None
        self._refresh_donor_ui(self.edits[self.selected.romaji])
        self._on_slider()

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
        self._set_status(f"已记下 {self.selected.kana}")

    def reset_current(self) -> None:
        if not self.selected:
            return
        self.edits[self.selected.romaji] = MoraEdit()
        self.start_var.set(0.0)
        self.end_var.set(1.0)
        self.pitch_var.set(0.0)
        self.ov_start_var.set(0.0)
        self.ov_end_var.set(1.0)
        self.cons_ms_var.set(60.0)
        self.trans_ms_var.set(18.0)
        self._mark_edited(self.selected.romaji)
        self._refresh_donor_ui(self.edits[self.selected.romaji])
        self._on_slider()

    def export_utau(self) -> None:
        if not self.originals:
            messagebox.showinfo("还没有声库", "先把声音放进来，再调出五十音。")
            return
        name = sanitize_singer_name(self.singer_var.get())
        folder = filedialog.askdirectory(title=f"选择导出文件夹（会写入 {name} 子目录）")
        if not folder:
            return
        bank = {}
        for mora in ALL_MORA:
            src = self.originals.get(mora.romaji)
            if src is None:
                continue
            edit = self.edits.get(mora.romaji, MoraEdit())
            wave = apply_edit(
                src,
                self._edit_with_global(edit),
                sr=self.sr,
                overlay=self._overlay_wave(edit),
            )
            if self.depop_var.get():
                wave = depop(wave, self.sr)
            bank[mora.romaji] = wave
        out = Path(folder) / name
        write_utau_dir(out, bank, self.sr, name=name, include_oto=self.include_oto_var.get())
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
