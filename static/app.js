const state = {
  data: null,
  selected: null,          // a merchant; "All spending" lives on the profile page
  gran: "day",
  days: 36500,
  charts: {},
  pollTimer: null,
};

// ---------- login ----------
// Any API call that finds no valid session shows the login form instead.
const rawFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const res = await rawFetch(...args);
  if (res.status === 401 && !String(args[0]).startsWith("/auth/")) showLoggedOut();
  return res;
};

function openLogin() {
  $("loginError").hidden = true;
  $("loginScreen").hidden = false;
  document.body.classList.add("logged-out");
  window.LoginBackground && window.LoginBackground.start();
  setTimeout(() => ($("loginEmail").value ? $("loginPassword") : $("loginEmail")).focus(), 60);
}

function closeLogin() {
  $("loginScreen").hidden = true;
  document.body.classList.remove("logged-out");
  window.LoginBackground && window.LoginBackground.stop();
}

function showLoggedOut() {
  clearInterval(state.pollTimer);
  state.pollTimer = null;
  state.data = null;
  $("loginBtn").hidden = false;
  $("signout").hidden = true;
  $("profileBtn").hidden = true;
  setLoading(false);
  openLogin();
}

function showLoggedIn(email) {
  $("loginBtn").hidden = true;
  $("signout").hidden = false;
  $("signout").title = "Logged in as " + email;
  $("profileBtn").hidden = false;
  $("profileBtn").title = "Your profile · " + email;
  $("profileAvatar").textContent = initials(email);
}

$("loginBtn").addEventListener("click", openLogin);
$("pwToggle").addEventListener("click", () => {
  const input = $("loginPassword");
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  $("pwToggle").textContent = show ? "HIDE" : "SHOW";
  $("pwToggle").setAttribute("aria-label", show ? "Hide password" : "Show password");
});

$("loginForm").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const email = $("loginEmail").value.trim();
  const appPassword = $("loginPassword").value;
  const error = $("loginError");
  if (!email || !appPassword) {
    error.textContent = "Enter your Gmail address and app password.";
    error.hidden = false;
    return;
  }
  const submit = $("loginSubmit");
  submit.disabled = true;
  submit.classList.add("busy");
  submit.querySelector(".btn-label").textContent = "CHECKING WITH GMAIL";
  submit.querySelector(".btn-arrow").textContent = "◌";
  error.hidden = true;
  try {
    const res = await fetch("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, app_password: appPassword }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      error.textContent = body.error || "Login failed.";
      error.hidden = false;
      return;
    }
    $("loginPassword").value = "";
    closeLogin();
    showLoggedIn(body.email);
    setLoading(true, "Connecting to Gmail…");
    await loadData();
  } catch (e) {
    error.textContent = "Could not reach the server.";
    error.hidden = false;
  } finally {
    submit.disabled = false;
    submit.classList.remove("busy");
    submit.querySelector(".btn-label").textContent = "OPEN TERMINAL";
    submit.querySelector(".btn-arrow").textContent = "→";
  }
});

$("signout").addEventListener("click", async () => {
  await fetch("/auth/logout", { method: "POST" });
  showLoggedOut();
});

const granLabel = () => CHANGE_LABELS[state.gran] || "PoP";
const granChange = (c) => {
  const series = c.series[state.gran] || c.series.day;
  return series ? series.change : null;
};
// Merchants with spend in range, biggest first ("All" is shown on the profile page).
const merchantNames = () =>
  state.data.order.filter((n) => n !== "All" && state.data.categories[n] && state.data.categories[n].orders > 0)
    .sort((a, b) => state.data.categories[b].total - state.data.categories[a].total);

