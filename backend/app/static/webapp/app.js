/**
 * ZIYO+ 2.0 Mini App & Admin Cockpit SPA Controller
 */
(function () {
  const FX = window.ZiyoFX;
  const tg = FX.tg;

  const state = {
    token: localStorage.getItem("ziyo_access_token") || "",
    authMode: "login",
    boot: null,
    activeView: "home",
    tutorTab: "chat",
    tutorMode: "step",
    tutorSessionId: null,
    studioTab: "flashcards",
    docType: "essay",
    adminTab: "ai",
    activeDeck: null,
    cardIdx: 0,
    activeDiagram: null,
    activeSubjectId: null,
    pendingRef: "",
    countdownTimer: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function toast(msg, isErr = false) {
    const stack = $("#toast-stack");
    if (!stack) return;
    const el = document.createElement("div");
    el.className = "toast" + (isErr ? " err" : "");
    el.textContent = msg;
    stack.appendChild(el);
    if (isErr) FX.haptic("error");
    setTimeout(() => el.remove(), 3800);
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (state.token) {
      headers["Authorization"] = `Bearer ${state.token}`;
    }
    if (opts.json !== undefined) {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.json);
    }
    const resp = await fetch(`/api/v1${path}`, { ...opts, headers });
    let data = null;
    try {
      data = await resp.json();
    } catch (_) {}
    if (!resp.ok) {
      const msg = (data && (data.detail || data.message)) || `HTTP ${resp.status}`;
      if (resp.status === 401 && path !== "/auth/login" && path !== "/auth/telegram-webapp") {
        clearAuth();
      }
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return data;
  }

  function setToken(tok) {
    state.token = tok || "";
    if (tok) localStorage.setItem("ziyo_access_token", tok);
    else localStorage.removeItem("ziyo_access_token");
  }

  function clearAuth() {
    setToken("");
    state.boot = null;
    $("#hdr-streak").textContent = "0";
    $("#hdr-credits").textContent = "0";
    $("#topbar-faculty-label").textContent = "Akademik Studiya";
    $("#nav-admin-btn").classList.add("hidden");
    $("#main-content").classList.add("hidden");
    $("#bottom-nav").classList.add("hidden");
    $("#auth-gate").classList.remove("hidden");
  }

  // ---- Theme & Sound Init ----
  function initThemeAndTG() {
    if (tg) {
      try {
        tg.ready();
        tg.expand();
        const scheme = tg.colorScheme === "light" ? "light" : "dark";
        document.documentElement.setAttribute("data-theme", localStorage.getItem("ziyo_theme") || scheme);
      } catch (_) {}
    } else {
      document.documentElement.setAttribute("data-theme", localStorage.getItem("ziyo_theme") || "dark");
    }
    $("#sound-toggle").textContent = FX.isSoundEnabled() ? "🔊" : "🔇";

    $("#theme-toggle").addEventListener("click", () => {
      FX.tap();
      const cur = document.documentElement.getAttribute("data-theme") || "dark";
      const nxt = cur === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", nxt);
      localStorage.setItem("ziyo_theme", nxt);
    });

    $("#sound-toggle").addEventListener("click", () => {
      const nxt = !FX.isSoundEnabled();
      FX.setSoundEnabled(nxt);
      $("#sound-toggle").textContent = nxt ? "🔊" : "🔇";
      if (nxt) FX.tap();
    });

    $("#brand-home-btn").addEventListener("click", () => navigate("home"));
  }

  // ---- Modal Helpers ----
  function openModal(title, htmlContent) {
    $("#modal-title").textContent = title;
    $("#modal-body").innerHTML = htmlContent;
    $("#modal-backdrop").classList.remove("hidden");
    FX.tap();
  }

  function closeModal() {
    $("#modal-backdrop").classList.add("hidden");
    $("#modal-body").innerHTML = "";
    $("#modal-body").onclick = null;
    $("#modal-body").oninput = null;
    $("#modal-body").onchange = null;
    state.presEditor = null;
  }

  $("#modal-close-btn").addEventListener("click", closeModal);
  $("#modal-backdrop").addEventListener("click", (e) => {
    if (e.target === $("#modal-backdrop")) closeModal();
  });

  // ---- Auth Bootstrapping ----
  async function bootApp() {
    initThemeAndTG();
    FX.startOrbCanvas("neural-orb");
    FX.startOrbCanvas("auth-orb-canvas");

    const params = new URLSearchParams(window.location.search);
    const startParam =
      (tg && tg.initDataUnsafe && tg.initDataUnsafe.start_param) ||
      params.get("startapp") ||
      params.get("start") ||
      params.get("ref") ||
      "";
    const lowSP = startParam.toLowerCase();
    if (startParam && !lowSP.startsWith("duel_") && !lowSP.startsWith("pack_") && !lowSP.startsWith("deck_")) {
      state.pendingRef = startParam.trim();
    }

    // 1. If inside Telegram Mini App with real initData, verify cryptographically
    if (tg && tg.initData && tg.initData.length > 10) {
      try {
        const tok = await api("/auth/telegram-webapp", {
          method: "POST",
          json: { init_data: tg.initData, start_param: startParam || null },
        });
        setToken(tok.access_token);
      } catch (e) {
        toast("Telegram avtorizatsiya xatosi: " + e.message, true);
      }
    }

    if (state.token) {
      try {
        await loadBootstrap();
        handleDeepLink(startParam);
        return;
      } catch (_) {
        setToken("");
      }
    }

    $("#auth-gate").classList.remove("hidden");
    $("#main-content").classList.add("hidden");
    $("#bottom-nav").classList.add("hidden");
    applyPendingRefToAuth();
  }

  function applyPendingRefToAuth() {
    if (!state.pendingRef) return;
    const refInput = $("#auth-ref");
    if (refInput) refInput.value = state.pendingRef;
    state.authMode = "register";
    $$("[data-auth-tab]").forEach((b) => b.classList.toggle("active", b.dataset.authTab === "register"));
    $("#register-only-fields").classList.remove("hidden");
  }

  async function loadBootstrap() {
    const data = await api("/studio/bootstrap");
    state.boot = data;
    $("#auth-gate").classList.add("hidden");
    $("#main-content").classList.remove("hidden");
    $("#bottom-nav").classList.remove("hidden");

    const u = data.user;
    FX.setOrbFaculty(u.faculty);
    $("#hdr-streak").textContent = u.streak_days || 0;
    $("#hdr-credits").textContent = u.credits ?? 0;
    const facProf = data.faculties[u.faculty] || data.faculties.general;
    $("#topbar-faculty-label").textContent = `${facProf.emoji} ${facProf.label}`;

    // Admin visibility
    if (u.role === "admin") {
      $("#nav-admin-btn").classList.remove("hidden");
    } else {
      $("#nav-admin-btn").classList.add("hidden");
    }

    // Check URL path /admin
    if (window.location.pathname === "/admin" && u.role === "admin") {
      navigate("admin");
    }

    renderHome();
    renderTutorSetup();
    renderStudioLists();
    renderTemplateCards();
    renderPlanView();
    renderProfileView();
  }

  function handleDeepLink(param) {
    if (!param) return;
    const low = param.toLowerCase();
    if (low.startsWith("duel_")) {
      const code = param.slice(5);
      openDuelArena(code);
    } else if (low.startsWith("pack_")) {
      const code = param.slice(5);
      openSharedPack(code);
    } else if (low.startsWith("deck_")) {
      const code = param.slice(5);
      importSharedDeckCode(code);
    }
  }

  // ---- Web Auth Gate Listeners ----
  $$("[data-auth-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      FX.tap();
      state.authMode = btn.dataset.authTab;
      $$("[data-auth-tab]").forEach((b) => b.classList.toggle("active", b === btn));
      $("#register-only-fields").classList.toggle("hidden", state.authMode !== "register");
    });
  });

  $("#auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = $("#auth-email").value.trim();
    const password = $("#auth-password").value;
    const btn = $("#auth-submit-btn");
    btn.disabled = true;
    try {
      let res;
      if (state.authMode === "register") {
        res = await api("/auth/register", {
          method: "POST",
          json: {
            email,
            password,
            full_name: $("#auth-fullname").value.trim() || "ZIYO+ Talabasi",
            faculty: $("#auth-faculty").value,
            referral_code: $("#auth-ref").value.trim() || state.pendingRef || null,
          },
        });
      } else {
        res = await api("/auth/login", { method: "POST", json: { email, password } });
      }
      setToken(res.access_token);
      state.pendingRef = "";
      FX.celebrate();
      await loadBootstrap();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("#quick-preview-btn").addEventListener("click", async () => {
    FX.tap();
    const btn = $("#quick-preview-btn");
    btn.disabled = true;
    try {
      const rand = Math.random().toString(36).slice(2, 8);
      const res = await api("/auth/register", {
        method: "POST",
        json: {
          email: `preview_${rand}@ziyoplus.uz`,
          password: `ZiyoPreview_${rand}`,
          full_name: "Sinov Talabasi",
          faculty: "medical",
        },
      });
      setToken(res.access_token);
      FX.celebrate();
      await loadBootstrap();
      toast("Sinov akkaunti ochildi — barcha funksiyalarni sinab ko'ring!");
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  // ---- Navigation ----
  function navigate(viewName) {
    FX.tap();
    state.activeView = viewName;
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewName}`));
    $$(".nav-item").forEach((n) => n.classList.toggle("active", n.dataset.nav === viewName));
    if (viewName === "admin") {
      loadAdminPanel();
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  $$("[data-nav]").forEach((el) => {
    el.addEventListener("click", () => navigate(el.dataset.nav));
  });

  // ---- 1. HOME RENDERING ----
  function renderHome() {
    const b = state.boot;
    const u = b.user;
    const fac = b.faculties[u.faculty] || b.faculties.general;

    $("#hero-greeting").textContent = `Salom, ${u.full_name.split(" ")[0]}!`;
    $("#hero-subtitle").textContent = `${fac.emoji} ${fac.label} yo'nalishi · ${fac.tagline}`;
    $("#stat-xp").textContent = `${u.xp || 0} XP`;
    $("#stat-best-streak").textContent = `${u.longest_streak || 0} kun`;
    $("#stat-tier").textContent = u.tier === "premium" ? "👑 Premium" : "Free";

    const led = $("#ai-led");
    led.classList.toggle("real", b.ai.mode === "real");
    $("#ai-status-text").textContent =
      b.ai.mode === "real"
        ? `Jonli AI faol: ${b.ai.configured_providers.join(" · ").toUpperCase()}`
        : "Demo shablon rejimi (Admin panelda AI kalit ulang)";

    // Faculty Rail
    const rail = $("#faculty-rail");
    rail.innerHTML = Object.entries(b.faculties)
      .map(([key, f]) => `
        <button type="button" class="faculty-card ${u.faculty === key ? "active" : ""}" data-set-faculty="${key}">
          <span class="fac-emoji">${f.emoji}</span>
          <span class="fac-name">${esc(f.label)}</span>
          <span class="fac-desc">${esc(f.tagline.split(",")[0])}</span>
        </button>
      `)
      .join("");

    rail.querySelectorAll("[data-set-faculty]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const chosen = btn.dataset.setFaculty;
        FX.tap();
        try {
          await api("/auth/me", { method: "PATCH", json: { faculty: chosen } });
          state.boot.user.faculty = chosen;
          FX.setOrbFaculty(chosen);
          const f = state.boot.faculties[chosen];
          $("#topbar-faculty-label").textContent = `${f.emoji} ${f.label}`;
          renderHome();
          renderTutorSetup();
          toast(`${f.emoji} ${f.label} rejimi yoqildi`);
        } catch (err) {
          toast(err.message, true);
        }
      });
    });

    // Next Exam Countdown Banner
    renderCountdownBanner();

    // Smart Contextual Launchpad
    const tilesByFaculty = {
      medical: [
        { ico: "🗺", title: "Anatomiya Xaritasi", sub: "Interaktiv organ & tizim", go: () => { navigate("tutor"); switchTutorTab("diagram"); } },
        { ico: "📸", title: "Rasm / EKG Tahlili", sub: "Vision AI bilan ko'rish", go: () => { navigate("tutor"); switchTutorTab("vision"); } },
        { ico: "🃏", title: "Krok Flashcardlar", sub: "Lotincha + mnemonika", go: () => { navigate("studio"); switchStudioTab("flashcards"); } },
        { ico: "📄", title: "Referat & Slayd", sub: "DOCX / PPTX studiya", go: () => { navigate("studio"); switchStudioTab("docs"); } },
      ],
      law: [
        { ico: "⚖️", title: "IRAC Kazus Tahlili", sub: "Masala · Norma · Xulosa", go: () => { navigate("tutor"); switchTutorTab("chat"); state.tutorMode = "irac"; renderTutorSetup(); } },
        { ico: "🗺", title: "Huquqiy Sxema", sub: "Sud & protsess xaritasi", go: () => { navigate("tutor"); switchTutorTab("diagram"); } },
        { ico: "📸", title: "Shartnoma / Hujjat", sub: "Rasm yuklab risk tekshirish", go: () => { navigate("tutor"); switchTutorTab("vision"); } },
        { ico: "🃏", title: "Kodeks Kartochkalar", sub: "Moddalar & atamalar", go: () => { navigate("studio"); switchStudioTab("flashcards"); } },
      ],
      teacher: [
        { ico: "📋", title: "Dars Ishlanmasi", sub: "45/80 daqiqalik reja", go: () => { navigate("tutor"); switchTutorTab("chat"); state.tutorMode = "lesson"; renderTutorSetup(); } },
        { ico: "⚔️", title: "Sinfga Test & Duel", sub: "Ulashiladigan tezkor test", go: () => { navigate("studio"); switchStudioTab("exam"); } },
        { ico: "📊", title: "Taqdimot (PPTX)", sub: "Dars slaydlari 1 daqiqada", go: () => { navigate("studio"); switchStudioTab("docs"); switchDocType("presentation"); } },
        { ico: "📚", title: "O'quv Materiallari", sub: "PDF yuklab savol-javob", go: () => { navigate("studio"); switchStudioTab("subjects"); } },
      ],
      general: [
        { ico: "🧠", title: "Feynman AI Ustoz", sub: "Eng sodda tushuntirish", go: () => { navigate("tutor"); switchTutorTab("chat"); } },
        { ico: "📄", title: "Referat & Taqdimot", sub: "Akademik DOCX / PPTX", go: () => { navigate("studio"); switchStudioTab("docs"); } },
        { ico: "🃏", title: "3D Flashcardlar", sub: "Imtihon uchun tez yodlash", go: () => { navigate("studio"); switchStudioTab("flashcards"); } },
        { ico: "📝", title: "Test & Bilim Jangi", sub: "OCR test + 1v1 duel", go: () => { navigate("studio"); switchStudioTab("exam"); } },
      ],
      pupil: [
        { ico: "🧠", title: "Uy vazifasiga yordam", sub: "Sodda tilda tushuntirish", go: () => { navigate("tutor"); switchTutorTab("chat"); } },
        { ico: "📊", title: "Maktab taqdimoti", sub: "Tayyor dizayn bilan slayd", go: () => { navigate("studio"); switchStudioTab("docs"); switchDocType("presentation"); } },
        { ico: "🃏", title: "Yodlash kartalari", sub: "Darsni tez yodlash", go: () => { navigate("studio"); switchStudioTab("flashcards"); } },
        { ico: "📝", title: "Mavzu bo'yicha test", sub: "O'zingizni sinang", go: () => { navigate("studio"); switchStudioTab("exam"); } },
      ],
      teacher: [
        { ico: "🧑‍🏫", title: "Dars ishlanmasi", sub: "Maqsad, reja va topshiriqlar", go: () => { navigate("tutor"); switchTutorTab("chat"); } },
        { ico: "📊", title: "Dars taqdimoti", sub: "Tayyor dizayn bilan slayd", go: () => { navigate("studio"); switchStudioTab("docs"); switchDocType("presentation"); } },
        { ico: "📝", title: "Test va savol banki", sub: "Oson, o'rta, qiyin savollar", go: () => { navigate("studio"); switchStudioTab("exam"); } },
        { ico: "🃏", title: "Flashcard to'plam", sub: "Mavzuni mustahkamlash", go: () => { navigate("studio"); switchStudioTab("flashcards"); } },
      ],
      it: [
        { ico: "💻", title: "Kod va xatolarni tushunish", sub: "AI dasturlash ustozi", go: () => { navigate("tutor"); switchTutorTab("chat"); } },
        { ico: "📊", title: "Loyiha taqdimoti", sub: "Tayyor IT dizaynlari", go: () => { navigate("studio"); switchStudioTab("docs"); switchDocType("presentation"); } },
        { ico: "🃏", title: "IT flashcardlar", sub: "Atamalar va sintaksis", go: () => { navigate("studio"); switchStudioTab("flashcards"); } },
        { ico: "📝", title: "Bilim Janggi", sub: "Test va 1v1 duel", go: () => { navigate("studio"); switchStudioTab("exam"); } },
      ],
    };
    tilesByFaculty.science = tilesByFaculty.general;
    tilesByFaculty.humanities = tilesByFaculty.general;
    tilesByFaculty.engineering = tilesByFaculty.general;
    tilesByFaculty.economics = tilesByFaculty.general;

    const tiles = tilesByFaculty[u.faculty] || tilesByFaculty.general;
    const lp = $("#home-launchpad");
    lp.innerHTML = tiles
      .map((t, idx) => `
        <button type="button" class="launch-tile" data-launch="${idx}">
          <span class="launch-ico">${t.ico}</span>
          <span class="launch-title">${esc(t.title)}</span>
          <span class="launch-sub">${esc(t.sub)}</span>
        </button>
      `)
      .join("");
    lp.querySelectorAll("[data-launch]").forEach((btn) => {
      btn.addEventListener("click", () => tiles[Number(btn.dataset.launch)].go());
    });

    // Leaderboard preview
    renderLeaderboardList($("#home-leaderboard"), b.leaderboard.slice(0, 5));
  }

  function renderCountdownBanner() {
    if (state.countdownTimer) clearInterval(state.countdownTimer);
    const slot = $("#home-countdown-slot");
    const active = (state.boot.reminders || []).filter((r) => !r.is_completed && r.seconds_left > 0);
    if (!active.length) {
      slot.innerHTML = "";
      return;
    }
    const next = active[0];
    const targetMs = new Date(next.exam_at).getTime();

    slot.innerHTML = `
      <div class="countdown-card">
        <div>
          <span class="eyebrow-tag">⏰ KEYINGI IMTIHON</span>
          <div class="list-item-title">${esc(next.title)}</div>
          <div class="list-item-sub">${esc(next.subject || "Bot avtomatik eslatadi")}</div>
        </div>
        <div style="text-align:right">
          <div class="countdown-clock" id="live-cd-clock">--:--:--</div>
          <button type="button" class="text-link" id="open-next-cram">Rejani ko'rish</button>
        </div>
      </div>
    `;

    function updateClock() {
      const el = $("#live-cd-clock");
      if (!el) return;
      const diff = Math.max(0, Math.floor((targetMs - Date.now()) / 1000));
      const d = Math.floor(diff / 86400);
      const h = Math.floor((diff % 86400) / 3600);
      const m = Math.floor((diff % 3600) / 60);
      const s = diff % 60;
      el.textContent = (d > 0 ? `${d}k ` : "") + [h, m, s].map((x) => String(x).padStart(2, "0")).join(":");
    }
    updateClock();
    state.countdownTimer = setInterval(updateClock, 1000);

    $("#open-next-cram").addEventListener("click", () => showCramPlanModal(next));
  }

  function renderLeaderboardList(container, rows) {
    if (!rows || !rows.length) {
      container.innerHTML = `<p class="muted-text">Hozircha reyting bo'sh — birinchi bo'ling!</p>`;
      return;
    }
    const medals = ["🥇", "🥈", "🥉"];
    container.innerHTML = `<div class="list-stack">${rows
      .map((r, i) => `
        <div class="list-item">
          <div class="mono" style="width:28px;font-weight:700">${medals[i] || `#${r.rank}`}</div>
          <div class="list-item-main">
            <div class="list-item-title">${esc(r.name)}</div>
            <div class="list-item-sub">${esc(r.university || r.faculty)} · 🔥 ${r.streak_days} kun</div>
          </div>
          <span class="badge-pill real mono">${r.xp} XP</span>
        </div>
      `)
      .join("")}</div>`;
  }

  // ---- 2. AI USTOZ + VISION + DIAGRAM LAB ----
  function switchTutorTab(tab) {
    state.tutorTab = tab;
    $$("[data-tutor-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tutorTab === tab));
    ["chat", "vision", "diagram"].forEach((t) => {
      $(`#tutor-panel-${t}`).classList.toggle("active", t === tab);
      $(`#tutor-panel-${t}`).classList.toggle("hidden", t !== tab);
    });
  }
  $$("[data-tutor-tab]").forEach((b) => b.addEventListener("click", () => { FX.tap(); switchTutorTab(b.dataset.tutorTab); }));

  function renderTutorSetup() {
    const b = state.boot;
    const fac = b.faculties[b.user.faculty] || b.faculties.general;
    const modes = fac.modes || [];
    if (!modes.some((m) => m.id === state.tutorMode)) {
      state.tutorMode = modes[0] ? modes[0].id : "step";
    }
    const modeChips = $("#tutor-mode-chips");
    modeChips.innerHTML = modes
      .map((m) => `<button type="button" class="chip-btn ${state.tutorMode === m.id ? "active" : ""}" data-tmode="${m.id}" title="${esc(m.hint)}">${esc(m.title)}</button>`)
      .join("");
    modeChips.querySelectorAll("[data-tmode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        FX.tap();
        state.tutorMode = btn.dataset.tmode;
        renderTutorSetup();
      });
    });

    const sug = $("#tutor-suggestions");
    sug.innerHTML = (fac.suggestions || [])
      .map((s) => `<button type="button" class="chip-btn">${esc(s)}</button>`)
      .join("");
    sug.querySelectorAll("button").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("#tutor-input").value = btn.textContent;
        $("#tutor-input").focus();
      });
    });
  }

  $("#tutor-chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("#tutor-input");
    const q = input.value.trim();
    if (!q) return;
    const feed = $("#chat-feed");
    feed.insertAdjacentHTML("beforeend", `<div class="chat-bubble user">${esc(q)}</div>`);
    input.value = "";
    const loadingId = "msg-" + Date.now();
    feed.insertAdjacentHTML("beforeend", `<div class="chat-bubble assistant" id="${loadingId}"><div class="bubble-meta">AI fikrlamoqda...</div>⏳ Javob tayyorlanmoqda...</div>`);
    feed.scrollTop = feed.scrollHeight;
    $("#tutor-send-btn").disabled = true;

    try {
      const res = await api("/studio/tutor", {
        method: "POST",
        json: {
          question: q,
          faculty: state.boot.user.faculty,
          mode: state.tutorMode,
          session_id: state.tutorSessionId,
        },
      });
      state.tutorSessionId = res.session_id;
      updateUserMetrics(res);
      const el = document.getElementById(loadingId);
      el.innerHTML = `<div class="bubble-meta">${esc(res.provider)} · ${esc(res.ai_mode)}</div><div>${esc(res.answer)}</div>`;
      FX.success();
    } catch (err) {
      const el = document.getElementById(loadingId);
      el.innerHTML = `<div class="bubble-meta" style="color:var(--coral)">Xato</div><div>${esc(err.message)}</div>`;
      toast(err.message, true);
    } finally {
      $("#tutor-send-btn").disabled = false;
      feed.scrollTop = feed.scrollHeight;
    }
  });

  // Vision Upload
  $("#vision-file").addEventListener("change", () => {
    const f = $("#vision-file").files[0];
    if (!f) return;
    $("#vision-file-label").textContent = `✅ Tanlandi: ${f.name}`;
    const prev = $("#vision-preview");
    prev.src = URL.createObjectURL(f);
    prev.classList.remove("hidden");
  });

  $("#vision-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = $("#vision-file").files[0];
    if (!f) return toast("Avval rasm tanlang", true);
    const btn = $("#vision-submit-btn");
    btn.disabled = true;
    btn.textContent = "🔍 Vision AI tahlil qilmoqda...";
    try {
      const fd = new FormData();
      fd.append("file", f);
      fd.append("prompt", $("#vision-prompt").value.trim() || "Ushbu rasmni batafsil tushuntirib ber.");
      fd.append("faculty", state.boot.user.faculty);
      const res = await api("/studio/vision", { method: "POST", body: fd });
      updateUserMetrics(res);
      const box = $("#vision-result");
      box.classList.remove("hidden");
      box.innerHTML = `
        <div class="row-between">
          <h3>Rasm Tahlili</h3>
          <span class="badge-pill ${res.ai_mode === "real" ? "real" : "demo"}">${esc(res.provider)} · ${esc(res.ai_mode)}</span>
        </div>
        <div style="white-space:pre-wrap;margin-top:10px">${esc(res.answer)}</div>
      `;
      FX.success();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "🔍 Rasmni tahlil qilish";
    }
  });

  // Interactive Diagrams
  $("#diagram-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const topic = $("#diagram-topic").value.trim();
    if (!topic) return;
    const btn = $("#diagram-gen-btn");
    btn.disabled = true;
    btn.textContent = "⏳...";
    try {
      const res = await api("/studio/diagrams/generate", {
        method: "POST",
        json: { topic, faculty: state.boot.user.faculty },
      });
      state.boot.diagrams.unshift(res);
      renderDiagram(res);
      renderDiagramHistory();
      FX.celebrate();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "Yaratish";
    }
  });

  function renderDiagram(diag) {
    state.activeDiagram = diag;
    const g = diag.graph || {};
    $("#diagram-canvas-card").classList.remove("hidden");
    $("#diagram-title").textContent = g.title || diag.title;
    $("#diagram-summary").textContent = g.summary || "";

    const byLevel = { 0: [], 1: [], 2: [] };
    (g.nodes || []).forEach((n) => {
      const lv = Math.min(2, Math.max(0, Number(n.level || 0)));
      byLevel[lv].push(n);
    });

    const stage = $("#diagram-stage");
    stage.innerHTML = `<div class="diagram-levels">${[0, 1, 2]
      .filter((lv) => byLevel[lv].length > 0)
      .map(
        (lv) => `<div class="diagram-row">${byLevel[lv]
          .map(
            (n) => `<button type="button" class="diag-node ${esc(n.category || "step")}" data-node-id="${esc(n.id)}">
              <strong>${esc(n.label)}</strong>
              ${n.latin_or_ref ? `<span>${esc(n.latin_or_ref)}</span>` : ""}
            </button>`
          )
          .join("")}</div>`
      )
      .join("")}</div>`;

    const nodesMap = Object.fromEntries((g.nodes || []).map((n) => [n.id, n]));
    stage.querySelectorAll("[data-node-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        FX.tap();
        stage.querySelectorAll(".diag-node").forEach((x) => x.classList.remove("selected"));
        btn.classList.add("selected");
        const node = nodesMap[btn.dataset.nodeId];
        $("#diagram-inspector").innerHTML = `
          <div style="font-weight:700">${esc(node.label)} ${node.latin_or_ref ? `<span class="badge-pill">${esc(node.latin_or_ref)}</span>` : ""}</div>
          <p style="margin:6px 0 0">${esc(node.detail || "Tafsilot mavjud emas")}</p>
        `;
      });
    });
  }

  $("#diagram-share-btn").addEventListener("click", async () => {
    if (!state.activeDiagram) return;
    try {
      const pack = await api("/studio/packs", {
        method: "POST",
        json: {
          title: state.activeDiagram.title,
          faculty: state.activeDiagram.faculty,
          pack_type: "diagram",
          content: state.activeDiagram.graph,
        },
      });
      await copyOrShare(pack.share_link, `🗺 ${pack.title} — ZIYO+ interaktiv xaritasi! Do'stlarga yuboring:`);
    } catch (err) {
      toast(err.message, true);
    }
  });

  function renderDiagramHistory() {
    const list = $("#diagram-history");
    const items = state.boot.diagrams || [];
    if (!items.length) {
      list.innerHTML = `<p class="muted-text">Hali xarita yaratilmagan.</p>`;
      return;
    }
    list.innerHTML = items
      .map(
        (d, idx) => `
        <div class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">${esc(d.title)}</div>
            <div class="list-item-sub">${esc(d.faculty)} · ${esc(d.provider)} (${esc(d.ai_mode)})</div>
          </div>
          <button type="button" class="btn-secondary small" data-open-diag="${idx}">Ochish</button>
        </div>
      `
      )
      .join("");
    list.querySelectorAll("[data-open-diag]").forEach((b) => {
      b.addEventListener("click", () => {
        FX.tap();
        renderDiagram(items[Number(b.dataset.openDiag)]);
      });
    });
  }

  // ---- 3. STUDIYA (FLASHCARDS, DOCS, EXAMS/DUELS, SUBJECTS) ----
  function switchStudioTab(tab) {
    state.studioTab = tab;
    $$("[data-studio-tab]").forEach((b) => b.classList.toggle("active", b.dataset.studioTab === tab));
    ["flashcards", "docs", "exam", "subjects", "mistakes"].forEach((t) => {
      $(`#studio-panel-${t}`).classList.toggle("active", t === tab);
      $(`#studio-panel-${t}`).classList.toggle("hidden", t !== tab);
    });
    if (tab === "mistakes") renderMistakesList();
  }
  $$("[data-studio-tab]").forEach((b) => b.addEventListener("click", () => { FX.tap(); switchStudioTab(b.dataset.studioTab); }));

  function renderStudioLists() {
    renderDiagramHistory();
    renderDeckList();
    renderDocList();
    renderExamList();
    renderMistakesList();
    renderSubjectsList();
  }

  // Flashcards
  $("#fc-gen-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const topic = $("#fc-topic").value.trim();
    if (!topic) return;
    const btn = $("#fc-gen-btn");
    btn.disabled = true;
    try {
      const deck = await api("/studio/flashcards/generate", {
        method: "POST",
        json: { topic, faculty: state.boot.user.faculty, count: 8 },
      });
      $("#fc-topic").value = "";
      state.boot.flashcards.unshift({
        id: deck.id,
        title: deck.title,
        faculty: deck.faculty,
        share_code: deck.share_code,
        cards_count: deck.cards.length,
        mastered_count: 0,
      });
      renderDeckList();
      openDeckPlayer(deck);
      FX.celebrate();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  function renderDeckList() {
    const list = $("#fc-deck-list");
    const decks = state.boot.flashcards || [];
    if (!decks.length) {
      list.innerHTML = `<p class="muted-text">Birinchi flashcard to'plamini tuzing!</p>`;
      return;
    }
    list.innerHTML = decks
      .map(
        (d) => `
        <div class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">🃏 ${esc(d.title)}</div>
            <div class="list-item-sub">${d.cards_count} ta kartochka · Yodlandi: ${d.mastered_count || 0}</div>
          </div>
          <button type="button" class="btn-primary small" data-play-deck="${esc(d.id)}">O'rganish</button>
        </div>
      `
      )
      .join("");
    list.querySelectorAll("[data-play-deck]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        FX.tap();
        try {
          const deck = await api(`/studio/flashcards/${btn.dataset.playDeck}`);
          openDeckPlayer(deck);
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  function openDeckPlayer(deck) {
    state.activeDeck = deck;
    state.cardIdx = 0;
    $("#fc-player-card").classList.remove("hidden");
    $("#fc-deck-title").textContent = deck.title;
    renderCurrentCard();
  }

  function renderCurrentCard() {
    const deck = state.activeDeck;
    if (!deck || !deck.cards || !deck.cards.length) return;
    const card = deck.cards[state.cardIdx];
    $("#fc-card-3d").classList.remove("flipped");
    $("#fc-progress-text").textContent = `${state.cardIdx + 1} / ${deck.cards.length}`;
    $("#fc-card-ref").textContent = card.source_ref || "SAVOL";
    $("#fc-front-text").textContent = card.front;
    $("#fc-hint-text").textContent = card.hint ? `💡 ${card.hint}` : "";
    $("#fc-back-text").textContent = card.back;
    $("#fc-mnemonic-text").textContent = card.mnemonic ? `🧠 Eslab qolish: ${card.mnemonic}` : "";
    $("#fc-mnemonic-text").classList.toggle("hidden", !card.mnemonic);
  }

  $("#fc-card-3d").addEventListener("click", () => {
    FX.flip();
    $("#fc-card-3d").classList.toggle("flipped");
  });

  async function handleCardReview(known) {
    const deck = state.activeDeck;
    if (!deck) return;
    const card = deck.cards[state.cardIdx];
    try {
      const res = await api(`/studio/flashcards/cards/${card.id}/review`, {
        method: "POST",
        json: { known },
      });
      updateUserMetrics(res);
      if (known) FX.success();
      else FX.tap();
      if (state.cardIdx + 1 < deck.cards.length) {
        state.cardIdx++;
        renderCurrentCard();
      } else {
        FX.celebrate();
        toast("🎉 Barcha kartochkalar yakunlandi!");
        state.cardIdx = 0;
        renderCurrentCard();
      }
    } catch (err) {
      toast(err.message, true);
    }
  }

  $("#fc-btn-again").addEventListener("click", () => handleCardReview(false));
  $("#fc-btn-know").addEventListener("click", () => handleCardReview(true));
  $("#fc-close-player").addEventListener("click", () => $("#fc-player-card").classList.add("hidden"));
  $("#fc-share-btn").addEventListener("click", async () => {
    if (!state.activeDeck) return;
    const link = buildBotLink(`deck_${state.activeDeck.share_code}`);
    await copyOrShare(link, `🃏 "${state.activeDeck.title}" flashcard to'plamini ZIYO+ da oching:`);
  });

  async function importSharedDeckCode(code) {
    try {
      const res = await api(`/studio/flashcards/import/${encodeURIComponent(code)}`, { method: "POST" });
      toast(`🃏 "${res.title}" to'plami saqlandi!`);
      await loadBootstrap();
      navigate("studio");
      switchStudioTab("flashcards");
    } catch (err) {
      toast(err.message, true);
    }
  }

  // Docs (Essay / Presentation)
  function renderTemplateCards() {
    const wrap = $("#doc-template-cards");
    if (!wrap) return;
    const tpls = (state.boot && state.boot.templates) || [];
    wrap.innerHTML = tpls
      .map(
        (t) => `
        <button type="button" class="tpl-card${t.id === $("#doc-template").value ? " selected" : ""}" data-tpl="${esc(t.id)}" role="radio" aria-checked="${t.id === $("#doc-template").value}" title="${esc(t.desc || t.name)}">
          <span class="tpl-thumb" style="background:${esc(t.bg)};border-color:${esc(t.accent)}22">
            <span class="tpl-thumb-title" style="color:${esc(t.title)}">${esc(t.name)}</span>
            <span class="tpl-thumb-bar" style="background:${esc(t.accent)}"></span>
            <span class="tpl-thumb-line" style="background:${esc(t.body)}66"></span>
            <span class="tpl-thumb-line short" style="background:${esc(t.body)}44"></span>
            <span class="tpl-thumb-dot" style="background:${esc(t.accent2 || t.accent)}"></span>
          </span>
          <span class="tpl-card-name">${esc(t.emoji)} ${esc(t.name)}</span>
        </button>`
      )
      .join("");
    wrap.querySelectorAll("[data-tpl]").forEach((btn) => {
      btn.addEventListener("click", () => {
        FX.tap();
        $("#doc-template").value = btn.dataset.tpl;
        wrap.querySelectorAll("[data-tpl]").forEach((b) => {
          const on = b === btn;
          b.classList.toggle("selected", on);
          b.setAttribute("aria-checked", on ? "true" : "false");
        });
      });
    });
  }

  function switchDocType(type) {
    state.docType = type;
    $$("[data-doc-type]").forEach((b) => b.classList.toggle("active", b.dataset.docType === type));
    if (type === "presentation") renderTemplateCards();
    $("#essay-options-wrap").classList.toggle("hidden", type !== "essay");
    $("#pres-options-wrap").classList.toggle("hidden", type !== "presentation");
    $("#doc-count-label").textContent = type === "essay" ? "Hajmi (bet)" : "Slaydlar soni";
    $("#doc-format").innerHTML =
      type === "essay"
        ? `<option value="docx">DOCX (Word)</option><option value="pdf">PDF</option>`
        : `<option value="pptx">PPTX (PowerPoint)</option><option value="pdf">PDF</option>`;
  }
  $$("[data-doc-type]").forEach((b) => b.addEventListener("click", () => { FX.tap(); switchDocType(b.dataset.docType); }));

  $("#doc-gen-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("#doc-submit-btn");
    btn.disabled = true;
    const banner = $("#doc-task-banner");
    banner.classList.remove("hidden");
    banner.innerHTML = `<span>⏳ Hujjat tayyorlanmoqda...</span>`;

    try {
      const payload =
        state.docType === "essay"
          ? {
              topic: $("#doc-topic").value.trim(),
              subject: $("#doc-subject").value.trim() || null,
              work_type: $("#doc-worktype").value,
              volume_pages: Number($("#doc-count").value || 10),
              format: $("#doc-format").value,
            }
          : {
              topic: $("#doc-topic").value.trim(),
              subject: $("#doc-subject").value.trim() || null,
              slides_count: Number($("#doc-count").value || 10),
              template: $("#doc-template").value,
              format: $("#doc-format").value,
            };

      const endpoint = state.docType === "essay" ? "/services/essay/generate" : "/services/presentation/generate";
      const task = await api(endpoint, { method: "POST", json: payload });
      pollTask(task.id, banner);
    } catch (err) {
      banner.classList.add("hidden");
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  async function pollTask(taskId, banner) {
    for (let i = 0; i < 60; i++) {
      await new Promise((r) => setTimeout(r, 2000));
      try {
        const st = await api(`/tasks/${taskId}`);
        if (st.status === "succeeded") {
          FX.celebrate();
          const docId = st.output_data && st.output_data.document_id;
          banner.innerHTML = `<span>✅ Tayyor! (${esc(st.output_data?.provider || "AI")})</span>` +
            (docId ? `<button type="button" class="btn-primary small" id="dl-latest-doc">Yuklab olish</button>` : "");
          if (docId) {
            $("#dl-latest-doc").addEventListener("click", () => downloadDoc(docId));
          }
          await loadBootstrap();
          return;
        }
        if (st.status === "failed") {
          banner.innerHTML = `<span style="color:var(--coral)">❌ Xato: ${esc(st.error_message)}</span>`;
          return;
        }
        if (st.status === "waiting") {
          banner.innerHTML = `<span>⏳ Navbatda (AI kvota tiklanmoqda)...</span>`;
        }
      } catch (_) {}
    }
  }

  function downloadDoc(docId) {
    FX.tap();
    const url = `/api/v1/documents/${docId}/download?token=${encodeURIComponent(state.token)}`;
    if (tg && tg.openLink) {
      tg.openLink(window.location.origin + url);
    } else {
      window.open(url, "_blank");
    }
  }

  function renderDocList() {
    const list = $("#doc-list");
    const docs = state.boot.documents || [];
    if (!docs.length) {
      list.innerHTML = `<p class="muted-text">Hali hujjat yaratilmagan.</p>`;
      return;
    }
    list.innerHTML = docs
      .map(
        (d) => `
        <div class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">${d.document_type === "presentation" ? "📊" : "📄"} ${esc(d.title)}</div>
            <div class="list-item-sub">${esc((d.file_format || "").toUpperCase())} · ${esc(d.status)} · ${esc(d.ai_mode || "")}</div>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            ${d.document_type === "presentation" && d.status === "completed" ? `<button type="button" class="btn-secondary small" data-edit-doc="${esc(d.id)}">✏️ Tahrirlash</button>` : ""}
            ${d.status === "completed" ? `<button type="button" class="btn-secondary small" data-dl-doc="${esc(d.id)}">Yuklash</button>` : ""}
          </div>
        </div>
      `
      )
      .join("");
    list.querySelectorAll("[data-dl-doc]").forEach((btn) => {
      btn.addEventListener("click", () => downloadDoc(btn.dataset.dlDoc));
    });
    list.querySelectorAll("[data-edit-doc]").forEach((btn) => {
      btn.addEventListener("click", () => openPresentationEditor(btn.dataset.editDoc));
    });
  }

  // Xatolar daftari
  function renderMistakesList() {
    const list = $("#mistakes-list");
    if (!list) return;
    const items = (state.boot && state.boot.mistakes) || [];
    if (!items.length) {
      list.innerHTML = `<p class="muted-text">Hozircha xato yo'q. Test topshirsangiz, noto'g'ri javoblar shu yerga tushadi.</p>`;
      return;
    }
    list.innerHTML = items
      .map(
        (m) => `
        <div class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">❌ ${esc(m.question_text)}</div>
            <div class="list-item-sub">Siz: ${esc(m.given_answer || "—")} · To'g'ri: ${esc(m.correct_answer || "—")}${m.topic ? " · " + esc(m.topic) : ""}</div>
          </div>
          ${m.explanation ? `<div class="list-item-sub">💡 ${esc(m.explanation)}</div>` : ""}
          ${m.ai_explanation ? `<div class="ai-tip">🤖 ${esc(m.ai_explanation)}</div>` : ""}
          <div class="mistake-actions">
            ${!m.ai_explanation ? `<button type="button" class="btn-secondary small" data-explain-mistake="${esc(m.id)}">🤖 AI tushuntirsin</button>` : ""}
            <button type="button" class="btn-success small" data-resolve-mistake="${esc(m.id)}">✓ Yodladim</button>
          </div>
        </div>`
      )
      .join("");
    list.querySelectorAll("[data-resolve-mistake]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(`/studio/mistakes/${btn.dataset.resolveMistake}`, { method: "PATCH", json: { resolved: true } });
          FX.success();
          toast("✅ Xatolar daftaridan olib tashlandi");
          await loadBootstrap();
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
    list.querySelectorAll("[data-explain-mistake]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.textContent = "⏳ AI o'ylayapti...";
        try {
          const res = await api(`/studio/mistakes/${btn.dataset.explainMistake}/explain`, { method: "POST" });
          const item = items.find((x) => x.id === btn.dataset.explainMistake);
          if (item) item.ai_explanation = res.ai_explanation;
          renderMistakesList();
        } catch (err) {
          toast(err.message, true);
          btn.disabled = false;
          btn.textContent = "🤖 AI tushuntirsin";
        }
      });
    });
  }

  // ---- Presentation editor (light Canva-style: edit text, images, order, theme) ----
  function slideEditorHtml(s, i) {
    return `
      <div class="ed-slide">
        <div class="ed-slide-head">
          <strong>Slayd ${i + 1}</strong>
          <div class="ed-slide-actions">
            <button type="button" data-ed-move="-1" data-ed-idx="${i}" title="Yuqoriga">↑</button>
            <button type="button" data-ed-move="1" data-ed-idx="${i}" title="Pastga">↓</button>
            <button type="button" data-ed-del="${i}" title="O'chirish">🗑</button>
          </div>
        </div>
        <input type="text" class="ed-slide-title" data-ed-idx="${i}" value="${esc(s.title || "")}" placeholder="Slayd sarlavhasi" />
        <textarea class="ed-slide-bullets" data-ed-idx="${i}" rows="3" placeholder="Har bir band yangi qatorda...">${esc((s.bullets || []).join("\n"))}</textarea>
        <div class="ed-slide-media">
          ${s.image_url ? `<img src="${s.image_url}" class="ed-img-preview" alt="Slayd rasmi" />` : ""}
          <label class="btn-secondary small">🖼 Rasm qo'shish<input type="file" accept="image/*" data-ed-file="${i}" hidden /></label>
          ${s.image ? `<button type="button" class="btn-secondary small" data-ed-rm-img="${i}">Rasmni o'chirish</button>` : ""}
          ${s.image ? `<select class="compact-select ed-layout" data-ed-layout="${i}"><option value="right"${s.layout === "right" ? " selected" : ""}>Rasm o'ngda</option><option value="left"${s.layout === "left" ? " selected" : ""}>Rasm chapda</option></select>` : ""}
        </div>
      </div>`;
  }

  function renderEditorSlides() {
    const e = state.presEditor;
    if (!e) return;
    const wrap = $("#ed-slides");
    if (wrap) wrap.innerHTML = e.slides.map((s, i) => slideEditorHtml(s, i)).join("");
  }

  function renderPresentationEditor() {
    const e = state.presEditor;
    const tpls = (state.boot && state.boot.templates) || [];
    openModal(
      "🎨 Taqdimotni tahrirlash",
      `
      <div class="pres-editor">
        <label class="field-label">Taqdimot nomi</label>
        <input id="ed-title" type="text" value="${esc(e.title || "")}" />
        <label class="field-label">Dizayn</label>
        <div class="tpl-grid" id="ed-tpl-grid">
          ${tpls.map((t) => `<button type="button" class="tpl-card${t.id === e.template ? " selected" : ""}" data-ed-tpl="${esc(t.id)}">
            <span class="tpl-thumb" style="background:${esc(t.bg)}"><span class="tpl-thumb-title" style="color:${esc(t.title)}">${esc(t.name)}</span><span class="tpl-thumb-bar" style="background:${esc(t.accent)}"></span><span class="tpl-thumb-dot" style="background:${esc(t.accent2 || t.accent)}"></span></span>
          </button>`).join("")}
        </div>
        <label class="field-label">Muqova rasmi (ixtiyoriy)</label>
        <div class="ed-cover">
          ${e.cover_image_url ? `<img src="${e.cover_image_url}" class="ed-img-preview" alt="Muqova" />` : ""}
          <label class="btn-secondary small">🖼 Rasm tanlash<input type="file" accept="image/*" data-ed-cover-file hidden /></label>
          ${e.cover_image ? `<button type="button" class="btn-secondary small" data-ed-cover-rm>O'chirish</button>` : ""}
        </div>
        <div class="section-head"><h3>Slaydlar</h3><span class="hint-text">Matn, rasm, tartib</span></div>
        <div id="ed-slides" class="list-stack">${e.slides.map((s, i) => slideEditorHtml(s, i)).join("")}</div>
        <button type="button" class="btn-secondary full-width" data-ed-add>+ Yangi slayd</button>
        <button type="button" class="btn-primary full-width" id="ed-save">💾 Saqlash va yuklab olish</button>
      </div>`
    );
    const root = $("#modal-body");
    root.onclick = async (ev) => {
      const ed = state.presEditor;
      if (!ed) return;
      const tplBtn = ev.target.closest("[data-ed-tpl]");
      if (tplBtn) {
        ed.template = tplBtn.dataset.edTpl;
        root.querySelectorAll("[data-ed-tpl]").forEach((b) => b.classList.toggle("selected", b === tplBtn));
        return;
      }
      if (ev.target.closest("[data-ed-add]")) {
        ed.slides.push({ title: "Yangi slayd", bullets: [""], image: null, image_url: null, layout: "right" });
        renderEditorSlides();
        return;
      }
      if (ev.target.closest("[data-ed-cover-rm]")) {
        ed.cover_image = null;
        ed.cover_image_url = null;
        renderPresentationEditor();
        return;
      }
      const del = ev.target.closest("[data-ed-del]");
      if (del) {
        if (ed.slides.length <= 1) return toast("Kamida 1 ta slayd bo'lishi kerak", true);
        ed.slides.splice(Number(del.dataset.edDel), 1);
        renderEditorSlides();
        return;
      }
      const mv = ev.target.closest("[data-ed-move]");
      if (mv) {
        const i = Number(mv.dataset.edIdx), j = i + Number(mv.dataset.edMove);
        if (j < 0 || j >= ed.slides.length) return;
        [ed.slides[i], ed.slides[j]] = [ed.slides[j], ed.slides[i]];
        renderEditorSlides();
        return;
      }
      const rmImg = ev.target.closest("[data-ed-rm-img]");
      if (rmImg) {
        const s = ed.slides[Number(rmImg.dataset.edRmImg)];
        s.image = null;
        s.image_url = null;
        renderEditorSlides();
        return;
      }
      if (ev.target.closest("#ed-save")) {
        const btn = $("#ed-save");
        btn.disabled = true;
        btn.textContent = "⏳ Saqlanmoqda...";
        try {
          const payload = {
            title: ed.title || "Taqdimot",
            template: ed.template,
            cover_image: ed.cover_image || null,
            slides: ed.slides.map((s) => ({
              title: s.title || "",
              bullets: (s.bullets || []).map((b) => String(b).trim()).filter(Boolean),
              image: s.image || null,
              layout: s.layout || "right",
            })),
          };
          const updated = await api(`/studio/presentations/${ed.docId}`, { method: "PUT", json: payload });
          const docId = updated.id;
          state.presEditor = null;
          closeModal();
          FX.celebrate();
          toast("✅ Taqdimot yangilandi!");
          await loadBootstrap();
          downloadDoc(docId);
        } catch (err) {
          toast(err.message, true);
          btn.disabled = false;
          btn.textContent = "💾 Saqlash va yuklab olish";
        }
      }
    };
    root.oninput = (ev) => {
      const ed = state.presEditor;
      if (!ed) return;
      if (ev.target.id === "ed-title") {
        ed.title = ev.target.value;
      } else if (ev.target.classList.contains("ed-slide-title")) {
        ed.slides[Number(ev.target.dataset.edIdx)].title = ev.target.value;
      } else if (ev.target.classList.contains("ed-slide-bullets")) {
        ed.slides[Number(ev.target.dataset.edIdx)].bullets = ev.target.value.split("\n");
      }
    };
    root.onchange = async (ev) => {
      const ed = state.presEditor;
      if (!ed) return;
      if (ev.target.matches("[data-ed-layout]")) {
        ed.slides[Number(ev.target.dataset.edLayout)].layout = ev.target.value;
        return;
      }
      const isCover = ev.target.matches("[data-ed-cover-file]");
      const isSlide = ev.target.matches("[data-ed-file]");
      if (!isCover && !isSlide) return;
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      try {
        toast("🖼 Rasm yuklanmoqda...");
        const fd = new FormData();
        fd.append("file", file);
        const res = await api(`/studio/presentations/${ed.docId}/images`, { method: "POST", body: fd });
        if (isCover) {
          ed.cover_image = res.filename;
          ed.cover_image_url = res.data_url;
          renderPresentationEditor();
        } else {
          const s = ed.slides[Number(ev.target.dataset.edFile)];
          s.image = res.filename;
          s.image_url = res.data_url;
          renderEditorSlides();
        }
        FX.success();
        toast("✅ Rasm qo'shildi");
      } catch (err) {
        toast(err.message, true);
      }
    };
  }

  async function openPresentationEditor(docId) {
    try {
      const data = await api(`/studio/presentations/${docId}`);
      state.presEditor = Object.assign({ docId }, data);
      renderPresentationEditor();
    } catch (err) {
      toast(err.message, true);
    }
  }

  // Exams & Duels
  $("#duel-create-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const topic = $("#duel-topic").value.trim();
    if (!topic) return;
    const btn = $("#duel-create-btn");
    btn.disabled = true;
    try {
      const duel = await api("/studio/duels", {
        method: "POST",
        json: { topic, faculty: state.boot.user.faculty, count: 5 },
      });
      $("#duel-topic").value = "";
      FX.celebrate();
      openDuelArena(duel.code, duel);
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("#exam-upload-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = $("#exam-file").files[0];
    if (!f) return toast("Avval PDF, DOCX yoki rasm tanlang", true);
    const btn = $("#exam-upload-btn");
    btn.disabled = true;
    try {
      const fd = new FormData();
      fd.append("file", f);
      const title = encodeURIComponent($("#exam-title").value.trim() || f.name);
      const exam = await api(`/services/exam/process?title=${title}`, { method: "POST", body: fd });
      FX.success();
      toast(`✅ ${exam.total_questions} ta savol ajratildi!`);
      await loadBootstrap();
      startExamSession(exam.id, exam.title);
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  function renderExamList() {
    const list = $("#exam-list");
    const exams = state.boot.exams || [];
    if (!exams.length) {
      list.innerHTML = `<p class="muted-text">Test fayli yuklang yoki tezkor Duel yarating.</p>`;
      return;
    }
    list.innerHTML = exams
      .map(
        (ex) => `
        <div class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">📝 ${esc(ex.title)}</div>
            <div class="list-item-sub">${ex.total_questions} ta savol</div>
          </div>
          <div style="display:flex;gap:6px">
            <button type="button" class="btn-secondary small" data-duel-exam="${esc(ex.id)}" data-duel-title="${esc(ex.title)}">⚔️ Duel</button>
            <button type="button" class="btn-primary small" data-run-exam="${esc(ex.id)}" data-exam-title="${esc(ex.title)}">Boshlash</button>
          </div>
        </div>
      `
      )
      .join("");
    list.querySelectorAll("[data-run-exam]").forEach((b) => {
      b.addEventListener("click", () => startExamSession(b.dataset.runExam, b.dataset.examTitle));
    });
    list.querySelectorAll("[data-duel-exam]").forEach((b) => {
      b.addEventListener("click", async () => {
        try {
          const duel = await api("/studio/duels", {
            method: "POST",
            json: { topic: b.dataset.duelTitle, exam_id: b.dataset.duelExam, count: 5 },
          });
          openDuelArena(duel.code, duel);
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  async function startExamSession(examId, title) {
    try {
      const qs = await api(`/exams/${examId}/questions`);
      if (!qs.length) return toast("Bu imtihonda savol topilmadi", true);
      const card = $("#exam-runner-card");
      card.classList.remove("hidden");
      let idx = 0;
      const answers = {};

      function renderQ() {
        const q = qs[idx];
        const opts = q.options || [];
        card.innerHTML = `
          <div class="row-between">
            <h3>${esc(title)}</h3>
            <span class="mono badge-pill">${idx + 1} / ${qs.length}</span>
          </div>
          <p style="font-weight:600;margin:12px 0">${esc(q.question_text)}</p>
          <div class="stack-form">
            ${
              opts.length
                ? opts
                    .map((o, i) => {
                      const letter = o[0] && /[A-Za-z]/.test(o[0]) ? o[0].toUpperCase() : String.fromCharCode(65 + i);
                      return `<button type="button" class="quiz-opt" data-opt="${letter}">${esc(o)}</button>`;
                    })
                    .join("")
                : `<input id="open-q-ans" type="text" placeholder="Javobingizni yozing"/><button type="button" class="btn-primary" id="open-q-next">Keyingisi →</button>`
            }
          </div>
        `;
        card.querySelectorAll("[data-opt]").forEach((btn) => {
          btn.addEventListener("click", async () => {
            FX.tap();
            answers[q.id] = btn.dataset.opt;
            if (idx + 1 < qs.length) {
              idx++;
              renderQ();
            } else {
              await finishExam();
            }
          });
        });
        const nextBtn = card.querySelector("#open-q-next");
        if (nextBtn) {
          nextBtn.addEventListener("click", async () => {
            answers[q.id] = (card.querySelector("#open-q-ans").value || "").trim();
            if (idx + 1 < qs.length) {
              idx++;
              renderQ();
            } else {
              await finishExam();
            }
          });
        }
      }

      async function finishExam() {
        const res = await api(`/exams/${examId}/submit`, { method: "POST", json: { answers } });
        FX.celebrate();
        card.innerHTML = `
          <h3>🏁 Natija: ${res.score_percent}% (${res.correct}/${res.total})</h3>
          <button type="button" class="btn-primary mt-12" id="exam-share-result">🏆 Natija kartasini yaratish</button>
        `;
        $("#exam-share-result").addEventListener("click", () => {
          openShareCardModal(`${res.score_percent}%`, `${title} testidan natija`);
        });
      }
      renderQ();
    } catch (err) {
      toast(err.message, true);
    }
  }

  // Viral Duel Arena Modal
  async function openDuelArena(code, preloaded = null) {
    try {
      const duel = preloaded || (await api(`/studio/duels/${encodeURIComponent(code)}`));
      const qs = duel.questions || [];
      let idx = 0;
      const answers = {};
      const startedAt = Date.now();

      function renderStep() {
        const q = qs[idx];
        openModal(
          `⚔️ ${duel.title}`,
          `
          <div class="row-between">
            <span class="badge-pill real">Savol ${idx + 1} / ${qs.length}</span>
            <button type="button" class="btn-secondary small" id="duel-invite-btn">📤 Do'stni chaqirish</button>
          </div>
          <p style="font-weight:700;font-size:15.5px;margin:8px 0">${esc(q.question_text)}</p>
          <div class="stack-form">
            ${q.options
              .map((o, i) => {
                const letter = o[0] && /[A-Za-z]/.test(o[0]) ? o[0].toUpperCase() : String.fromCharCode(65 + i);
                return `<button type="button" class="quiz-opt" data-duel-opt="${letter}">${esc(o)}</button>`;
              })
              .join("")}
          </div>
        `
        );
        $("#duel-invite-btn").addEventListener("click", () => {
          copyOrShare(duel.share_link, `⚔️ Meni "${duel.title}" Bilim Jangida yenga olasanmi? Sinab ko'r!`);
        });
        $("#modal-body").querySelectorAll("[data-duel-opt]").forEach((btn) => {
          btn.addEventListener("click", async () => {
            FX.tap();
            answers[String(idx)] = btn.dataset.duelOpt;
            if (idx + 1 < qs.length) {
              idx++;
              renderStep();
            } else {
              const sec = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
              const res = await api(`/studio/duels/${duel.code}/submit`, {
                method: "POST",
                json: { answers, time_sec: sec },
              });
              updateUserMetrics(res);
              FX.celebrate();
              openModal(
                `🏆 Duel Natijasi: ${res.my_score}%`,
                `
                <p>To'g'ri javoblar: <strong>${res.my_correct}/${res.my_total}</strong>${res.bonus_credits ? ` · 🎁 +${res.bonus_credits} kredit!` : ""}</p>
                <button type="button" class="btn-primary full-width" id="duel-share-link">⚔️ Do'stga yuborish (Bellashuv)</button>
                <button type="button" class="btn-secondary full-width" id="duel-make-card">🖼 Natija kartasini yuklash</button>
                <div class="section-head"><h3>Duel Reytingi</h3></div>
                <div class="list-stack">
                  ${(res.leaderboard || [])
                    .map(
                      (p, i) => `<div class="list-item"><span>#${i + 1} ${esc(p.name)}</span><strong class="mono">${p.score}% (${p.time_sec}s)</strong></div>`
                    )
                    .join("")}
                </div>
              `
              );
              $("#duel-share-link").addEventListener("click", () =>
                copyOrShare(res.share_link, `⚔️ "${res.title}" duelida ${res.my_score}% to'pladim! Meni yengib ko'r:`)
              );
              $("#duel-make-card").addEventListener("click", () =>
                openShareCardModal(`${res.my_score}%`, `⚔️ ${res.title}`, res.share_link)
              );
            }
          });
        });
      }
      renderStep();
    } catch (err) {
      toast(err.message, true);
    }
  }

  // Subjects RAG
  $("#subject-create-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = $("#subject-name-input").value.trim();
    if (!name) return;
    try {
      const subj = await api("/services/subjects", { method: "POST", json: { name } });
      $("#subject-name-input").value = "";
      state.boot.subjects.unshift(subj);
      renderSubjectsList();
      openSubjectWorkspace(subj);
      FX.success();
    } catch (err) {
      toast(err.message, true);
    }
  });

  function renderSubjectsList() {
    const list = $("#subjects-list");
    const subs = state.boot.subjects || [];
    if (!subs.length) {
      list.innerHTML = `<p class="muted-text">Fan qo'shing va ma'ruza PDF yuklang.</p>`;
      return;
    }
    list.innerHTML = subs
      .map(
        (s) => `
        <div class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">📚 ${esc(s.name)}</div>
            <div class="list-item-sub">${s.materials_count} ta material</div>
          </div>
          <button type="button" class="btn-secondary small" data-open-subj="${esc(s.id)}">Ochish</button>
        </div>
      `
      )
      .join("");
    list.querySelectorAll("[data-open-subj]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const s = subs.find((x) => x.id === btn.dataset.openSubj);
        if (s) openSubjectWorkspace(s);
      });
    });
  }

  function openSubjectWorkspace(subj) {
    state.activeSubjectId = subj.id;
    const ws = $("#subject-workspace");
    ws.classList.remove("hidden");
    ws.innerHTML = `
      <div class="row-between">
        <h3>📖 ${esc(subj.name)}</h3>
        <div style="display:flex;gap:6px">
          <button type="button" class="btn-secondary small" id="subj-summary-btn">📝 Konspekt</button>
          <button type="button" class="btn-secondary small" id="subj-fc-btn">🃏 Kartochka</button>
        </div>
      </div>
      <form id="subj-upload-form" class="inline-form mt-12">
        <input id="subj-mat-file" type="file" accept=".pdf,.docx,.txt,.md" />
        <button type="submit" class="btn-secondary small">⬆️ Yuklash</button>
      </form>
      <form id="subj-chat-form" class="inline-form mt-12">
        <input id="subj-q-input" type="text" placeholder="Material bo'yicha savol..." required />
        <button type="submit" class="btn-primary small">So'rash</button>
      </form>
      <div id="subj-answer-box" class="code-out hidden"></div>
    `;

    ws.querySelector("#subj-upload-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = ws.querySelector("#subj-mat-file").files[0];
      if (!f) return toast("Fayl tanlang", true);
      try {
        const fd = new FormData();
        fd.append("file", f);
        const m = await api(`/services/subjects/${subj.id}/materials`, { method: "POST", body: fd });
        FX.success();
        toast(`✅ Yuklandi: ${m.title} (${m.page_count} sahifa)`);
        await loadBootstrap();
      } catch (err) {
        toast(err.message, true);
      }
    });

    ws.querySelector("#subj-chat-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const q = ws.querySelector("#subj-q-input").value.trim();
      if (!q) return;
      try {
        const res = await api(`/services/subjects/${subj.id}/chat`, { method: "POST", json: { question: q } });
        const box = ws.querySelector("#subj-answer-box");
        box.classList.remove("hidden");
        const srcTxt = (res.sources || []).map((s) => `• ${s.title}, ${s.page || "?"}-sahifa`).join("\n");
        box.textContent = res.answer + (srcTxt ? `\n\n📄 Manbalar:\n${srcTxt}` : "");
        FX.success();
      } catch (err) {
        toast(err.message, true);
      }
    });

    ws.querySelector("#subj-summary-btn").addEventListener("click", async () => {
      try {
        const res = await api(`/studio/subjects/${subj.id}/summary`, { method: "POST" });
        const box = ws.querySelector("#subj-answer-box");
        box.classList.remove("hidden");
        box.textContent = res.answer;
        updateUserMetrics(res);
        FX.success();
      } catch (err) {
        toast(err.message, true);
      }
    });

    ws.querySelector("#subj-fc-btn").addEventListener("click", async () => {
      try {
        const deck = await api("/studio/flashcards/generate", {
          method: "POST",
          json: { topic: subj.name, faculty: state.boot.user.faculty, count: 8, subject_id: subj.id },
        });
        FX.celebrate();
        toast("🃏 Material asosida flashcardlar tuzildi!");
        switchStudioTab("flashcards");
        openDeckPlayer(deck);
      } catch (err) {
        toast(err.message, true);
      }
    });
  }

  // ---- 4. REJA & VIRAL GROWTH ----
  function renderPlanView() {
    const b = state.boot;
    $("#plan-ref-link").textContent = b.user.referral_link;
    const refStats = $("#plan-ref-stats");
    if (refStats) refStats.textContent = `Taklif qilingan: ${b.user.referrals_count || 0} · Mukofot olgan: ${b.user.referrals_completed || 0}`;
    renderRemindersList();
    renderLeaderboardList($("#full-leaderboard"), b.leaderboard);
  }

  function renderRemindersList() {
    const list = $("#reminders-list");
    const items = state.boot.reminders || [];
    if (!items.length) {
      list.innerHTML = `<p class="muted-text">Ertaga yoki kelgusi imtihonni qo'shing — bot o'zi eslatadi.</p>`;
      return;
    }
    list.innerHTML = items
      .map((r) => {
        const hrs = Math.round(r.seconds_left / 3600);
        return `
          <div class="list-item">
            <div class="list-item-main">
              <div class="list-item-title">${r.is_completed ? "✅" : "⏰"} ${esc(r.title)}</div>
              <div class="list-item-sub">${esc(r.subject || "")} · ${r.is_completed ? "Yakunlangan" : `${hrs} soat qoldi`}</div>
            </div>
            <div style="display:flex;gap:6px">
              ${r.cram_plan ? `<button type="button" class="btn-secondary small" data-view-cram="${esc(r.id)}">Reja</button>` : ""}
              ${!r.is_completed ? `<button type="button" class="btn-secondary small" data-done-rem="${esc(r.id)}">✓</button>` : ""}
            </div>
          </div>
        `;
      })
      .join("");

    list.querySelectorAll("[data-view-cram]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rem = items.find((x) => x.id === btn.dataset.viewCram);
        if (rem) showCramPlanModal(rem);
      });
    });
    list.querySelectorAll("[data-done-rem]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/studio/reminders/${btn.dataset.doneRem}/complete`, { method: "PATCH" });
        FX.success();
        await loadBootstrap();
      });
    });
  }

  function showCramPlanModal(rem) {
    const plan = rem.cram_plan || {};
    const blocks = (plan.blocks || [])
      .map((b) => `<div class="list-item"><div><strong>${esc(b.time)}: ${esc(b.focus)}</strong><div class="list-item-sub">${esc(b.tip)}</div></div></div>`)
      .join("");
    const checks = (plan.checklist || []).map((c) => `<li>${esc(c)}</li>`).join("");
    openModal(
      `📋 ${rem.title} — Tezkor Reja`,
      `
      <p>${esc(plan.summary || "")}</p>
      <div class="list-stack">${blocks}</div>
      ${checks ? `<ul>${checks}</ul>` : ""}
    `
    );
  }

  $("#reminder-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const dt = $("#rem-datetime").value;
    if (!dt) return;
    const btn = $("#rem-submit-btn");
    btn.disabled = true;
    try {
      const rem = await api("/studio/reminders", {
        method: "POST",
        json: {
          title: $("#rem-title").value.trim(),
          subject: $("#rem-subject").value.trim() || null,
          exam_at: new Date(dt).toISOString(),
          faculty: state.boot.user.faculty,
          generate_plan: true,
        },
      });
      $("#rem-title").value = "";
      state.boot.reminders.unshift(rem);
      renderRemindersList();
      renderCountdownBanner();
      FX.celebrate();
      toast("⏰ Eslatma va tayyor reja saqlandi!");
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("#copy-ref-btn").addEventListener("click", () =>
    copyOrShare(state.boot.user.referral_link, "🎓 ZIYO+ da bepul AI ustoz, anatomiya xaritasi va test duellari! Havolam orqali kiring:")
  );

  $("#promo-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/referral/apply-promo", {
        method: "POST",
        json: { code: $("#promo-code-input").value.trim() },
      });
      $("#promo-code-input").value = "";
      FX.celebrate();
      toast(res.message);
      await loadBootstrap();
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("#lb-faculty-filter").addEventListener("change", async () => {
    const f = $("#lb-faculty-filter").value;
    const rows = await api(`/studio/leaderboard${f ? `?faculty=${encodeURIComponent(f)}` : ""}`);
    renderLeaderboardList($("#full-leaderboard"), rows);
  });

  // ---- 5. PROFILE & VIRAL CARD ----
  function renderProfileView() {
    const u = state.boot.user;
    $("#profile-avatar").textContent = (u.full_name || "Z")[0].toUpperCase();
    $("#profile-name").textContent = u.full_name;
    $("#profile-meta").textContent = `${u.tier.toUpperCase()} · ${u.xp} XP · ${u.referrals_count} ta taklif`;
    $("#prof-fullname").value = u.full_name || "";
    $("#prof-university").value = u.university || "";
    $("#prof-faculty").value = u.faculty || "general";
    $("#prof-mode").value = u.mode || "simple";
  }

  $("#profile-update-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/auth/me", {
        method: "PATCH",
        json: {
          full_name: $("#prof-fullname").value.trim(),
          university: $("#prof-university").value.trim() || null,
          faculty: $("#prof-faculty").value,
          mode: $("#prof-mode").value,
        },
      });
      FX.success();
      toast("✅ Profil yangilandi");
      await loadBootstrap();
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("#logout-btn").addEventListener("click", () => {
    FX.tap();
    clearAuth();
  });

  $("#btn-open-quick-duel").addEventListener("click", () => {
    navigate("studio");
    switchStudioTab("exam");
    $("#duel-topic").focus();
  });

  $("#btn-open-card-studio").addEventListener("click", () => openShareCardModal());
  $("#profile-share-card-btn").addEventListener("click", () => openShareCardModal());

  function openShareCardModal(mainStat = null, subtitle = null, customLink = null) {
    const u = state.boot.user;
    const fac = state.boot.faculties[u.faculty] || state.boot.faculties.general;
    const dataUrl = FX.renderAchievementCard({
      name: u.full_name,
      facultyLabel: `${fac.emoji} ${fac.label}`,
      subtitle: subtitle || `${u.university || "ZIYO+ Akademiya"} · AI bilan o'sish`,
      mainStat: mainStat || `${u.xp} XP`,
      streak: u.streak_days,
      code: u.referral_code,
      shareLink: customLink || u.referral_link,
    });
    openModal(
      "🏆 Ulashiladigan Natija Kartasi",
      `
      <img src="${dataUrl}" alt="Natija kartasi" style="width:100%;border-radius:14px;border:1px solid var(--border)" />
      <a href="${dataUrl}" download="ziyo_natija.png" class="btn-primary full-width">⬇️ Rasmni saqlash (PNG)</a>
      <button type="button" class="btn-secondary full-width" id="card-copy-link">📤 Taklif havolasini ulashish</button>
    `
    );
    $("#card-copy-link").addEventListener("click", () =>
      copyOrShare(customLink || u.referral_link, "🔥 ZIYO+ dagi natijamni ko'ring! Mening havolam orqali kiring:")
    );
  }

  async function openSharedPack(code) {
    try {
      const pack = await api(`/studio/packs/${encodeURIComponent(code)}`);
      openModal(
        `📦 ${pack.title}`,
        `
        <p class="muted-text">Muallif: ${esc(pack.creator_name)} · ${pack.imports_count} marta saqlangan</p>
        <button type="button" class="btn-primary full-width" id="import-pack-btn">⬇️ Mening studiyamga saqlash</button>
      `
      );
      $("#import-pack-btn").addEventListener("click", async () => {
        await api(`/studio/packs/${encodeURIComponent(code)}/import`, { method: "POST" });
        FX.celebrate();
        toast("✅ Material studiyangizga saqlandi!");
        closeModal();
        await loadBootstrap();
      });
    } catch (err) {
      toast(err.message, true);
    }
  }

  // ---- 6. ADMIN COCKPIT ----
  function switchAdminTab(tab) {
    state.adminTab = tab;
    $$("[data-admin-tab]").forEach((b) => b.classList.toggle("active", b.dataset.adminTab === tab));
    ["ai", "analytics", "users", "broadcast"].forEach((t) => {
      $(`#admin-panel-${t}`).classList.toggle("active", t === tab);
      $(`#admin-panel-${t}`).classList.toggle("hidden", t !== tab);
    });
  }
  $$("[data-admin-tab]").forEach((b) => b.addEventListener("click", () => { FX.tap(); switchAdminTab(b.dataset.adminTab); }));

  async function loadAdminPanel() {
    if (!state.boot || state.boot.user.role !== "admin") return;
    try {
      const [providers, analytics, logs, usersRes] = await Promise.all([
        api("/admin/ai-providers"),
        api("/admin/analytics"),
        api("/admin/logs?limit=15"),
        api("/admin/users?limit=25"),
      ]);
      renderAdminAIMatrix(providers);
      renderAdminAnalytics(analytics, logs);
      renderAdminUsers(usersRes.items || []);
      if (analytics.webapp_url) $("#adm-webapp-url").value = analytics.webapp_url;
    } catch (err) {
      toast("Admin yuklash xatosi: " + err.message, true);
    }
  }

  function renderAdminAIMatrix(providers) {
    const box = $("#admin-ai-matrix");
    box.innerHTML = providers
      .map((p) => {
        const badge = !p.configured
          ? `<span class="badge-pill">Sozlanmagan</span>`
          : p.last_error
          ? `<span class="badge-pill err">Xato · ${p.error_count}</span>`
          : `<span class="badge-pill real">Faol${p.latency_ms ? ` · ${p.latency_ms}ms` : ""}</span>`;
        return `
          <div class="list-item">
            <div class="list-item-main">
              <div class="list-item-title">#${p.priority} ${esc(p.provider.toUpperCase())} ${p.supports_vision ? "👁️" : ""}</div>
              <div class="list-item-sub">
                ${p.masked_key ? `Kalit: <span class="mono">${esc(p.masked_key)}</span> · ` : ""}
                Model: <span class="mono">${esc(p.active_model || (p.models && p.models[0]) || "—")}</span>
              </div>
              ${p.last_error ? `<div class="list-item-sub" style="color:var(--coral)">${esc(p.last_error)}</div>` : ""}
            </div>
            <div style="display:flex;flex-direction:column;align-items:flex-end;gap:6px">
              ${badge}
              ${!p.is_demo && p.configured ? `<button type="button" class="btn-secondary small" data-probe-ai="${esc(p.provider)}">Test</button>` : ""}
            </div>
          </div>
        `;
      })
      .join("");

    box.querySelectorAll("[data-probe-ai]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        btn.textContent = "⏳...";
        try {
          const res = await api("/admin/ai-providers/test", { method: "POST", json: { provider: btn.dataset.probeAi } });
          const r = res.results[0];
          toast(r.ok ? `✅ ${r.provider}: ${r.model} (${r.latency_ms}ms)` : `❌ ${r.provider}: ${r.error}`, !r.ok);
          loadAdminPanel();
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  $("#admin-test-all-ai").addEventListener("click", async () => {
    const btn = $("#admin-test-all-ai");
    btn.disabled = true;
    btn.textContent = "⏳ Tekshirilmoqda...";
    try {
      const res = await api("/admin/ai-providers/test", { method: "POST", json: {} });
      const okCount = res.results.filter((r) => r.ok).length;
      toast(`⚡ Test tugadi: ${okCount}/${res.results.length} provayder jonli!`);
      loadAdminPanel();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = "⚡ Hammasini testlash";
    }
  });

  $("#admin-ai-config-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const prov = $("#adm-ai-provider").value;
    const keyVal = $("#adm-ai-key").value.trim();
    const modelVal = $("#adm-ai-model").value.trim();
    const prio = $("#adm-ai-priority")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const body = { priority: prio };
    if (keyVal) body.keys = { [prov]: keyVal };
    if (modelVal) body.models = { [prov]: modelVal };
    try {
      await api("/admin/ai-providers/config", { method: "POST", json: body });
      $("#adm-ai-key").value = "";
      FX.success();
      toast("✅ AI sozlamalari saqlandi!");
      loadAdminPanel();
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("#admin-prompt-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const out = $("#adm-prompt-output");
    out.classList.remove("hidden");
    out.textContent = "⏳ So'rov yuborilmoqda...";
    try {
      const res = await api("/admin/ai-providers/prompt-test", {
        method: "POST",
        json: {
          provider: $("#adm-prompt-provider").value,
          prompt: $("#adm-prompt-text").value.trim(),
        },
      });
      out.textContent = `[${res.provider} · ${res.model} · ${res.latency_ms}ms]\n\n${res.text}`;
    } catch (err) {
      out.textContent = `XATO: ${err.message}`;
    }
  });

  function renderAdminAnalytics(a, logs) {
    $("#admin-analytics-grid").innerHTML = [
      { k: "Foydalanuvchilar", v: a.total_users },
      { k: "Premium", v: a.premium_users },
      { k: "Hujjatlar", v: a.total_docs },
      { k: "Duellar", v: a.total_duels },
    ]
      .map((x) => `<div class="stat-tile"><span class="stat-label">${x.k}</span><strong class="mono">${x.v}</strong></div>`)
      .join("");

    const totalFac = Math.max(1, Object.values(a.faculty_breakdown || {}).reduce((acc, v) => acc + v, 0));
    $("#admin-faculty-bars").innerHTML = Object.entries(a.faculty_breakdown || {})
      .map(([k, v]) => {
        const pct = Math.round((v / totalFac) * 100);
        return `
          <div class="bar-row">
            <div class="row-between"><span>${esc(k)}</span><span class="mono">${v} (${pct}%)</span></div>
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
          </div>
        `;
      })
      .join("");

    $("#admin-ambassadors").innerHTML = (a.top_ambassadors || [])
      .map((u) => `<div class="list-item"><div class="list-item-main"><div class="list-item-title">${esc(u.name)}</div><div class="list-item-sub">${esc(u.faculty)} · ${u.xp} XP</div></div><span class="badge-pill real">${u.rewards} taklif</span></div>`)
      .join("") || `<p class="muted-text">Ma'lumot yo'q</p>`;

    $("#admin-logs").innerHTML = (logs || [])
      .map((l) => `<div class="list-item"><div class="list-item-main"><div class="list-item-title">${esc(l.message)}</div><div class="list-item-sub">${esc(l.level)} · ${esc(l.created_at || "")}</div></div></div>`)
      .join("") || `<p class="muted-text">Loglar toza</p>`;
  }

  function renderAdminUsers(users) {
    const box = $("#admin-users-list");
    box.innerHTML = users
      .map(
        (u) => `
        <div class="list-item">
          <div class="list-item-main">
            <div class="list-item-title">${esc(u.full_name)} <span class="badge-pill">${esc(u.faculty || "general")}</span></div>
            <div class="list-item-sub">💎 ${u.credits} · ${esc(u.tier)} · tg:${esc(u.telegram_id || "web")}</div>
          </div>
          <div style="display:flex;gap:6px">
            <button type="button" class="btn-secondary small" data-adm-addcr="${esc(u.id)}" data-cur-cr="${u.credits}">+100💎</button>
            <button type="button" class="btn-secondary small" data-adm-prem="${esc(u.id)}">👑 30k</button>
          </div>
        </div>
      `
      )
      .join("");

    box.querySelectorAll("[data-adm-addcr]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const nextCr = Number(btn.dataset.curCr || 0) + 100;
        await api(`/admin/users/${btn.dataset.admAddcr}`, { method: "PATCH", json: { credits: nextCr } });
        toast("✅ +100 kredit berildi");
        loadAdminPanel();
      });
    });
    box.querySelectorAll("[data-adm-prem]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/admin/users/${btn.dataset.admPrem}`, { method: "PATCH", json: { premium_days: 30 } });
        toast("👑 30 kun Premium berildi");
        loadAdminPanel();
      });
    });
  }

  $("#admin-user-search-btn").addEventListener("click", async () => {
    const q = $("#admin-user-search").value.trim();
    const res = await api(`/admin/users?search=${encodeURIComponent(q)}`);
    renderAdminUsers(res.items || []);
  });

  $("#admin-broadcast-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/admin/broadcast", {
        method: "POST",
        json: {
          faculty: $("#adm-bc-target").value || null,
          message: $("#adm-bc-msg").value.trim(),
        },
      });
      $("#adm-bc-msg").value = "";
      toast(`📣 Yuborildi: ${res.sent}/${res.total_targets}`);
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("#admin-webapp-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/admin/webapp-config", {
        method: "POST",
        json: { webapp_url: $("#adm-webapp-url").value.trim() },
      });
      FX.success();
      toast("✅ Mini App URL bot menyusiga ulandi!");
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("#admin-promo-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/admin/promo-codes", {
        method: "POST",
        json: {
          code: $("#adm-promo-code").value.trim(),
          reward_type: $("#adm-promo-type").value,
          reward_amount: Number($("#adm-promo-amount").value || 100),
          max_uses: Number($("#adm-promo-uses").value || 50),
        },
      });
      $("#adm-promo-code").value = "";
      FX.success();
      toast(`🎁 Promo yaratildi: ${res.code}`);
    } catch (err) {
      toast(err.message, true);
    }
  });

  // ---- Shared Utilities ----
  function updateUserMetrics(res) {
    if (res.credits !== undefined) {
      state.boot.user.credits = res.credits;
      $("#hdr-credits").textContent = res.credits;
    }
    if (res.xp !== undefined) {
      state.boot.user.xp = res.xp;
      $("#stat-xp").textContent = `${res.xp} XP`;
    }
    if (res.streak_days !== undefined) {
      state.boot.user.streak_days = res.streak_days;
      $("#hdr-streak").textContent = res.streak_days;
    }
    if (state.boot && state.boot.user) {
      renderProfileView();
    }
  }

  function buildBotLink(startParam) {
    const base = (state.boot && state.boot.user && state.boot.user.referral_link || "").split("?")[0];
    return `${base}?start=${encodeURIComponent(startParam)}`;
  }

  async function copyOrShare(url, text) {
    if (tg && tg.openTelegramLink) {
      const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`;
      tg.openTelegramLink(shareUrl);
      return;
    }
    try {
      await navigator.clipboard.writeText(`${text}\n${url}`);
      FX.success();
      toast("📋 Havola nusxalandi! Do'stlarga yuboring.");
    } catch (_) {
      toast(url);
    }
  }

  document.addEventListener("DOMContentLoaded", bootApp);
})();
