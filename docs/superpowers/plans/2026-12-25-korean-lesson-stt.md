# Korean Lesson STT Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local Ubuntu app that turns a YouTube lesson's spoken Korean into a searchable, correctable, exportable transcript beside the video.

**Architecture:** A FastAPI server on localhost serves one static page. YouTube's Korean captions are the base text. One background worker recognizes chosen time ranges in 5-minute windows, saving every line to SQLite so a job can resume. The transcript shown is the captions with recognized ranges laid over them; the captions underneath are never changed. A second small worker loads captions for playlist lessons.

**Tech Stack:** Python 3.12 (uv), FastAPI, uvicorn, yt-dlp[default], faster-whisper, SQLite, ffmpeg, plain HTML/CSS/JS, pytest.

**Spec:** `docs/superpowers/specs/2026-12-25-korean-lesson-stt-design.md`

## Global Constraints

- All paths below are relative to the project root.
- `requires-python = ">=3.12,<3.13"`; the system Python 3.14 is not used.
- CPU is a Celeron J4125: SSE4.2, **no AVX/AVX2**. Recognition uses `device="cpu"`, `compute_type="int8"`, `cpu_threads=4`.
- About 2 GB RAM is free and swap is already in use: never load a whole lesson's audio at once; load the model only while a job runs.
- Server binds to 127.0.0.1 only, port 8765. No accounts, no paid services.
- Non-goals: live subtitles, translation, summaries, more than one job at a time.
- Lessons may be over 7 hours long and unlisted: never commit a lesson's link, ID, text or audio, including in `docs/benchmark.md`.
- Recognition of more than 30 minutes never starts without the user asking.
- Automated tests never touch the network or load a real model.
- User data lives in `~/.local/share/korean-lesson-stt/` (`lessons.db`, `audio/`), overridable with `LESSON_STT_HOME`.

## Review Focus

1. A non-Korean video for which YouTube offers *machine-translated* Korean captions: must not be treated as Korean speech captions (Task 2).
2. Long silence or music: transcription moves on and finishes, never loops (Task 4).
3. The app is closed mid-job: on restart it continues with no duplicated lines (Tasks 4, 5).
4. Recognizing a range that overlaps one already done: only the gaps run, and corrections survive (Tasks 3, 5).
5. Caption text containing HTML such as `<b>`: displayed as text, never executed (Task 6).

## Files

| File | Responsibility |
|---|---|
| `src/lesson_stt/types.py` | Shared dataclasses and `LessonError` |
| `src/lesson_stt/youtube.py` | Link parsing, metadata, captions, audio download |
| `src/lesson_stt/store.py` | SQLite persistence |
| `src/lesson_stt/transcriber.py` | Windowed speech recognition |
| `src/lesson_stt/jobs.py` | The recognition worker and the caption loader |
| `src/lesson_stt/export.py` | TXT and SRT |
| `src/lesson_stt/server.py` | HTTP API and startup |
| `src/lesson_stt/static/` | `index.html`, `app.js`, `style.css` |
| `scripts/benchmark.py`, `scripts/install-desktop.sh` | Model timing; Ubuntu launcher |

---

### Task 1: Prove recognition works on this CPU and pick the model

This comes first because everything else is wasted if it fails.

**Files:** Create `pyproject.toml`, `.gitignore`, `src/lesson_stt/__init__.py`, `scripts/benchmark.py`, `docs/benchmark.md`

**Interfaces:**
- Produces: the chosen model name and whether course terms help, recorded in `docs/benchmark.md`.

