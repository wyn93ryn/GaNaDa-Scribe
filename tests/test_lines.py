import pytest

from lesson_stt.lines import sentence_lines
from lesson_stt.types import Segment as S

LONG = "이 문장은 서른 글자가 넘도록 일부러 길게 써 둔 문장입니다"  # over 30 characters, no mark


def texts(*segments):
    return [x.text for x in sentence_lines(segments)]


@pytest.mark.parametrize("mark", [".", "!", "?"])
def test_line_ends_at_each_mark(mark):
    assert texts(S(0, 5, LONG + mark), S(5, 10, LONG + ".")) == [LONG + mark, LONG + "."]


def test_fragments_are_joined_until_the_sentence_ends():
    a, b = LONG[:12], LONG[13:]
    assert list(sentence_lines([S(0, 2, a), S(2, 4, b + ".")])) == [S(0, 4, LONG + ".")]


def test_each_complete_sentence_has_its_own_line():
    assert texts(S(0, 9, "사이즈 조절해야죠. 이거 뭐예요? 정말 좋네!")) == ["사이즈 조절해야죠.", "이거 뭐예요?", "정말 좋네!"]


def test_unfinished_and_very_short_sentences_continue_into_the_next():
    assert texts(S(0, 9, "우리 거에 맞게. 그래서 사이즈를 줄였어요.")) == ["우리 거에 맞게. 그래서 사이즈를 줄였어요."]
    assert texts(S(0, 1, "네."), S(1, 4, "아주 좋아요.")) == ["네. 아주 좋아요."]


def test_mark_inside_a_fragment_splits_it_and_its_time():
    first, second = sentence_lines([S(10, 20, f"{LONG}. {LONG}.")])
    assert (first.text, second.text) == (LONG + ".", LONG + ".")
    assert first.start == 10 and second.end == 20
    assert first.end == pytest.approx(15, abs=0.5) and second.start == pytest.approx(15, abs=0.5)


def test_numbers_are_not_split():
    text = f"{LONG} 학습률은 0.001이고 버전은 3.5 입니다."
    assert texts(S(0, 9, text)) == [text]


def test_missing_space_after_a_mark():
    assert texts(S(0, 9, f"{LONG}.이제 {LONG}.")) == [LONG + ".", f"이제 {LONG}."]


def test_closing_quote_stays_with_its_sentence():
    assert texts(S(0, 9, f'"{LONG}." {LONG}.')) == [f'"{LONG}."', LONG + "."]


def test_long_pause_ends_a_line():
    assert texts(S(0, 5, LONG), S(3600, 3605, LONG + ".")) == [LONG, LONG + "."]


def test_leftover_at_the_end_is_kept():
    assert texts(S(0, 5, LONG + "."), S(6, 7, "네.")) == [LONG + ".", "네."]


def test_leftover_far_from_other_speech_stays_alone():
    assert texts(S(0, 5, LONG + "."), S(60, 61, "네."), S(120, 125, LONG + ".")) == [LONG + ".", "네.", LONG + "."]


def test_text_without_marks_is_still_divided():
    out = texts(*(S(t, t + 2, "가" * 19) for t in range(0, 100, 2)))
    assert len(out) > 1 and all(30 <= len(x) <= 200 for x in out)
    assert "".join(out).replace(" ", "") == "가" * 19 * 50


def test_finished_line_is_saved_at_once():
    seen = []

    def segments():
        for i in range(3):
            seen.append(i)
            yield S(i * 5, i * 5 + 5, LONG + ".")
    assert next(sentence_lines(segments())).start == 0
    assert seen == [0]


def test_joined_line_is_as_unsure_as_its_worst_part():
    out = list(sentence_lines([S(0, 5, LONG, -0.1), S(5, 6, "네.", -0.8), S(60, 65, LONG + ".", -0.2)]))
    assert [x.confidence for x in out] == [-0.8, -0.2]
