import random

import pytest

from lesson_stt.accuracy import Checked, letters, mistakes, pieces, score
from lesson_stt.store import Store
from lesson_stt.types import Segment, VideoInfo

V = "abcdefghijk"


def slow(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return row[-1]


def test_mistakes_match_the_plain_method():
    pick = random.Random(1)
    for _ in range(400):
        a, b = ("".join(pick.choice("가나다라") for _ in range(pick.randrange(90))) for _ in "ab")
        assert mistakes(a, b) == slow(a, b)


def test_score_ignores_spacing_punctuation_and_case():
    assert letters("전이 학습, VGG-16!") == "전이학습vgg16"
    assert score([("전이 학습입니다.", "전이학습 입니다")]) == 1
    assert score([("산술계산", "산수계산")]) == 0.75
    assert score([("가", "나다라마")]) == 0 and score([]) is None and score([("...", "가")]) is None


def row(start, end):
    return Checked(start, end, "가", None)


def test_only_long_stretches_without_unchecked_lines_count():
    lines = [row(t, t + 10) for t in range(0, 100, 10)]
    assert [len(p) for p in pieces(lines, [])] == [10]
    assert pieces(lines, [(40, 50)]) == [] or pieces(lines[:4] + lines[5:], [(40, 50)]) == []
    assert pieces(lines[:5], []) == []
    assert [len(p) for p in pieces(lines + [row(200, 270)], [])] == [10, 1]  # a long silence ends a stretch


def test_pieces_are_at_most_five_minutes_and_stay_the_same_when_more_is_checked():
    lines = [row(t, t + 10) for t in range(0, 700, 10)]
    cut = [(p[0].start, p[-1].end) for p in pieces(lines, [])]
    assert cut == [(0, 300), (300, 600), (600, 700)]
    assert [(p[0].start, p[-1].end) for p in pieces(lines[:65], [])][:2] == cut[:2]


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "l.db")
    s.add_lesson(VideoInfo(V, "강의", 200))
    s.set_captions(V, "auto", [Segment(t, t + 10, f"문장{t}", -0.9) for t in range(0, 200, 10)])
    return s


def test_confirming_lines(store):
    first, second, *_ = store.lines(V)
    assert store.confirm(V, first.id, first.text) and store.confirm(V, second.id, "고친 문장")
    a, b, c, *_ = store.lines(V)
    assert (a.checked, a.edited, b.checked, b.edited, b.text, c.checked) == (True, False, True, True, "고친 문장", False)
    store.confirm(V, second.id, "다시 고친 문장")  # what recognition wrote is still remembered
    assert store._read("SELECT text, original FROM truth ORDER BY start") == [("문장0", "문장0"), ("다시 고친 문장", "문장10")]
    assert not store.confirm(V, 999, "x")
    store.edit(V, first.id, "나중에 바꿈")
    assert not store.lines(V)[0].checked


def test_checked_text_outlives_recognizing_again(store):
    for x in store.lines(V)[:8]:
        store.confirm(V, x.id, x.text)
    assert [len(p) for p in store.checked_pieces(V)] == [8]
    part, = store.add_ranges(V, 0, 200)
    for t in range(0, 200, 20):
        store.append(part.id, Segment(t, t + 20, f"새 문장{t}", -0.1))
    assert [len(p) for p in store.checked_pieces(V)] == [8]
    new = store.lines(V)[0]
    store.confirm(V, new.id, "새로 확인")  # covers two of the old lines
    assert store._read("SELECT start, end, text FROM truth ORDER BY start LIMIT 2") == [(0, 20, "새로 확인"), (20, 30, "문장20")]
