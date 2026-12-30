import threading
import time

import numpy as np
import pytest

from lesson_stt.jobs import CaptionLoader, Jobs
from lesson_stt.store import Store
from lesson_stt.types import LessonError, Segment, VideoInfo

A, B = "aaaaaaaaaaa", "bbbbbbbbbbb"
SENTENCE = "이 문장은 서른 글자가 넘도록 일부러 길게 써 둔 문장입니다."


class Speech:
    """Stands in for audio and model: one 10-second sentence every 10 seconds."""

    def __init__(self):
        self.gate = threading.Event()
        self.gate.set()
        self.hold_at = None      # pause before the sentence starting here
        self.fail_at = None
        self.downloads = []

    def download(self, video_id, dest, check=None):
        self.downloads.append(video_id)
        dest.mkdir(parents=True, exist_ok=True)
        f = dest / f"{video_id}.m4a"
        f.write_bytes(b"x")
        return f

    def load(self, path, start, length):
        return np.array([start, length])

    def recognizer(self, model, terms, check=None):
        def recognize(audio):
            start, length = audio
            for t in np.arange(np.ceil(start / 10) * 10, start + length, 10):
                if self.hold_at is not None and t >= self.hold_at:
                    self.gate.wait(5)
                if self.fail_at is not None and t >= self.fail_at:
                    raise LessonError("memory", "메모리")
                yield Segment(float(t - start), float(min(t - start + 10, length)), f"s{t:.0f} {SENTENCE}")
        return recognize


@pytest.fixture
def speech():
    return Speech()


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "l.db")
    for vid in (A, B):
        s.add_lesson(VideoInfo(vid, vid[0], 1000))
        s.set_captions(vid, "auto", [Segment(t, t + 50, f"c{t}") for t in range(0, 1000, 50)])
        s.set_status(vid, "ready")
    return s


@pytest.fixture
def jobs(store, speech, tmp_path):
    return make(store, speech, tmp_path)


def make(store, speech, tmp_path):
    return Jobs(store, tmp_path / "audio", speech.download, speech.recognizer, speech.load)


def until(check):
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def wait(store, status, vid=A):
    until(lambda: store.get(vid).status == status)


def stt(store):
    return [x.text.removesuffix(" " + SENTENCE) for x in store.lines(A) if x.source == "stt"]


def test_job_fills_only_its_range(store, jobs):
    jobs.start(A, 100, 200)
    wait(store, "ready")
    assert stt(store) == [f"s{t}" for t in range(100, 200, 10)]
    assert [x.text for x in store.lines(A) if x.source == "auto"] == [
        f"c{t}" for t in range(0, 1000, 50) if t not in (100, 150)]
    assert jobs.progress(A) is None


def test_second_job_waits_its_turn(store, jobs, speech):
    speech.gate.clear()
    speech.hold_at = 0
    jobs.start(A, 0, 100)
    assert jobs.start(B, 0, 100) == 1 and jobs.start(A, 200, 250) == 2
    with pytest.raises(LessonError) as e:
        jobs.start(B, 0, 100)
    assert e.value.code == "waiting"
    assert store.pending(B) == [] and store.get(B).status == "ready"
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert store.queue() == [] and speech.downloads == [A, B, A]  # one lesson's audio at a time
    assert store.get(B).recognized == [(0, 100)] and store.get(A).recognized == [(0, 100), (200, 250)]


def test_progress(store, jobs, speech):
    speech.gate.clear()
    speech.hold_at = 80
    jobs.start(A, 0, 200)
    until(lambda: (jobs.progress(A) or {}).get("done") == 70)
    p = jobs.progress(A)
    assert p["total"] == 200 and p["eta"] >= 0
    assert jobs.progress(B) is None
    speech.gate.set()
    wait(store, "ready")


def test_stop_then_resume_has_no_duplicates(store, jobs, speech):
    speech.gate.clear()
    speech.hold_at = 350
    jobs.start(A, 0, 700)
    until(lambda: len(stt(store)) >= 30)
    jobs.stop(A)
    speech.gate.set()
    wait(store, "interrupted")
    assert len(stt(store)) < 70
    speech.hold_at = None
    until(lambda: not jobs.busy())
    jobs.resume(A)
    wait(store, "ready")
    assert stt(store) == [f"s{t}" for t in range(0, 700, 10)]


