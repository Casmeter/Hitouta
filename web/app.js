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
  if (!zip.hidden) zip.href = apiUrl(`/api/bank.zip?t=${Date.now()}`);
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
  player.src = url;
  try {
    await player.play();
  } catch (_) {
    /* autoplay guards */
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
    const file = $("file").files[0];
    if (!file) {
      btn.disabled = false;
      $("ribbon-status").textContent = "喵？先放进一段声音";
      $("tape").parentElement.classList.remove("printing");
      return;
    }
    fd.set("file", file);
  }
  try {
    const res = await fetch(apiUrl("/api/bake"), { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "失败");
    $("m-f0").textContent = `${data.voice.f0} Hz`;
    $("m-harm").textContent = data.voice.harmonicity.toFixed(2);
    $("m-count").textContent = String(data.count);
    $("m-rev").textContent = data.rev || data.engine || "—";
    $("spec").src = apiUrl(`/api/spectrogram.png?t=${Date.now()}`);
    $("spec").classList.add("show");
    const rev = data.rev || "未知版本";
    $("ribbon-status").textContent = `已生成 ${rev} · ${new Date().toLocaleTimeString()} · 请重听`;
    $("play-aiueo").disabled = false;
    $("say").disabled = false;
    $("zip").hidden = false;
    $("zip").href = apiUrl(`/api/bank.zip?t=${Date.now()}`);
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

$("drop").addEventListener("click", () => $("file").click());
$("drop").addEventListener("dragover", (e) => {
  e.preventDefault();
  $("drop").classList.add("over");
});
$("drop").addEventListener("dragleave", () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", (e) => {
  e.preventDefault();
  $("drop").classList.remove("over");
  if (e.dataTransfer.files[0]) {
    $("file").files = e.dataTransfer.files;
    $("file-name").textContent = e.dataTransfer.files[0].name;
  }
});
$("file").addEventListener("change", () => {
  if ($("file").files[0]) $("file-name").textContent = $("file").files[0].name;
});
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
fetch(apiUrl("/api/chart"))
  .then((r) => r.json())
  .then((data) => {
    chart = data;
    if (!chart.youon || !chart.youon.length) chart.youon = YOUON_FALLBACK;
    drawGojuon(false);
    drawDaku(false);
    drawYouon(false);
  });
