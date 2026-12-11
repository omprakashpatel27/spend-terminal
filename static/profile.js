// Profile page: who you are + an analysis of all your spending.

const pstate = { days: 36500, gran: "month", profile: null, data: null };

function goHome() { window.location.href = "/"; }

async function getJson(url) {
  const res = await fetch(url, { headers: { Accept: "application/json" } });
  if (res.status === 401) { goHome(); throw new Error("logged out"); }
  return { status: res.status, body: await res.json() };
}

function setLoading(show, text) {
  $("loading").classList.toggle("hidden", !show);
  if (text) $("loadText").textContent = text;
}

// ---------- hero ----------
function renderHero(p) {
  const ini = initials(p.user.email);
  $("heroAvatar").textContent = ini;
  $("topAvatar").textContent = ini;
  $("heroEmail").textContent = p.user.email;
  const box = p.mailbox;
  const chips = [
    ["Member since", prettyDate(p.user.member_since)],
    ["Receipts since", prettyDate(p.analytics.kpis.first_receipt)],
    ["Mailbox", `${nf0.format(box.emails_read || 0)} emails read`],
    ["Status", box.done ? '<span class="live-dot"></span>LIVE' : `SYNCING ${box.percent || 0}%`],
  ];
  $("heroChips").innerHTML = chips
    .map(([k, v]) => `<span class="hero-chip"><span class="k">${k}</span><span class="v">${k === "Status" ? v : esc(v)}</span></span>`)
    .join("");
}