def endless(check):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        check()
        time.sleep(0.01)
    raise AssertionError("Stop was ignored")


def test_stop_during_audio_download(store, jobs):
    downloading = threading.Event()

    def download(video_id, dest, check):
        downloading.set()
        endless(check)
    jobs.download = download
    jobs.start(A, 0, 100)
    assert downloading.wait(5)
    jobs.stop(A)
    until(lambda: not jobs.busy())
    assert store.get(A).status == "interrupted"


def test_stop_during_model_download(store, jobs):
    downloading = threading.Event()

    def recognizer(model, terms, check):
        downloading.set()
        endless(check)
    jobs.recognizer = recognizer
    jobs.start(A, 0, 100)
    assert downloading.wait(5)
    jobs.stop(A)
    until(lambda: not jobs.busy())
    assert store.get(A).status == "interrupted"


def test_progress_says_when_stopping(store, jobs, speech):
    speech.gate.clear()
    speech.hold_at = 0
    jobs.start(A, 0, 100)
    assert jobs.progress(A)["stopping"] is False
    jobs.stop(A)
    assert jobs.progress(A)["stopping"] is True
    speech.gate.set()
    wait(store, "interrupted")


def test_resume_interrupted_continues_from_done_to(store, speech, tmp_path):
    r, = store.add_ranges(A, 0, 100)
    store.append(r.id, Segment(0, 50, "before"))
    store.set_status(A, "running")
    make(store, speech, tmp_path).resume_interrupted()
    wait(store, "ready")
    assert stt(store) == ["before", "s50", "s60", "s70", "s80", "s90"]


def test_failure_keeps_lines_and_message(store, jobs, speech):
    speech.fail_at = 50
    jobs.start(A, 0, 100)
    wait(store, "failed")
    assert store.get(A).error == "메모리"
    assert stt(store) == ["s0", "s10", "s20", "s30"]


def test_starting_another_lesson_removes_old_audio(store, jobs, speech, tmp_path):
    jobs.start(A, 0, 10)
    wait(store, "ready")
    until(lambda: not jobs.busy())
    jobs.start(A, 50, 60)
    until(lambda: not jobs.busy())
    assert speech.downloads == [A]
    jobs.start(B, 0, 10)
    until(lambda: not jobs.busy())
    assert [f.name for f in (tmp_path / "audio").iterdir()] == [f"{B}.m4a"]


@pytest.mark.parametrize("start,end", [(10, 10), (20, 10), (-1, 10), (990, 1100), (float("nan"), 10)])
def test_bad_range(store, jobs, start, end):
    with pytest.raises(LessonError) as e:
        jobs.start(A, start, end)
    assert e.value.code == "bad_range"
    assert store.pending(A) == []


def test_already_done(store, jobs):
    jobs.start(A, 0, 50)
    until(lambda: not jobs.busy())
    with pytest.raises(LessonError) as e:
        jobs.start(A, 10, 40)
    assert e.value.code == "already_done"


def test_part_can_be_redone_on_request(store, jobs, speech):
    jobs.start(A, 0, 50)
    until(lambda: not jobs.busy())
    jobs.start(A, 10, 30, replace=True)
    until(lambda: not jobs.busy())
    assert stt(store) == ["s0", "s10", "s20", "s30", "s40"]


def test_corrected_captions_need_confirmation(store, jobs):
    store.edit(A, store.lines(A)[0].id, "고침")
    with pytest.raises(LessonError) as e:
        jobs.start(A, 0, 50)
    assert e.value.code == "has_corrections"
    assert store.lines(A)[0].text == "고침"
    jobs.start(A, 0, 50, replace=True)
    wait(store, "ready")
    assert stt(store)[0] == "s0"


