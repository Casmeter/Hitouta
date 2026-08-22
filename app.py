"""Local lab server for HITOKOE."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import soundfile as sf
from flask import Flask, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

from engine.analyze import analyze_source, spectrogram_image
from engine.demo import make_demo_meow
from engine.formants import VOWELS, vowel_formants
from engine.kana import DAKUTEN, GOJUON, YOUON, bake_bank, concat_aiueo, render_phrase
from engine.synth import ENGINE_REV, depop
from engine.edit import pitch_shift
from engine.utau import sanitize_singer_name, utau_zip_bytes

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"

app = Flask(__name__, static_folder=str(WEB), static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024


class _HitoutaPrefix:
    """Same app at / and /hitouta so 宝塔 can reverse-proxy tools.sthzc.site/hitouta."""

    PREFIX = "/hitouta"

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "") or "/"
        if path == self.PREFIX:
            start_response("302 Found", [("Location", self.PREFIX + "/")])
            return [b""]
        if path.startswith(self.PREFIX + "/"):
            environ["PATH_INFO"] = path[len(self.PREFIX) :] or "/"
            environ["SCRIPT_NAME"] = (environ.get("SCRIPT_NAME") or "").rstrip("/") + self.PREFIX
        return self.wsgi_app(environ, start_response)


app.wsgi_app = _HitoutaPrefix(app.wsgi_app)

STATE: dict = {
    "vp": None,
    "bank": None,
    "spec_png": None,
    "semitones": 0.0,
    "mora_pitch": {},
    "depop": False,
}


def _wav_bytes(wave: np.ndarray, sr: int) -> io.BytesIO:
    buf = io.BytesIO()
    sf.write(buf, wave.astype(np.float32), sr, format="WAV")
    buf.seek(0)
    return buf


def _audio_response(buf: io.BytesIO, mimetype: str, download_name: str | None = None):
    buf.seek(0)
    resp = send_file(
        buf,
        mimetype=mimetype,
        download_name=download_name,
        as_attachment=bool(download_name),
        max_age=0,
    )
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    return resp


def _png_bytes(image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _vp_info(vp) -> dict:
    f1, f2, f3 = vowel_formants("a", vp.f0)
    return {
        "f0": round(vp.f0, 1),
        "harmonicity": round(vp.harmonicity, 3),
        "duration": round(vp.duration, 3),
        "transients": len(vp.transients),
        "formants_a": [round(f1), round(f2), round(f3)],
        "vowels": {k: [round(x) for x in vowel_formants(k, vp.f0)] for k in VOWELS},
    }


def _mora_semitones(romaji: str) -> float:
    global_st = float(STATE.get("semitones") or 0.0)
    extra = float((STATE.get("mora_pitch") or {}).get(romaji, 0.0))
    return global_st + extra


def _pitched(wave: np.ndarray, romaji: str | None = None) -> np.ndarray:
    if romaji is None:
        return pitch_shift(wave, float(STATE.get("semitones") or 0.0))
    return pitch_shift(wave, _mora_semitones(romaji))


def _pitched_bank() -> dict:
    bank = STATE["bank"] or {}
    return {k: pitch_shift(v, _mora_semitones(k)) for k, v in bank.items()}


def _maybe_depop(wave: np.ndarray, sr: int, enabled: bool | None = None) -> np.ndarray:
    if enabled is None:
        enabled = bool(STATE.get("depop"))
    if not enabled:
        return wave
    return depop(wave, sr)


def _ready_bank(enabled: bool | None = None) -> dict:
    sr = STATE["vp"].sr
    return {k: _maybe_depop(v, sr, enabled) for k, v in _pitched_bank().items()}


def _bake_from_audio(audio: np.ndarray, sr: int, glide: float, duration: float) -> dict:
    vp = analyze_source(audio, sr)
    bank = bake_bank(vp, include_dakuten=True, duration=duration, glide=glide)
    spec = spectrogram_image(vp.audio, vp.sr)
    STATE["vp"] = vp
    STATE["bank"] = bank
    STATE["spec_png"] = _png_bytes(spec)
    return _vp_info(vp)


@app.errorhandler(RequestEntityTooLarge)
def _too_large(_err):
    return jsonify({"error": "文件太大，请剪到 20MB 以内"}), 413


@app.get("/")
def index():
    return send_from_directory(WEB, "index.html")


@app.get("/api/chart")
def chart():
    rows: dict[str, list] = {}
    for m in GOJUON:
        rows.setdefault(m.row, []).append({"kana": m.kana, "romaji": m.romaji, "row": m.row})
    daku: dict[str, list] = {}
    for m in DAKUTEN:
        daku.setdefault(m.row, []).append({"kana": m.kana, "romaji": m.romaji, "row": m.row})
    youon = [{"kana": m.kana, "romaji": m.romaji, "row": m.row} for m in YOUON]
    return jsonify({"gojuon": rows, "dakuten": daku, "youon": youon})


@app.post("/api/bake")
def bake():
    glide = float(request.form.get("glide", 0.28))
    duration = float(request.form.get("duration", 0.44))
    use_demo = request.form.get("demo") == "1"
    if use_demo:
        audio, sr = make_demo_meow(), 44100
    else:
        f = request.files.get("file")
        if not f:
            return jsonify({"error": "没有音频"}), 400
        data = f.read()
        if not data:
            return jsonify({"error": "文件是空的，请换一段 WAV"}), 400
        try:
            audio, sr = sf.read(io.BytesIO(data), always_2d=False)
        except Exception:
            return jsonify({
                "error": "读不了这个音频。请用 WAV / FLAC / OGG / MP3；手机备忘录请先导出成 WAV。",
            }), 400
        audio = np.asarray(audio, dtype=np.float64)
        if audio.size < 64:
            return jsonify({"error": "音频太短，请换成 0.4 秒以上"}), 400
    try:
        info = _bake_from_audio(audio, sr, glide=glide, duration=duration)
    except Exception:
        return jsonify({"error": "这段声音处理失败，请换一段更短、更干净的 WAV"}), 400
    STATE["semitones"] = float(request.form.get("semitones", 0.0))
    STATE["mora_pitch"] = {}
    return jsonify({
        "ok": True,
        "voice": info,
        "count": len(STATE["bank"]),
        "rev": ENGINE_REV,
        "has_youon": "sha" in (STATE["bank"] or {}),
    })


@app.get("/api/spectrogram.png")
def spec_png():
    if not STATE["spec_png"]:
        return ("", 404)
    return send_file(io.BytesIO(STATE["spec_png"]), mimetype="image/png")


@app.get("/api/mora/<romaji>.wav")
def mora_wav(romaji: str):
    bank = STATE["bank"]
    vp = STATE["vp"]
    if not bank or romaji not in bank:
        return ("", 404)
    extra = request.args.get("st")
    if extra is not None:
        wave = pitch_shift(bank[romaji], float(extra))
    else:
        wave = _pitched(bank[romaji], romaji)
    flag = request.args.get("depop")
    on = flag == "1" if flag is not None else None
    return _audio_response(_wav_bytes(_maybe_depop(wave, vp.sr, on), vp.sr), "audio/wav")


@app.get("/api/aiueo.wav")
def aiueo():
    bank, vp = STATE["bank"], STATE["vp"]
    if not bank:
        return ("", 404)
    flag = request.args.get("depop")
    on = flag == "1" if flag is not None else None
    return _audio_response(_wav_bytes(concat_aiueo(_ready_bank(on), vp.sr), vp.sr), "audio/wav")


@app.post("/api/say")
def say():
    bank, vp = STATE["bank"], STATE["vp"]
    if not bank:
        return jsonify({"error": "先调出五十音"}), 400
    payload = request.json or {}
    text = payload.get("text", "")
    on = payload["depop"] if "depop" in payload else None
    wave = render_phrase(_ready_bank(on), text, vp.sr)
    return _audio_response(_wav_bytes(wave, vp.sr), "audio/wav")


@app.get("/api/bank.zip")
def bank_zip():
    bank, vp = STATE["bank"], STATE["vp"]
    if not bank:
        return ("", 404)
    name = sanitize_singer_name(request.args.get("name"))
    include_oto = str(request.args.get("oto") or "").strip().lower() in {"1", "true", "yes", "on"}
    data = utau_zip_bytes(_ready_bank(), vp.sr, name=name, include_oto=include_oto)
    return _audio_response(io.BytesIO(data), "application/zip", download_name=f"{name}.zip")


@app.post("/api/tune")
def tune():
    data = request.json or {}
    if "semitones" in data:
        STATE["semitones"] = float(data["semitones"])
    romaji = data.get("romaji")
    if romaji:
        mp = STATE.setdefault("mora_pitch", {})
        mp[str(romaji)] = float(data.get("mora_semitones", 0.0))
    if "depop" in data:
        STATE["depop"] = bool(data["depop"])
    return jsonify({"ok": True, "semitones": STATE["semitones"], "mora_pitch": STATE.get("mora_pitch") or {}, "depop": STATE["depop"]})


@app.after_request
def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def main() -> None:
    print("hitouta  http://127.0.0.1:8787")
    app.run(host="127.0.0.1", port=8787, debug=False)


if __name__ == "__main__":
    main()
