const $ = (id) => document.getElementById(id);

/** Empty locally; `/hitouta` when reverse-proxied at tools.sthzc.site/hitouta */
function apiUrl(path) {
  const p = location.pathname;
  const prefix = p === "/hitouta" || p.startsWith("/hitouta/") ? "/hitouta" : "";
  return prefix + path;
}

let chart = { gojuon: {}, dakuten: {}, youon: [] };
let moraPitches = {};
let selectedMora = null;
let sourceFile = null;

const YOUON_FALLBACK = [
  ["きゃ", "kya"], ["きゅ", "kyu"], ["きょ", "kyo"],
  ["しゃ", "sha"], ["しゅ", "shu"], ["しょ", "sho"],
  ["ちゃ", "cha"], ["ちゅ", "chu"], ["ちょ", "cho"],
  ["にゃ", "nya"], ["にゅ", "nyu"], ["にょ", "nyo"],
  ["ひゃ", "hya"], ["ひゅ", "hyu"], ["ひょ", "hyo"],
  ["みゃ", "mya"], ["みゅ", "myu"], ["みょ", "myo"],
  ["りゃ", "rya"], ["りゅ", "ryu"], ["りょ", "ryo"],
  ["ぎゃ", "gya"], ["ぎゅ", "gyu"], ["ぎょ", "gyo"],
  ["じゃ", "ja"], ["じゅ", "ju"], ["じょ", "jo"],
  ["びゃ", "bya"], ["びゅ", "byu"], ["びょ", "byo"],
  ["ぴゃ", "pya"], ["ぴゅ", "pyu"], ["ぴょ", "pyo"],
].map(([kana, romaji]) => ({ kana, romaji, row: kana }));

function pitchLabel(st) {
  if (st === 0) return "C 调 · 不移";
  return st < 0 ? `降 ${-st} key（${-st} 半音）` : `升 ${st} key（${st} 半音）`;
}

function glideVal() {
  return Number($("glide").value) / 100;
}
function durVal() {
  return Number($("dur").value) / 100;
}
function pitchVal() {
  return Number($("pitch").value);
}

function syncDials() {
  const g = Math.round(glideVal() * 100);
  $("glide-read").textContent = g === 0 ? "稳音高（适合当歌姬）" : `保留 ${g}% 原滑音`;
  $("dur-read").textContent = `${durVal().toFixed(2)} s`;
  $("pitch-read").textContent = pitchLabel(pitchVal());
}

function cellButton(item, enabled) {
  const b = document.createElement("button");
  const extra = Number(moraPitches[item.romaji] || 0);
  b.className = "cell" + (enabled ? " ready" : "") + (extra ? " tuned" : "") + (selectedMora && selectedMora.romaji === item.romaji ? " picked" : "");
  b.type = "button";
  b.disabled = !enabled;
  b.dataset.romaji = item.romaji;
  b.innerHTML = `<span class="kana">${item.kana}</span><span class="roma">${item.romaji}</span>`;
  b.addEventListener("click", () => selectMora(item));
  return b;
}

function emptyCell() {
  const d = document.createElement("div");
  d.className = "ghost-cell";
  d.setAttribute("aria-hidden", "true");
  return d;
}

function drawGojuon(enabled) {
  const root = $("chart");
  root.innerHTML = "";
  const byRow = chart.gojuon;
  const lookup = {};
  for (const row of Object.values(byRow)) {
    for (const m of row) lookup[m.kana] = m;
  }
  const table = [
    ["あ", "か", "さ", "た", "な", "は", "ま", "や", "ら", "わ", "ん"],
    ["い", "き", "し", "ち", "に", "ひ", "み", "", "り", "", ""],
    ["う", "く", "す", "つ", "ぬ", "ふ", "む", "ゆ", "る", "", ""],
    ["え", "け", "せ", "て", "ね", "へ", "め", "", "れ", "", ""],
    ["お", "こ", "そ", "と", "の", "ほ", "も", "よ", "ろ", "を", ""],
  ];
  for (const row of table) {
    for (const kana of row) {
      if (!kana) {
        root.appendChild(emptyCell());
        continue;
      }
      root.appendChild(cellButton(lookup[kana], enabled));
    }
  }
}

function drawDaku(enabled) {
  const root = $("daku");
  root.innerHTML = "";
  for (const row of Object.values(chart.dakuten)) {
    for (const m of row) root.appendChild(cellButton(m, enabled));
  }
}

function drawYouon(enabled) {
  const root = $("youon");
  root.innerHTML = "";
  for (const m of chart.youon || []) root.appendChild(cellButton(m, enabled));
}

function moraSt() {
  return Number($("mora-pitch").value);
}

function depopOn() {
  return $("depop-on").classList.contains("primary");
}

function setDepopUi(on) {
  $("depop-on").classList.toggle("primary", on);
  $("depop-off").classList.toggle("primary", !on);
  $("depop-read").textContent = on ? "开 · 试听和导出时去掉爆音" : "关 · 生成后可随时开关";
}

