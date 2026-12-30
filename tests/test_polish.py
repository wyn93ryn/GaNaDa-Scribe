import sqlite3
import threading

import pytest

from lesson_stt import polish
from lesson_stt.export import to_txt
from lesson_stt.polish import LOOKUP, Polisher, chunks, make_outline, match_captions, polish_chunk
from lesson_stt.store import Line, Section, Store
from lesson_stt.types import LessonError, Segment, VideoInfo

V = "aaaaaaaaaaa"


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "l.db")
    s.add_lesson(VideoInfo(V, "딥러닝", 3600))
    s.set_captions(V, "auto", [Segment(i * 10, i * 10 + 10, f"어 문장 {i} 입니다.") for i in range(6)])
    return s


def claude(instructions, data, schema, check=None, tools=None):
    """Drops the filler, and starts a topic at the first line of each piece."""
    if "transcript" in data:
        return {"subject": "딥러닝", "terms": ["Dense", "전이학습"]}
    if "lines" not in data:
        return {"topics": [{"n": t["n"], "title": "큰 " + t["title"], "summary": "요약"} for t in data["topics"][::2]]}
    return {"lines": [{"n": x["n"], "text": x["text"].removeprefix("어 ")} for x in data["lines"]],
            "topics": [{"n": 0, "title": data["lines"][0]["text"], "summary": "s"}, {"n": 99, "title": "없음", "summary": ""}],
            "doubts": []}


def run(polisher):
    polisher.start(V)
    polisher._thread.join(5)
    return polisher.state(V)


def test_smooth_text_is_kept_beside_the_original(store, monkeypatch):
    monkeypatch.setattr(polish, "CHUNK", 1)  # one line in each piece
    before = store.revision(V)
    assert run(Polisher(store, claude)) == {"running": False, "stage": "Improving the text", "done": 7, "total": 7, "message": ""}
    assert [(x.text, x.readable) for x in store.lines(V)][1] == ("어 문장 1 입니다.", "문장 1 입니다.")
    assert [(s.start, s.title) for s in store.sections(V)] == [(t, f"큰 어 문장 {t // 10} 입니다.") for t in (0, 20, 40)]
    assert store.revision(V) != before  # so that the page shows it


def test_failed_run_keeps_finished_pieces_and_continues(store, monkeypatch):
    monkeypatch.setattr(polish, "CHUNK", 1)
    monkeypatch.setattr(polish, "WORKERS", 1)
    asked = []

    def limited(instructions, data, *a, **k):
        asked.append(data)
        if len(asked) == 4:
            raise LessonError("claude", "한도")
        return claude(instructions, data, *a, **k)
    polisher = Polisher(store, limited)
    assert run(polisher)["message"] == "한도"
    assert [x.smooth is not None for x in store.lines(V)] == [True, True, False, False, False, False]
    assert run(polisher)["message"] == "" and len(asked) == 4 + 1 + 4 + 1  # the subject, the rest and the outline
    assert len(store.sections(V)) == 3


def test_stop(store):
    asked = threading.Event()

    def slow(i, data, schema, check, tools=None):
        asked.set()
        while True:
            check()
    polisher = Polisher(store, slow)
    polisher.start(V)
    assert asked.wait(5)
    polisher.stop()
    polisher._thread.join(5)
    assert "Stopped" in polisher.state(V)["message"]


def test_corrected_lines_stay_as_the_user_wrote_them(store):
    lines = store.lines(V)

    def edit_meanwhile(*a, **k):
        store.edit(V, lines[0].id, "내 문장")
        return claude(*a, **k)
    run(Polisher(store, edit_meanwhile))
    store.edit(V, lines[1].id, "나중에 고침")
    assert [x.readable for x in store.lines(V)][:3] == ["내 문장", "나중에 고침", "문장 2 입니다."]


def test_missing_or_shortened_answers_keep_the_original(store):
    lines = store.lines(V)
    partly = lambda *a, **k: {"lines": [{"n": i, "text": "고친 문장입니다."} for i in range(5)], "topics": [], "doubts": []}
    assert polish_chunk({}, [], lines, {}, ask=partly)[0][lines[5].id] == lines[5].text
    summary = lambda *a, **k: {"lines": [{"n": i, "text": "요약" if i == 0 else ""} for i in range(6)], "topics": [], "doubts": []}
    assert list(polish_chunk({}, [], lines, {}, ask=summary)[0].values()) == [x.text for x in lines]


