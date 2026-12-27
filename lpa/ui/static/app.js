"use strict";

const $ = (id) => document.getElementById(id);
const HINTS = {
  google: "Oyunun metinleri çeviri için Google'a gönderilir.",
  groq: "Oyunun metinleri Groq'a gönderilir. Ücretsiz hesapta büyük oyunlar saatler sürebilir; yarıda kalırsa kaldığı yerden sürer.",
  ollama: "Hiçbir metin bilgisayarından çıkmaz. Ollama'nın kurulu ve açık olması gerekir.",
};
let games = [];
let game = null;
let config = {};
let timer = null;

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Uygulama kapanmış. start-ui.bat dosyasını yeniden çalıştır.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "İşlem başarısız oldu.");
  return data;
}

function say(text, spoken = "", bad = false) {
  $("subtitle").textContent = text;
  $("spoken").textContent = spoken;
  $("stage").classList.toggle("bad", bad);
}

function short(text, limit = 150) {
  const line = text.replace(/\s+/g, " ").trim();
  return line.length > limit ? line.slice(0, limit - 1) + "…" : line;
}

function drawShelf() {
  const query = $("search").value.toLocaleLowerCase("tr");
  const shown = games.filter((row) => row.name.toLocaleLowerCase("tr").includes(query));
  $("shelf").replaceChildren(...shown.map((row) => {
    const button = document.createElement("button");
    const cover = document.createElement(row.cover ? "img" : "span");
    cover.className = "cover";
    if (row.cover) {
      cover.src = `/api/kapak/${row.cover}`;
      cover.alt = "";
      cover.loading = "lazy";
    } else {
      cover.textContent = row.name;
      cover.setAttribute("aria-hidden", "true");
    }
    const title = document.createElement("span");
    title.className = "title";
    title.textContent = row.name;
    button.append(cover, title);
    if (row.installed) {
      const done = document.createElement("span");
      done.className = "done";
      done.textContent = "Türkçe";
      button.append(done);
    }
    button.addEventListener("click", () => open(row.path, row));
    const item = document.createElement("li");
    item.append(button);
    return item;
  }));
  $("picker-status").textContent = games.length
    ? (shown.length ? "" : "Aramana uyan oyun yok.")
    : "Steam ya da Epic'te kurulu oyun bulunamadı. Oyunun klasörünü seçerek devam et.";
}

async function loadGames(refresh = 0) {
  $("picker-status").textContent = "Oyunların aranıyor…";
  try {
    games = await api(`/api/oyunlar?refresh=${refresh}`);
    drawShelf();
  } catch (error) {
    $("picker-status").textContent = error.message;
  }
}

function showPicker() {
  game = null;
  $("picker").hidden = false;
  $("panel").hidden = $("samples").hidden = $("stage-art").hidden = $("progress").hidden = true;
  say("Hangi oyunu Türkçe oynamak istiyorsun?");
  loadGames();
}

function drawPanel(busy = false) {
  $("game-name").textContent = game.name;
  $("game-info").textContent = game.supported
    ? `${game.engine} oyunu. ${game.note}` : "";
  $("options").hidden = !game.supported || busy;
  $("translate").hidden = !game.supported || busy;
  $("translate").textContent = game.installed ? "Yeniden Türkçeleştir" : "Türkçeleştir";
  $("restore").hidden = !game.installed || busy;
  $("change").hidden = busy;
  $("stop").hidden = !busy;
}

async function open(path, row = {}) {
  say("Oyuna bakılıyor…", row.name || "");
  try {
    const info = await api("/api/incele", { path });
    game = { ...info, name: row.name || info.name, cover: row.cover || "" };
  } catch (error) {
    say(error.message, "", true);
    return;
  }
  $("picker").hidden = true;
  $("panel").hidden = false;
  $("samples").hidden = true;
  $("stage-art").hidden = !game.cover;
  if (game.cover) $("stage-art").src = `/api/kapak/${game.cover}`;
  drawPanel();
  if (!game.supported) say(game.reason, game.name, true);
  else if (game.installed) say("Bu oyun Türkçeleştirilmiş.", game.name);
  else say("Türkçeleştirmeye hazır.", game.name);
  window.scrollTo({ top: 0 });
}

function drawSamples(rows) {
  $("samples").hidden = !rows.length;
  $("sample-rows").replaceChildren(...rows.map((pair) => {
    const tr = document.createElement("tr");
    for (const text of pair) {
      const td = document.createElement("td");
      td.textContent = text;
      tr.append(td);
    }
    return tr;
  }));
}

