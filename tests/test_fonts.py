import subprocess
from types import SimpleNamespace

from lesson_stt.fonts import korean_fonts


def test_korean_fonts_are_listed_once(monkeypatch):
    out = "NanumGothic,나눔고딕\nNoto Sans CJK KR,Noto Sans CJK KR Black\nNoto Sans CJK KR\nNoto Sans CJK JP\n\n"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=out))
    assert korean_fonts() == ["NanumGothic", "Noto Sans CJK KR"]


def test_without_fontconfig(monkeypatch):
    def missing(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(subprocess, "run", missing)
    assert korean_fonts() == []
