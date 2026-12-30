from datetime import date

from lesson_stt.export import md_name, to_md, to_srt, to_txt
from lesson_stt.store import Lesson, Line, Section

L = [Line(1, 0, 1.5, "안녕하세요", "auto"), Line(2, 3661.002, 3662, "여러분", "stt")]


def test_txt():
    assert to_txt(L) == "안녕하세요\n여러분\n"


def test_srt():
    assert to_srt(L) == ("1\n00:00:00,000 --> 00:00:01,500\n안녕하세요\n\n"
                         "2\n01:01:01,002 --> 01:01:02,000\n여러분\n\n")


def lesson(**more):
    return Lesson("abcdefghijk", '[딥러닝] "14강"', 7200, "ready", None, True, "AI 과정", 1, True, [],
                  channel="채널", channel_url="https://www.youtube.com/@c", **more)


def test_markdown_note():
    text = to_md(lesson(), L, [Section(0, "소개", "인사"), Section(3600, "본론", "내용")], [(2, 3600)], date(2026, 1, 2))
    assert text == """---
title: "[딥러닝] '14강'"
type: transcript
url: "https://www.youtube.com/watch?v=abcdefghijk"
channel: "채널"
playlist: "AI 과정"
retrieved: 2026-01-02
---

# [딥러닝] "14강"

YouTube 강의를 자동으로 받아쓴 글이라 틀린 곳이 있을 수 있습니다.

## 목차

- 0:00:00 소개: 인사
- 1:00:00 본론: 내용

## 0:00:00 소개

**0:00:00** 안녕하세요

(휴식 60분, 0:00:02–1:00:00)

## 1:00:00 본론

**1:01:01** 여러분

## References

- [(딥러닝) "14강"](https://www.youtube.com/watch?v=abcdefghijk)
- [채널](https://www.youtube.com/@c)
"""


def test_markdown_without_topics_has_a_heading_every_ten_minutes_and_paragraphs():
    lines = [Line(n, n * 100, n * 100 + 9, f"문장{n}.", "stt") for n in range(8)]
    text = to_md(lesson(pending=[(800, 7200)]), lines)
    assert "## 0:00:00\n\n**0:00:00** 문장0. 문장1. 문장2. 문장3. 문장4.\n\n**0:08:20** 문장5.\n\n## 0:10:00\n\n**0:10:00** 문장6. 문장7.\n\n## References" in text
    assert "않은 부분: 0:13:20–2:00:00." in text and "목차" not in text


def test_each_paragraph_begins_with_its_time():
    lines = [Line(n, n * 10, n * 10 + 9, f"문장{n}.", "stt") for n in range(7)]
    text = to_md(lesson(), lines)
    assert "\n\n**0:00:00** " in text
    assert "\n\n**0:00:50** " in text   # the sixth line begins the second paragraph
    assert text.count("**0:") == 2


def test_a_paragraph_after_a_heading_or_break_takes_its_own_time():
    lines = [Line(n, at, at + 1, f"문장{n}.", "stt") for n, at in enumerate([0, 10, 20, 3700])]
    text = to_md(lesson(), lines, [Section(0, "소개", "인사"), Section(20, "본론", "내용")], [(21, 3700)])
    assert ("## 0:00:00 소개\n\n**0:00:00** 문장0. 문장1.\n\n## 0:00:20 본론\n\n**0:00:20** 문장2.\n\n"
            "(휴식 61분, 0:00:21–1:01:40)\n\n**1:01:40** 문장3.\n\n## References") in text


def test_markdown_keeps_lines_before_the_first_topic_out_of_the_outline():
    text = to_md(lesson(), L, [Section(3600, "본론", "내용")])
    assert "본론: 내용\n\n## 0:00:00\n\n**0:00:00** 안녕하세요\n\n## 1:00:00 본론" in text


def test_speech_is_not_taken_for_markdown():
    said = ["# 제목", "- 목록", "1. 하나", "[[링크]] <b> $x$ 2*3*4", "__init__ model_name\n둘째"]
    shown = ["\\# 제목", "\\- 목록", "1\\. 하나", "\\[[링크]] \\<b> \\$x\\$ 2\\*3\\*4", "\\__init_\\_ model_name 둘째"]
    for a, b in zip(said, shown):
        assert f"\n\n**0:00:00** {b}\n\n## References" in to_md(lesson(), [Line(1, 0, 1, a, "stt")])


def test_numbered_titles_are_left_as_they_are():
    numbered = lesson()
    numbered.title = "01. 파이썬"
    text = to_md(numbered, L, [Section(0, "1. 소개", "a * b")])
    assert "\n# 01. 파이썬\n" in text and "- 0:00:00 1. 소개: a * b\n" in text


def test_markdown_file_names():
    assert md_name("[딥/러닝] 14강: 합성곱 #2", "id") == "딥 러닝 14강 합성곱 2.md"
    assert (md_name("_초안", "id"), md_name("???", "id")) == ("초안.md", "id.md")
    assert len(md_name("가" * 100, "id").encode()) < 210