function sparkline(values, color) {
  const w = 72, h = 24, pad = 2;
  if (!values || !values.length) return "";
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => {
    const x = pad + (i / Math.max(1, values.length - 1)) * (w - pad * 2);
    const y = h - pad - ((v - min) / span) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline points="${pts.join(" ")}" fill="none" stroke="${color}" stroke-width="1.4" stroke-linejoin="round" stroke-linecap="round" opacity="0.95"/></svg>`;
}

function renderTicker() {
  const cats = state.data.order.filter((n) => n !== "All" && state.data.categories[n].orders > 0);
  const item = (n) => {
    const c = state.data.categories[n];
    const ch = granChange(c);
    return `<span class="tick"><b style="color:${catColor(c.color)}">${c.symbol}</b><span class="tval">${money(c.total)}</span><span class="${cls(ch)}">${pct(ch)}</span></span>`;
  };
  const half = cats.map(item).join("");
  $("ticker").innerHTML = half + half;
}

function renderWatch() {
  const row = (name) => {
    const c = state.data.categories[name];
    const label = name;
    const ch = granChange(c);
    return `<div class="wrow ${name === state.selected ? "active" : ""}" data-cat="${esc(name)}">
      <div class="wleft">
        <div class="wtop"><span class="wsym" style="color:${catColor(c.color)}">${c.symbol}</span></div>
        <div class="wname">${esc(label)}</div>
        <div class="wsub">${c.orders} orders · ${c.share}%</div>
      </div>
      <div class="wspark">${sparkline(c.sparkline, catColor(c.color))}</div>
      <div class="wright">
        <div class="wtotal">${money(c.total)}</div>
        <div class="wdelta ${cls(ch)}">${pct(ch)} <span class="wgran">${granLabel()}</span></div>
      </div>
    </div>`;
  };

  let html = "";
  for (const section of state.data.sections || []) {
    html += `<div class="wsec"><span>${esc(section.name)}</span><span>${money(section.total)}</span></div>`;
    for (const name of section.categories) {
      if (state.data.categories[name]) html += row(name);
    }
  }
  $("watchRows").innerHTML = html;
  $("wlMeta").textContent = state.data.meta.orders + " txns";
  document.querySelectorAll(".wrow").forEach((el) =>
    el.addEventListener("click", () => selectCategory(el.dataset.cat))
  );
}

function renderChartStats(c) {
  const ch = granChange(c);
  const chips = [
    ["SPEND", money(c.total), ""],
    [`CHANGE · ${granLabel()}`, pct(ch), cls(ch)],
    ["ORDERS", c.orders, ""],
    ["AVG ORDER", money2(c.avg), ""],
  ];
  $("chartStats").innerHTML = chips
    .map(([k, v, cl]) => `<div class="chip"><span class="k">${k}</span><span class="v ${cl}">${v}</span></div>`)
    .join("");
}

function renderStats(c) {
  const ch = granChange(c);
  const rows = [
    ["Total spend", money(c.total), ""],
    ["Orders", c.orders, ""],
    ["Avg order", money2(c.avg), ""],
    ["Biggest order", money2(c.max_order), ""],
    ["Wallet share", c.share + "%", ""],
    [`Change (${granLabel()})`, pct(ch), cls(ch)],
  ];
  $("statsList").innerHTML = rows
    .map(([k, v, cl]) => `<div class="stat"><span class="k">${k}</span><span class="v ${cl}">${v}</span></div>`)
    .join("");
}

function renderTx(c) {
  if (!c.transactions.length) {
    $("txList").innerHTML = '<div class="empty-tip">No transactions in range.</div>';
    return;
  }
  $("txList").innerHTML = c.transactions
    .slice(0, 40)
    .map(
      (t) => `<div class="tx">
        <div class="tx-l">
          <div class="tx-mer">${esc(t.merchant || "Unknown")}${t.platform && t.platform !== t.merchant ? ` <span class="tx-plat">· ${esc(t.platform)}</span>` : ""}</div>
          <div class="tx-sub" title="${esc(itemsText(t))}">${esc(itemsText(t) || t.subject || t.order_id || "")}</div>
          <div class="tx-date">${esc(t.date)}${t.source === "invoice_pdf" ? " · from invoice PDF" : ""}</div>
        </div>
        <div class="tx-amt">${money2(t.amount)}</div>
      </div>`
    )
    .join("");
}

function renderMainChart(c) {
  const series = c.series[state.gran] || c.series.day;
  Charts.spendLine("main", $("mainChart"), series.line, catColor(c.color), state.gran, 392, true);
}

function renderVolume(c) {
  const series = c.series[state.gran] || c.series.day;
  Charts.volume("volume", $("volumeChart"), series.volume, catColor(c.color), 190);
}

function selectCategory(name) {
  if (!state.data.categories[name]) return;
  state.selected = name;
  const c = state.data.categories[name];
  document.querySelectorAll(".wrow").forEach((el) => el.classList.toggle("active", el.dataset.cat === name));
  $("symBadge").textContent = c.symbol;
  $("symBadge").style.color = catColor(c.color);
  $("symBadge").style.borderColor = catColor(c.color) + "66";
  $("symName").textContent = name;
  $("symSub").textContent = `${c.orders} orders · ${c.share}% of wallet · ${c.section || ""}`.replace(/ · $/, "");
  $("statsTag").textContent = c.symbol;
  renderChartStats(c);
  renderStats(c);
  renderMainChart(c);
  renderVolume(c);
  renderTx(c);
}

function renderAll(data) {
  state.data = data;
  state.sync = data.sync || state.sync;
  renderUpdated(data.meta.generated);
  const names = merchantNames();
  if (!names.includes(state.selected)) state.selected = names[0] || null;
  renderTicker();
  renderWatch();
  if (state.selected) selectCategory(state.selected);
  else showEmpty();
}

function showEmpty() {
  $("symName").textContent = "No merchants in this range";
  $("symSub").textContent = "Try a longer range";
  $("chartStats").innerHTML = "";
  $("statsList").innerHTML = "";
  $("txList").innerHTML = '<div class="empty-tip">No transactions in range.</div>';
  Charts.spendLine("main", $("mainChart"), [], catColor("#f0b90b"), state.gran, 392);
  Charts.volume("volume", $("volumeChart"), [], catColor("#f0b90b"), 190);
}

function renderUpdated(generated) {
  const sync = state.sync || {};
  let tail = "";
  if (sync.done) tail = " · LIVE";
  else if (sync.percent !== undefined) tail = ` · SYNC ${sync.percent}%`;
  $("updated").textContent = "UPDATED " + (generated || "—") + tail;
  $("updated").classList.toggle("is-live", !!sync.done);
  $("updated").title = sync.done
    ? "All emails read. New mail is checked automatically every minute."
    : `Reading your mailbox in batches in the background (${(sync.emails_read || 0).toLocaleString("en-IN")} emails checked so far). Charts update as it goes.`;
}

function setLoading(show, text, isError) {
  const overlay = $("loading");
  overlay.classList.toggle("hidden", !show);
  if (text) $("loadText").textContent = text;
  $("retry").style.display = isError ? "inline-block" : "none";
  overlay.querySelector(".spinner").style.display = isError ? "none" : "block";
}

async function loadData() {
  try {
    const res = await fetch("/api/data?days=" + state.days);
    if (res.status === 202) { startPolling(); return; }
    const data = await res.json();
    if (data.status === "scanning") { startPolling(); return; }
    renderAll(data);
    setLoading(false);
  } catch (err) {
    setLoading(true, "Could not reach the server. " + err.message, true);
  }
}

function startPolling() {
  clearInterval(state.pollTimer);
  const knownGen = state.data ? state.data.meta.generated : null;
  setLoading(true, "Scanning your Gmail invoices…");
  state.pollTimer = setInterval(async () => {
    try {
      const s = await (await fetch("/api/status")).json();
      if (s.progress) setLoading(true, s.progress);
      if (s.status === "ready" && s.generated && s.generated !== knownGen) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        await loadData();
      } else if (s.status === "error") {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        setLoading(true, s.error || "Scan failed.", true);
      }
    } catch (e) {}
  }, 400);
}

document.querySelectorAll("#ranges button").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.days = parseInt(btn.dataset.days, 10);
    document.querySelectorAll("#ranges button").forEach((b) => b.classList.toggle("active", b === btn));
    setLoading(true, "Loading range…");
    loadData();
  });
});

document.querySelectorAll("#granularity button").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.gran = btn.dataset.gran;
    document.querySelectorAll("#granularity button").forEach((b) => b.classList.toggle("active", b === btn));
    if (state.data && state.selected) {
      const c = state.data.categories[state.selected];
      renderTicker();
      renderWatch();
      renderChartStats(c);
      renderStats(c);
      renderMainChart(c);
      renderVolume(c);
    }
  });
});

// Refresh: ask the background scheduler to check new mail now and wait only for that.
// Shift-click restarts the full mailbox crawl (it runs in the background).
$("refresh").addEventListener("click", async (ev) => {
  const url = ev.shiftKey ? "/api/refresh?full=1" : "/api/refresh";
  const btn = $("refresh");
  btn.disabled = true;
  btn.classList.add("spinning");
  btn.setAttribute("aria-label", "Checking new emails");
  let seq = null;
  try {
    seq = (await (await fetch(url, { method: "POST" })).json()).seq;
  } catch (e) {}
  const started = Date.now();
  while (seq !== null && Date.now() - started < 20000) {
    try {
      const s = await (await fetch("/api/status")).json();
      state.sync = s.sync || state.sync;
      if (s.refresh_done >= seq) break;
    } catch (e) {}
    await new Promise((r) => setTimeout(r, 250));
  }
  await loadData();
  btn.disabled = false;
  btn.classList.remove("spinning");
  btn.setAttribute("aria-label", "Refresh");
});

// Background sync: pick up new batches without any clicks.
setInterval(async () => {
  if (state.pollTimer || !state.data) return;
  try {
    const s = await (await fetch("/api/status")).json();
    state.sync = s.sync || state.sync;
    if (s.generated && s.generated !== state.data.meta.generated) await loadData();
    else renderUpdated(state.data.meta.generated);
  } catch (e) {}
}, 8000);

$("retry").addEventListener("click", async () => {
  await fetch("/api/refresh", { method: "POST" }).catch(() => {});
  startPolling();
});

setupTheme(() => { if (state.data) renderAll(state.data); });
startClock();

const initialGran = new URLSearchParams(location.search).get("gran");
if (initialGran && ["day", "week", "month", "year"].includes(initialGran)) {
  state.gran = initialGran;
  document.querySelectorAll("#granularity button").forEach((b) =>
    b.classList.toggle("active", b.dataset.gran === initialGran)
  );
}

(async function boot() {
  try {
    const res = await fetch("/api/me");
    if (!res.ok) return;           // 401 already showed the login form
    showLoggedIn((await res.json()).email);
    await loadData();
  } catch (e) {
    setLoading(true, "Could not reach the server.", true);
  }
})();