def test_part_is_widened_to_whole_lines(store, jobs):
    """Half a caption line would otherwise be lost at the end, or shown twice at the start."""
    jobs.start(A, 120, 180)
    until(lambda: not jobs.busy())
    assert store.get(A).recognized == [(100, 200)]
    assert stt(store) == [f"s{t}" for t in range(100, 200, 10)]


def test_redone_part_is_widened_to_whole_recognized_lines(store, jobs):
    jobs.start(A, 0, 50)
    until(lambda: not jobs.busy())
    jobs.start(A, 12, 28, replace=True)
    until(lambda: not jobs.busy())
    assert stt(store) == ["s0", "s10", "s20", "s30", "s40"]


def test_recognized_fragments_become_sentences(store, jobs):
    def recognizer(model, terms, check):
        return lambda audio: [Segment(0, 10, SENTENCE[:12]), Segment(10, 20, SENTENCE[13:]), Segment(20, 50, SENTENCE)]
    jobs.recognizer = recognizer
    jobs.start(A, 0, 50)
    until(lambda: not jobs.busy())
    assert [(x.start, x.end, x.text) for x in store.lines(A) if x.source == "stt"] == [(0, 20, SENTENCE), (20, 50, SENTENCE)]


def test_captions_become_sentences(fresh):
    yt = FakeYouTube()
    yt.fetch_captions = lambda url: [Segment(0, 2, SENTENCE[:12]), Segment(2, 4, SENTENCE[13:]), Segment(4, 9, SENTENCE)]
    CaptionLoader(fresh, yt, delay=0).load(A)
    assert [(x.start, x.end, x.text) for x in fresh.lines(A)] == [(0, 4, SENTENCE), (4, 9, SENTENCE)]


def test_short_part_after_stopping_a_long_job(store, jobs, speech):
    speech.gate.clear()
    jobs.download = lambda *args: speech.gate.wait(5) and speech.download(*args)  # stopped before the first sentence
    jobs.start(A, 0, 1000)
    jobs.stop(A)
    speech.gate.set()
    until(lambda: not jobs.busy())
    jobs.start(A, 500, 550)
    until(lambda: not jobs.busy())
    assert [x for x in stt(store) if int(x[1:]) >= 400] == ["s500", "s510", "s520", "s530", "s540"]
    assert [(r.start, r.end) for r in store.pending(A)] == [(0, 500), (550, 1000)]  # the rest is remembered
    assert store.get(A).status == "interrupted" and store.get(A).pending == [(0, 500), (550, 1000)]
    jobs.resume(A)
    wait(store, "ready")
    assert stt(store) == [f"s{t}" for t in range(0, 1000, 10)] and store.pending(A) == []


def test_redoing_a_part_keeps_the_stopping_point(store, jobs, speech):
    speech.gate.clear()
    speech.hold_at = 350
    jobs.start(A, 0, 1000)
    until(lambda: len(stt(store)) >= 30)
    jobs.stop(A)
    speech.gate.set()
    until(lambda: not jobs.busy())
    left = store.get(A).pending
    speech.hold_at = None
    jobs.start(A, 100, 150, True)
    until(lambda: not jobs.busy())
    assert store.get(A).pending == left and left[0][0] >= 300 and left[0][1] == 1000
    assert stt(store) == [f"s{t}" for t in range(0, int(left[0][0]), 10)]


class FakeYouTube:
    def __init__(self, **errors):
        self.errors, self.fetched, self.auto = errors, [], "u"

    def fetch_info(self, vid):
        self.fetched.append(vid)
        if vid in self.errors:
            raise LessonError(self.errors[vid], "문제")
        return VideoInfo(vid, "제목", 1000, None, self.auto)

    def fetch_captions(self, url):
        return [Segment(0, 1, "자막")]


@pytest.fixture
def fresh(tmp_path):
    s = Store(tmp_path / "f.db")
    for vid in (A, B):
        s.add_lesson(VideoInfo(vid, vid[0], 1000))
    return s


