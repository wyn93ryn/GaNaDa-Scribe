import numpy as np
import pytest

from lesson_stt.slides import EVERY, HEIGHT, WIDTH, grab, moments, read_slides, screen_text
from lesson_stt.store import Line, Store
from lesson_stt.types import LessonError, VideoInfo

V = "aaaaaaaaaaa"
LINES = [Line(i, t, t + 5, "가", "auto") for i, t in enumerate((10, 60, 170, 400, 4000))]


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "l.db")
    s.add_lesson(VideoInfo(V, "딥러닝", 5000))
    return s


def picture(shade):
    return np.full((HEIGHT, WIDTH, 3), shade, np.uint8)


def read(store, pictures, reads=None, streams=None, check=lambda: None):
    """Runs with these pictures in turn; each is read as its shade."""
    pictures, reads = iter(pictures), [] if reads is None else reads
    streams = [] if streams is None else streams
    read_slides(store, V, LINES, lambda *a: None, lambda n: None, check, stream=lambda v: streams.append(v) or "u",
                grab=lambda *a: next(pictures), make_reader=lambda: lambda p: reads.append(1) or [f"shade {p[0, 0, 0]}"])


def test_looks_only_while_someone_speaks():
    assert moments(LINES) == {0: 60, 360: 400, 3960: 4000}


def test_unchanged_screen_is_read_once(store):
    reads = []
    read(store, [picture(9), picture(9), picture(200)], reads)
    assert store.slides(V) == [(0, ["shade 9"]), (360, ["shade 9"]), (3960, ["shade 200"])] and len(reads) == 2


def test_continues_after_a_stop(store):
    store.add_slide(V, 0, ["전"])
    store.add_slide(V, 360, [])
    read(store, [picture(1)])
    assert store.slides(V) == [(0, ["전"]), (360, []), (3960, ["shade 1"])]
    read(store, [])  # nothing left to do


def test_expired_address_is_renewed(store):
    streams = []
    read(store, [picture(1), None, picture(50), picture(90)], streams=streams)
    assert len(store.slides(V)) == 3 and len(streams) == 2


def test_missing_video_is_explained(store):
    with pytest.raises(LessonError, match="without the slides"):
        read(store, [None] * 6)


def test_screen_text_is_near_and_without_menus():
    slides = [(i * EVERY, ["File Edit", f"slide {i}"]) for i in range(10)]
    assert screen_text(slides, 5 * EVERY, 5 * EVERY + 60) == ["slide 4", "slide 5", "slide 6"]
    assert screen_text(slides, 0, 9999, limit=15) == ["slide 0", "slide 1"]


def test_grab_reads_one_picture(tmp_path):
    import subprocess
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:size=320x180:duration=2", str(video)], check=True)
    red = grab(str(video), 1, lambda: None)
    assert red.shape == (HEIGHT, WIDTH, 3) and red[300, 600, 2] > 200 and red[300, 600, 0] < 60
    assert grab(str(tmp_path / "none.mp4"), 1, lambda: None) is None
