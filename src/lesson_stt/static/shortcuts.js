"use strict";
// Keyboard shortcuts. Each has a name, its usual keys, and what it does: the id of the button it presses, or a function.
// Keys are kept by their place on the keyboard (KeyK), so they work while typing Korean too.
const SHORTCUTS = {
  home: ["Home", "Alt+KeyH", "home-button"],
  search: ["Search all lessons", "Ctrl+KeyK", () => enter("search")],
  find: ["Find in this lesson", "Ctrl+KeyF", () => enter("find")],
  add: ["Paste a YouTube link", "Alt+KeyA", () => enter("url")],
  list: ["Show or hide the lesson list", "Ctrl+KeyB", "sidebar"],
  settings: ["Open or close Settings", "Ctrl+Comma", "open-settings"],
  play: ["Play or pause the video", "Alt+KeyK", () => onPlayer((p) => p.getPlayerState() === 1 ? p.pauseVideo() : p.playVideo())],
  back: ["Back 5 seconds", "Alt+KeyJ", () => onPlayer((p) => p.seekTo(Math.max(0, p.getCurrentTime() - 5), true))],
  forward: ["Forward 5 seconds", "Alt+KeyL", () => onPlayer((p) => p.seekTo(p.getCurrentTime() + 5, true))],
  recognize: ["Recognize speech", "Alt+KeyR", "recognize"],
  check: ["Check unclear lines", "Alt+KeyU", "check"],
  correct: ["Correct by ear", "Alt+KeyC", "correct"],
  readable: ["Make a readable version", "Alt+KeyM", "polish"],
  refine: ["Refine the Markdown text", "Alt+KeyE", "refine"],
  smooth: ["Smooth text on or off", "Alt+KeyS", "smooth"],
  outline: ["Show or hide the outline", "Alt+KeyO", "show-outline"],
  bookmark: ["Bookmark this lesson", "Alt+KeyB", "star"],
  save: ["Save as Markdown", "Ctrl+KeyS", "save-md"],
};
// Taken by typing, by correcting, or by the browser itself, which doesn't pass some of these on.
const RESERVED = ["Ctrl+KeyA", "Ctrl+KeyC", "Ctrl+KeyV", "Ctrl+KeyX", "Ctrl+KeyY", "Ctrl+KeyZ", "Ctrl+Shift+KeyZ", "Ctrl+KeyN", "Ctrl+KeyT", "Ctrl+KeyW", "Ctrl+KeyQ",
  "Ctrl+Shift+KeyN", "Ctrl+Shift+KeyT", "Ctrl+Shift+KeyW", "Ctrl+Shift+KeyQ", "Ctrl+Tab", "Ctrl+Shift+Tab", "Alt+Tab", "Alt+Shift+Tab", "Alt+F4", "Alt+Enter", "Alt+ArrowUp", "Alt+ArrowDown", "Alt+ArrowLeft", "Alt+ArrowRight"];
const SIGNS = { Comma: ",", Period: ".", Slash: "/", Backslash: "\\", Semicolon: ";", Quote: "'", BracketLeft: "[", BracketRight: "]", Minus: "-", Equal: "=", Backquote: "`",
  ArrowUp: "↑", ArrowDown: "↓", ArrowLeft: "←", ArrowRight: "→" };

const visible = (id) => { const at = document.getElementById(id); return at?.getClientRects().length && !at.disabled ? at : null; };
function enter(id) {
  const box = visible(id);
  box?.focus();
  box?.select();
  return !!box;
}
function onPlayer(act) {
  const ready = !!state.player?.getPlayerState && !!visible("video");
  if (ready) { state.touched = 0; act(state.player); }
  return ready;
}

function savedKeys() { // only what the user changed; "" is a shortcut that was removed
  try { return Object.fromEntries(Object.entries(JSON.parse(localStorage.getItem("shortcuts")) ?? {}).filter(([name, keys]) => name in SHORTCUTS && typeof keys === "string")); } catch { return {}; }
}
const keysOf = (name) => savedKeys()[name] ?? SHORTCUTS[name][1];
const keysText = (keys) => keys.split("+").map((k) => SIGNS[k] ?? k.replace(/^(Key|Digit)/, "")).join("+");
const pressed = (e) => [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.code].filter(Boolean).join("+");

