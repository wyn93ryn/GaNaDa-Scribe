import json
import sqlite3
import sys
import threading

import pytest

from lesson_stt import assistant
from lesson_stt.assistant import Checker, ask, find_fixes, suggest_terms
from lesson_stt.store import Fix, Store
from lesson_stt.types import LessonError, Segment, VideoInfo

V = "aaaaaaaaaaa"
BAD = "전의학습과 가중칙을 배웁니다."


def fix(line, wrong, right, source="https://ko.wikipedia.org/wiki/x"):
    return {"line": line, "wrong": wrong, "right": right, "reason": "Term.", "source": source}


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "l.db")
    s.add_lesson(VideoInfo(V, "딥러닝", 60))
    r = s.add_ranges(V, 0, 60)[0]
    for i, (text, sure) in enumerate([("하나", -0.1), ("둘", -0.1), (BAD, -2.0), ("넷", -0.1), ("다섯", -0.1)]):
        s.append(r.id, Segment(i * 10, i * 10 + 10, text, sure))
    return s


def run(checker):
    checker.start(V)
    checker._thread.join(5)
    return checker.state(V)


def test_only_unclear_lines_and_their_neighbours_are_sent(store):
    sent = []
    run(Checker(store, lambda i, data, *a: sent.append(data) or {"fixes": []}))
    assert [(x["text"], x["unclear"]) for x in sent[0]["lines"]] == [("둘", False), (BAD, True), ("넷", False)]


def test_invented_answers_are_dropped(store):
    lines = store.lines(V)
    answers = [fix(2, "전의학습", "전이학습", "javascript:alert(1)"), fix(2, "없는말", "x"), fix(99, "하나", "x"),
               fix(-3, "전의학습", "x"), fix(1, "둘", "x"), fix(2, "전의학습", " "), fix(2, "전의학습", "전의학습")]
    out = find_fixes("딥러닝", lines, [lines[2]], ask=lambda *a: {"fixes": answers})
    assert [(f.wrong, f.right, f.source) for f in out] == [("전의학습", "전이학습", "")]


def test_two_fixes_in_one_line_both_apply(store):
    run(Checker(store, lambda *a: {"fixes": [fix(2, "전의학습", "전이학습"), fix(2, "가중칙을", "가중치를")]}))
    assert store.lines(V)[2].text == BAD  # nothing changes until accepted
    for f in store.fixes(V):
        store.settle(V, [f.id], True)
    line = store.lines(V)[2]
    assert (line.text, line.unclear, store.fixes(V)) == ("전이학습과 가중치를 배웁니다.", False, [])


def test_rejecting_keeps_the_text(store):
    run(Checker(store, lambda *a: {"fixes": [fix(2, "전의학습", "전이학습")]}))
    store.settle(V, [store.fixes(V)[0].id], False)
    line = store.lines(V)[2]
    assert (line.text, line.unclear, store.fixes(V)) == (BAD, False, [])


def test_line_corrected_during_the_check_is_left_alone(store):
    def answer(*a):
        store.edit(V, store.lines(V)[2].id, "내가 고침")
        return {"fixes": [fix(2, "전의학습", "전이학습")]}
    run(Checker(store, answer))
    assert store.fixes(V) == [] and store.lines(V)[2].text == "내가 고침"


def test_correcting_or_recognizing_again_removes_suggestions(store):
    line = store.lines(V)[2]
    suggestion = [Fix(0, line.id, "전의학습", "전이학습", "", "")]
    store.suggest([line], suggestion)
    store.clear_part(V, 0, 60)
    assert store._read("SELECT * FROM fixes") == []


def test_problem_is_reported_and_stop_works(store):
    def broken(*a):
        raise LessonError("claude", "한도")
    checker = Checker(store, broken)
    assert run(checker) == {"running": False, "stage": "", "done": 0, "total": 1, "message": "한도"}

    asked = threading.Event()

    def slow(i, data, schema, check):
        asked.set()
        while True:
            check()
    checker.ask = slow
    checker.start(V)
    assert asked.wait(5)
    with pytest.raises(LessonError, match="already"):
        checker.start(V)
    checker.stop()
    checker._thread.join(5)
    assert "stopped" in checker.state(V)["message"]


def test_nothing_unclear(store):
    store.edit(V, store.lines(V)[2].id, "고침")
    with pytest.raises(LessonError, match="no unclear"):
        Checker(store).start(V)


def test_terms_are_clean_and_limited(store):
    out = suggest_terms("딥러닝", None, store.lines(V), ask=lambda *a: {"terms": ["전이학습", " a,b ", "", "전이학습", "x" * 99,
                                                                              *(f"t{i}" for i in range(50))]})
    assert out[:2] == ["전이학습", "a b"] and len(out) == assistant.MAX_TERMS


