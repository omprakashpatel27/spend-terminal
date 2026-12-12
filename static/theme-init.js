// Runs before the stylesheet so the page never flashes the wrong theme.
try {
  var t = localStorage.getItem("spend-theme");
  if (!t) t = window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  document.documentElement.dataset.theme = t;
} catch (e) {
  document.documentElement.dataset.theme = "dark";
}