- [ ] **Step 1:** `git init`. Create `pyproject.toml` (src layout, hatchling, script `lesson-stt = "lesson_stt.server:main"`, pytest `pythonpath = ["src", "scripts"]`). Dependencies: `faster-whisper>=1.2.1`, `yt-dlp[default]>=2026.12.12`, `fastapi`, `uvicorn`; dev: `pytest`, `httpx`, `httpx2`. Ignore `.venv/`, `__pycache__/`, `*.wav`, `*.m4a`, `*.webm`.
- [ ] **Step 2:** Run `uv sync --python 3.12 && uv run python -c "import faster_whisper, ctranslate2; print(ctranslate2.get_supported_compute_types('cpu'))"`. Expected: a set containing `int8`. If it dies with `Illegal instruction`, stop and report: the engine must change to whisper.cpp built for this CPU.
- [ ] **Step 3:** Implement the CLI `benchmark.py AUDIO --model NAME [--terms "A, B"]`: prints seconds of processing per second of audio, peak RSS in MB (`resource.getrusage`), then the text. One model per process so peak memory is accurate.
- [ ] **Step 4:** Cut a 2-minute clip of clear speech with technical terms from the user's lesson into the scratchpad. Run `base`, `small` and `large-v3-turbo`; rerun the best with `--terms` (passed as faster-whisper `hotwords`).
- [ ] **Step 5:** Default to the most readable model with peak RSS ≤ 1800 MB and processing time ≤ 3× audio length. Record only the numbers in `docs/benchmark.md`. Show the user the texts beside YouTube's captions; the default is one constant, so building continues meanwhile. If no model qualifies, stop and ask.
- [ ] **Step 6:** Commit: `feat: project setup and speech model benchmark`.

### Task 2: YouTube links, captions and audio

**Files:** Create `src/lesson_stt/types.py`, `src/lesson_stt/youtube.py`; Test `tests/test_youtube.py`

**Interfaces — Produces:**

```python
# types.py
Source = Literal["manual", "auto", "stt"]
@dataclass(frozen=True)
class Segment: start: float; end: float; text: str
@dataclass(frozen=True)
class VideoInfo: video_id: str; title: str; duration: float; manual_url: str | None; auto_url: str | None; embeddable: bool = True
@dataclass(frozen=True)
class Playlist: playlist_id: str; title: str; videos: list[VideoInfo]   # caption URLs None
class LessonError(Exception): code: str; message: str   # __init__(code, message)

# youtube.py
def parse_video_id(url: str) -> str
def parse_playlist_id(url: str) -> str | None
def fetch_playlist(playlist_id: str) -> Playlist
def info_from_ytdlp(raw: dict) -> VideoInfo
def fetch_info(video_id: str) -> VideoInfo
def parse_json3(data: dict) -> list[Segment]
def fetch_captions(url: str) -> list[Segment]
def download_audio(video_id: str, dest: Path) -> Path
def map_error(message: str) -> LessonError
```

- [ ] **Step 1:** Write failing tests:

```python
@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abcdefghijk&list=PL1&t=30s",
    "https://youtu.be/abcdefghijk?si=x", "https://m.youtube.com/watch?v=abcdefghijk",
    "https://www.youtube.com/shorts/abcdefghijk", "https://www.youtube.com/live/abcdefghijk",
    "youtube.com/embed/abcdefghijk"])
def test_video_id(url): assert parse_video_id(url) == "abcdefghijk"

@pytest.mark.parametrize("url", ["", "hello", "https://evil.com/watch?v=abcdefghijk", "https://youtube.com/watch?v=short"])
def test_bad_link(url):
    with pytest.raises(LessonError) as e: parse_video_id(url)
    assert e.value.code == "bad_link"

def test_playlist_id():
    assert parse_playlist_id("https://www.youtube.com/watch?v=abcdefghijk&list=PLabc123") == "PLabc123"
    assert parse_playlist_id("https://www.youtube.com/playlist?list=PLabc123") == "PLabc123"
    assert parse_playlist_id("https://youtu.be/abcdefghijk") is None
    assert parse_playlist_id("https://www.youtube.com/watch?v=abcdefghijk&list=RDabc") is None  # endless mix

def raw(**kw): return {"id": "abcdefghijk", "title": "문법", "duration": 60, **kw}
def fmt(url): return [{"ext": "vtt", "url": "v"}, {"ext": "json3", "url": url}]

def test_manual_korean(): assert info_from_ytdlp(raw(subtitles={"ko-KR": fmt("m")})).manual_url == "m"
def test_original_auto(): assert info_from_ytdlp(raw(automatic_captions={"ko": fmt("https://y/t?lang=ko")})).auto_url
def test_translated_auto_is_ignored():
    i = info_from_ytdlp(raw(automatic_captions={"ko": fmt("https://y/t?lang=en&tlang=ko")}))
    assert i.auto_url is None
def test_embedding_disabled(): assert info_from_ytdlp(raw(playable_in_embed=False)).embeddable is False
def test_live_is_rejected():
    with pytest.raises(LessonError) as e: info_from_ytdlp(raw(duration=None, is_live=True))
    assert e.value.code == "live"

def test_json3():
    data = {"events": [{"tStartMs": 0, "dDurationMs": 5000, "segs": [{"utf8": "안녕"}, {"utf8": "하세요"}]},
                       {"tStartMs": 1000, "dDurationMs": 10, "aAppend": 1, "segs": [{"utf8": "\n"}]},
                       {"tStartMs": 3000, "dDurationMs": 2000, "segs": [{"utf8": "여러분"}]}]}
    assert parse_json3(data) == [Segment(0, 3, "안녕하세요"), Segment(3, 5, "여러분")]

@pytest.mark.parametrize("msg,code", [
    ("Private video. Sign in", "private"), ("Video unavailable", "unavailable"),
    ("Sign in to confirm your age", "age_restricted"),
    ("Temporary failure in name resolution", "network"), ("anything else", "download_failed")])
def test_errors(msg, code): assert map_error(msg).code == code
```

