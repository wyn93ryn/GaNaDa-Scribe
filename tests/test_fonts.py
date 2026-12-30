import subprocess
from types import SimpleNamespace

import pytest

from lesson_stt import system
from lesson_stt.fonts import korean_fonts


@pytest.fixture(autouse=True)
def ubuntu(monkeypatch):
    monkeypatch.setattr(system, "MAC", False)
    monkeypatch.setattr(system, "WINDOWS", False)


def test_korean_fonts_are_listed_once(monkeypatch):
    out = "NanumGothic,나눔고딕\nNoto Sans CJK KR,Noto Sans CJK KR Black\nNoto Sans CJK KR\nNoto Sans CJK JP\n\n"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=out))
    assert korean_fonts() == ["NanumGothic", "Noto Sans CJK KR"]


def test_fonts_are_chosen_by_their_hangul(monkeypatch):
    """Not by `:lang=ko`, which leaves out Pretendard: it has all of Hangul, but not every sign on fontconfig's list."""
    asked = []
    monkeypatch.setattr(subprocess, "run", lambda args, **k: asked.append(args) or SimpleNamespace(stdout="Pretendard\n"))
    assert korean_fonts() == ["Pretendard"]
    assert asked == [("fc-list", ":charset=ac00 bdc1 d7a3", "family")]


def test_without_fontconfig(monkeypatch):
    def missing(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(subprocess, "run", missing)
    assert korean_fonts() == []
