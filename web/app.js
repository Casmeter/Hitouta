const $ = (id) => document.getElementById(id);

let chart = { gojuon: {}, dakuten: {} };

function glideVal() {
  return Number($("glide").value) / 100;
}
function durVal() {
  return Number($("dur").value) / 100;
}

function syncDials() {
  const g = Math.round(glideVal() * 100);
  $("glide-read").textContent = g === 0 ? "稳音高（适合当歌姬）" : `保留 ${g}% 原滑音`;
  $("dur-read").textContent = `${durVal().toFixed(2)} s`;
}

function cellButton(item, enabled) {
  const b = document.createElement("button");
  b.className = "cell" + (enabled ? " ready" : "");
  b.type = "button";
  b.disabled = !enabled;
  b.dataset.romaji = item.romaji;
  b.innerHTML = `<span class="kana">${item.kana}</span><span class="roma">${item.romaji}</span>`;
  b.addEventListener("click", () => play(`/api/mora/${item.romaji}.wav?t=${Date.now()}`));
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
    const res = await fetch("/api/bake", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "失败");
    $("m-f0").textContent = `${data.voice.f0} Hz`;
    $("m-harm").textContent = data.voice.harmonicity.toFixed(2);
    $("m-count").textContent = String(data.count);
    $("m-rev").textContent = data.rev || data.engine || "—";
    $("spec").src = `/api/spectrogram.png?t=${Date.now()}`;
    $("spec").classList.add("show");
    const rev = data.rev || "未知版本";
    $("ribbon-status").textContent = `已生成 ${rev} · ${new Date().toLocaleTimeString()} · 请重听 や/み`;
    $("play-aiueo").disabled = false;
    $("say").disabled = false;
    $("zip").hidden = false;
    $("zip").href = `/api/bank.zip?t=${Date.now()}`;
    drawGojuon(true);
    drawDaku(true);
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
$("bake").addEventListener("click", () => bake(false));
$("demo").addEventListener("click", () => bake(true));
$("play-aiueo").addEventListener("click", () => play(`/api/aiueo.wav?t=${Date.now()}`));
$("say").addEventListener("click", async () => {
  const text = $("phrase").value.trim();
  if (!text) return;
  const res = await fetch("/api/say", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) return;
  const blob = await res.blob();
  play(URL.createObjectURL(blob));
});

syncDials();
fetch("/api/chart")
  .then((r) => r.json())
  .then((data) => {
    chart = data;
    drawGojuon(false);
    drawDaku(false);
  });