unix = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a shell script")


def fake_claude(tmp_path, monkeypatch, script):
    f = tmp_path / "claude"
    f.write_text("#!/bin/sh\n" + script, encoding="utf-8")
    f.chmod(0o755)
    monkeypatch.setattr(assistant, "_claude", lambda: str(f))


@unix
def test_ask_sends_data_on_stdin_with_only_web_search(tmp_path, monkeypatch):
    log = tmp_path / "log"
    fake_claude(tmp_path, monkeypatch, f"""printf '%s\\n' "$@" > {log}; cat >> {log}; sleep 0.5; echo '{{"structured_output": {{"terms": []}}}}'""")
    assert ask("Do.", {"lesson": "딥러닝"}, {}) == {"terms": []}
    said = log.read_text(encoding="utf-8")
    assert "--tools\nWebSearch\n" in said and "--safe-mode" in said and said.endswith(json.dumps({"lesson": "딥러닝"}, ensure_ascii=False))


@unix
@pytest.mark.parametrize("script,message", [
    ("""echo '{"is_error": true, "result": "Please log in"}'; exit 1""", "Please log in"),
    ("echo oops", "couldn't answer"), ("exit 1", "couldn't answer"), ("exec sleep 30", "too long")])
def test_ask_explains_failures(tmp_path, monkeypatch, script, message):
    fake_claude(tmp_path, monkeypatch, script)
    monkeypatch.setattr(assistant, "TIMEOUT", 0.3 if "sleep" in script else 10)
    with pytest.raises(LessonError, match=message):
        ask("Do.", {}, {})


def test_missing_claude(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(assistant.Path, "home", lambda: tmp_path)
    with pytest.raises(LessonError, match="isn't installed"):
        ask("Do.", {}, {})


def test_claude_from_npm_is_not_used_on_windows(tmp_path, monkeypatch):
    """Its claude.cmd runs through cmd.exe, which breaks the quotes in a question."""
    monkeypatch.setattr(assistant, "WINDOWS", True)
    monkeypatch.setattr(assistant.shutil, "which", lambda name, path=None: "claude.cmd" if name == "claude" else None)
    with pytest.raises(LessonError, match="npm"):
        ask("Do.", {}, {})


def test_older_database_is_upgraded(tmp_path):
    db = sqlite3.connect(tmp_path / "old.db")
    db.executescript(f"""CREATE TABLE lines (id INTEGER PRIMARY KEY, video_id TEXT NOT NULL, source TEXT NOT NULL,
        start REAL NOT NULL, end REAL NOT NULL, text TEXT NOT NULL, edited INTEGER NOT NULL DEFAULT 0);
        INSERT INTO lines VALUES (1, '{V}', 'stt', 0, 1, '그대로', 0);""")
    db.close()
    line = Store(tmp_path / "old.db").lines(V)[0]
    assert (line.text, line.unclear) == ("그대로", False)


def test_only_low_confidence_counts_as_unclear(store):
    store.clear_part(V, 0, 60)
    r = store.add_ranges(V, 0, 60)[0]
    for i, sure in enumerate((-0.36, -0.42, None)):
        store.append(r.id, Segment(i * 10, i * 10 + 10, "가", sure))
    assert [x.unclear for x in store.lines(V)] == [False, True, False]


def test_line_confirmed_during_the_check_is_left_alone(store):
    def answer(*a):
        store.confirm(V, store.lines(V)[2].id, BAD)
        return {"fixes": [fix(2, "전의학습", "전이학습")]}
    run(Checker(store, answer))
    assert store.fixes(V) == [] and store.lines(V)[2].checked


def test_words_that_occur_twice_are_not_replaced(store):
    line = store.lines(V)[2]
    line.text = "댄스 층과 댄스파티"
    assert find_fixes("딥러닝", store.lines(V)[:2] + [line], [line], ask=lambda *a: {"fixes": [fix(2, "댄스", "Dense"), fix(2, "댄스 층", "Dense 층")]})[0].wrong == "댄스 층"
    store.suggest([store.lines(V)[2]], [Fix(0, line.id, "을", "x", "", ""), Fix(0, line.id, "습", "x", "", "")])
    store._write("UPDATE lines SET text = '습습을' WHERE id = ?", (line.id,))
    store.settle(V, [f.id for f in store.fixes(V)], True)
    assert store.lines(V)[2].text == "습습x" and [f.wrong for f in store.fixes(V)] == ["습"]
