"use strict";
// Groups of words that are shown in a colour of their own, in the transcript and in search results.
// They are painted over the text (CSS highlights), so the text itself and everything made from it stay as they are.
const KEYWORD_COLORS = ["#d6336c", "#1c7ed6", "#2b8a3e", "#e8590c", "#7048e8", "#0c8599", "#a07000", "#c2255c"];
function keywordPattern(text) { // the words are separated by commas or lines
  const words = [...new Set(text.normalize("NFC").split(/[,\n]/).map((w) => w.trim().replace(/\s+/g, " ")).filter(Boolean))].sort((a, b) => b.length - a.length);
  if (!words.length) return null;
  // One or two syllables only at the start of a word, so 로스 isn't found in 크로스, but 학습률 is in 차등학습률. Korean particles may follow; English words end where they end.
  return new RegExp(words.map((w) => (/^[가-힣]{1,2}(?![가-힣])/.test(w) ? "(?<![가-힣])" : /^[a-z0-9]/i.test(w) ? "(?<![A-Za-z0-9])" : "")
    + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ /g, "\\s*") + (/[a-z0-9]$/i.test(w) ? "(?![A-Za-z0-9])" : "")).join("|"), "giu");
}
function savedKeywords() {
  try {
    const groups = JSON.parse(localStorage.getItem("keywords"));
    return Array.isArray(groups) ? groups.map((g) => ({ name: String(g.name ?? ""), color: /^#[0-9a-f]{6}$/i.test(g.color) ? g.color : KEYWORD_COLORS[0], words: String(g.words ?? ""), on: g.on !== false })) : [];
  } catch { return []; }
}
if (typeof document !== "undefined") {
  let groups = savedKeywords(), waiting = false;
  const style = document.head.appendChild(document.createElement("style"));
  const list = document.getElementById("keywords-list"), places = ["lines", "preview", "results"].map((id) => document.getElementById(id));
  const painting = () => {
    waiting = false;
    const active = groups.map((g, i) => ({ i, pattern: g.on && keywordPattern(g.words), ranges: [], count: 0 }));
    for (const place of active.some((g) => g.pattern) ? places : []) {
      const texts = document.createTreeWalker(place, NodeFilter.SHOW_TEXT);
      for (let node; (node = texts.nextNode());) {
        if (!node.parentElement.closest('.text, [lang="ko"]') || node.parentElement.closest("button small, textarea")) continue;
        for (const g of active) {
          if (!g.pattern) continue;
          for (const m of node.data.matchAll(g.pattern)) {
            g.ranges.push(new StaticRange({ startContainer: node, startOffset: m.index, endContainer: node, endOffset: m.index + m[0].length }));
            if (place === places[0]) g.count++;
          }
        }
      }
    }
    for (const name of [...CSS.highlights.keys()]) if (name.startsWith("keyword-")) CSS.highlights.delete(name);
    for (const g of active) {
      const highlight = new Highlight(...[]);
      for (const range of g.ranges) highlight.add(range);
      highlight.priority = groups.length - g.i; // a word in two groups has the colour of the upper one
      if (g.ranges.length) CSS.highlights.set(`keyword-${g.i}`, highlight);
      const found = list.children[g.i]?.querySelector("output");
      if (found) found.textContent = !groups[g.i].on ? "Not shown" : !g.pattern ? "No words yet" : places[0].childElementCount ? `${g.count.toLocaleString("en")} in the open lesson` : "";
    }
  };
  const paint = () => { if (!waiting) { waiting = true; requestAnimationFrame(painting); } };
  const colors = () => { // as chosen, but dark enough on a light theme and light enough on a dark one
    const rule = (side, limit) => groups.map((g, i) => `:root:is(${THEMES[side].map((t) => `[data-theme="${t}"]`).join()}) ::highlight(keyword-${i}) { color: oklch(from ${g.color} ${limit} c h); }`);
    style.textContent = [...rule("light", "min(l, .49)"), ...rule("dark", "max(l, .76)")].join("\n");
  };
  const keep = () => { localStorage.setItem("keywords", JSON.stringify(groups)); colors(); paint(); };
  const draw = () => {
    list.replaceChildren(...groups.map((g, i) => {
      const change = (name, key = "value") => (e) => { g[name] = e.target[key]; keep(); }, called = g.name || `group ${i + 1}`;
      const remove = make("button", { type: "button", className: "only", title: "Remove this group", onclick: () => {
        if (g.words.trim() && !confirm(`Remove “${called}” and its words?`)) return;
        groups.splice(i, 1);
        keep();
        draw();
        document.getElementById("keywords-add").focus();
      } }, iconOf("remove"));
      const label = (input, text) => { input.setAttribute("aria-label", text); return input; };
      label(remove, `Remove ${called}`);
      return make("div", { className: "group" },
        label(make("input", { type: "color", value: g.color, title: "Colour", oninput: change("color") }), `Colour of ${called}`),
        label(make("input", { value: g.name, placeholder: "Name of the group", maxLength: 40, autocomplete: "off", oninput: change("name") }), "Name of the group"),
        make("label", {}, make("input", { type: "checkbox", checked: g.on, onchange: change("on", "checked") }), " Show"), remove,
        label(make("textarea", { value: g.words, rows: 2, placeholder: "Words, separated by commas: 신경망, LSTM, 학습률", spellcheck: false, lang: "ko", oninput: change("words") }), `Words of ${called}`),
        make("output"));
    }));
    paint();
  };
  document.getElementById("keywords-add").onclick = () => {
    const color = KEYWORD_COLORS.find((c) => !groups.some((g) => g.color === c)) ?? KEYWORD_COLORS[groups.length % KEYWORD_COLORS.length];
    groups.push({ name: "", color, words: "", on: true });
    keep();
    draw();
    list.lastElementChild.querySelector("input:not([type])").focus();
  };
  if (CSS.highlights) {
    for (const place of places) new MutationObserver(paint).observe(place, { childList: true, subtree: true, characterData: true });
    addEventListener("storage", (e) => { if (e.key === "keywords") { groups = savedKeywords(); colors(); draw(); } }); // another window changed it
    colors();
    draw();
  } else {
    document.getElementById("keywords-add").disabled = true;
    list.textContent = "This browser can't show words in colours. Use a newer Chrome, Edge or Firefox.";
  }
}