- [ ] **Step 2:** Run `uv run pytest tests/test_youtube.py -v`. Expected: FAIL on import.
- [ ] **Step 3:** Implement. Decisions: accept only `youtube.com`, its subdomains, and `youtu.be`; IDs match `[A-Za-z0-9_-]{11}`; caption keys are `ko` or start with `ko-`; an automatic track whose URL has a `tlang` parameter is a translation and is skipped; playlist IDs must start with `PL`, `UU` or `OL`; playlists use `extract_flat`, skipping private and deleted entries; a segment's end is clipped to the next one's start. Use the yt-dlp Python API with `noplaylist`, `quiet`, `js_runtimes={"node": {}}`; fetch captions through `YoutubeDL.urlopen`; download format `bestaudio[abr<=64]/worstaudio` to `dest/<video_id>.<ext>`. Pass every yt-dlp `DownloadError` and network error through `map_error`; messages are plain sentences saying what happened and what to try.
- [ ] **Step 4:** Run the tests. Expected: all pass. Then run `fetch_info` by hand on one real captioned lesson and confirm title and `manual_url`.
- [ ] **Step 5:** Commit: `feat: read YouTube links, captions and audio`.

### Task 3: Saved lessons and export

**Files:** Create `src/lesson_stt/store.py`, `src/lesson_stt/export.py`; Test `tests/test_store.py`, `tests/test_export.py`

**Interfaces — Produces:**

```python
# store.py
Status = Literal["new", "ready", "no_captions", "running", "interrupted", "failed"]   # new = captions not loaded yet
@dataclass
class Lesson: video_id: str; title: str; duration: float; status: Status; error: str | None; embeddable: bool; playlist: str | None; position: int; has_captions: bool; recognized: list[tuple[float, float]]
@dataclass
class Line: id: int; start: float; end: float; text: str; source: Source
@dataclass
class Range: id: int; start: float; end: float; done_to: float
@dataclass
class Hit: video_id: str; title: str; line: Line
class Store:
    def __init__(self, path: Path)
    def add_playlist(self, p: Playlist) -> None                   # keeps lessons already saved
    def add_lesson(self, info: VideoInfo) -> Lesson               # status "new"; updates metadata if saved
    def set_captions(self, video_id: str, source: Source, segments: list[Segment]) -> None   # no-op if already present
    def get(self, video_id: str) -> Lesson | None
    def list(self) -> list[Lesson]                                # by playlist, then position
    def lines(self, video_id: str, captions_only: bool = False) -> list[Line]
    def add_ranges(self, video_id: str, start: float, end: float) -> list[Range]   # only the gaps
    def pending(self, video_id: str) -> list[Range]               # done_to < end, by start
    def append(self, range_id: int, seg: Segment) -> None         # stt line and done_to, one transaction
    def finish_range(self, range_id: int) -> None                 # done_to = end
    def set_status(self, video_id: str, status: Status, error: str | None = None) -> None
    def edit(self, video_id: str, line_id: int, text: str) -> bool  # False if no such line in that lesson
    def search(self, query: str, limit: int = 200) -> list[Hit]   # visible lines only
    def terms(self) -> str
    def set_terms(self, text: str) -> None
# export.py
def to_txt(lines: list[Line]) -> str
def to_srt(lines: list[Line]) -> str
```

