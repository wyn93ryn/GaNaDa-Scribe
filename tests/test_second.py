import sys
from types import SimpleNamespace

import numpy as np
import pytest

from lesson_stt import second
from lesson_stt.types import LessonError, Segment


def test_syllables_become_words_with_times():
    assert second.words([" ", "에", "이", " ", "쭉", " 또"], [0, 1, 1.5, 2, 2.5, 3]) == [
        Segment(1, 1.7, "에이"), Segment(2.5, 2.7, "쭉"), Segment(3, 3.2, "또")]
    assert second.words([], []) == []


@pytest.fixture
def model(monkeypatch, tmp_path):
    fed = []

    class Model:
        def create_stream(self):
            return SimpleNamespace(accept_waveform=lambda rate, audio: fed.append(len(audio)))

        def is_ready(self, stream):
            return False

        def get_result_all(self, stream):
            return SimpleNamespace(tokens=["가"], timestamps=[0.5])
    recognizer = SimpleNamespace(from_transducer=lambda **k: Model())
    monkeypatch.setitem(sys.modules, "sherpa_onnx", SimpleNamespace(OnlineRecognizer=recognizer))
    monkeypatch.setattr(second, "_downloaded", lambda: tmp_path)
    return SimpleNamespace(fed=fed, recognizer=recognizer)


def test_all_of_the_audio_is_heard(model):
    assert second.make_listener()(np.zeros(25 * second.RATE, np.float32)) == [Segment(0.5, 0.7, "가")]
    assert sum(model.fed) == 28 * second.RATE


def test_listening_can_be_stopped(model):
    class Stop(Exception):
        pass

    def check():
        if len(model.fed) == 2:
            raise Stop
    with pytest.raises(Stop):
        second.make_listener(check)(np.zeros(300 * second.RATE, np.float32))
    assert len(model.fed) == 2


def test_too_little_memory_is_explained(model):
    def fail(**k):
        raise RuntimeError("bad alloc")
    model.recognizer.from_transducer = fail
    with pytest.raises(LessonError) as e:
        second.make_listener()
    assert e.value.code == "memory"
