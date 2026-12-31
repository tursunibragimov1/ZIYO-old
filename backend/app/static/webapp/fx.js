/**
 * ZIYO+ Kinetic FX Engine:
 * - Neural Knowledge Orb Canvas (pointer reactive)
 * - WebAudio tactile sound synthesizer (glass tap, flip, win chime)
 * - Telegram WebApp Haptics bridge
 * - Confetti burst particle engine
 * - Shareable Canvas Achievement / Result Card PNG generator
 */
(function () {
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  let soundOn = localStorage.getItem("ziyo_sound") !== "off";
  let audioCtx = null;

  function ensureAudio() {
    if (!soundOn) return null;
    if (!audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (Ctx) audioCtx = new Ctx();
    }
    if (audioCtx && audioCtx.state === "suspended") {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  function playTone(freq, dur = 0.06, type = "sine", vol = 0.045, delay = 0) {
    const ctx = ensureAudio();
    if (!ctx) return;
    const t = ctx.currentTime + delay;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, t);
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.exponentialRampToValueAtTime(vol, t + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(t);
    osc.stop(t + dur + 0.02);
  }

  function haptic(kind = "light") {
    try {
      if (tg && tg.HapticFeedback) {
        if (kind === "success" || kind === "warning" || kind === "error") {
          tg.HapticFeedback.notificationOccurred(kind);
        } else {
          tg.HapticFeedback.impactOccurred(kind);
        }
      }
    } catch (_) {}
  }

  function tap() {
    playTone(540, 0.045, "triangle", 0.035);
    haptic("light");
  }

  function flip() {
    playTone(380, 0.05, "sine", 0.03);
    playTone(620, 0.06, "sine", 0.03, 0.04);
    haptic("light");
  }

  function success() {
    playTone(523.25, 0.09, "triangle", 0.05, 0);
    playTone(659.25, 0.09, "triangle", 0.05, 0.07);
    playTone(783.99, 0.16, "triangle", 0.055, 0.14);
    haptic("success");
  }

  function celebrate() {
    success();
    burstConfetti();
  }

  function setSoundEnabled(v) {
    soundOn = !!v;
    localStorage.setItem("ziyo_sound", soundOn ? "on" : "off");
  }

  function isSoundEnabled() {
    return soundOn;
  }

  // ---- Confetti Engine ----
  function burstConfetti() {
    const canvas = document.getElementById("fx-confetti");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    const colors = ["#14b8a6", "#f59e0b", "#10b981", "#f43f5e", "#e2e8f0"];
    const particles = Array.from({ length: 64 }, () => ({
      x: canvas.width * (0.3 + Math.random() * 0.4),
      y: canvas.height * 0.45,
      vx: (Math.random() - 0.5) * 11,
      vy: -Math.random() * 11 - 3,
      size: 4 + Math.random() * 5,
      color: colors[Math.floor(Math.random() * colors.length)],
      rot: Math.random() * Math.PI,
      vr: (Math.random() - 0.5) * 0.25,
      life: 1,
    }));
    let frame = 0;
    function tick() {
      frame++;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      let alive = false;
      for (const p of particles) {
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.34;
        p.rot += p.vr;
        p.life -= 0.015;
        if (p.life > 0 && p.y < canvas.height + 20) {
          alive = true;
          ctx.save();
          ctx.globalAlpha = Math.max(0, p.life);
          ctx.translate(p.x, p.y);
          ctx.rotate(p.rot);
          ctx.fillStyle = p.color;
          ctx.fillRect(-p.size / 2, -p.size / 2, p.size, p.size * 0.65);
          ctx.restore();
        }
      }
      if (alive && frame < 110) {
        requestAnimationFrame(tick);
      } else {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
      }
    }
    requestAnimationFrame(tick);
  }

  // ---- Neural Knowledge Orb Canvas ----
  let orbTint = "#14b8a6";
  function setOrbFaculty(faculty) {
    const map = {
      medical: "#14b8a6",
      law: "#f59e0b",
      general: "#10b981",
      teacher: "#38bdf8",
      pupil: "#a78bfa",
      it: "#06b6d4",
      engineering: "#f97316",
      economics: "#eab308",
      science: "#84cc16",
      humanities: "#ec4899",
    };
    orbTint = map[faculty] || "#14b8a6";
  }

  function startOrbCanvas(canvasId) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const pts = Array.from({ length: 28 }, (_, i) => ({
      a: (i / 28) * Math.PI * 2,
      r: 36 + (i % 4) * 16,
      s: 0.004 + (i % 5) * 0.0015,
      z: Math.random() * Math.PI * 2,
    }));
    let pointerX = 0;
    let pointerY = 0;
    window.addEventListener("pointermove", (e) => {
      pointerX = (e.clientX / Math.max(1, window.innerWidth) - 0.5) * 18;
      pointerY = (e.clientY / Math.max(1, window.innerHeight) - 0.5) * 12;
    }, { passive: true });

    function draw() {
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(200, Math.floor(rect.width));
      const h = Math.max(180, Math.floor(rect.height));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      ctx.clearRect(0, 0, w, h);
      const cx = w * 0.82 + pointerX;
      const cy = h * 0.45 + pointerY;

      const coords = pts.map((p) => {
        p.a += p.s;
        p.z += 0.015;
        const rad = p.r + Math.sin(p.z) * 8;
        return {
          x: cx + Math.cos(p.a) * rad,
          y: cy + Math.sin(p.a * 1.15) * rad * 0.78,
        };
      });

      ctx.strokeStyle = orbTint;
      ctx.lineWidth = 0.8;
      for (let i = 0; i < coords.length; i++) {
        for (let j = i + 1; j < coords.length; j++) {
          const dx = coords[i].x - coords[j].x;
          const dy = coords[i].y - coords[j].y;
          const dist = Math.hypot(dx, dy);
          if (dist < 62) {
            ctx.globalAlpha = (1 - dist / 62) * 0.25;
            ctx.beginPath();
            ctx.moveTo(coords[i].x, coords[i].y);
            ctx.lineTo(coords[j].x, coords[j].y);
            ctx.stroke();
          }
        }
      }
      for (const c of coords) {
        ctx.globalAlpha = 0.55;
        ctx.fillStyle = orbTint;
        ctx.beginPath();
        ctx.arc(c.x, c.y, 2.1, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      requestAnimationFrame(draw);
    }
    requestAnimationFrame(draw);
  }

  // ---- Shareable Achievement PNG Card Generator ----
  function renderAchievementCard(data) {
    const canvas = document.createElement("canvas");
    canvas.width = 960;
    canvas.height = 540;
    const ctx = canvas.getContext("2d");

    // Deep editorial background
    const grad = ctx.createLinearGradient(0, 0, 960, 540);
    grad.addColorStop(0, "#08101c");
    grad.addColorStop(1, "#102136");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 960, 540);

    // Subtle radial glow
    const glow = ctx.createRadialGradient(800, 120, 20, 800, 120, 340);
    glow.addColorStop(0, "rgba(20, 184, 166, 0.28)");
    glow.addColorStop(1, "rgba(20, 184, 166, 0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, 960, 540);

    // Border frame
    ctx.strokeStyle = "rgba(245, 158, 11, 0.45)";
    ctx.lineWidth = 2;
    ctx.strokeRect(24, 24, 912, 492);

    // Brand
    ctx.fillStyle = "#14b8a6";
    ctx.font = "bold 26px sans-serif";
    ctx.fillText("ZIYO+  ·  BILIM. IMKONIYAT. KELAJAK.", 56, 76);

    ctx.fillStyle = "#f59e0b";
    ctx.font = "bold 20px sans-serif";
    ctx.fillText((data.facultyLabel || "AKADEMIK NATIJA").toUpperCase(), 56, 124);

    // User Name
    ctx.fillStyle = "#f8fafc";
    ctx.font = "bold 46px Georgia, serif";
    ctx.fillText((data.name || "ZIYO+ Talabasi").slice(0, 32), 56, 195);

    ctx.fillStyle = "#94a3b8";
    ctx.font = "24px sans-serif";
    ctx.fillText(data.subtitle || "Sun'iy intellekt bilan o'zlashtirish natijasi", 56, 238);

    // 3 Stat Tiles
    const stats = [
      { k: "NATIJA / XP", v: data.mainStat || `${data.xp || 0} XP` },
      { k: "STREAK", v: `${data.streak || 0} kun 🔥` },
      { k: "KOD / HAVOLA", v: data.code || "ZIYO+" },
    ];
    stats.forEach((st, idx) => {
      const x = 56 + idx * 288;
      const y = 300;
      ctx.fillStyle = "rgba(255,255,255,0.06)";
      ctx.fillRect(x, y, 266, 136);
      ctx.strokeStyle = "rgba(148,163,184,0.22)";
      ctx.strokeRect(x, y, 266, 136);
      ctx.fillStyle = "#94a3b8";
      ctx.font = "bold 16px sans-serif";
      ctx.fillText(st.k, x + 20, y + 42);
      ctx.fillStyle = "#f8fafc";
      ctx.font = "bold 34px monospace";
      ctx.fillText(String(st.v).slice(0, 14), x + 20, y + 98);
    });

    ctx.fillStyle = "#cbd5e1";
    ctx.font = "20px sans-serif";
    ctx.fillText(data.shareLink || "t.me/B1limdonai2_bot", 56, 486);

    return canvas.toDataURL("image/png");
  }

  window.ZiyoFX = {
    tg,
    tap,
    flip,
    success,
    celebrate,
    haptic,
    setSoundEnabled,
    isSoundEnabled,
    setOrbFaculty,
    startOrbCanvas,
    renderAchievementCard,
  };
})();