function setTitle(button, text) { // the explanation on hover ends with the shortcut
  const name = Object.keys(SHORTCUTS).find((n) => SHORTCUTS[n][2] === button.id), keys = name && keysOf(name);
  button.dataset.about = text;
  button.title = keys ? `${text} (${keysText(keys)})` : text;
}
function showKeys() {
  for (const [name, [, , does]] of Object.entries(SHORTCUTS)) {
    const about = document.getElementById(typeof does === "string" ? does : { search: "search-box", find: "find-box", add: "url-box" }[name]);
    if (about?.title) {
      const text = about.dataset.about ?? about.title;
      about.dataset.about = text;
      about.title = keysOf(name) ? `${text} (${keysText(keysOf(name))})` : text;
    }
  }
  document.getElementById("keys-list").replaceChildren(...Object.entries(SHORTCUTS).map(([name, [text]]) => {
    const button = make("button", { type: "button", className: "keys", textContent: keysOf(name) ? keysText(keysOf(name)) : "None", onclick: () => record(name, button) });
    button.setAttribute("aria-label", `${text}: ${button.textContent}. Change`);
    button.dataset.name = name;
    return make("div", {}, make("span", { textContent: text }), button);
  }));
}
function tell(text) { document.getElementById("keys-text").textContent = text; }
function record(name, button) {
  const [text] = SHORTCUTS[name];
  let done = false;
  const finish = (message, keys) => {
    if (done) return;
    done = true;
    if (keys !== undefined) {
      const saved = { ...savedKeys(), [name]: keys };
      if (keys === SHORTCUTS[name][1]) delete saved[name];
      localStorage.setItem("shortcuts", JSON.stringify(saved));
    }
    showKeys();
    tell(message);
    return document.querySelector(`#keys-list [data-name="${name}"]`);
  };
  button.textContent = "Press keys…";
  button.classList.add("recording");
  tell(`Press the new keys for “${text}”. Backspace removes the shortcut, Esc keeps it as it is.`);
  button.onblur = () => finish("");
  button.onclick = null;
  button.onkeydown = (e) => {
    if (e.key === "Tab" && !e.ctrlKey && !e.altKey) return; // moves on, which cancels
    e.preventDefault();
    e.stopPropagation();
    if (["Control", "Alt", "Shift", "Meta", "AltGraph"].includes(e.key)) return;
    if (e.key === "Escape") return finish("")?.focus();
    if (e.key === "Backspace" || e.key === "Delete") return finish(`“${text}” has no shortcut now.`, "")?.focus();
    const keys = pressed(e), other = Object.keys(SHORTCUTS).find((n) => n !== name && keysOf(n) === keys);
    if (e.metaKey || !e.code || !(e.ctrlKey || e.altKey || /^F\d+$/.test(e.code))) return tell("Use Ctrl or Alt with another key, or a key from F1 to F12.");
    if (RESERVED.includes(keys)) return tell(`${keysText(keys)} is already used for typing, for correcting or by your system. Press others.`);
    if (other) return tell(`${keysText(keys)} is already used for “${SHORTCUTS[other][0]}”. Press others.`);
    finish(`“${text}” is ${keysText(keys)} now.`, keys)?.focus();
  };
}
document.addEventListener("keydown", (e) => {
  if (e.defaultPrevented || e.isComposing || document.querySelector("dialog[open]")) return;
  const keys = pressed(e), name = !e.metaKey && e.code && Object.keys(SHORTCUTS).find((n) => keysOf(n) === keys);
  if (!name) return;
  const does = SHORTCUTS[name][2];
  if (typeof does === "string" && !visible(does)) return;
  if (e.repeat && !["back", "forward"].includes(name)) return e.preventDefault();
  if (typeof does === "string") document.getElementById(does).click();
  else if (!does()) return;
  e.preventDefault();
});