def test_nothing_is_lost_between_pieces(store, monkeypatch):
    monkeypatch.setattr(polish, "CHUNK", 25)
    lines = store.lines(V)
    parts = chunks(lines)
    assert len(parts) > 1 and sum(parts, []) == lines and chunks([]) == []


def test_empty_outline_answer_falls_back_to_the_topics():
    topics = [Section(i, str(i), "") for i in range(5)]
    assert make_outline("", topics, ask=lambda *a, **k: {"topics": []}) == topics


def test_breaks(store, tmp_path):
    long = Store(tmp_path / "b.db")
    long.add_lesson(VideoInfo(V, "딥러닝", 9000))
    long.set_captions(V, "auto", [Segment(840, 850, "가"), Segment(1149, 1150, "나"), Segment(1450, 1460, "다")])
    assert long.breaks(V) == [(0.0, 840), (1150, 1450)]  # 4 min 59 s isn't one
    unknown = Store(tmp_path / "c.db")
    unknown.add_lesson(VideoInfo(V, "딥러닝", 9000))
    for a, b in ((0, 100), (5000, 8000)):
        r = unknown.add_ranges(V, a, b)[0]
        unknown.append(r.id, Segment(a, a + 10, "가"))
        unknown.append(r.id, Segment(b - 10, b, "나"))
    assert unknown.breaks(V) == [(5010, 7990)]  # not the part between, which nobody has recognized


def test_text_export_has_outline_headings_and_breaks(store):
    text = to_txt(store.lines(V)[:2], [Section(0, "소개", "인사"), Section(5, "본론", "내용")], [(3600, 3610)])
    assert text == ("목차\n0:00:00  소개: 인사\n0:00:05  본론: 내용\n\n[0:00:00] 소개\n어 문장 0 입니다.\n"
                    "\n[0:00:05] 본론\n어 문장 1 입니다.\n")


def test_older_lines_are_divided_once_and_corrections_kept(tmp_path):
    path = tmp_path / "old.db"
    s = Store(path)
    s.add_lesson(VideoInfo(V, "딥러닝", 60))
    s.set_captions(V, "auto", [Segment(0, 10, "우리 배웠죠. 그래서 나와요."), Segment(10, 20, "하나예요. 둘이에요.")])
    s.edit(V, s.lines(V)[1].id, "하나예요. 둘이에요.")
    s._db.execute("PRAGMA user_version = 0")
    s._db.close()
    for _ in range(2):
        lines = Store(path).lines(V)
        assert [x.text for x in lines] == ["우리 배웠죠.", "그래서 나와요.", "하나예요. 둘이에요."]
        assert lines[0].end == lines[1].start and lines[1].end == 10
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone() == (1,)


def test_subject_terms_screen_and_unclear_lines_reach_claude(store):
    sent = []

    def ask(instructions, data, *a, **k):
        sent.append(data)
        return claude(instructions, data, *a, **k)
    store.set_terms(V, "내 용어, Dense")
    r = store.add_ranges(V, 0, 10)[0]
    store.append(r.id, Segment(0, 10, "댄스 층입니다.", -1.5))

    def read(store, video_id, lines, stage, step, check):
        store.add_slide(video_id, 0, ["model.add(Dense(64))"])
    polisher = Polisher(store, ask, read)
    polisher.start(V, slides=True)
    polisher._thread.join(5)
    assert sent[0]["screen"] == ["model.add(Dense(64))"]
    piece = sent[1]
    assert (piece["subject"], piece["terms"], piece["screen"]) == ("딥러닝", ["내 용어", "Dense", "전이학습"], ["model.add(Dense(64))"])
    assert piece["lines"][0] == {"n": 0, "text": "댄스 층입니다.", "unclear": True, "caption": "어 문장 0 입니다."}
    assert piece["lines"][1] == {"n": 1, "text": "어 문장 1 입니다."}


def test_complete_version_can_be_made_again(store):
    polisher = Polisher(store, claude)
    run(polisher)
    polisher.ask = lambda *a, **k: {**claude(*a, **k), "lines": [{"n": i, "text": f"새 문장 {i} 입니다."} for i in range(6)]}
    run(polisher)
    assert store.lines(V)[2].readable == "새 문장 2 입니다."


