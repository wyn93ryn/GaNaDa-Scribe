"""Speech recognition in short windows, so memory stays small and work can resume."""
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import numpy as np

from .system import HIDDEN
from .types import LessonError, Segment

# Name and seconds of work per second of audio, measured in docs/benchmark.md.
# "best" also has the second listener, in second.py.
MODELS = {"best": ("large-v3-turbo", 4.1), "accurate": ("large-v3-turbo", 3.3), "fast": ("small", 0.75)}
RATE = 16000
# Whisper copies the style of its prompt. Without this, Accurate writes hardly any sentence marks.
STYLE = "네, 안녕하세요. 오늘은 무엇을 배울까요? 자, 그럼 시작하겠습니다!"
FETCH = "import sys, faster_whisper; faster_whisper.download_model(sys.argv[1])"

Recognize = Callable[[np.ndarray], Iterable[Segment]]


def load_audio(path: Path, start: float, length: float) -> np.ndarray:
    result = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-t", str(length), "-i", str(path),
         "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"], capture_output=True, **HIDDEN)
    if result.returncode:
        raise LessonError("audio", "The lesson's audio couldn't be read. Press Resume to try again.")
    return np.frombuffer(result.stdout, np.int16).astype(np.float32) / 32768


def memory_error() -> LessonError:
    return LessonError("memory", "Not enough free memory for speech recognition. "
                       "Close some other programs, then press Resume.")


def _download_error() -> LessonError:
    return LessonError("model_download", "The speech model couldn't be loaded. The first use of each quality "
                       "downloads it, so check your internet connection, then press Resume.")


def _downloaded(model_name: str) -> str | None:
    """The model's folder, if all of it is on this computer. A stopped download leaves only part."""
    import faster_whisper
    try:
        folder = Path(faster_whisper.download_model(model_name, local_files_only=True))
    except Exception:  # the library raises several kinds when there is nothing
        return None
    needed = ("model.bin", "config.json", "tokenizer.json", "vocabulary.*")
    return str(folder) if all(any(folder.glob(name)) for name in needed) else None


def fetch_model(model_name: str, check: Callable[[], None]) -> None:
    download(FETCH, [model_name], check)


def download(script: str, args: list[str], check: Callable[[], None]) -> None:
    """Run a script that downloads a model. `check` is called meanwhile, and stops it by raising.

    It runs in its own process because the download library can't be interrupted.
    """
    process = subprocess.Popen([sys.executable, "-c", script, *args], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **HIDDEN)
    try:
        while True:
            check()
            try:
                code = process.wait(0.2)
                break
            except subprocess.TimeoutExpired:
                pass
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    if code:
        raise _download_error()


def make_recognizer(model_name: str, terms: str, check: Callable[[], None] = lambda: None) -> Recognize:
    folder = _downloaded(model_name)
    if not folder:
        fetch_model(model_name, check)
    from faster_whisper import WhisperModel  # slow to import, and only needed for a job

    def guard(e: Exception) -> Exception:
        return memory_error() if isinstance(e, MemoryError) or "alloc" in str(e).lower() else e

    try:
        model = WhisperModel(folder or model_name, device="cpu", compute_type="int8", cpu_threads=4)
    except (MemoryError, RuntimeError) as e:
        raise guard(e) from e
    except Exception as e:  # the download library raises many kinds of connection error
        raise _download_error() from e

    # Terms go last, because a prompt that is too long loses its end.
    prompt = f"{STYLE} {terms}." if terms else STYLE

    def recognize(audio: np.ndarray) -> Iterator[Segment]:
        try:
            # Fewer and cheaper retries than the library's own, for speech it finds unclear: see docs/benchmark.md.
            segments, _ = model.transcribe(audio, language="ko", vad_filter=True, beam_size=1,
                                           condition_on_previous_text=False, hotwords=prompt,
                                           best_of=1, temperature=(0.0, 0.2, 0.4, 0.6))
            for s in segments:
                yield Segment(s.start, s.end, s.text, s.avg_logprob)
        except (MemoryError, RuntimeError) as e:
            raise guard(e) from e

    return recognize


def transcribe(end: float, start: float, load: Callable[[float, float], np.ndarray],
               recognize: Recognize, window: float = 300.0) -> Iterator[Segment]:
    pos = start
    while pos < end - 0.1:
        length = min(window, end - pos)
        final = pos + length >= end - 0.1
        held, emitted = None, False  # hold one back: the window's edge may have cut it short
        for seg in recognize(load(pos, length)):
            text = seg.text.strip()
            if not text or seg.start >= length:  # silence, or invented past the end
                continue
            if held:
                yield held
                emitted = True
            held = Segment(pos + seg.start, min(pos + seg.end, end), text, seg.confidence)
        if held and (final or not emitted):
            yield held
            next_pos = pos + length if final else held.end
        elif held:
            next_pos = held.start
        else:
            next_pos = pos + length
        pos = next_pos if next_pos > pos + 1 else pos + length  # always move forward
