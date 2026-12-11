// Animated background for the login screen: a live "spending" price line with
// candles, drifting receipt chips and rotating taglines. Purely decorative —
// the numbers are made up and nothing here touches real data.
window.LoginBackground = (function () {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const TAGLINES = [
    "Where did your money go this month?",
    "Know your spending. Own your money.",
    "Every receipt in your inbox, charted.",
    "Swiggy at 2 AM? We noticed. 🍕",
    "Your spending, traded like a stock.",
    "From invoice PDFs to insights, automatically.",
  ];

  // Illustrative receipts for the floating chips.
  const RECEIPTS = [
    ["SWGY", "#fc8019", "Swiggy", 239], ["FKRT", "#2874f0", "Flipkart", 649],
    ["AMZN", "#ff9900", "Amazon", 1299], ["UBER", "#9aa4b2", "Uber", 182],
    ["ZMTO", "#e23744", "Zomato", 288], ["BBKT", "#84c225", "BigBasket", 354],
    ["INSM", "#a259ff", "Instamart", 500], ["DOMS", "#0a7cc1", "Domino's", 459],
    ["MYNT", "#ff3f6c", "Myntra", 899], ["INDG", "#1e40af", "IndiGo", 4820],
  ];

  let canvas, ctx, raf = 0, running = false;
  let points = [], tick = 0, w = 0, h = 0, dpr = 1;
  let chipTimer = 0, tagTimer = 0, tagIndex = 0;

  function css(name, fallback) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
  }

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = canvas.clientWidth; h = canvas.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const n = Math.ceil(w / STEP) + 3;
    while (points.length < n) points.push(next());
    points = points.slice(-n);
  }

  const STEP = 14;
  let level = 0.55, drift = 0;
  function next() {
    drift = drift * 0.92 + (Math.random() - 0.48) * 0.018;
    level = Math.min(0.85, Math.max(0.25, level + drift));
    const open = level, close = level + (Math.random() - 0.5) * 0.05;
    return { open, close, high: Math.max(open, close) + Math.random() * 0.03,
             low: Math.min(open, close) - Math.random() * 0.03 };
  }

  function y(v) { return h - v * h * 0.75 - h * 0.08; }

  function draw() {
    ctx.clearRect(0, 0, w, h);
    const offset = (tick % STEP);
    const grid = css("--chart-grid", "#1b2838");
    const amber = css("--amber", "#f0b90b");
    const green = css("--green", "#16c784");
    const red = css("--red", "#ea3943");

    // grid
    ctx.strokeStyle = grid; ctx.globalAlpha = 0.35; ctx.lineWidth = 1;
    for (let gx = -offset; gx < w; gx += STEP * 6) {
      ctx.beginPath(); ctx.moveTo(gx + 0.5, 0); ctx.lineTo(gx + 0.5, h); ctx.stroke();
    }
    for (let gy = 0; gy < h; gy += 70) {
      ctx.beginPath(); ctx.moveTo(0, gy + 0.5); ctx.lineTo(w, gy + 0.5); ctx.stroke();
    }

    // candles
    ctx.globalAlpha = 0.16;
    points.forEach((p, i) => {
      const x = i * STEP - offset;
      ctx.strokeStyle = ctx.fillStyle = p.close >= p.open ? green : red;
      ctx.beginPath(); ctx.moveTo(x, y(p.high)); ctx.lineTo(x, y(p.low)); ctx.stroke();
      const top = y(Math.max(p.open, p.close));
      ctx.fillRect(x - 4, top, 8, Math.max(2, y(Math.min(p.open, p.close)) - top));
    });

    // area + line
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, amber + "33"); grad.addColorStop(1, amber + "00");
    ctx.globalAlpha = 1;
    ctx.beginPath();
    points.forEach((p, i) => {
      const x = i * STEP - offset, py = y(p.close);
      i ? ctx.lineTo(x, py) : ctx.moveTo(x, py);
    });
    const lastX = (points.length - 1) * STEP - offset;
    ctx.save();
    ctx.lineTo(lastX, h); ctx.lineTo(-offset, h); ctx.closePath();
    ctx.fillStyle = grad; ctx.globalAlpha = 0.7; ctx.fill();
    ctx.restore();
    ctx.strokeStyle = amber; ctx.globalAlpha = 0.55; ctx.lineWidth = 2;
    ctx.shadowColor = amber; ctx.shadowBlur = 12; ctx.stroke(); ctx.shadowBlur = 0;

    // live dot on the right edge
    const lp = points[points.length - 3];
    const lx = (points.length - 3) * STEP - offset, ly = y(lp.close);
    const pulse = 4 + Math.sin(tick / 10) * 2;
    ctx.globalAlpha = 0.25; ctx.fillStyle = amber;
    ctx.beginPath(); ctx.arc(lx, ly, pulse + 6, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = 0.9;
    ctx.beginPath(); ctx.arc(lx, ly, 3.5, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = 1;
  }

  function frame() {
    if (!running) return;
    tick += 0.6;
    if (tick % STEP < 0.6) { points.push(next()); points.shift(); }
    draw();
    raf = requestAnimationFrame(frame);
  }

  function spawnChip() {
    const box = document.getElementById("loginReceipts");
    if (!box || box.childElementCount > 14) return;
    const [sym, color, name, base] = RECEIPTS[Math.floor(Math.random() * RECEIPTS.length)];
    const amount = Math.round(base * (0.7 + Math.random() * 0.6));
    const chip = document.createElement("div");
    chip.className = "receipt-chip";
    chip.innerHTML = `<span class="sym"></span><b></b><span class="amt"></span>`;
    chip.querySelector(".sym").textContent = sym;
    chip.querySelector("b").textContent = name;
    chip.querySelector(".amt").textContent = "−₹" + amount.toLocaleString("en-IN");
    chip.style.setProperty("--c", color);
    chip.style.left = (3 + Math.random() * 90) + "%";
    chip.style.setProperty("--dur", (13 + Math.random() * 9) + "s");
    chip.style.setProperty("--rot", (Math.random() * 8 - 4) + "deg");
    chip.style.setProperty("--op", (0.35 + Math.random() * 0.35).toFixed(2));
    chip.addEventListener("animationend", () => chip.remove());
    box.appendChild(chip);
  }

  function typeTagline(text) {
    const el = document.getElementById("loginTagline");
    if (!el) return;
    if (reduceMotion) { el.textContent = text; return; }
    let i = 0;
    el.textContent = "";
    const t = setInterval(() => {
      el.textContent = text.slice(0, ++i);
      if (i >= text.length || !running) clearInterval(t);
    }, 28);
  }

  function start() {
    canvas = document.getElementById("loginBg");
    if (!canvas || running) return;
    ctx = canvas.getContext("2d");
    running = true;
    resize();
    window.addEventListener("resize", resize);
    typeTagline(TAGLINES[tagIndex]);
    if (reduceMotion) { draw(); return; }
    for (let i = 0; i < 4; i++) setTimeout(spawnChip, i * 700);
    chipTimer = setInterval(spawnChip, 1600);
    tagTimer = setInterval(() => {
      tagIndex = (tagIndex + 1) % TAGLINES.length;
      typeTagline(TAGLINES[tagIndex]);
    }, 4200);
    frame();
  }

  function stop() {
    running = false;
    cancelAnimationFrame(raf);
    clearInterval(chipTimer); clearInterval(tagTimer);
    window.removeEventListener("resize", resize);
    const box = document.getElementById("loginReceipts");
    if (box) box.textContent = "";
  }

  return { start, stop };
})();
