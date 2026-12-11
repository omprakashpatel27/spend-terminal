// Shared by the terminal (app.js) and the profile page (profile.js):
// formatting, theme, clock and ApexCharts builders.

const $ = (id) => document.getElementById(id);

// ---------- formatting ----------
const isLight = () => document.documentElement.dataset.theme === "light";
const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
function shadeColor(hex, factor) {
  if (!/^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(hex || "")) return hex;
  const full = hex.length === 4 ? hex.slice(1).split("").map((c) => c + c).join("") : hex.slice(1);
  const n = parseInt(full, 16);
  const parts = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) =>
    Math.max(0, Math.min(255, Math.round(v * factor)))
  );
  return "#" + parts.map((v) => v.toString(16).padStart(2, "0")).join("");
}
const catColor = (hex) => (isLight() ? shadeColor(hex, 0.72) : hex);
const nf0 = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const nf2 = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const money = (n) => "₹" + nf0.format(Math.round(n || 0));
const money2 = (n) => "₹" + nf2.format(n || 0);
const CHANGE_LABELS = { day: "DoD", week: "WoW", month: "MoM", year: "YoY" };

function compact(n) {
  const v = Math.abs(n);
  if (v >= 1e7) return "₹" + (n / 1e7).toFixed(2) + "Cr";
  if (v >= 1e5) return "₹" + (n / 1e5).toFixed(1) + "L";
  if (v >= 1e3) return "₹" + (n / 1e3).toFixed(0) + "k";
  return "₹" + Math.round(n);
}
function pct(d) {
  return d === null || d === undefined ? "—" : (d > 0 ? "+" : "") + d.toFixed(1) + "%";
}
function cls(d) {
  return d === null || d === undefined ? "flat" : d > 0 ? "up" : d < 0 ? "down" : "flat";
}
function esc(s) {
  return String(s === 0 ? "0" : s || "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function initials(email) {
  const local = String(email || "").split("@")[0].replace(/[^a-z0-9]/gi, " ").trim();
  const parts = local.split(/\s+/).filter(Boolean);
  const letters = parts.length > 1 ? parts[0][0] + parts[1][0] : local.slice(0, 2);
  return (letters || "?").toUpperCase();
}
function itemsText(t) {
  return (t.items || []).map((i) => (i.qty && i.qty !== 1 ? `${i.qty} × ` : "") + i.name).join(", ");
}
function prettyDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso.replace(" ", "T"));
  return isNaN(d) ? iso : d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

// ---------- theme + clock ----------
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const btn = $("themeToggle");
  if (btn) {
    const label = theme === "light" ? "Switch to dark mode" : "Switch to light mode";
    btn.title = label;
    btn.setAttribute("aria-label", label);
  }
}
function setupTheme(onChange) {
  const fromUrl = new URLSearchParams(location.search).get("theme");
  applyTheme(["light", "dark"].includes(fromUrl) ? fromUrl : isLight() ? "light" : "dark");
  const btn = $("themeToggle");
  if (!btn) return;
  btn.addEventListener("click", () => {
    const next = isLight() ? "dark" : "light";
    applyTheme(next);
    try { localStorage.setItem("spend-theme", next); } catch (e) {}
    if (onChange) onChange();
  });
}
function startClock() {
  const tick = () => { if ($("clock")) $("clock").textContent = new Date().toLocaleTimeString("en-GB"); };
  tick();
  setInterval(tick, 1000);
}

