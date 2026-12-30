"""The theme menu, the script and the colours are in three files that must agree."""
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "src/lesson_stt/static"
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
SIDES = {side: re.findall(r'"([\w-]+)"', names)
         for side, names in re.findall(r"^  (light|dark): \[(.*?)\]", (STATIC / "theme.js").read_text(encoding="utf-8"), re.M)}
NAMES = SIDES["light"] + SIDES["dark"]
BLOCKS = dict(re.findall(r':root\[data-theme="([\w-]+)"\] \{(.*?)\}', CSS, re.S))
DEFAULT = re.findall(r"--([\w-]+): light-dark\((#\w{6}), (#\w{6})\)", CSS)


def colours(theme: str) -> dict[str, str]:
    if theme in ("light", "dark"):
        return {name: light if theme == "light" else dark for name, light, dark in DEFAULT}
    return dict(re.findall(r"--([\w-]+): (#\w{6})", BLOCKS[theme]))


def contrast(a: str, b: str) -> float:
    def luminance(colour: str) -> float:
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    dark, light = sorted((luminance(a), luminance(b)))
    return (light + 0.05) / (dark + 0.05)


def test_menus_script_and_styles_have_the_same_themes():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for side, names in SIDES.items():
        menu = re.search(rf'<select id="theme-{side}".*?</select>', html, re.S)[0]
        assert re.findall(r'value="([\w-]+)"', menu) == names
        assert all(f"color-scheme: {side};" in BLOCKS[name] for name in names)
    assert set(BLOCKS) == set(NAMES)



@pytest.mark.parametrize("theme", NAMES)
def test_text_is_readable(theme):
    c = colours(theme)
    assert set(c) == {name for name, _, _ in DEFAULT}
    pairs = [("ink", "page"), ("ink", "side"), ("ink", "mark"), ("quiet", "page"), ("quiet", "side"),
             ("pen", "page"), ("pen", "side"), ("on-pen", "pen"), ("alert", "page")]
    low = {pair: round(contrast(c[pair[0]], c[pair[1]]), 2) for pair in pairs}
    assert not {pair: ratio for pair, ratio in low.items() if ratio < 4.5}


def test_settings_page_and_script_agree():
    script, html = (STATIC / "theme.js").read_text(encoding="utf-8"), (STATIC / "index.html").read_text(encoding="utf-8")
    names = re.findall(r'"([\w-]+)": \[', re.search(r"const UI = \{(.*?)\n\};", script, re.S)[1])
    assert len(names) == 11 and set(names) == set(re.findall(r'id="ui-([\w-]+)"', html)) - {"reset"}
    for name, allowed in re.findall(r'"([\w-]+)": \["[^"]*", \[("[^\]]+)\]\]', script):
        menu = re.search(rf'<select id="ui-{name}".*?</select>', html, re.S)
        assert not menu or re.findall(r'value="([^"]+)"', menu[0]) == re.findall(r'"([^"]+)"', allowed)


def test_every_icon_used_is_drawn():
    script, html = (STATIC / "app.js").read_text(encoding="utf-8"), (STATIC / "index.html").read_text(encoding="utf-8")
    labels = re.findall(r'label\("([\w-]+)", "(\w+)"', script)
    assert labels and all(re.search(rf'<button id="{id}"[^>]*><svg class="icon".*?<span>', html) for id, _ in labels)
    drawn = set(re.findall(r'<symbol id="i-(\w+)"', html))
    assert {icon for _, icon in labels} | set(re.findall(r'href="#i-(\w+)"', html)) <= drawn
    assert all(f'"{icon}"' in script or f'"#i-{icon}"' in html for icon in drawn)


def test_shortcuts_press_buttons_that_exist_and_differ():
    script, html = (STATIC / "shortcuts.js").read_text(encoding="utf-8"), (STATIC / "index.html").read_text(encoding="utf-8")
    table = re.search(r"const SHORTCUTS = \{(.*?)\n\};", script, re.S)[1]
    rows = re.findall(r'^  (\w+): \["([^"]+)", "([^"]+)", (.*)\],$', table, re.M)
    assert len(rows) == len(table.strip().splitlines())
    keys = [k for _, _, k, _ in rows]
    reserved = re.findall(r'"([^"]+)"', re.search(r"const RESERVED = \[(.*?)\];", script, re.S)[1])
    assert len(set(keys)) == len(keys) and not set(keys) & set(reserved)
    ids = re.findall(r'id="([\w-]+)"', html)
    assert all(target.strip('"') in ids for *_, target in rows if target.startswith('"'))


def test_buttons_without_words_are_named():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    only = re.findall(r'<button [^>]*class="[^"]*\bonly\b[^>]*>', html)
    assert len(only) >= 8 and all("aria-label=" in b and "title=" in b for b in only)