function playMora(romaji, draftExtra) {
  const extra = draftExtra === undefined ? Number(moraPitches[romaji] || 0) : Number(draftExtra);
  const st = pitchVal() + extra;
  play(apiUrl(`/api/mora/${romaji}.wav?t=${Date.now()}&st=${st}&depop=${depopOn() ? 1 : 0}`));
}

function selectMora(item) {
  selectedMora = item;
  const panel = $("mora-edit");
  panel.hidden = false;
  $("mora-edit-name").textContent = `${item.kana}  ${item.romaji} · 单独升降这个音`;
  $("mora-pitch").value = String(moraPitches[item.romaji] || 0);
  $("mora-pitch-read").textContent = pitchLabel(moraSt());
  document.querySelectorAll(".cell.picked").forEach((el) => el.classList.remove("picked"));
  document.querySelectorAll(`.cell[data-romaji="${item.romaji}"]`).forEach((el) => el.classList.add("picked"));
  playMora(item.romaji);
}

function bumpZip() {
  const zip = $("zip");
  if (zip.hidden) return;
  const name = encodeURIComponent(($("singer").value || "hitouta").trim() || "hitouta");
  const oto = $("include-oto").checked ? "1" : "0";
  zip.href = apiUrl(`/api/bank.zip?name=${name}&oto=${oto}&t=${Date.now()}`);
}

function sendTune(extra) {
  return fetch(apiUrl("/api/tune"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ semitones: pitchVal(), depop: depopOn(), ...extra }),
  }).then(() => bumpZip());
}

async function play(url) {
  const player = $("player");
  try {
    const res = await fetch(url);
    if (!res.ok) {
      $("ribbon-status").textContent =
        res.status === 404
          ? "这个音还没有生成。请再点「调出五十音」（拗音要新引擎，假名应约 102）"
          : "播放失败";
      return;
    }
    const blob = await res.blob();
    if (player.src && player.src.startsWith("blob:")) URL.revokeObjectURL(player.src);
    player.src = URL.createObjectURL(blob);
    await player.play();
  } catch (_) {
    $("ribbon-status").textContent = "播放失败";
  }
}

function fmtSize(n) {
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
}

function drawLocalWave(samples) {
  const cv = $("local-wave");
  cv.hidden = false;
  const w = Math.max(160, Math.floor(($("drop").clientWidth || 320) * 2));
  const h = 72;
  cv.width = w;
  cv.height = h;
  const g = cv.getContext("2d");
  g.fillStyle = "#140e18";
  g.fillRect(0, 0, w, h);
  g.strokeStyle = "#ff7540";
  g.lineWidth = 2;
  g.beginPath();
  const step = Math.max(1, Math.floor(samples.length / w));
  const mid = h / 2;
  for (let x = 0; x < w; x++) {
    let lo = 1;
    let hi = -1;
    const start = x * step;
    for (let i = 0; i < step; i++) {
      const v = samples[start + i] || 0;
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
    g.moveTo(x + 0.5, mid + lo * mid * 0.88);
    g.lineTo(x + 0.5, mid + hi * mid * 0.88);
  }
  g.stroke();
}

async function previewFile(file) {
  sourceFile = file;
  $("file-name").textContent = file.name || "已选中音频";
  $("file-meta").textContent = `${fmtSize(file.size)} · 已选中，再点「调出五十音」才会出频谱和假名`;
  $("ribbon-status").textContent = `已选 ${file.name || "音频"}`;
  if (file.size > 20 * 1024 * 1024) {
    $("file-meta").textContent = `${fmtSize(file.size)} · 太大了，请剪到 20MB 以内再生成`;
  }
  if (file.size > 32 * 1024 * 1024 || file.size < 64) {
    $("local-wave").hidden = true;
    return;
  }
  try {
    const raw = await file.arrayBuffer();
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) throw new Error("no audio");
    const ac = new Ctx();
    const buf = await ac.decodeAudioData(raw.slice(0));
    drawLocalWave(buf.getChannelData(0));
    if (ac.close) ac.close();
  } catch (_) {
    $("local-wave").hidden = true;
  }
}

async function readJson(res) {
  const text = await res.text();
  try {
    return JSON.parse(text);
  } catch (_) {
    if (res.status === 413) throw new Error("文件太大，请换成更短的 WAV");
    throw new Error(res.status ? `服务器 ${res.status}` : "读不了返回");
  }
}

