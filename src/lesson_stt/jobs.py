"""Background work: one recognition job at a time, with a waiting list, and loading captions."""
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from . import youtube
from .accuracy import Trial
from .english import to_english
from .lines import sentence_lines
from .second import make_listener
from .store import Range, Store, Waiting
from .transcriber import MODELS, load_audio, make_recognizer, transcribe
from .types import LessonError, Segment, VideoInfo
from .youtube import download_audio

log = logging.getLogger(__name__)
STOPS_ALL = {"memory", "model_download", "network"}  # problems that the next lesson in the list would have too
UNFINISHED = {".part", ".ytdl", ".temp"}


class _Stopped(Exception):
    pass


def _finished(f: Path, video_id: str) -> bool:
    """Whether this is the whole audio. A download in progress has names such as id.webm.part-Frag7 and id.temp.m4a."""
    return f.stem == video_id and f.suffix not in UNFINISHED


class Jobs:
    def __init__(self, store: Store, audio_dir: Path, download=download_audio,
                 recognizer=make_recognizer, load=load_audio, listener=make_listener):
        self.store, self.audio_dir = store, audio_dir
        self.download, self.recognizer, self.load = download, recognizer, load
        self.listener = listener
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._idle = True  # whether the thread has found nothing more to do
        self._stop = threading.Event()
        self._current: str | None = None
        self._progress: dict | None = None
        self._task: dict | None = None  # work that leaves the transcript alone

    def busy(self) -> bool:
        return not self._idle and self._thread is not None and self._thread.is_alive()

    def start(self, video_id: str, start: float, end: float, replace: bool = False) -> int:
        """Recognize a part, now or when it is its turn. Returns its place in the waiting list, 0 when it has begun.
        `replace` confirms losing what was corrected or recognized there."""
        with self._lock:
            duration = self.store.get(video_id).duration
            if not 0 <= start < end <= duration + 1:  # also false for NaN
                raise LessonError("bad_range", "Choose a start and an end inside the lesson, with the end after the start.")
            start, end = self.store.whole_lines(video_id, start, min(end, duration))
            corrected = self._corrected(video_id, start, end)
            if corrected and not replace:
                raise LessonError("has_corrections", f"{corrected} Recognized text will be shown instead. Recognize it anyway?")
            if self._is_done(video_id, start, end) and not replace:
                raise LessonError("already_done", "This part is already recognized. Recognize it again? "
                                  "The current text and your corrections to it will be replaced.")
            return self._begin_or_wait(video_id, start, end, replace)

    def resume(self, video_id: str) -> int:
        with self._lock:
            return self._begin_or_wait(video_id, None, None, False)

    def add_lessons(self, video_ids: list[str], model: str) -> int:
        """Put what isn't recognized yet of these lessons in the waiting list. Returns how many were added."""
        with self._lock:
            waiting, added = {x.video_id for x in self.store.queue()}, 0
            for video_id in dict.fromkeys(video_ids):
                lesson = self.store.get(video_id)
                if (not lesson or lesson.status == "running" or video_id in waiting or self._is_done(video_id, 0, lesson.duration)
                        or self._corrected(video_id, 0, lesson.duration)):
                    continue
                self.store.add_to_queue(video_id, 0, lesson.duration, False, model)
                added += 1
            self._go_on()
            return added

    def pause(self, on: bool) -> None:
        """Whether to begin nothing new from the waiting list. What runs goes on."""
        with self._lock:
            self.store.pause_queue("" if on else None)
            self._go_on()

    def current(self) -> str | None:
        return self._current

    def _corrected(self, video_id: str, start: float, end: float) -> str:
        n = self.store.corrected_captions(video_id, start, end)
        return f"You corrected {n} {'caption' if n == 1 else 'captions'} in this part." if n else ""

    def _is_done(self, video_id: str, start: float, end: float) -> bool:
        for a, b in self.store.get(video_id).recognized:
            if a <= start < b:
                start = b
        return start >= end

    def _begin_or_wait(self, video_id: str, start: float | None, end: float | None, again: bool) -> int:
        item = Waiting(0, video_id, start, end, again, self.store.model(), None)
        if not self.busy():
            if work := self._prepare(item):
                self._spawn(work)
            return 0
        waiting = self.store.queue()
        if any((x.video_id, x.start, x.end) == (video_id, start, end) and not x.problem for x in waiting):
            raise LessonError("waiting", "This is in the waiting list already.")
        self.store.add_to_queue(video_id, start, end, again, item.model)
        return len(waiting) + 1

    def _prepare(self, item: Waiting) -> Callable[[], None] | None:
        """Set everything up for this job. None if nothing is left to do."""
        if item.start is None:
            parts = self.store.pending(item.video_id)
        else:
            parts = self.store.add_ranges(item.video_id, item.start, item.end)
            if not parts and item.again:
                self.store.clear_part(item.video_id, item.start, item.end)
                parts = self.store.add_ranges(item.video_id, item.start, item.end)
        if not parts:
            return None
        self._stop.clear()
        self.store.set_running_model(item.model)
        self.store.set_status(item.video_id, "running")
        self._progress = {"done": 0.0, "total": sum(r.end - r.done_to for r in parts), "eta": None}
        self._current = item.video_id
        return lambda: self._run(item.video_id, parts, item.model)

    def _next(self) -> Callable[[], None] | None:
        """The next job of the waiting list."""
        with self._lock:
            for item in self.store.queue() if self.store.queue_paused() is None else []:
                if item.problem:
                    continue
                # The user may have corrected captions since this was added.
                problem = item.start is not None and not item.again and self._corrected(item.video_id, item.start, item.end)
                if problem:
                    self.store.pass_over(item.id, f"{problem} Open the lesson and choose Recognize if you still want this.")
                    continue
                work = self._prepare(item)
                self.store.remove_from_queue(item.id)
                if work:
                    return work
            self._idle = True
            return None

    def _go_on(self) -> None:
        """Begin with the waiting list, unless something runs: then it follows by itself."""
        with self._lock:
            if not self.busy() and (work := self._next()):
                self._spawn(work)

    def _spawn(self, work: Callable[[], None]) -> None:
        def run() -> None:
            following: Callable[[], None] | None = work
            try:
                while following:
                    following()
                    following = self._next()
            except BaseException:  # not at a normal end: a new thread may have begun by then
                self._idle = True
                raise
        self._idle = False
        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop(self, video_id: str) -> None:
        if self._current == video_id or self._task and self._task["running"] and self._task["video_id"] == video_id:
            self._stop.set()

    def audio(self, video_id: str) -> Path | None:
        """This lesson's audio, if it is on this computer."""
        return next((f for f in self.audio_dir.glob(f"{video_id}.*") if _finished(f, video_id)), None)

    def task(self, video_id: str) -> dict | None:
        task = self._task
        return {**task, "stopping": task["running"] and self._stop.is_set()} if task and task["video_id"] == video_id else None

    def fetch_audio(self, video_id: str) -> None:
        self._start_task(video_id, "audio", lambda: self._audio(video_id))

    def compare(self, video_id: str, choices: list[tuple[str, str]]) -> None:
        """Recognize the checked speech with each quality and course terms. What was measured before is kept."""
        parts = [(p[0].start, p[-1].end) for p in self.store.checked_pieces(video_id)]
        if not parts:
            raise LessonError("nothing", "Check every line of at least one minute of speech first.")
        done = {(t.start, t.end, t.model, t.terms) for t in self.store.trials(video_id)}
        plan = [(model, terms, left) for model, terms in choices
                if (left := [(a, b) for a, b in parts if (a, b, model, terms) not in done])]
        if not plan:
            raise LessonError("measured", "These are all measured already. The results are above.")
        self._start_task(video_id, "compare", lambda: self._compare(video_id, plan))

    def _start_task(self, video_id: str, kind: str, work: Callable[[], object]) -> None:
        with self._lock:
            self._check_free()
            self._stop.clear()
            task = self._task = {"video_id": video_id, "kind": kind, "running": True, "done": 0.0, "total": 0.0, "eta": None, "message": ""}

            def run() -> None:
                message = ""
                try:
                    work()
                except _Stopped:
                    message = "Stopped. What was measured is kept." if kind == "compare" else ""
                except LessonError as e:
                    message = e.message.replace("press Resume", "try again").replace("Press Resume", "Start again")
                except Exception:
                    log.exception("Task failed")
                    message = "This stopped unexpectedly. Try again."
                self._task = {**(self._task or task), "running": False, "message": message}
            self._spawn(run)

    def _compare(self, video_id: str, plan: list[tuple[str, str, list[tuple[float, float]]]]) -> None:
        path = self._audio(video_id)
        total = sum((b - a) * MODELS[model][1] for model, _, parts in plan for a, b in parts)
        began, finished = time.monotonic(), 0.0
        for model, terms, parts in plan:
            recognize, speed = None, MODELS[model][1]  # lets go of the last model before the next needs its memory
            self._check_stop()
            recognize = self.recognizer(MODELS[model][0], terms, self._check_stop)
            for start, end in parts:
                texts = []
                for seg in transcribe(end, start, lambda at, length: self.load(path, at, length), recognize):
                    self._check_stop()
                    texts.append(seg.text)
                    done = finished + (seg.end - start) * speed
                    eta = (time.monotonic() - began) / done * (total - done) if done >= 30 else None
                    self._task = {**self._task, "done": done, "total": total, "eta": eta}
                self._check_stop()
                self.store.add_trial(video_id, Trial(start, end, model, terms, " ".join(texts)))
                finished += (end - start) * speed

    def resume_interrupted(self) -> None:
        """After a start: go on with what was running, then with the waiting list."""
        with self._lock:
            running = [x.video_id for x in self.store.list() if x.status == "running"]
            for video_id in running:
                self.store.set_status(video_id, "interrupted" if self.store.pending(video_id) else "ready")
            if running and (work := self._prepare(Waiting(0, running[0], None, None, False, self.store.running_model(), None))):
                self._spawn(work)
            else:
                self._go_on()

    def progress(self, video_id: str) -> dict | None:
        progress = self._progress
        if self._current != video_id or progress is None:
            return None
        return {**progress, "stopping": self._stop.is_set()}

    def _check_free(self) -> None:
        if self.busy():
            raise LessonError("busy", "The app is already recognizing speech or getting audio. Wait for it to finish, or stop it first.")

    def _run(self, video_id: str, parts: list[Range], model: str) -> None:
        status, error, stops_all = "ready", None, False
        try:
            self._work(video_id, parts, model)
            if self.store.pending(video_id):  # an older part that was stopped can still be resumed
                status = "interrupted"
        except _Stopped:
            status = "interrupted"
        except LessonError as e:
            status, error, stops_all = "failed", e.message, e.code in STOPS_ALL
        except Exception:
            log.exception("Recognition failed")
            status, error, stops_all = "failed", "Speech recognition stopped unexpectedly. Press Resume to continue.", True
        if stops_all and self.store.queue():
            self.store.pause_queue(f"Paused, because the last lesson had a problem: {error}")
        self._current = self._progress = None
        self.store.set_status(video_id, status, error)

    def _work(self, video_id: str, parts: list[Range], quality: str) -> None:
        path = self._audio(video_id)
        self._check_stop()
        recognize = self.recognizer(MODELS[quality][0], self.store.terms(video_id), self._check_stop)
        listen = self.listener(self._check_stop) if quality == "best" else None
        began, finished = time.monotonic(), 0.0
        total = self._progress["total"]

        def report(done: float) -> None:
            eta = (time.monotonic() - began) / done * (total - done) if done >= 30 else None
            self._progress = {"done": done, "total": total, "eta": eta}

        for r in parts:
            def load(at: float, length: float):
                self._check_stop()
                report(finished + at - r.done_to)
                audio = self.load(path, at, length)
                if listen:
                    heard = [Segment(at + x.start, at + x.end, x.text) for x in listen(audio)]
                    self.store.set_heard(video_id, at, at + length, heard)
                return audio

            ends: set[float] = set()

            def heard_until(segments):
                for seg in segments:
                    ends.add(seg.end)
                    yield seg
            held = []  # lines up to an estimated time inside a segment: stopping there would cut words when resuming
            for seg in sentence_lines(heard_until(transcribe(r.end, r.done_to, load, recognize))):
                held.append(seg)
                if seg.end in ends:
                    for x in held:
                        self.store.append(r.id, replace(x, text=to_english(x.text)))
                    held = []
                    report(finished + seg.end - r.done_to)
                self._check_stop()
            self.store.finish_range(r.id)
            finished += r.end - r.done_to

    def _check_stop(self) -> None:
        if self._stop.is_set():
            raise _Stopped

    def _audio(self, video_id: str) -> Path:
        """This lesson's audio. Only one lesson's audio is kept, as each is about 160 MB."""
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        found = None
        for f in self.audio_dir.iterdir():
            if not f.name.startswith(video_id + "."):
                try:
                    f.unlink()
                except PermissionError:
                    pass  # Windows keeps a file while it is being played; it goes the next time
            elif _finished(f, video_id):
                found = f
        return found or self.download(video_id, self.audio_dir, self._check_stop)


