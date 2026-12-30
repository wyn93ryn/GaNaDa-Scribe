from types import SimpleNamespace
import time

import numpy as np
import pytest

from lesson_stt import transcriber
from lesson_stt.transcriber import load_audio, make_recognizer, transcribe
from lesson_stt.types import LessonError
from lesson_stt.types import Segment as S


def run(end, windows, start=0.0):
    """windows: what the recognizer returns for each window, in order."""
    loads, script = [], iter(windows)

    def load(at, length):
        loads.append((at, length))
        assert len(loads) < 20, "never finishes"
        return np.zeros(1)

    return list(transcribe(end, start, load, lambda audio: next(script, []))), loads


def test_times_are_absolute():
    out, _ = run(160, [[S(1, 2, "가")]], start=100)
    assert out == [S(101, 102, "가")]


def test_cut_sentence_is_redone():
    out, loads = run(500, [[S(0, 290, "가"), S(290, 300, "나")], [S(0, 12, "나다")]])
    assert out == [S(0, 290, "가"), S(290, 302, "나다")]
    assert loads == [(0, 300), (290, 210)]


def test_final_window_keeps_last_segment():
    assert run(60, [[S(0, 60, "가")]])[0] == [S(0, 60, "가")]


def test_silence_advances():
    out, loads = run(900, [])
    assert out == []
    assert [a for a, _ in loads] == [0, 300, 600]


def test_single_long_segment_advances():
    out, loads = run(600, [[S(0, 300, "가")], [S(0, 300, "나")]])
    assert out == [S(0, 300, "가"), S(300, 600, "나")]
    assert len(loads) == 2


def test_blank_text_skipped():
    assert run(60, [[S(0, 1, "  "), S(1, 2, " 가 ")]])[0] == [S(1, 2, "가")]


def test_text_past_the_end_is_dropped():
    assert run(20, [[S(0, 18, "가"), S(22, 25, "헛것")]])[0] == [S(0, 18, "가")]


def test_model_that_cannot_be_downloaded(monkeypatch):
    import faster_whisper

    def offline(*a, **k):
        raise ConnectionError("no route")
    monkeypatch.setattr(faster_whisper, "WhisperModel", offline)
    monkeypatch.setattr(transcriber, "FETCH", "")
    with pytest.raises(LessonError) as e:
        make_recognizer("small", "")
    assert e.value.code == "model_download"


def test_model_download_can_be_stopped(monkeypatch):
    class Stop(Exception):
        pass

    def check():
        raise Stop
    monkeypatch.setattr(transcriber, "FETCH", "import time; time.sleep(30)")
    began = time.monotonic()
    with pytest.raises(Stop):
        transcriber.fetch_model("small", check)
    assert time.monotonic() - began < 5


def test_failed_model_download_is_explained(monkeypatch):
    monkeypatch.setattr(transcriber, "FETCH", "raise SystemExit(1)")
    with pytest.raises(LessonError) as e:
        transcriber.fetch_model("small", lambda: None)
    assert e.value.code == "model_download"


@pytest.fixture
def whisper(monkeypatch):
    """Records how the speech library is used."""
    import faster_whisper
    used = {}

    class Model:
        def __init__(self, name, **options):
            used["model"] = name

        def transcribe(self, audio, **options):
            used["options"] = options
            return [SimpleNamespace(start=0, end=1, text="가", avg_logprob=-0.7)], None
    monkeypatch.setattr(faster_whisper, "WhisperModel", Model)
    monkeypatch.setattr(transcriber, "fetch_model", lambda name, check: used.setdefault("fetched", name))
    return used


def model_folder(monkeypatch, folder, *files):
    import faster_whisper
    for name in files:
        (folder / name).write_bytes(b"x")

    def download_model(name, local_files_only):
        assert local_files_only
        return str(folder)
    monkeypatch.setattr(faster_whisper, "download_model", download_model)


def test_downloaded_model_is_loaded_directly(monkeypatch, whisper, tmp_path):
    model_folder(monkeypatch, tmp_path, "model.bin", "config.json", "tokenizer.json", "vocabulary.json")
    make_recognizer("small", "")
    assert whisper == {"model": str(tmp_path)}


def test_half_downloaded_model_is_fetched(monkeypatch, whisper, tmp_path):
    model_folder(monkeypatch, tmp_path, "config.json", "tokenizer.json", "vocabulary.json")
    make_recognizer("small", "")
    assert whisper == {"model": "small", "fetched": "small"}


def test_unclear_speech_is_retried_only_a_few_times(monkeypatch, whisper, tmp_path):
    model_folder(monkeypatch, tmp_path)
    assert list(make_recognizer("small", "VGG16")(np.zeros(1))) == [S(0, 1, "가", -0.7)]
    options = whisper["options"]
    assert (options["best_of"], len(options["temperature"])) == (1, 4)


@pytest.mark.parametrize("terms,after", [("", ""), ("VGG16, 가중치", " VGG16, 가중치.")])
def test_model_is_shown_punctuation(monkeypatch, whisper, tmp_path, terms, after):
    """Without an example, Accurate writes no marks, and lines can't end at sentences."""
    model_folder(monkeypatch, tmp_path)
    list(make_recognizer("small", terms)(np.zeros(1)))
    prompt = whisper["options"]["hotwords"]
    assert all(mark in prompt for mark in ".?!")
    assert prompt == transcriber.STYLE + after


def test_load_audio_reads_only_the_asked_part(tmp_path):
    import subprocess
    f = tmp_path / "t.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=5", str(f)], check=True)
    audio = load_audio(f, 1.0, 2.0)
    assert audio.dtype == np.float32
    assert len(audio) == pytest.approx(32000, abs=200)
    assert 0 < np.abs(audio).max() <= 1


def test_confidence_is_kept_across_windows():
    out = list(transcribe(2, 0, lambda at, length: None, lambda audio: [S(0, 1, "가", -0.2), S(1, 2, "나", -0.9)]))
    assert [x.confidence for x in out] == [-0.2, -0.9]