// ---------- charts ----------
const MONO = "SF Mono, Menlo, monospace";
const Charts = {
  _live: {},
  _theme() {
    return { muted: cssVar("--chart-muted"), dim: cssVar("--chart-dim"), grid: cssVar("--chart-grid"),
             tooltip: isLight() ? "light" : "dark" };
  },
  _axis(dim, size) {
    return { style: { colors: dim, fontSize: size || "10px", fontFamily: MONO } };
  },
  draw(key, el, options) {
    if (this._live[key]) { try { this._live[key].destroy(); } catch (e) {} }
    el.innerHTML = "";
    this._live[key] = new ApexCharts(el, options);
    this._live[key].render();
  },

  // Spend over time, with a period-over-period change in the tooltip.
  spendLine(key, el, points, color, gran, height, area) {
    const t = this._theme();
    const changes = points.map((d) => d.change);
    this.draw(key, el, {
      chart: { type: area ? "area" : "line", height, background: "transparent", foreColor: t.muted,
               toolbar: { show: false }, zoom: { enabled: false }, animations: { enabled: false } },
      series: [{ name: "Spend", data: points.map((d) => ({ x: d.x, y: d.y })) }],
      colors: [color],
      stroke: { curve: "straight", width: 2 },
      fill: area ? { type: "gradient", gradient: { shadeIntensity: 1, opacityFrom: 0.38, opacityTo: 0.02, stops: [0, 95] } } : { type: "solid" },
      dataLabels: { enabled: false },
      markers: { size: 0, hover: { size: 4 } },
      grid: { borderColor: t.grid, strokeDashArray: 3, padding: { left: 8, right: 8 } },
      xaxis: { type: "datetime", labels: Object.assign(this._axis(t.dim), { datetimeUTC: false }),
               axisBorder: { show: false }, axisTicks: { show: false } },
      yaxis: { labels: Object.assign(this._axis(t.dim), { formatter: (v) => compact(v) }) },
      tooltip: {
        theme: t.tooltip,
        custom: ({ series, seriesIndex, dataPointIndex }) => {
          const p = points[dataPointIndex] || {};
          const ch = changes[dataPointIndex];
          const day = p.x ? new Date(p.x).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "";
          const chColor = ch === null || ch === undefined ? "var(--chart-muted)" : ch >= 0 ? "var(--pos)" : "var(--neg)";
          return `<div class="tt"><div class="tt-h">${day}</div>
            <div class="tt-r"><span>Spend</span><b>${money2(series[seriesIndex][dataPointIndex])}</b></div>
            <div class="tt-r"><span>Orders</span><b>${p.orders || 0}</b></div>
            <div class="tt-r"><span>${CHANGE_LABELS[gran] || "PoP"} change</span><b style="color:${chColor}">${pct(ch)}</b></div></div>`;
        },
      },
      noData: { text: "No data in range", style: { color: t.dim } },
    });
  },

  // Simple bar chart over categories (years, weekdays, hours, months).
  bars(key, el, labels, values, color, height, opts) {
    const t = this._theme();
    opts = opts || {};
    this.draw(key, el, {
      chart: { type: "bar", height, background: "transparent", foreColor: t.muted, toolbar: { show: false },
               animations: { enabled: true, speed: 500 } },
      series: [{ name: opts.name || "Spend", data: values }],
      colors: [color],
      fill: { type: "gradient", gradient: { shade: "dark", type: "vertical", shadeIntensity: 0.3, opacityFrom: 1, opacityTo: 0.55 } },
      plotOptions: { bar: { columnWidth: opts.width || "58%", borderRadius: 3, distributed: false } },
      dataLabels: { enabled: false },
      grid: { borderColor: t.grid, strokeDashArray: 3, padding: { left: 6, right: 6 } },
      xaxis: { categories: labels, labels: this._axis(t.dim, "9px"), axisBorder: { show: false }, axisTicks: { show: false } },
      yaxis: { labels: Object.assign(this._axis(t.dim, "9px"), { formatter: opts.count ? (v) => Math.round(v) : (v) => compact(v) }) },
      tooltip: { theme: t.tooltip, y: { formatter: opts.count ? (v) => v + " orders" : (v) => money2(v) } },
      noData: { text: "No data", style: { color: t.dim } },
    });
  },

  // Orders per period (datetime axis).
  volume(key, el, points, color, height) {
    const t = this._theme();
    this.draw(key, el, {
      chart: { type: "bar", height, background: "transparent", foreColor: t.muted, toolbar: { show: false }, animations: { enabled: false } },
      series: [{ name: "Orders", data: points.map((d) => ({ x: d.x, y: d.y })) }],
      colors: [color],
      plotOptions: { bar: { columnWidth: "55%", borderRadius: 1 } },
      dataLabels: { enabled: false },
      grid: { borderColor: t.grid, strokeDashArray: 3, padding: { left: 6, right: 6 } },
      xaxis: { type: "datetime", labels: Object.assign(this._axis(t.dim, "9px"), { datetimeUTC: false }),
               axisBorder: { show: false }, axisTicks: { show: false } },
      yaxis: { labels: Object.assign(this._axis(t.dim, "9px"), { formatter: (v) => Math.round(v) }), forceNiceScale: true, decimalsInFloat: 0 },
      tooltip: { theme: t.tooltip, x: { format: "dd MMM yyyy" }, y: { formatter: (v) => v + " orders" } },
      noData: { text: "No orders", style: { color: t.dim } },
    });
  },

  donut(key, el, items, height) {
    const t = this._theme();
    const total = items.reduce((s, x) => s + x.total, 0);
    this.draw(key, el, {
      chart: { type: "donut", height, background: "transparent", foreColor: t.muted, animations: { enabled: true, speed: 600 } },
      series: items.map((x) => x.total),
      labels: items.map((x) => x.name),
      colors: items.map((x) => catColor(x.color)),
      stroke: { colors: [cssVar("--chart-stroke")], width: 3 },
      dataLabels: { enabled: false },
      legend: { show: false },
      plotOptions: { pie: { expandOnClick: false, donut: { size: "72%", labels: {
        show: true,
        name: { show: true, fontSize: "11px", fontFamily: MONO, color: t.muted, offsetY: -4 },
        value: { show: true, fontSize: "20px", fontWeight: 800, color: cssVar("--text"), offsetY: 6, formatter: (v) => compact(+v) },
        total: { show: true, label: "TOTAL", fontSize: "10px", fontFamily: MONO, color: t.dim, formatter: () => compact(total) },
      } } } },
      tooltip: { theme: t.tooltip, y: { formatter: (v) => money(v) + " · " + ((v / (total || 1)) * 100).toFixed(1) + "%" } },
      noData: { text: "No data", style: { color: t.dim } },
    });
  },

  stackedMonthly(key, el, monthly, height) {
    const t = this._theme();
    const names = Object.keys(monthly.series);
    this.draw(key, el, {
      chart: { type: "bar", height, stacked: true, background: "transparent", foreColor: t.muted, toolbar: { show: false }, animations: { enabled: false } },
      series: names.map((name) => ({ name, data: monthly.series[name] })),
      colors: names.map((n) => catColor((monthly.colors && monthly.colors[n]) || "#94a3b8")),
      plotOptions: { bar: { columnWidth: "52%", borderRadius: 2 } },
      dataLabels: { enabled: false },
      grid: { borderColor: t.grid, strokeDashArray: 3, padding: { left: 8, right: 8 } },
      xaxis: { categories: monthly.months, labels: this._axis(t.dim, "9px"), axisBorder: { show: false }, axisTicks: { show: false } },
      yaxis: { labels: Object.assign(this._axis(t.dim, "9px"), { formatter: (v) => compact(v) }) },
      legend: { show: true, position: "top", horizontalAlign: "right", fontSize: "10px", fontFamily: MONO,
                labels: { colors: t.muted }, markers: { size: 5 }, itemMargin: { horizontal: 8 } },
      tooltip: { theme: t.tooltip, y: { formatter: (v) => money2(v) } },
      noData: { text: "No monthly data", style: { color: t.dim } },
    });
  },
};
