import sqlite3
import sys

import pytest

from lesson_stt.store import Store
from lesson_stt.types import LessonError, Playlist, Segment, VideoInfo

A, B = "aaaaaaaaaaa", "bbbbbbbbbbb"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "lessons.db"


@pytest.fixture
def store(path):
    s = Store(path)
    for vid in (A, B):
        s.add_lesson(VideoInfo(vid, vid[0], 40))
        s.set_captions(vid, "auto", [Segment(t, t + 10, f"{vid[0]}{t}") for t in (0, 10, 20, 30)])
    return s


def starts(lines):
    return [line.start for line in lines]


def test_survives_reopen(store, path):
    line = store.lines(A)[1]
    assert store.edit(A, line.id, "고침")
    assert Store(path).lines(A)[1].text == "고침"


def test_captions_loaded_once(store):
    store.set_captions(A, "auto", [Segment(0, 1, "다시")])
    assert starts(store.lines(A)) == [0, 10, 20, 30]


def test_range_overlays_captions(store):
    r, = store.add_ranges(A, 10, 30)
    store.append(r.id, Segment(12, 14, "가"))
    store.finish_range(r.id)
    assert starts(store.lines(A)) == [0, 12, 30]
    assert starts(store.lines(A, captions_only=True)) == [0, 10, 20, 30]
    assert store.get(A).recognized == [(10, 30)]
    assert store.pending(A) == []


def test_unfinished_range_only_hides_what_is_done(store):
    r, = store.add_ranges(A, 10, 30)
    store.append(r.id, Segment(12, 15, "가"))
    assert starts(store.lines(A)) == [0, 12, 20, 30]
    assert store.pending(A)[0].done_to == 15


def test_overlap_adds_only_gaps(store):
    r, = store.add_ranges(A, 10, 20)
    store.finish_range(r.id)
    assert store.add_ranges(A, 12, 18) == []
    assert [(r.start, r.end) for r in store.add_ranges(A, 0, 30)] == [(0, 10), (20, 30)]


def test_new_part_keeps_the_unfinished_remainder(store):
    r, = store.add_ranges(A, 0, 40)
    store.append(r.id, Segment(0, 5, "가"))
    assert [(r.start, r.end) for r in store.add_ranges(A, 20, 30)] == [(20, 30)]
    assert [(r.start, r.end) for r in store.pending(A)] == [(5, 20), (20, 30), (30, 40)]
    assert store.get(A).recognized == [(0, 5)]


def test_corrected_captions_in(store):
    store.edit(A, store.lines(A)[1].id, "고침")
    assert store.corrected_captions(A, 0, 20) == 1
    assert store.corrected_captions(A, 20, 40) == 0


def test_clear_part_keeps_the_rest(store):
    r, = store.add_ranges(A, 0, 30)
    for t in (0, 10, 20):
        store.append(r.id, Segment(t, t + 10, f"s{t}"))
    store.clear_part(A, 10, 20)
    assert [x.text for x in store.lines(A)] == ["s0", "a10", "s20", "a30"]
    assert store.get(A).recognized == [(0, 10), (20, 30)]


def test_edited_stt_line_survives_wider_range(store):
    r, = store.add_ranges(A, 10, 20)
    store.append(r.id, Segment(12, 14, "가"))
    store.finish_range(r.id)
    line = next(x for x in store.lines(A) if x.source == "stt")
    store.edit(A, line.id, "고침")
    for r in store.add_ranges(A, 0, 40):
        store.finish_range(r.id)
    assert [x.text for x in store.lines(A)] == ["고침"]


def test_edit_wrong_lesson(store):
    line = store.lines(A)[0]
    assert store.edit(B, line.id, "x") is False
    assert store.lines(A)[0].text == "a0"


def test_playlist_keeps_loaded_lessons(store):
    store.edit(A, store.lines(A)[0].id, "고침")
    store.set_status(A, "ready")
    p = Playlist("PL1", "강의", [VideoInfo("ccccccccccc", "c", 5), VideoInfo(A, "a", 40)])
    store.add_playlist(p)
    store.add_playlist(p)
    assert store.lines(A)[0].text == "고침"
    lesson = store.get(A)
    assert (lesson.status, lesson.playlist, lesson.position) == ("ready", "강의", 1)
    assert store.get("ccccccccccc").status == "new"
    assert [x.video_id for x in store.list() if x.playlist] == ["ccccccccccc", A]