def test_one_failing_lesson_does_not_stop_the_rest(fresh):
    first, second = (x.video_id for x in fresh.list())
    CaptionLoader(fresh, FakeYouTube(**{first: "private"}), delay=0).enqueue_new()
    until(lambda: fresh.get(second).status == "ready")
    assert (fresh.get(first).status, fresh.get(first).error) == ("failed", "문제")
    assert fresh.lines(second)[0].text == "자막"


def test_network_failure_is_retried_later(fresh):
    loader = CaptionLoader(fresh, FakeYouTube(**{A: "network"}), delay=0)
    loader.load(A)
    assert (fresh.get(A).status, fresh.get(A).error) == ("new", "문제")
    loader.youtube = FakeYouTube()
    loader.load(A)
    assert (fresh.get(A).status, fresh.get(A).error) == ("ready", None)


def test_late_caption_load_leaves_running_job_alone(fresh):
    yt = FakeYouTube()
    yt.auto = None
    original = yt.fetch_info

    def job_starts_meanwhile(vid):
        fresh.set_status(vid, "running")
        return original(vid)
    yt.fetch_info = job_starts_meanwhile
    loader = CaptionLoader(fresh, yt, delay=0)
    loader.load(A)
    assert fresh.get(A).status == "running"
    loader.load(A)
    assert fresh.get(A).status == "running" and yt.fetched == [A]


def test_no_captions_status(fresh):
    yt = FakeYouTube()
    yt.auto = None
    CaptionLoader(fresh, yt, delay=0).load(A)
    assert fresh.get(A).status == "no_captions"


def test_best_keeps_what_the_second_listener_heard(store, speech, tmp_path):
    checks = []

    def listener(check):
        checks.append(check)
        return lambda audio: [Segment(1, 2, f"w{audio[0]:.0f}")]
    jobs = Jobs(store, tmp_path / "audio", speech.download, speech.recognizer, speech.load, listener)
    jobs.start(A, 0, 100)
    wait(store, "ready")
    assert store.heard(A) == [] and not checks  # only for Best
    store.set_model("best")
    for _ in range(2):  # done again, it replaces what was heard before
        jobs.start(A, 100, 200, replace=True)
        wait(store, "ready")
        jobs._thread.join(5)
        assert store.heard(A) == [Segment(101, 102, "w100")]
    assert store.heard(B) == []


def check_lines(store, until_time):
    for x in store.lines(A):
        if x.end <= until_time:
            store.confirm(A, x.id, x.text)


def test_comparing_measures_checked_speech_and_leaves_the_lesson_alone(store, jobs):
    with pytest.raises(LessonError) as e:
        jobs.compare(A, [("fast", "")])
    assert e.value.code == "nothing"
    check_lines(store, 100)
    before = store.lines(A)
    jobs.compare(A, [("fast", ""), ("accurate", "용어")])
    until(lambda: not jobs.busy())
    assert [(t.start, t.end, t.model, t.terms) for t in store.trials(A)] == [(0, 100, "accurate", "용어"), (0, 100, "fast", "")]
    assert store.trials(A)[0].text.startswith("s0 ") and "s90" in store.trials(A)[0].text
    assert store.lines(A) == before and store.get(A).status == "ready"
    assert jobs.task(A)["running"] is False and jobs.task(A)["message"] == "" and jobs.task(B) is None
    with pytest.raises(LessonError) as e:
        jobs.compare(A, [("fast", "")])
    assert e.value.code == "measured"


def test_stopping_a_comparison_keeps_what_is_measured(store, jobs, speech):
    check_lines(store, 600)
    speech.gate.clear()
    speech.hold_at = 350
    jobs.compare(A, [("fast", "")])
    until(lambda: len(store.trials(A)) == 1)
    with pytest.raises(LessonError):
        jobs.compare(A, [("fast", "x")])
    jobs.stop(B)
    assert not jobs.task(A)["stopping"]
    jobs.stop(A)
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert "Stopped" in jobs.task(A)["message"] and len(store.trials(A)) == 1
    speech.hold_at = None
    jobs.compare(A, [("fast", "")])
    until(lambda: not jobs.busy())
    assert [(t.start, t.end) for t in store.trials(A)] == [(0, 300), (300, 600)]