// ---------- headline numbers (count up) ----------
function animateNumber(el, to, format) {
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) { el.textContent = format(to); return; }
  const start = performance.now(), dur = 900;
  const step = (now) => {
    const t = Math.min(1, (now - start) / dur);
    el.textContent = format(to * (1 - Math.pow(1 - t, 3)));
    if (t < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function renderKpis(k) {
  const tiles = [
    ["Total spend", k.total, money, "#f0b90b", "₹"],
    ["Orders", k.orders, (v) => nf0.format(Math.round(v)), "#22d3ee", "#"],
    ["Avg order", k.avg_order, money, "#a78bfa", "x̄"],
    ["Per month", k.per_month, money, "#16c784", "/m"],
    ["Biggest order", k.biggest, money, "#fb7185", "▲"],
    ["Merchants", k.merchants, (v) => nf0.format(Math.round(v)), "#f97316", "◎"],
  ];
  $("kpis").innerHTML = tiles
    .map(([label, , , color, icon], i) => `<div class="kpi" style="--c:${color};animation-delay:${i * 60}ms">
        <div class="kpi-icon">${esc(icon)}</div>
        <div class="kpi-label">${label}</div>
        <div class="kpi-value" data-i="${i}">—</div>
      </div>`)
    .join("");
  tiles.forEach(([, value, format], i) =>
    animateNumber(document.querySelector(`.kpi-value[data-i="${i}"]`), value || 0, format));
}

// ---------- insights ----------
function renderInsights(a) {
  const out = [];
  const top = a.top_merchants[0];
  if (top) out.push(["🏆", "Top merchant", `<b>${esc(top.name)}</b> takes ${top.share}% of your spending`]);
  const wd = a.by_weekday.slice().sort((x, y) => y.orders - x.orders)[0];
  if (wd && wd.orders) out.push(["📅", "Busiest day", `You order most on <b>${wd.day}</b> (${wd.orders} orders)`]);
  const hr = a.by_hour.slice().sort((x, y) => y.orders - x.orders)[0];
  if (hr && hr.orders) {
    const h = hr.hour, label = `${((h + 11) % 12) + 1} ${h < 12 ? "AM" : "PM"}`;
    out.push(["⏰", "Peak hour", `Most orders land around <b>${label}</b>`]);
  }
  if (a.kpis.top_day) out.push(["💸", "Biggest day", `<b>${money(a.kpis.top_day.total)}</b> on ${prettyDate(a.kpis.top_day.date)}`]);
  $("insights").innerHTML = out
    .map(([icon, title, text], i) => `<div class="insight" style="animation-delay:${120 + i * 70}ms">
        <div class="insight-icon">${icon}</div>
        <div><div class="insight-title">${title}</div><div class="insight-text">${text}</div></div>
      </div>`)
    .join("");
}

// ---------- lists ----------
function rankRow(rank, color, title, sub, value, share) {
  return `<div class="rank">
    <span class="rank-n">${rank}</span>
    <div class="rank-body">
      <div class="rank-top"><span class="rank-title">${title}</span><span class="rank-value">${value}</span></div>
      <div class="rank-bar"><span style="width:${Math.max(2, share)}%;background:${color}"></span></div>
      <div class="rank-sub">${sub}</div>
    </div>
  </div>`;
}

function renderTopMerchants(list) {
  const max = Math.max(1, ...list.map((m) => m.total));
  $("merchantCount").textContent = `top ${list.length}`;
  $("topMerchants").innerHTML = list.length
    ? list.map((m, i) => rankRow(i + 1, catColor(m.color),
        `<span class="wsym" style="color:${catColor(m.color)}">${esc(m.symbol)}</span> ${esc(m.name)}`,
        `${m.orders} orders · ${m.share}% of spend · ${esc(m.section)}`, money(m.total), (m.total / max) * 100)).join("")
    : '<div class="empty-tip">No spending in this range.</div>';
}

function renderTopItems(list) {
  const max = Math.max(1, ...list.map((x) => x.orders));
  $("topItems").innerHTML = list.length
    ? list.map((x, i) => rankRow(i + 1, "linear-gradient(90deg,var(--cyan),var(--amber))", esc(x.name),
        `bought ${nf0.format(x.quantity)} time${x.quantity === 1 ? "" : "s"}`, `${x.orders} orders`, (x.orders / max) * 100)).join("")
    : '<div class="empty-tip">No item details in this range.</div>';
}

function txRow(t) {
  const items = itemsText(t);
  return `<div class="tx">
    <div class="tx-l">
      <div class="tx-mer">${esc(t.merchant || "Unknown")}${t.platform && t.platform !== t.merchant ? ` <span class="tx-plat">· ${esc(t.platform)}</span>` : ""}</div>
      <div class="tx-sub" title="${esc(items)}">${esc(items || t.subject || t.order_id || "")}</div>
      <div class="tx-date">${esc(t.date)}</div>
    </div>
    <div class="tx-amt">${money2(t.amount)}</div>
  </div>`;
}

function renderDistLegend(dist) {
  const total = dist.reduce((s, x) => s + x.total, 0) || 1;
  $("distLegend").innerHTML = dist
    .map((x) => `<div class="dl-row">
        <span class="dl-dot" style="background:${catColor(x.color)}"></span>
        <span class="dl-name">${esc(x.name)}</span>
        <span class="dl-val">${money(x.total)}</span>
        <span class="dl-pct">${((x.total / total) * 100).toFixed(1)}%</span>
      </div>`)
    .join("");
}

// ---------- charts ----------
function renderCharts() {
  const a = pstate.profile.analytics, d = pstate.data;
  const all = d.categories.All;
  const series = all.series[pstate.gran] || all.series.day;
  Charts.spendLine("all", $("allChart"), series.line, catColor("#f0b90b"), pstate.gran, 330, true);
  Charts.donut("dist", $("distChart"), d.distribution, 260);
  Charts.stackedMonthly("monthly", $("monthlyChart"), d.monthly, 270);
  Charts.bars("year", $("yearChart"), a.by_year.map((y) => String(y.year)), a.by_year.map((y) => y.total), catColor("#f0b90b"), 210);
  Charts.bars("weekday", $("weekdayChart"), a.by_weekday.map((x) => x.day), a.by_weekday.map((x) => x.orders), catColor("#22d3ee"), 210, { count: true, name: "Orders" });
  Charts.bars("hour", $("hourChart"), a.by_hour.map((x) => String(x.hour).padStart(2, "0")), a.by_hour.map((x) => x.orders), catColor("#a78bfa"), 210, { count: true, name: "Orders", width: "70%" });
}

function renderAll() {
  const p = pstate.profile, d = pstate.data;
  renderHero(p);
  renderKpis(p.analytics.kpis);
  renderInsights(p.analytics);
  $("rangeSub").textContent = `${nf0.format(p.analytics.kpis.orders)} orders · ${p.analytics.range.since} → ${p.analytics.range.until}`;
  renderTopMerchants(p.analytics.top_merchants);
  renderTopItems(p.analytics.top_items);
  renderDistLegend(d.distribution);
  $("biggest").innerHTML = p.analytics.biggest.map(txRow).join("") || '<div class="empty-tip">No purchases in this range.</div>';
  $("recent").innerHTML = d.categories.All.transactions.slice(0, 24).map(txRow).join("") || '<div class="empty-tip">No transactions in range.</div>';
  renderCharts();
}

async function load() {
  try {
    const [profile, data] = await Promise.all([
      getJson("/api/profile?days=" + pstate.days),
      getJson("/api/data?days=" + pstate.days),
    ]);
    if (data.status === 202 || data.body.status === "scanning") {
      setLoading(true, "Still reading your Gmail… your profile appears as soon as receipts are found.");
      setTimeout(load, 3000);
      return;
    }
    pstate.profile = profile.body;
    pstate.data = data.body;
    renderAll();
    setLoading(false);
  } catch (e) {
    if (e.message !== "logged out") setLoading(true, "Could not reach the server.");
  }
}

// ---------- controls ----------
document.querySelectorAll("#ranges button").forEach((btn) =>
  btn.addEventListener("click", () => {
    pstate.days = parseInt(btn.dataset.days, 10);
    document.querySelectorAll("#ranges button").forEach((b) => b.classList.toggle("active", b === btn));
    setLoading(true, "Loading range…");
    load();
  }));

document.querySelectorAll("#granularity button").forEach((btn) =>
  btn.addEventListener("click", () => {
    pstate.gran = btn.dataset.gran;
    document.querySelectorAll("#granularity button").forEach((b) => b.classList.toggle("active", b === btn));
    if (pstate.data) {
      const all = pstate.data.categories.All;
      Charts.spendLine("all", $("allChart"), (all.series[pstate.gran] || all.series.day).line, catColor("#f0b90b"), pstate.gran, 330, true);
    }
  }));

$("logoutBtn").addEventListener("click", async () => {
  await fetch("/auth/logout", { method: "POST" });
  goHome();
});

setupTheme(() => { if (pstate.data) renderAll(); });
startClock();
load();