def test_search(store):
    store.edit(A, store.lines(A)[0].id, "ResNet 100% 모델")
    store.edit(B, store.lines(B)[1].id, "resnet_모델")
    assert [h.video_id for h in store.search("RESNET")] == [A, B]
    assert [h.video_id for h in store.search("0%")] == [A]
    assert [h.video_id for h in store.search("t_모")] == [B]
    assert store.search("  ") == []
    r, = store.add_ranges(A, 0, 10)
    store.finish_range(r.id)
    assert [h.video_id for h in store.search("모델")] == [B]


def test_terms(store, path):
    store.add_playlist(Playlist("PL1", "강의", [VideoInfo(A, "a", 40), VideoInfo("ccccccccccc", "c", 5)]))
    assert store.terms(A) == ""
    store.set_terms(A, "전이학습, VGG16")
    again = Store(path)
    assert again.terms("ccccccccccc") == "전이학습, VGG16"  # same course
    assert again.terms(B) == ""


def test_search_also_finds_the_readable_text(tmp_path):
    s = Store(tmp_path / "r.db")
    s.add_lesson(VideoInfo("aaaaaaaaaaa", "딥러닝", 60))
    s.set_captions("aaaaaaaaaaa", "auto", [Segment(0, 5, "산소계산이에요."), Segment(5, 9, "다음이에요.")])
    lines = s.lines("aaaaaaaaaaa")
    s.save_smooth("aaaaaaaaaaa", lines, {lines[0].id: "산술 계산이에요.", lines[1].id: "다음입니다."}, [])
    found = lambda q: [(h.line.start, h.line.text) for h in s.search(q)]
    assert found("산술") == [(0, "산술 계산이에요.")]
    assert found("산소") == [(0, "산소계산이에요.")]
    s.edit("aaaaaaaaaaa", lines[0].id, "직접 고쳤어요.")
    assert found("산술") == [] and found("고쳤") == [(0, "직접 고쳤어요.")]


def tree(store):
    return [(f.id, f.name, f.parent, f.items) for f in store.folders()]


def test_deleting_a_folder_moves_what_is_in_it_up(tmp_path):
    store = Store(tmp_path / "f.db")
    ai, other = store.add_folder("AI", None), store.add_folder("Week 1", None)
    week = store.add_folder("Week 1", ai)
    deep = store.add_folder("Deep", week)
    store.set_folder("PLx", week)
    store.set_folder(A, ai)
    assert store.places() == {"PLx": ["AI", "Week 1"], A: ["AI"]}
    store.remove_folder(ai)  # its Week 1 meets another one
    assert tree(store) == [(other, "Week 1", None, []), (week, "Week 1 2", None, ["PLx"]), (deep, "Deep", week, [])]
    assert store.places() == {"PLx": ["Week 1 2"]}
    store.remove_folder(week)
    assert store.places() == {} and tree(store)[1] == (deep, "Deep", None, [])


def test_folders_move_but_never_into_themselves(tmp_path):
    store = Store(tmp_path / "f.db")
    a = store.add_folder("a", None)
    b = store.add_folder("b", a)
    for bad in (a, b):
        with pytest.raises(LessonError):
            store.move_folder(a, bad)
    assert store.move_folder(b, None) and store.move_folder(a, b)
    assert tree(store) == [(a, "a", b, []), (b, "b", None, [])]


def test_old_categories_become_folders(tmp_path):
    path = tmp_path / "f.db"
    Store(path)
    db = sqlite3.connect(path)
    db.executescript("""CREATE TABLE categories (id INTEGER PRIMARY KEY, name TEXT, position INTEGER);
                        CREATE TABLE category_items (item_id TEXT PRIMARY KEY, category_id INTEGER);
                        INSERT INTO categories VALUES (3, 'AI', 1); INSERT INTO category_items VALUES ('PLx', 3);""")
    db.close()
    for _ in range(2):
        assert tree(Store(path)) == [(3, "AI", None, ["PLx"])]


def test_captions_as_youtube_sent_them(tmp_path):
    s, v = Store(tmp_path / "c.db"), "ccccccccccc"
    s.add_lesson(VideoInfo(v, "c", 60))
    s.set_captions(v, "auto", [Segment(t, t + 10, f"원래 {t}") for t in (0, 10, 20)])
    a, b, _ = s.lines(v)
    s.confirm(v, a.id, "들은 대로")
    s.edit(v, b.id, "그냥 고침")
    assert s.sent_captions(v) == [(0, 10, "원래 0"), (10, 20, None), (20, 30, "원래 20")]


@pytest.mark.skipif(sys.platform == "win32", reason="a folder in AppData is private already")
def test_other_users_of_the_computer_cannot_read_a_new_data_folder(tmp_path):
    Store(tmp_path / "data" / "lessons.db")
    assert (tmp_path / "data").stat().st_mode & 0o077 == 0