- [ ] **Step 1:** Write failing tests, using a `tmp_path` database:
  - `test_survives_reopen`: add captions, edit a line; a new `Store` on the same path returns the edited text.
  - `test_range_overlays_captions`: captions at 0, 10, 20, 30; range 10–30 finished with one stt line at 12. `lines` starts are 0, 12, 30; with `captions_only`, 0, 10, 20, 30.
  - `test_unfinished_range_only_hides_what_is_done`: same range with `done_to` 15 shows 0, 12, 20, 30.
  - `test_overlap_adds_only_gaps`: with 10–20 present, `add_ranges(0, 30)` gives 0–10 and 20–30; `add_ranges(12, 18)` gives `[]`.
  - `test_edited_stt_line_survives_wider_range`.
  - `test_playlist_keeps_loaded_lessons`: adding a playlist twice keeps captions and edits.
  - `test_search`: finds text across two lessons, treats `%` and `_` literally, ignores English letter case, skips hidden captions, returns `[]` for blank.
  - `test_edit_wrong_lesson`: editing lesson A's line through lesson B returns `False` and changes nothing.
  - Export:

```python
L = [Line(1, 0, 1.5, "안녕하세요", "auto"), Line(2, 3661.002, 3662, "여러분", "stt")]
def test_txt(): assert to_txt(L) == "안녕하세요\n여러분\n"
def test_srt(): assert to_srt(L) == ("1\n00:00:00,000 --> 00:00:01,500\n안녕하세요\n\n"
                                      "2\n01:01:01,002 --> 01:01:02,000\n여러분\n\n")
```

- [ ] **Step 2:** Run both files. Expected: FAIL on import.
- [ ] **Step 3:** Implement. Tables `lessons`, `lines`, `ranges`, `settings`. A caption is hidden when its start lies in `[start, done_to)` of a range. Worker and web threads share one connection (`check_same_thread=False`) guarded by a lock; WAL mode.
- [ ] **Step 4:** Run the tests. Expected: all pass.
- [ ] **Step 5:** Commit: `feat: save lessons and export TXT and SRT`.

### Task 4: Windowed transcription

**Files:** Create `src/lesson_stt/transcriber.py`; Test `tests/test_transcriber.py`