def test_getting_the_audio(store, jobs, speech):
    assert jobs.audio(A) is None
    jobs.fetch_audio(A)
    until(lambda: not jobs.busy())
    assert jobs.audio(A).name == f"{A}.m4a" and jobs.audio(B) is None
    assert store.get(A).status == "ready"

    def fails(*args):
        raise LessonError("network", "Check your connection, then press Resume.")
    jobs.download = fails
    jobs.fetch_audio(B)
    until(lambda: not jobs.busy())
    assert jobs.task(B)["message"] == "Check your connection, then try again."


def test_stopping_inside_a_segment_goes_back_to_its_start(store, jobs, speech):
    first, second = "첫째 " + SENTENCE, "둘째 " + SENTENCE

    def recognizer(model, terms, check):
        def recognize(audio):
            for t in range(int(audio[0]), int(audio[0] + audio[1]), 50):
                if t == 50 and len(started) == 1:
                    jobs.stop(A)
                yield Segment(t - audio[0], t - audio[0] + 50, f"{first} {second}")
        started.append(1)
        return recognize
    started = []
    jobs.recognizer = recognizer
    jobs.start(A, 0, 200)
    until(lambda: not jobs.busy())
    assert store.get(A).pending[0][0] % 50 == 0
    jobs.resume(A)
    wait(store, "ready")
    assert [x.text for x in store.lines(A) if x.source == "stt"] == [first, second] * 4


@pytest.mark.parametrize("name", ["webm.part-Frag7", "webm.part", "webm.ytdl", "temp.m4a", "webm.part-Frag7.part"])
def test_leftovers_of_a_download_are_not_audio(jobs, speech, name):
    jobs.audio_dir.mkdir()
    (jobs.audio_dir / f"{A}.{name}").write_bytes(b"x")
    assert jobs.audio(A) is None
    assert jobs._audio(A).name == f"{A}.m4a" and speech.downloads == [A]
    assert jobs.audio(A).name == f"{A}.m4a"


def test_lessons_are_tried_again_while_the_rest_are_loading(fresh):
    first, second = (x.video_id for x in fresh.list())
    yt, gate, at_second = FakeYouTube(), threading.Event(), threading.Event()
    yt.auto, original = None, yt.fetch_info

    def fetch_info(vid):
        if vid == second:
            at_second.set()
            gate.wait(5)
        return original(vid)
    yt.fetch_info = fetch_info
    loader = CaptionLoader(fresh, yt, delay=0)
    loader.enqueue_new()
    assert at_second.wait(5) and fresh.get(first).status == "no_captions"
    yt.auto = "u"
    fresh.set_status(first, "new")
    loader.enqueue_new()
    gate.set()
    until(lambda: fresh.get(first).status == "ready")


def test_recognized_english_is_written_in_english(store, jobs):
    jobs.recognizer = lambda *a: lambda audio: [Segment(0, 50, "파이토치로 레즈넷을 불러와서 우리 데이터로 다시 학습해 보겠습니다.")]
    jobs.start(A, 0, 50)
    until(lambda: not jobs.busy())
    assert stt(store) == ["PyTorch로 ResNet을 불러와서 우리 데이터로 다시 학습해 보겠습니다."]


C = "ccccccccccc"


@pytest.fixture
def three(store):
    store.add_lesson(VideoInfo(C, "c", 1000))
    store.set_status(C, "ready")
    return store


def held(jobs, speech):
    """A job that waits for the gate, so that others line up behind it."""
    speech.gate.clear()
    speech.hold_at = 0
    jobs.start(A, 0, 100)


def test_several_lessons_one_after_another_with_their_own_quality(three, jobs, speech):
    used, original = [], jobs.recognizer
    jobs.recognizer = lambda model, *a: used.append(model) or original(model, *a)
    three.set_model("accurate")
    held(jobs, speech)
    three.edit(B, three.lines(B)[0].id, "고침")
    assert jobs.add_lessons([A, B, C, C, "nothing-hre"], "fast") == 1  # A runs, and B has corrections
    assert jobs.add_lessons([C], "best") == 0
    assert [(x.video_id, x.start, x.end, x.model) for x in three.queue()] == [(C, 0, 1000, "fast")]
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert used == ["large-v3-turbo", "small"] and three.get(C).recognized == [(0, 1000)]