def test_each_caption_goes_to_the_recognized_line_it_overlaps_most():
    lines = [Line(1, 0, 10, "가", "stt"), Line(2, 10, 20, "나", "stt"), Line(3, 100, 110, "다", "stt"), Line(4, 110, 120, "라", "auto")]
    captions = [Line(i + 10, a, b, t, "auto") for i, (a, b, t) in enumerate(
        [(0, 4, "a"), (4, 11, "b"), (9, 19, "c"), (21, 25, "d"), (50, 60, "far"), (95, 99, "e"), (108, 125, "f")])]
    assert match_captions(lines, captions) == {1: "a b", 2: "c d", 3: "e f"}
    assert match_captions([], captions) == match_captions(lines, []) == {}


def test_doubtful_words_are_looked_up_on_the_web(store):
    lines, asked = store.lines(V), []

    def ask(instructions, data, schema, check=None, tools="WebSearch"):
        asked.append((instructions, tools, data))
        if instructions == LOOKUP:
            return {"fixes": [{"n": 1, "wrong": "스콧 캠", "right": "Score-CAM"}, {"n": 2, "wrong": "문장", "right": "안 물어본 것"},
                              {"n": 50, "wrong": "a", "right": "b"}, {"n": 1, "wrong": "", "right": "x"}]}
        return {"lines": [{"n": 1, "text": "이건 스콧 캠이에요."}], "topics": [],
                "doubts": [{"n": 1, "words": "스콧 캠"}, {"n": 2, "words": "없는 말"}, {"n": 50, "words": "a"}, {"n": 0, "words": ""}]}
    smooth, _ = polish_chunk({"subject": "딥러닝"}, [], lines, {lines[1].id: "스코어 캠"}, ask=ask)
    assert smooth[lines[1].id] == "이건 Score-CAM이에요." and smooth[lines[2].id] == lines[2].text
    assert [tools for _, tools, _ in asked] == ["", "WebSearch"]
    doubt, = asked[1][2]["doubts"]
    assert (doubt["words"], doubt["heard"], doubt["caption"]) == ("스콧 캠", lines[1].text, "스코어 캠")


def test_second_listener_and_style_reach_claude(store):
    r = store.add_ranges(V, 0, 10)[0]
    store.append(r.id, Segment(0, 10, "산소계산만 해도 됩니다."))
    store.finish_range(r.id)
    store.set_heard(V, 0, 10, [Segment(1, 2, "산술에서만"), Segment(2, 3, "해도")])
    sent = []

    def ask(instructions, data, *a, **k):
        if "lines" in data:
            sent.append((instructions, data["lines"]))
        return claude(instructions, data, *a, **k)
    polisher = Polisher(store, ask)
    for fluent, style in ((True, polish.FLUENT), (False, polish.CLOSE)):
        polisher.start(V, fluent=fluent)
        polisher._thread.join(5)
        instructions, lines = sent.pop()
        assert style in instructions and "{style}" not in instructions
        assert lines[0]["second"] == "산술에서만 해도" and "second" not in lines[1]


def test_no_words_are_lost_beside_lines_the_user_changed(store):
    lines, sent = store.lines(V), []
    joined = lambda i, data, *a, **k: sent.append(data) or {**claude(i, data, None), "lines": [
        {"n": n, "text": t} for n, t in enumerate(["둘을 하나로 길게 합친 문장입니다.", "", "셋을 하나로 길게 합친 문장입니다.", "", "", "끝"])]}
    store.edit(V, lines[0].id, "내 문장")
    run(Polisher(store, joined))
    assert [x.get("fixed") for x in sent[1]["lines"]] == [True] + [None] * 5
    assert [x.readable for x in store.lines(V)] == ["내 문장", lines[1].text, "셋을 하나로 길게 합친 문장입니다.", "", "", "끝"]
    store.confirm(V, lines[2].id, "들은 대로")
    assert [x.readable for x in store.lines(V)][2:] == ["들은 대로", lines[3].text, lines[4].text, "끝"]


def test_correcting_the_readable_text_keeps_what_was_recognized(store):
    line = store.lines(V)[1]
    assert not store.edit_readable(V, line.id, "x")  # there is none yet
    run(Polisher(store, claude))
    assert store.edit_readable(V, line.id, "읽기 좋게")
    now = store.lines(V)[1]
    assert (now.text, now.readable, now.edited) == (line.text, "읽기 좋게", False)