**Interfaces:**
- Consumes: `Segment`.
- Produces: `MODEL_NAME: str` (Task 1's choice); `load_audio(path: Path, start: float, length: float) -> np.ndarray`; `make_recognizer(model_name: str, terms: str) -> Recognize`; `transcribe(end: float, start: float, load: Callable[[float, float], np.ndarray], recognize: Recognize, window: float = 300.0) -> Iterator[Segment]`, where `Recognize = Callable[[np.ndarray], Iterable[Segment]]` returns times relative to its window.

- [ ] **Step 1:** Write failing tests with a fake `load` (returns `np.array([start, length])`) and scripted `recognize`:
  - `test_times_are_absolute`: a segment at 1–2 in a run with `start=100` is yielded as 101–102.
  - `test_cut_sentence_is_redone`: `end=500`; the first window returns 0–290 and 290–300. Only 0–290 is yielded from it, and the next window starts at 290.
  - `test_final_window_keeps_last_segment`: `end=60`, one segment 0–60; it is yielded.
  - `test_silence_advances`: `end=900`, always empty; yields nothing and loads windows starting at 0, 300, 600.
  - `test_single_long_segment_advances`: `end=600`, each window returns only 0–300; terminates after 2 windows, both segments yielded.
  - `test_blank_text_skipped`: `"  "` is never yielded.
- [ ] **Step 2:** Run them. Expected: FAIL on import.
- [ ] **Step 3:** Implement `transcribe` with this algorithm:

```python
pos = start
while pos < end - 0.1:
    length = min(window, end - pos)
    final = pos + length >= end - 0.1
    held, emitted = None, False          # hold one back: it may be cut by the window edge
    for seg in recognize(load(pos, length)):
        if not seg.text.strip(): continue
        if held: yield held; emitted = True
        held = Segment(pos + seg.start, min(pos + seg.end, end), seg.text.strip())
    if held and (final or not emitted):
        yield held; next_pos = pos + length if final else held.end
    elif held: next_pos = held.start
    else: next_pos = pos + length
    pos = next_pos if next_pos > pos + 1 else pos + length   # always move forward
```

- [ ] **Step 4:** Implement `load_audio` (ffmpeg with `-ss`/`-t` before `-i`, 16 kHz mono `s16le` on stdout, scaled to float32 in [-1, 1]) and `make_recognizer` (`WhisperModel(...).transcribe(audio, language="ko", vad_filter=True, beam_size=1, condition_on_previous_text=False, hotwords=terms or None)`). `MemoryError`, or a `RuntimeError` mentioning allocation, becomes `LessonError("memory", ...)` advising the user to close other programs.
- [ ] **Step 5:** Run the tests. Expected: 6 passed. Then transcribe the Task 1 clip with `window=45` and confirm no line is lost or repeated at 45 s and 90 s.
- [ ] **Step 6:** Commit: `feat: transcribe Korean audio in windows`.

### Task 5: Background job and web API

**Files:** Create `src/lesson_stt/jobs.py`, `src/lesson_stt/server.py`; Test `tests/test_jobs.py`, `tests/test_server.py`

**Interfaces:**
- Consumes: everything produced by Tasks 2–4.
- Produces:

```python
class Jobs:
    def __init__(self, store: Store, audio_dir: Path, download=download_audio, recognizer=make_recognizer, load=load_audio)
    def start(self, video_id: str, start: float, end: float) -> None  # LessonError "busy", "bad_range" or "already_done"
    def resume(self, video_id: str) -> None     # continues pending ranges
    def stop(self, video_id: str) -> None       # after the current line; status "interrupted"
    def resume_interrupted(self) -> None        # at startup: the lesson left "running", if any
    def progress(self, video_id: str) -> dict | None   # {"done", "total", "eta"} in seconds of audio / time
class CaptionLoader:
    def __init__(self, store: Store, youtube=youtube, delay: float = 2.0)
    def load(self, video_id: str) -> None       # now, in this thread
    def enqueue_new(self) -> None               # all "new" lessons, one by one in the background
def create_app(store: Store, jobs: Jobs, loader: CaptionLoader, youtube=youtube) -> FastAPI
def main() -> None
```

| Request | Result |
|---|---|
| `POST /api/links {url}` | `{video_id}` to open; a playlist link adds all lessons and opens the linked one, else the first |
| `GET /api/lessons` | All lessons |
| `GET /api/lessons/{id}?captions_only=` | `{lesson, lines, progress}`; loads captions first if "new" |
| `POST /api/lessons/{id}/recognize {start, end}` | Starts recognition of that part |
| `POST /api/lessons/{id}/resume`, `/stop` | Continues or stops the job |
| `PATCH /api/lessons/{id}/lines/{line_id} {text}` | 204, or 404 |
| `GET /api/lessons/{id}/export?format=txt\|srt` | Download with a UTF-8 filename from the title |
| `GET /api/search?q=` | Hits across all lessons |
| `GET`, `PUT /api/terms {text}` | Course terms |

Errors return `{"code", "message"}`: 409 for `busy` and `already_done`, 404 for an unknown lesson, otherwise 400.

- [ ] **Step 1:** Write failing tests with fakes for YouTube and the recognizer:
  - Jobs: `test_job_fills_only_its_range`; `test_second_job_is_busy`; `test_stop_then_resume_has_no_duplicates` (final lines equal an uninterrupted run); `test_resume_interrupted_continues_from_done_to`; `test_failure_keeps_lines_and_message`; `test_starting_another_lesson_removes_old_audio`; `test_bad_range` (end ≤ start, or outside the lesson).
  - Loader: `test_one_failing_lesson_does_not_stop_the_rest`; `test_no_captions_status`.
  - Server: `test_captions_shown_without_starting_job`; `test_short_video_without_captions_starts_job` (1800 s); `test_long_video_without_captions_does_not` (1801 s); `test_playlist_link_opens_linked_lesson`; `test_same_video_other_link_is_not_fetched_again`; `test_search_route`; `test_export_korean_filename`; `test_unknown_host_rejected` (`Host: evil.com` gives 400).
- [ ] **Step 2:** Run them. Expected: FAIL on import.
- [ ] **Step 3:** Implement `jobs.py`: one daemon thread per job; keep the current lesson's audio for further ranges and delete other lessons' audio when a job starts; ETA is remaining audio × (elapsed ÷ audio processed in this run), `None` until 30 s of audio is done; drop the recognizer reference when the job ends.
- [ ] **Step 4:** Implement `server.py`: `TrustedHostMiddleware` allowing `localhost` and `127.0.0.1` (plus `testserver` in tests); header `Referrer-Policy: strict-origin-when-cross-origin`, which the YouTube player needs; static files at `/`. `main()` calls `resume_interrupted()` and `enqueue_new()`, opens `http://localhost:8765`, and if the port is already serving this app just opens the browser and exits.
- [ ] **Step 5:** Run `uv run pytest -v`. Expected: all pass.
- [ ] **Step 6:** Commit: `feat: background transcription and local API`.

### Task 6: The page

**Files:** Create `src/lesson_stt/static/index.html`, `app.js`, `style.css`; Modify `tests/test_server.py`

**Interfaces:** Consumes the Task 5 API. English interface, Korean transcript.

- [ ] **Step 1:** Add failing tests: `test_index_served` (`GET /` is 200 and contains `Search all lessons`), and `test_page_never_injects_html` (`app.js` contains none of `innerHTML`, `insertAdjacentHTML`, `document.write`).
- [ ] **Step 2:** Layout: link box and **Add** on top beside **Search all lessons**; lessons on the left, grouped by playlist; the transcript in the main area with the video beside it when it can play, full width when it can't. Under 800 px wide everything stacks. Font stack: `"Noto Sans CJK KR", "Noto Sans KR", sans-serif`. `test_index_served` checks for `Search all lessons`.
- [ ] **Step 3:** Behaviour, all text set with `textContent`:
  - Player: YouTube IFrame API; clicking a line's time calls `seekTo` and plays; every 250 ms highlight the last line whose start ≤ current time, scrolling to it unless the user scrolled in the last 5 s.
  - Not embeddable, or player error 101, 150 or 153: no player; each time is a link opening YouTube at that second in one reused tab.
  - **Recognize part…** opens start and end fields (`h:mm:ss`), prefilled from the selected line and 10 minutes after it, with an estimated duration from the benchmark speed. **Whole lesson** shows its estimate and asks for confirmation.
  - Running job: poll every 2 s, show percent, time left and **Stop**. Interrupted or failed: show the message and **Resume**.
  - Recognized lines carry a small mark; **Show YouTube's captions** toggles `captions_only`.
  - **Course terms** opens a text box, saved for later jobs.
  - Search hits are grouped by lesson; clicking one opens that lesson at the line.
  - Lessons can exceed 10,000 lines: use CSS `content-visibility: auto` on lines, and rebuild the list only when lines changed.
  - Correction: double-click a line; Enter saves, Escape cancels; polling never replaces a line being edited. On a failed save, keep the text and show the error.
  - Search: filter as you type, highlight matches, show the count. Skip Enter handling while `event.isComposing`, so Korean input works.
- [ ] **Step 4:** Run `uv run pytest -v`. Expected: all pass.
- [ ] **Step 5:** Commit: `feat: transcript page beside the video`.

### Task 7: Ubuntu launcher and real check

**Files:** Create `scripts/install-desktop.sh`, `README.md`

- [ ] **Step 1:** `install-desktop.sh` writes `~/.local/share/applications/korean-lesson-stt.desktop` (Name `Korean Lesson STT`, `Terminal=true` so closing the window quits, Exec using absolute paths to `uv` and the project). Check with `desktop-file-validate`; expected: no output.
- [ ] **Step 2:** README: install, start, where data lives, expected speed from `docs/benchmark.md`, and `uv lock --upgrade-package yt-dlp && uv sync` for when YouTube downloads stop working.
- [ ] **Step 3:** Check in a real browser and record each result:
  - The user's playlist link: all 13 lessons listed, the linked one opens, the others' captions load by themselves.
  - Search finds a term in more than one lesson, and a hit opens at the right line.
  - Clicking a time opens YouTube at that moment (this playlist can't play in the app).
  - Recognize 2 minutes; kill the app mid-job; restart; it finishes, only that part changed, no repeated lines.
  - Correction, toggle to captions and back, TXT and SRT.
  - A video that allows embedding: jump and highlight work.
- [ ] **Step 4:** Commit: `feat: Ubuntu launcher and guide`.
