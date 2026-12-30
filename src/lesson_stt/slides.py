"""Reads the text shown in the video, such as slides and code. The pictures stay on this computer."""
import re
import subprocess
from collections import Counter
from collections.abc import Callable

import numpy as np

from . import youtube
from .store import Line, Store
from .system import HIDDEN
from .types import LessonError

EVERY = 180           # seconds between two looks at the screen
WIDTH, HEIGHT = 1280, 720
SAME = 1.5            # average difference in brightness (of 255) below which the screen hasn't changed
SURE = 0.85           # how sure the text reader must be
MAX_SCREEN = 3000     # characters of on-screen text sent along with one piece of transcript
WORD = re.compile(r"[A-Za-z가-힣]{2}")


def moments(lines: list[Line]) -> dict[int, float]:
    """When to look, by the start of each stretch in which something is said."""
    spoken: dict[int, list[float]] = {}
    for x in lines:
        spoken.setdefault(int(x.start // EVERY) * EVERY, []).append(x.start)
    return {at: starts[len(starts) // 2] for at, starts in spoken.items()}


def grab(url: str, at: float, check: Callable[[], None]) -> np.ndarray | None:
    """One picture from the video, without downloading the rest."""
    process = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-rw_timeout", "20000000", "-ss", f"{at:.1f}", "-i", url, "-frames:v", "1", "-vf",
         f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,pad={WIDTH}:{HEIGHT}",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **HIDDEN)
    try:
        for _ in range(300):
            check()
            try:
                out, _ = process.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                pass
        else:
            return None
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    return np.frombuffer(out, np.uint8).reshape(HEIGHT, WIDTH, 3) if len(out) == WIDTH * HEIGHT * 3 else None


def make_reader() -> Callable[[np.ndarray], list[str]]:
    try:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR  # slow to import
        engine = RapidOCR(params={"Rec.lang_type": LangRec.KOREAN, "Rec.ocr_version": OCRVersion.PPOCRV5,
                                  "Rec.model_type": ModelType.MOBILE, "Global.use_cls": False,
                                  "Global.log_level": "error"})
    except Exception as e:  # its first use downloads a small model
        raise LessonError("slides", "The text reader for slides couldn't be loaded. Check your internet connection and try again.") from e

    def read(picture: np.ndarray) -> list[str]:
        result = engine(picture)
        return [" ".join(t.split()) for t, sure in zip(result.txts or (), result.scores or ()) if sure >= SURE and WORD.search(t)]
    return read


def read_slides(store: Store, video_id: str, lines: list[Line], stage, step, check,
                stream=youtube.video_stream, grab=grab, make_reader=make_reader) -> None:
    """Reads what hasn't been read yet, and saves each screen at once."""
    done = {at for at, _ in store.slides(video_id)}
    todo = [(at, when) for at, when in moments(lines).items() if at not in done]
    if not todo:
        return
    stage("Reading the slides", len(todo))
    read, url = make_reader(), stream(video_id)
    before, text, missed = None, [], 0
    for at, when in todo:
        check()
        picture = grab(url, when, check)
        if picture is None:  # the address may have expired
            url = stream(video_id)
            picture = grab(url, when, check)
        if picture is None:
            missed += 1
            if missed == 3:
                raise LessonError("slides", "The video's pictures couldn't be loaded from YouTube. Try again later, or without the slides.")
        else:
            missed = 0
            small = picture[::20, ::20].mean(axis=2)
            if before is None or np.abs(small - before).mean() >= SAME:
                text, before = read(picture), small
            store.add_slide(video_id, at, text)
        step(1)


def screen_text(slides: list[tuple[int, list[str]]], start: float, end: float, limit: int = MAX_SCREEN) -> list[str]:
    """What was on screen around this time, without what is always there, such as menus."""
    often = Counter(t for _, texts in slides for t in set(texts))
    always = {t for t, n in often.items() if len(slides) >= 6 and n > 0.4 * len(slides)}
    out, size = [], 0
    for t in dict.fromkeys(t for at, texts in slides if at + EVERY > start - EVERY and at <= end + EVERY for t in texts):
        if t not in always and size + len(t) <= limit:
            out.append(t)
            size += len(t)
    return out