async function bake(demo) {
  const btn = $("bake");
  btn.disabled = true;
  $("ribbon-status").textContent = "正在改泛音…";
  $("tape").parentElement.classList.add("printing");
  const fd = new FormData();
  fd.set("glide", String(glideVal()));
  fd.set("duration", String(durVal()));
  fd.set("semitones", String(pitchVal()));
  if (demo) fd.set("demo", "1");
  else {
    const file = sourceFile || $("file").files[0];
    if (!file) {
      btn.disabled = false;
      $("ribbon-status").textContent = "喵？先点上面选一段声音";
      $("tape").parentElement.classList.remove("printing");
      return;
    }
    fd.set("file", file);
  }
  try {
    const res = await fetch(apiUrl("/api/bake"), { method: "POST", body: fd });
    const data = await readJson(res);
    if (!res.ok) throw new Error(data.error || "失败");
    $("m-f0").textContent = `${data.voice.f0} Hz`;
    $("m-harm").textContent = data.voice.harmonicity.toFixed(2);
    $("m-count").textContent = String(data.count);
    $("m-rev").textContent = data.rev || data.engine || "—";
    $("spec").src = apiUrl(`/api/spectrogram.png?t=${Date.now()}`);
    $("spec").classList.add("show");
    const rev = data.rev || "未知版本";
    if (data.has_youon === false || data.count < 90) {
      $("ribbon-status").textContent = `已生成 ${rev} · 假名 ${data.count}，拗音还没有。请更新引擎并重启后再点「调出五十音」`;
    } else {
      $("ribbon-status").textContent = `已生成 ${rev} · ${new Date().toLocaleTimeString()} · 请重听`;
    }
    $("play-aiueo").disabled = false;
    $("say").disabled = false;
    $("zip").hidden = false;
    bumpZip();
    moraPitches = {};
    selectedMora = null;
    $("mora-edit").hidden = true;
    if (!chart.youon || !chart.youon.length) chart.youon = YOUON_FALLBACK;
    drawGojuon(true);
    drawDaku(true);
    drawYouon(true);
  } catch (err) {
    $("ribbon-status").textContent = err.message;
  } finally {
    btn.disabled = false;
    setTimeout(() => $("tape").parentElement.classList.remove("printing"), 1500);
  }
}

$("drop").addEventListener("dragover", (e) => {
  e.preventDefault();
  $("drop").classList.add("over");
});
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", (e) => {
  e.preventDefault();
  $("drop").classList.remove("over");
  const file = e.dataTransfer.files[0];
  if (!file) return;
  try {
    $("file").files = e.dataTransfer.files;
  } catch (_) {}
  previewFile(file);
});
$("file").addEventListener("change", () => {
  if ($("file").files[0]) previewFile($("file").files[0]);
});
$("singer").addEventListener("input", bumpZip);
$("include-oto").addEventListener("change", bumpZip);
document.addEventListener("pointerdown", () => {
  const p = $("player");
  if (p && p.play) p.play().then(() => p.pause()).catch(() => {});
}, { once: true });
$("glide").addEventListener("input", syncDials);
$("dur").addEventListener("input", syncDials);
$("pitch").addEventListener("input", () => {
  syncDials();
  sendTune();
  if (selectedMora) playMora(selectedMora.romaji, moraSt());
});
$("mora-pitch").addEventListener("input", () => {
  if (!selectedMora) return;
  $("mora-pitch-read").textContent = pitchLabel(moraSt());
});
$("mora-preview").addEventListener("click", () => {
  if (!selectedMora) return;
  playMora(selectedMora.romaji, moraSt());
});
$("mora-apply").addEventListener("click", () => {
  if (!selectedMora) return;
  const st = moraSt();
  moraPitches[selectedMora.romaji] = st;
  document.querySelectorAll(`.cell[data-romaji="${selectedMora.romaji}"]`).forEach((el) => {
    el.classList.toggle("tuned", st !== 0);
  });
  sendTune({ romaji: selectedMora.romaji, mora_semitones: st }).then(() => {
    playMora(selectedMora.romaji);
    $("ribbon-status").textContent = `已应用 ${selectedMora.kana} · ${pitchLabel(st)}`;
  });
});
$("depop-on").addEventListener("click", () => {
  setDepopUi(true);
  sendTune().then(() => {
    if (selectedMora) playMora(selectedMora.romaji);
  });
});
$("depop-off").addEventListener("click", () => {
  setDepopUi(false);
  sendTune().then(() => {
    if (selectedMora) playMora(selectedMora.romaji);
  });
});
$("bake").addEventListener("click", () => bake(false));
$("demo").addEventListener("click", () => bake(true));
$("play-aiueo").addEventListener("click", () => play(apiUrl(`/api/aiueo.wav?t=${Date.now()}&depop=${depopOn() ? 1 : 0}`)));
$("say").addEventListener("click", async () => {
  const text = $("phrase").value.trim();
  if (!text) return;
  const res = await fetch(apiUrl("/api/say"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, depop: depopOn() }),
  });
  if (!res.ok) return;
  const blob = await res.blob();
  play(URL.createObjectURL(blob));
});

syncDials();
if (/iP(hone|ad|od)/.test(navigator.userAgent)) {
  $("file").accept = ".wav,.mp3,.m4a,.aac,.caf,.ogg,.flac,audio/wav,audio/mpeg,audio/mp4";
}
if (/MicroMessenger|QQ\//.test(navigator.userAgent)) {
  $("ribbon-status").textContent = "微信/QQ 内选文件经常失败，请用 Safari 或 Chrome 打开";
}
fetch(apiUrl("/api/chart"))
  .then((r) => r.json())
  .then((data) => {
    chart = data;
    if (!chart.youon || !chart.youon.length) chart.youon = YOUON_FALLBACK;
    drawGojuon(false);
    drawDaku(false);
    drawYouon(false);
  });
