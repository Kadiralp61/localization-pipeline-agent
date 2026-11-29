(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);

  const DEFAULTS = {
    pakPath: "",
    locale: "en",
    locresName: "Game.locres",
    refLocale: "tr",
    provider: "groq",
    destDir: "",
    exePath: "",
  };

  const ACTION_IDS = [
    "btnInspect", "btnTranslate", "btnResolve", "btnLocate", "btnPackage",
    "btnApply", "btnLaunch", "btnRollback",
  ];

  const SETUP_KEY = "lpa.setup";
  const SETUP_VERSION = "3";

  const state = {
    config: null,
    pollTimer: null,
    offlineTimer: null,
    offline: false,
    busy: false,
    steamGames: [],
    steamLoading: false,
  };

  function loadSetup() {
    let saved = {};
    try {
      saved = JSON.parse(localStorage.getItem(SETUP_KEY) || "{}");
    } catch (_) {
      saved = {};
    }
    if (saved.__v !== SETUP_VERSION) {
      saved.pakPath = "";
      saved.destDir = "";
      saved.exePath = "";
      saved.__v = SETUP_VERSION;
      localStorage.setItem(SETUP_KEY, JSON.stringify(saved));
    }
    const values = Object.assign({}, DEFAULTS, saved);
    Object.keys(values).forEach((id) => {
      const el = $(id);
      if (el && values[id] !== undefined) el.value = values[id];
    });
  }

  function setup() {
    return {
      pak: $("pakPath").value.trim(),
      locale: $("locale").value.trim(),
      name: $("locresName").value.trim(),
      reference_locale: $("refLocale").value.trim(),
      provider: $("provider").value,
      dest_dir: $("destDir").value.trim(),
      exe: $("exePath").value.trim(),
    };
  }

  function saveSetup() {
    const values = { __v: SETUP_VERSION };
    Object.keys(DEFAULTS).forEach((id) => { values[id] = $(id).value; });
    localStorage.setItem(SETUP_KEY, JSON.stringify(values));
    updateTargets();
    updateSteamButtons();
  }

  function setBadgeOnline(config) {
    state.config = config;
    $("configBadge").textContent = config.groq_ready
      ? "Groq hazır · yerel: " + config.ollama_model
      : "Groq anahtarı yok · yerel önerilir";
  }

  function markOffline() {
    if (state.offline) return;
    state.offline = true;
    $("configBadge").textContent = "Sunucu kapalı";
    if (!state.offlineTimer) {
      state.offlineTimer = setInterval(async () => {
        try {
          const config = await api("/api/config");
          state.offline = false;
          clearInterval(state.offlineTimer);
          state.offlineTimer = null;
          setBadgeOnline(config);
          loadSteamGames(false);
          refreshFiles();
          refreshHistory();
        } catch (_) {
          // Sunucu geri gelene kadar sessizce bekle.
        }
      }, 4000);
    }
  }

  async function api(path, options) {
    const opts = Object.assign({ headers: { "Content-Type": "application/json" } }, options || {});
    let response;
    try {
      response = await fetch(path, opts);
    } catch (err) {
      console.error("[LPA] " + (opts.method || "GET") + " " + path + " — ağ hatası", err);
      markOffline();
      throw err;
    }
    let body;
    try { body = await response.json(); } catch (_) { body = {}; }
    if (!response.ok) {
      console.error("[LPA] " + (opts.method || "GET") + " " + path +
        " — HTTP " + response.status + " " + JSON.stringify(body));
      if (response.status === 502) {
        markOffline();
        throw new Error("Sunucu kapalı");
      }
      throw new Error(body.detail || ("HTTP " + response.status));
    }
    return body;
  }

  function post(path, payload) {
    return api(path, { method: "POST", body: JSON.stringify(payload || {}) });
  }

  async function plainText(name) {
    const response = await fetch("/api/text?name=" + encodeURIComponent(name));
    if (!response.ok) throw new Error("Dosya okunamadı: " + name);
    return response.text();
  }

  function setSteamStatus(text) {
    $("steamStatus").textContent = text;
  }

  function selectedSteamGame() {
    const appid = $("steamGame").value;
    return state.steamGames.find((game) => game.appid === appid) || null;
  }

  function updateSteamButtons() {
    const loading = state.steamLoading;
    const selected = !!selectedSteamGame();
    const hasPak = !!$("pakPath").value.trim();
    $("btnSteamPaks").disabled = loading || !selected;
    $("btnSteamExe").disabled = loading || !selected;
    $("btnSteamPaksDir").disabled = loading || !hasPak;
    $("btnSteamRefresh").disabled = loading;
  }

  async function loadSteamGames(refresh) {
    const previous = $("steamGame").value;
    state.steamLoading = true;
    updateSteamButtons();
    const url = "/api/detect/steam/games" + (refresh ? "?refresh=1" : "");
    try {
      const data = await api(url);
      state.steamGames = data.games || [];
      const select = $("steamGame");
      select.innerHTML = "";
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = state.steamGames.length ? "Oyun seç…" : "Steam oyunu yok";
      select.appendChild(placeholder);
      state.steamGames.forEach((game) => {
        const option = document.createElement("option");
        option.value = game.appid;
        option.textContent = game.name;
        select.appendChild(option);
      });
      const stillPresent = Array.from(select.options).some((option) => option.value === previous);
      if (previous && stillPresent) select.value = previous;
      setSteamStatus(
        data.steam_root
          ? state.steamGames.length + " Steam oyunu bulundu: " + data.steam_root
          : "Steam kurulumu bulunamadı; yolları elle girebilirsin."
      );
    } catch (err) {
      setSteamStatus("Steam taraması başarısız: " + err.message);
    } finally {
      state.steamLoading = false;
      updateSteamButtons();
    }
  }

  function showCandidates(title, items, targetId) {
    const box = $("candidateBox");
    const list = $("candidateList");
    $("candidateTitle").textContent = title;
    list.innerHTML = "";
    if (!items || !items.length) {
      const empty = document.createElement("p");
      empty.className = "hint";
      empty.textContent = "Aday bulunamadı.";
      list.appendChild(empty);
    }
    (items || []).forEach((item) => {
      const row = document.createElement("div");
      row.className = "candidate-row";
      const code = document.createElement("code");
      code.textContent = item.path + (item.size ? " · " + item.size + " B" : "");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "Kullan";
      button.addEventListener("click", () => {
        $(targetId).value = item.path;
        saveSetup();
        setSteamStatus("Seçildi: " + item.path);
      });
      row.appendChild(code);
      row.appendChild(button);
      list.appendChild(row);
    });
    box.hidden = false;
  }

  async function fetchSteamCandidates(kind) {
    const game = selectedSteamGame();
    if (!game) {
      setSteamStatus("Önce bir Steam oyunu seç.");
      return;
    }
    setSteamStatus("Taranıyor…");
    try {
      const data = await post("/api/detect/steam/" + kind, { appid: game.appid });
      const candidates = data.candidates || [];
      if (kind === "paks") {
        showCandidates("Pak adayları · " + game.name, candidates, "pakPath");
      } else {
        showCandidates("Exe adayları · " + game.name, candidates, "exePath");
      }
      setSteamStatus(candidates.length + " aday bulundu.");
    } catch (err) {
      setSteamStatus("Hata: " + err.message);
    }
  }

  function usePakDirectory() {
    const pak = $("pakPath").value.trim().replace(/[\\/]+$/, "");
    const dir = pak.replace(/[\\/][^\\/]*$/, "");
    if (!dir || dir === pak) {
      setSteamStatus("Önce bir pak yolu seç veya gir.");
      return;
    }
    $("destDir").value = dir;
    saveSetup();
    setSteamStatus("Paks klasörü ayarlandı: " + dir);
  }

  function setStatus(text, cls) {
    const el = $("jobStatus");
    el.textContent = text;
    el.className = "badge " + (cls || "idle");
  }

  function showMessage(title, text, cls) {
    $("jobTitle").textContent = title;
    setStatus(cls || "idle");
    $("jobLog").textContent = text;
  }

  function showError(message) {
    showMessage("İş: hata", "HATA: " + message, "failed");
  }

  function renderJob(job) {
    $("jobTitle").textContent = "İş: " + (job.kind || "yok") + " · " + job.status;
    setStatus(job.status || "idle", job.status);
    $("jobLog").textContent = (job.lines || []).join("\n") || "Çıktı yok.";
    $("btnCancelJob").disabled = !(job.status === "running" || job.status === "queued");
  }

  function setBusy(busy) {
    state.busy = busy;
    ACTION_IDS.forEach((id) => { if ($(id)) $(id).disabled = busy; });
    if (!busy) refreshApprovalButtons();
  }

  function stopPolling() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function pollJob() {
    api("/api/jobs/current")
      .then((job) => {
        renderJob(job);
        if (job.status === "running" || job.status === "queued") return;
        stopPolling();
        setBusy(false);
        if (job.kind === "resolve" && job.status === "done") loadTexts();
        if (job.kind === "build_verify" && job.status === "done") refreshFiles();
      })
      .catch((err) => {
        stopPolling();
        setBusy(false);
        showError(err.message);
      });
  }

  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(pollJob, 600);
    pollJob();
  }

  function runJob(kind, extra) {
    const payload = Object.assign({ kind: kind }, setup(), extra || {});
    setBusy(true);
    showMessage("İş: " + kind + " · başlatılıyor", "Başlatılıyor…", "running");
    post("/api/jobs", payload)
      .then(() => startPolling())
      .catch((err) => {
        setBusy(false);
        showError(err.message);
      });
  }

  async function loadTexts() {
    try {
      $("resolveLog").value = await plainText("resolve.log");
      $("resolvedJson").value = await plainText("tr.resolved.jsonl");
    } catch (err) {
      showError(err.message);
    }
  }

  async function refreshFiles() {
    try {
      const rows = await api("/api/files");
      const body = document.querySelector("#fileTable tbody");
      body.innerHTML = "";
      rows.forEach((row) => {
        const tr = document.createElement("tr");
        [row.name, row.size + " B", row.modified].forEach((value) => {
          const td = document.createElement("td");
          td.textContent = value;
          tr.appendChild(td);
        });
        body.appendChild(tr);
      });
    } catch (err) {
      showError(err.message);
    }
  }

  async function refreshHistory() {
    try {
      const rows = await api("/api/jobs/history");
      const list = $("historyList");
      list.innerHTML = "";
      if (!rows.length) {
        const li = document.createElement("li");
        li.textContent = "Henüz iş yok.";
        list.appendChild(li);
      }
      rows.forEach((job) => {
        const li = document.createElement("li");
        li.textContent = job.kind + " · " + job.status + " · " + new Date(job.started * 1000).toLocaleString();
        list.appendChild(li);
      });
    } catch (err) {
      showError(err.message);
    }
  }

  function showStep(number) {
    document.querySelectorAll(".panel").forEach((panel) => {
      panel.classList.toggle("active", Number(panel.dataset.step) === number);
    });
    document.querySelectorAll("#stepNav button").forEach((button) => {
      button.classList.toggle("active", Number(button.dataset.step) === number);
    });
    if (number === 4) loadTexts();
    if (number === 7) { refreshFiles(); refreshHistory(); }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function updateTargets() {
    const dest = $("destDir").value.trim();
    $("applyTarget").textContent = dest ? dest + "\\~mods\\ZZZ_LPA_TR_P.pak" : "—";
    $("launchTarget").textContent = $("exePath").value.trim() || "—";
  }

  function refreshApprovalButtons() {
    const pairs = [
      ["btnApply", "approveApply", "confirmApply"],
      ["btnLaunch", "approveLaunch", "confirmLaunch"],
      ["btnRollback", "approveRollback", "confirmRollback"],
    ];
    pairs.forEach(([btn, check, confirm]) => {
      const ready = $(check).checked && $(confirm).value.trim() === "APPROVE";
      $(btn).disabled = state.busy || !ready;
    });
  }

  function overridePakPath() {
    const work = state.config ? state.config.work_dir : "";
    return work.replace(/[\\/]+$/, "") + "\\ZZZ_LPA_TR_P.pak";
  }

  function wire() {
    document.querySelectorAll("#stepNav button").forEach((button) => {
      button.addEventListener("click", () => showStep(Number(button.dataset.step)));
    });
    document.querySelectorAll("[data-next]").forEach((button) => {
      button.addEventListener("click", () => showStep(Number(button.dataset.next)));
    });

    $("btnSaveSetup").addEventListener("click", () => { saveSetup(); showStep(2); });
    $("btnSteamPaks").addEventListener("click", () => fetchSteamCandidates("paks"));
    $("btnSteamExe").addEventListener("click", () => fetchSteamCandidates("exe"));
    $("btnSteamPaksDir").addEventListener("click", usePakDirectory);
    $("btnSteamRefresh").addEventListener("click", () => loadSteamGames(true));
    $("steamGame").addEventListener("change", () => {
      $("candidateBox").hidden = true;
      updateSteamButtons();
    });
    $("pakPath").addEventListener("input", updateSteamButtons);
    $("btnInspect").addEventListener("click", () => runJob("inspect"));
    $("btnTranslate").addEventListener("click", () => runJob("translate"));
    $("btnResolve").addEventListener("click", () => runJob("resolve"));
    $("btnPackage").addEventListener("click", () => {
      const internal = $("internalPath").value.trim();
      if (!internal) { showError("Önce pak içi locres yolunu bulun."); return; }
      runJob("build_verify", { internal_path: internal });
    });

    $("btnLocate").addEventListener("click", () => {
      setBusy(true);
      post("/api/locate", setup())
        .then((data) => {
          $("internalPath").value = data.internal_path;
          setBusy(false);
          showMessage("Yol bulundu", data.internal_path, "done");
        })
        .catch((err) => { setBusy(false); showError(err.message); });
    });

    $("btnSaveResolved").addEventListener("click", () => {
      post("/api/text", { name: "tr.resolved.jsonl", content: $("resolvedJson").value })
        .then(() => showMessage("JSONL kaydedildi", "tr.resolved.jsonl güncellendi.", "done"))
        .catch((err) => showError(err.message));
    });

    $("btnApply").addEventListener("click", () => {
      runJob("apply", {
        pak: overridePakPath(),
        dest_dir: $("destDir").value.trim(),
        approved: true,
        confirm: "APPROVE",
      });
    });

    $("btnLaunch").addEventListener("click", () => {
      runJob("launch", { approved: true, confirm: "APPROVE" });
    });

    $("btnRollback").addEventListener("click", () => {
      setBusy(true);
      post("/api/rollback", {
        dest_dir: $("destDir").value.trim(),
        approved: true,
        confirm: "APPROVE",
      })
        .then((data) => {
          setBusy(false);
          showMessage("Geri alma tamamlandı", data.lines.join("\n"), "done");
          refreshFiles();
        })
        .catch((err) => { setBusy(false); showError(err.message); });
    });

    $("btnCancelJob").addEventListener("click", () => {
      post("/api/jobs/cancel", {})
        .then(() => pollJob())
        .catch((err) => showError(err.message));
    });

    $("btnClearJob").addEventListener("click", () => {
      post("/api/jobs/clear", {})
        .then(() => {
          showMessage("İş: yok", "Temizlendi.", "idle");
          $("btnCancelJob").disabled = true;
          refreshHistory();
        })
        .catch((err) => showError(err.message));
    });

    $("btnRefreshFiles").addEventListener("click", () => { refreshFiles(); refreshHistory(); });

    ["approveApply", "approveLaunch", "approveRollback", "confirmApply", "confirmLaunch", "confirmRollback"].forEach((id) => {
      $(id).addEventListener("input", refreshApprovalButtons);
      $(id).addEventListener("change", refreshApprovalButtons);
    });

    ["destDir", "exePath"].forEach((id) => {
      $(id).addEventListener("input", updateTargets);
    });
  }

  async function init() {
    loadSetup();
    wire();
    updateTargets();
    refreshApprovalButtons();
    try {
      const config = await api("/api/config");
      if (!localStorage.getItem("lpa.setup") && !config.groq_ready) {
        $("provider").value = "ollama";
        saveSetup();
      }
      setBadgeOnline(config);
    } catch (err) {
      markOffline();
    }
    await loadSteamGames(false);
    refreshFiles();
    refreshHistory();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