class CaptionLoader:
    def __init__(self, store: Store, youtube=youtube, delay: float = 2.0):
        self.store, self.youtube, self.delay = store, youtube, delay
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._queue = threading.Lock()  # held only for a moment, unlike _lock
        self._tried: set[str] = set()
        self._ending = True  # whether the thread has found nothing more to do

    def load(self, video_id: str, info: VideoInfo | None = None) -> None:
        with self._lock:
            lesson = self.store.get(video_id)
            if lesson.status not in ("new", "failed"):  # settled while we waited
                return
            if lesson.has_captions:
                self.store.set_caption_status(video_id, "ready")
                return
            try:
                info = info or self.youtube.fetch_info(video_id)
                self.store.add_lesson(info)
                url = info.manual_url or info.auto_url
                segments = self.youtube.fetch_captions(url) if url else []
            except LessonError as e:
                temporary = e.code in ("network", "download_failed", "live")
                self.store.set_caption_status(video_id, "new" if temporary else "failed", e.message)
                return
            self.store.set_captions(video_id, "manual" if info.manual_url else "auto",
                                    list(sentence_lines(segments)))
            self.store.set_caption_status(video_id, "ready" if segments else "no_captions")

    def enqueue_new(self) -> None:
        with self._queue:
            self._tried.clear()  # a thread at work tries these again too
            if self._ending or not self._thread.is_alive():
                self._ending = False
                self._thread = threading.Thread(target=self._load_all, daemon=True)
                self._thread.start()

    def _load_all(self) -> None:
        while True:
            with self._queue:
                video_id = next((x.video_id for x in self.store.list() if x.status == "new" and x.video_id not in self._tried), None)
                if not video_id:
                    self._ending = True
                    return
                self._tried.add(video_id)
            try:
                self.load(video_id)
            except Exception:
                log.exception("Loading captions failed")
            time.sleep(self.delay)  # be gentle with YouTube