function readEvents(lines) {
  const last = { logs: [] };
  for (const line of lines) {
    if (!line.startsWith("@@")) continue;
    const event = JSON.parse(line.slice(2));
    if (event.kind === "log") last.logs.push(event.text);
    else last[event.kind] = event;
    last.latest = event;
  }
  return last;
}

async function start(kind) {
  const body = { kind, path: game.path };
  if (kind === "turkcelestir") {
    body.provider = $("provider").value;
    body.simplify = $("simplify").checked;
  }
  $("samples").hidden = true;
  try {
    await api("/api/jobs", body);
    drawPanel(true);
    poll();
  } catch (error) {
    say(error.message, game.name, true);
  }
}

async function poll() {
  clearTimeout(timer);
  let job;
  try {
    job = await api("/api/jobs/current");
  } catch (error) {
    say(error.message, "", true);
    timer = setTimeout(poll, 3000);
    return;
  }
  const events = readEvents(job.lines || []);
  if (job.status === "running" || job.status === "queued") {
    const { progress, latest, stage } = events;
    $("stop").hidden = job.kind !== "turkcelestir";
    $("progress").hidden = !progress;
    if (progress) $("progress").value = progress.total ? (100 * progress.done) / progress.total : 0;
    if (latest?.kind === "progress") {
      if (progress.pair) say(short(progress.pair[1]), short(progress.pair[0]));
      else say("Çeviri başladı.", game.name);
      $("game-info").textContent = `${progress.total.toLocaleString("tr")} metnin ${progress.done.toLocaleString("tr")} tanesi çevrildi.`;
    } else {
      say(stage ? `${stage.text}…` : "Başlıyor…", game.name);
    }
    timer = setTimeout(poll, 700);
    return;
  }
  $("progress").hidden = true;
  const info = await api("/api/incele", { path: game.path }).catch(() => game);
  Object.assign(game, { installed: info.installed });
  drawPanel();
  if (job.status === "canceled") {
    say("Durduruldu, oyun değişmedi.", "Yeniden başlatırsan çevrilen kısım saklı.");
  } else if (events.error || job.status !== "done") {
    say(events.error?.text || job.error || "Beklenmeyen bir hata oldu.", game.name, true);
  } else if (events.restored) {
    say("Oyun orijinal hâline döndü.", game.name);
  } else {
    say("Oyunun Türkçe. İyi oyunlar!", game.name);
    const count = events.done?.count;
    $("game-info").textContent =
      [count ? `${count.toLocaleString("tr")} metin çevrildi.` : "Türkçe eklentisi kuruldu.", events.done?.note, ...events.logs]
        .filter(Boolean).join(" ");
    drawSamples(events.samples?.rows || []);
  }
}

$("search").addEventListener("input", drawShelf);
$("refresh").addEventListener("click", () => loadGames(1));
$("change").addEventListener("click", showPicker);
$("translate").addEventListener("click", () => start("turkcelestir"));
$("restore").addEventListener("click", () => start("geri-al"));
$("stop").addEventListener("click", async () => {
  $("stop").disabled = true;
  await api("/api/jobs/cancel", {}).catch(() => {});
  $("stop").disabled = false;
  poll();
});
$("path-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const path = $("path").value.trim().replace(/^"|"$/g, "");
  if (path) open(path);
});
$("browse").addEventListener("click", async () => {
  $("browse").disabled = true;
  $("picker-status").textContent = "Açılan pencereden oyunun klasörünü seç.";
  try {
    const { path } = await api("/api/klasor-sec", {});
    $("picker-status").textContent = "";
    if (path) await open(path);
  } catch (error) {
    $("picker-status").textContent = error.message;
  }
  $("browse").disabled = false;
});
$("provider").addEventListener("change", () => {
  const value = $("provider").value;
  const missing = value === "groq" && !config.groq_ready;
  $("provider-hint").textContent = missing ? "Groq anahtarı tanımlı değil. .env dosyasına GROQ_API_KEY ekle." : HINTS[value];
  $("translate").disabled = missing;
});

(async () => {
  $("provider-hint").textContent = HINTS.google;
  config = await api("/api/config").catch(() => ({}));
  const job = await api("/api/jobs/current").catch(() => ({}));
  if (job.status === "running" && job.path) {
    await open(job.path);
    drawPanel(true);
    poll();
  } else {
    loadGames();
  }
})();
