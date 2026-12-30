"use strict";
// The colours of each theme are in style.css. The Settings page in index.html lists the same names.
const THEMES = {
  light: ["light", "tokyo-night-light", "rose-pine-dawn"],
  dark: ["dark", "tokyo-night", "rose-pine", "rose-pine-moon"],
};
const systemDark = matchMedia("(prefers-color-scheme: dark)");
function savedThemes() {
  const get = (key, allowed) => { const value = localStorage.getItem(key); return allowed.includes(value) ? value : allowed[0]; };
  return { mode: get("theme-mode", ["system", "light", "dark"]), light: get("theme-light", THEMES.light), dark: get("theme-dark", THEMES.dark) };
}
function applyTheme() {
  const saved = savedThemes(), side = saved.mode === "system" ? (systemDark.matches ? "dark" : "light") : saved.mode;
  document.documentElement.dataset.theme = saved[side];
}

// The other settings of the Settings page: the default, and the values allowed (a range, a list, or any text).
const UI = {
  "font": ["", null], "size": ["16", [12, 20]], "text-font": ["", null], "text-size": ["16", [12, 28]], "text-gap": ["1.55", ["1.35", "1.55", "1.8"]],
  "space": ["tight", ["tight", "roomy"]], "text-width": ["full", ["full", "narrow"]], "beside": ["34", [20, 60]],
  "sidebar": ["on", ["on", "off"]], "video": ["on", ["on", "off"]], "follow": ["on", ["on", "off"]],
};
function ui(name) {
  const value = localStorage.getItem(`ui-${name}`), [normal, allowed] = UI[name];
  if (value === null) return normal;
  if (!allowed) return value;
  return (typeof allowed[0] === "number" ? value !== "" && value >= allowed[0] && value <= allowed[1] : allowed.includes(value)) ? value : normal;
}
function applyUi() {
  const root = document.documentElement, font = (name) => ui(name) && `"${ui(name).replace(/["\\\n]/g, "")}", `;
  const base = `"Noto Sans CJK KR", "Noto Sans KR", sans-serif`;
  root.style.setProperty("--font", font("font") + base);
  root.style.setProperty("--text-font", (font("text-font") || font("font")) + base);
  root.style.setProperty("--size", `${ui("size")}px`);
  root.style.setProperty("--text-size", `${ui("text-size")}px`);
  root.style.setProperty("--text-gap", ui("text-gap"));
  root.style.setProperty("--beside", `${ui("beside")}%`);
  for (const name of ["space", "text-width", "sidebar"]) root.setAttribute(`data-${name}`, ui(name));
}
function showUi() {
  for (const name of Object.keys(UI)) {
    const input = document.getElementById(`ui-${name}`), value = ui(name);
    if (input.type === "checkbox") { input.checked = value === "on"; continue; }
    if (input.tagName === "SELECT" && ![...input.options].some((o) => o.value === value)) input.add(new Option(value)); // a font that isn't listed yet
    input.value = value;
    if (input.type === "range") input.nextElementSibling.textContent = value + (name === "beside" ? "%" : " px");
  }
}
function showThemes() {
  for (const [name, value] of Object.entries(savedThemes())) document.getElementById(`theme-${name}`).value = value;
}
// Older versions saved one theme for everything, under "theme".
const older = localStorage.getItem("theme");
for (const side of ["light", "dark"]) if (THEMES[side].includes(older)) {
  localStorage.setItem("theme-mode", side);
  localStorage.setItem(`theme-${side}`, older);
}
localStorage.removeItem("theme");
applyTheme();
applyUi();
systemDark.addEventListener("change", applyTheme);
addEventListener("storage", () => { applyTheme(); showThemes(); applyUi(); showUi(); }); // another window changed it