def test_version_without_topics_can_be_made_again(store):
    word = "첫"
    polisher = Polisher(store, lambda *a, **k: {**claude(*a, **k), "topics": [],
                                                **({"lines": [{"n": i, "text": f"{word} 문장 {i} 입니다."} for i in range(6)]} if "lines" in a[1] else {})})
    run(polisher)
    assert store.sections(V) == [] and not store.outline_missing(V)
    word = "새"
    run(polisher)
    assert store.lines(V)[2].readable == "새 문장 2 입니다."


def test_looked_up_words_that_occur_twice_are_left_alone(store):
    lines = store.lines(V)

    def ask(instructions, *a, **k):
        if instructions == LOOKUP:
            return {"fixes": [{"n": 1, "wrong": "댄스", "right": "Dense"}]}
        return {"lines": [{"n": 1, "text": "댄스 층과 댄스파티입니다."}], "topics": [], "doubts": [{"n": 1, "words": "댄스"}]}
    assert polish_chunk({}, [], lines, {}, ask=ask)[0][lines[1].id] == "댄스 층과 댄스파티입니다."


def refiner(answer, sent=None):
    """Like claude(), and answers a refining question with `answer`."""
    def ask(instructions, data, schema, check=None, tools=None, model=None):
        if instructions == polish.REFINE:
            assert model == "opus" and tools is None  # so it may search the web
            if sent is not None:
                sent.append(data)
            return {"lines": answer(data) if callable(answer) else answer}
        return claude(instructions, data, schema)
    return ask


def refine(polisher):
    polisher.refine(V)
    polisher._thread.join(5)
    return polisher.state(V)["message"]


def test_refining_makes_the_readable_version_first_and_corrects_it(store):
    sent = []
    before = [x.text for x in store.lines(V)]
    polisher = Polisher(store, refiner([{"n": 1, "text": "맞는 문장 1 입니다."}, {"n": 2, "text": ""}, {"n": 77, "text": "x"},
                                        {"n": 3, "text": "길어진 " * 30}, {"n": 4, "text": "문장 4 입니다."}], sent))
    assert refine(polisher) == "Refined. 1 sentence was corrected." and polisher.refining
    assert [x.readable for x in store.lines(V)][:4] == ["문장 0 입니다.", "맞는 문장 1 입니다.", "문장 2 입니다.", "문장 3 입니다."]
    assert [x.text for x in store.lines(V)] == before and store.sections(V)
    assert sent[0]["lines"][0] == {"n": 0, "text": "문장 0 입니다.", "heard": "어 문장 0 입니다."} and "terms" in sent[0]


def test_refining_leaves_the_users_wording_alone(store):
    run(Polisher(store, claude))
    a, b, c, *_ = store.lines(V)
    store.edit(V, a.id, "내가 쓴 문장")
    store.edit_readable(V, b.id, "내가 다듬은 문장")

    def answer(data):
        store.edit_readable(V, c.id, "그 사이에 고침")
        assert [x.get("fixed") for x in data["lines"]] == [True, True, None, None, None, None]
        return [{"n": n, "text": f"바꾼 문장 {n}"} for n in range(4)]
    assert refine(Polisher(store, refiner(answer))) == "Refined. 1 sentence was corrected."
    assert [x.readable for x in store.lines(V)][:4] == ["내가 쓴 문장", "내가 다듬은 문장", "그 사이에 고침", "바꾼 문장 3"]


def test_refining_continues_where_it_stopped_and_can_be_repeated(store, monkeypatch):
    monkeypatch.setattr(polish, "REFINE_CHUNK", 1)
    monkeypatch.setattr(polish, "WORKERS", 1)
    run(Polisher(store, claude))
    sent, revision = [], store.revision(V)

    def limited(data):
        if len(sent) == 3:
            raise LessonError("claude", "한도")
        return []
    assert refine(Polisher(store, refiner(limited, sent))) == "한도"
    assert store.revision(V) != revision  # so that the page shows what is done
    more = []
    assert refine(Polisher(store, refiner([], more))) == "Refined. 0 sentences were corrected." and len(more) == 4
    assert refine(Polisher(store, refiner([], more))) and len(more) == 4 + 6


def test_joined_lines_are_refined_with_all_that_was_heard(store):
    lines = store.lines(V)
    store.save_smooth(V, lines, {x.id: t for x, t in zip(lines, ["셋을 합친 문장.", "", "", "나", "다", "라"])}, [])
    sent = []
    refine(Polisher(store, refiner([], sent)))
    assert [x["n"] for x in sent[0]["lines"]] == [0, 1, 2, 3]
    assert sent[0]["lines"][0]["heard"] == " ".join(x.text for x in lines[:3])