def test_order_and_leaving_the_list(three, jobs, speech):
    held(jobs, speech)
    jobs.start(B, 0, 50)
    jobs.start(C, 0, 50)
    jobs.start(B, 100, 150)
    b, c, later = three.queue()
    three.put_first(c.id)
    three.remove_from_queue(later.id)
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert speech.downloads == [A, C, B] and three.get(B).recognized == [(0, 50)]


def test_stop_goes_on_with_the_next(three, jobs, speech):
    held(jobs, speech)
    jobs.start(B, 0, 50)
    jobs.stop(A)
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert (three.get(A).status, three.get(B).status, three.get(B).recognized) == ("interrupted", "ready", [(0, 50)])


def test_paused_list_waits_even_after_a_restart(three, jobs, speech, tmp_path):
    held(jobs, speech)
    jobs.start(B, 0, 50)
    jobs.pause(True)
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert three.get(A).status == "ready" and len(three.queue()) == 1
    again = make(three, speech, tmp_path)
    again.resume_interrupted()
    assert not again.busy()
    again.pause(False)
    until(lambda: not again.busy())
    assert three.queue() == [] and three.get(B).recognized == [(0, 50)]


def test_after_a_restart_the_list_goes_on(three, speech, tmp_path):
    three.add_ranges(A, 0, 100)
    three.set_status(A, "running")
    three.set_running_model("fast")
    three.add_to_queue(B, 0, 50, False, "fast")
    used, jobs = [], make(three, speech, tmp_path)
    original = jobs.recognizer
    jobs.recognizer = lambda model, *a: used.append(model) or original(model, *a)
    jobs.resume_interrupted()
    until(lambda: not jobs.busy())
    assert used == ["small", "small"] and three.get(A).recognized == [(0, 100)] and three.get(B).recognized == [(0, 50)]


def test_a_problem_the_others_would_share_pauses_the_list(three, jobs, speech):
    held(jobs, speech)
    jobs.start(B, 0, 50)
    speech.fail_at = 0  # not enough memory
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert three.get(A).status == "failed" and "메모리" in three.queue_paused() and len(three.queue()) == 1


def test_a_problem_of_one_lesson_does_not_stop_the_others(three, jobs, speech):
    original = jobs.download

    def download(video_id, *a):
        if video_id == A:
            speech.gate.wait(5)
            raise LessonError("private", "비공개")
        return original(video_id, *a)
    jobs.download = download
    speech.gate.clear()
    jobs.start(A, 0, 100)
    jobs.start(B, 0, 50)
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert three.get(A).status == "failed" and three.get(B).recognized == [(0, 50)]


def test_captions_corrected_while_waiting_are_not_lost(three, jobs, speech):
    held(jobs, speech)
    jobs.start(B, 0, 50)
    jobs.start(C, 0, 50)
    three.edit(B, three.lines(B)[0].id, "내가 고침")
    speech.gate.set()
    until(lambda: not jobs.busy())
    left, = three.queue()
    assert left.video_id == B and "You corrected 1 caption" in left.problem
    assert three.lines(B)[0].text == "내가 고침" and three.get(C).recognized == [(0, 50)]


def test_stopped_lesson_can_wait_to_be_resumed(three, jobs, speech):
    three.add_ranges(B, 0, 50)
    three.set_status(B, "interrupted")
    held(jobs, speech)
    assert jobs.resume(B) == 1
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert three.get(B).recognized == [(0, 50)] and three.get(B).status == "ready"


def test_the_list_goes_on_after_a_comparison(three, jobs, speech):
    check_lines(three, 600)
    speech.gate.clear()
    speech.hold_at = 0
    jobs.compare(A, [("fast", "")])
    assert jobs.start(B, 0, 50) == 1
    speech.gate.set()
    until(lambda: not jobs.busy())
    assert three.trials(A) and three.get(B).recognized == [(0, 50)]
