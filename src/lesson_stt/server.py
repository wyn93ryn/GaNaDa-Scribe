"""The local web app."""
import asyncio
import logging
import sys
import threading
from contextlib import asynccontextmanager
from dataclasses import replace
from importlib.metadata import version
import urllib.request
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import assistant, youtube
from .accuracy import score
from .assistant import Checker
from .export import md_name, to_md, to_srt, to_txt
from .fonts import korean_fonts
from .jobs import CaptionLoader, Jobs
from .notes import Notes
from .polish import Polisher
from .store import Lesson, Store
from .system import add_tool_folders, data_folder, give_output
from .transcriber import MODELS
from .types import LessonError
from .window import Pages, keep_awake, notify, open_window, quit_when_closed

PORT = 8765
URL = f"http://localhost:{PORT}"
# What the page may load: its own files, and YouTube's player. No other site may show the app inside its own page.
POLICY = ("default-src 'self'; script-src 'self' https://www.youtube.com; frame-src https://www.youtube.com; "
          "style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
          "form-action 'self'; frame-ancestors 'none'")
AUTO_START_LIMIT = 30 * 60  # seconds; longer videos ask which part to recognize


class Link(BaseModel):
    url: str


class Part(BaseModel):
    start: float
    end: float
    replace: bool = False


class Text(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Name(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class NewFolder(Name):
    parent: int | None = None


class Correction(Text):
    readable: bool = False  # correct the readable version, not what was recognized


class Place(BaseModel):
    folder_id: int | None  # None is the top level, or a lesson's own playlist


class Several(BaseModel):
    video_ids: list[str]
    model: Literal["best", "accurate", "fast"]


class Pause(BaseModel):
    paused: bool


class Decision(BaseModel):
    ids: list[int]
    accept: bool


class Polish(BaseModel):
    slides: bool = False
    style: Literal["fluent", "close"] = "fluent"


class NotesChoice(BaseModel):
    on: bool
    folder: str
    in_folders: bool = False


class Settings(BaseModel):
    terms: str
    model: Literal["best", "accurate", "fast"]


class Comparison(BaseModel):
    models: list[Literal["accurate", "fast"]]
    without_terms: bool = False


def create_app(store: Store, jobs: Jobs, loader: CaptionLoader, youtube=youtube,
               pages: Pages | None = None, ask=assistant.ask, notes: Notes | None = None) -> FastAPI:
    pages, notes = pages or Pages(), notes or Notes(store)
    checker, polisher = Checker(store, ask), Polisher(store, ask)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        checker.stop()  # so that no question to Claude outlives the app
        polisher.stop()
        await asyncio.to_thread(notes.stop)

    app = FastAPI(title="GaNaDa-Scribe", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.busy = lambda: jobs.busy() or checker.busy() or polisher.busy()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def headers(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"code": "other_site", "message": "Another website can't control this app."}, 403)
        response = await call_next(request)
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"  # YouTube's player needs it
        response.headers["Content-Security-Policy"] = POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-App"] = "lesson-stt"
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(LessonError)
    async def lesson_error(request: Request, e: LessonError):
        status = 409 if e.code in ("busy", "already_done", "has_corrections") else 400
        return JSONResponse({"code": e.code, "message": e.message}, status)

    def find(video_id: str) -> Lesson:
        lesson = store.get(video_id)
        if not lesson:
            raise HTTPException(404, "This lesson isn't in your list.")
        return lesson

    def read_playlist(playlist_id: str):
        playlist = youtube.fetch_playlist(playlist_id)
        if not playlist.videos:
            raise LessonError("empty", "This playlist has no videos that can be read.")
        return playlist

    @app.get("/api/alive")
    async def alive():
        return StreamingResponse(pages.watch(), media_type="text/event-stream")

    @app.post("/api/links")
    def add_link(link: Link):
        playlist_id = youtube.parse_playlist_id(link.url)
        try:
            video_id = youtube.parse_video_id(link.url)
        except LessonError:
            if not playlist_id:
                raise
            video_id = None
        warning = None
        if playlist_id:
            try:
                playlist = read_playlist(playlist_id)
                store.add_playlist(playlist)
                video_id = video_id or playlist.videos[0].video_id
            except LessonError as e:
                if not video_id:
                    raise
                warning = f"Only the linked video was opened, because its playlist couldn't be loaded. {e.message}"
        if not store.get(video_id):
            info = youtube.fetch_info(video_id)
            store.add_lesson(info)
            loader.load(video_id, info)
            lesson = store.get(video_id)
            if lesson.status == "no_captions" and lesson.duration <= AUTO_START_LIMIT:
                try:
                    jobs.start(video_id, 0, lesson.duration)
                except LessonError:
                    pass  # another job is running; the page offers recognition instead
        loader.enqueue_new()
        return {"video_id": video_id, **({"warning": warning} if warning else {})}

    @app.post("/api/playlists/{playlist_id}/refresh")
    def refresh_playlist(playlist_id: str):
        """Look for new videos. Lessons that are no longer in the playlist are kept."""
        if not any(x.playlist_id == playlist_id for x in store.list()):
            raise HTTPException(404, "This playlist isn't in your list.")
        new = store.add_playlist(read_playlist(playlist_id))
        store.retry_captions(playlist_id)
        loader.enqueue_new()
        return {"new": new}

    @app.get("/api/bookmarks")
    def bookmarks():
        return store.bookmarks()

    @app.post("/api/bookmarks")
    def add_bookmark(link: Link):
        """Save the link's playlist, or its video when there is none. Nothing is added to the lessons."""
        lessons, warning = store.list(), None
        playlist_id = youtube.parse_playlist_id(link.url)
        if playlist_id:
            title = next((x.playlist for x in lessons if x.playlist_id == playlist_id), None)
            try:
                store.add_bookmark(playlist_id, "playlist", title or youtube.fetch_playlist(playlist_id).title)
                return {"id": playlist_id}
            except LessonError as e:
                try:
                    youtube.parse_video_id(link.url)
                except LessonError:
                    raise e from None
                warning = f"Only the linked video was bookmarked, because its playlist couldn't be loaded. {e.message}"
        video_id = youtube.parse_video_id(link.url)
        title = next((x.title for x in lessons if x.video_id == video_id), None)
        store.add_bookmark(video_id, "video", title or youtube.fetch_info(video_id).title)
        return {"id": video_id, **({"warning": warning} if warning else {})}

    @app.delete("/api/bookmarks/{id}", status_code=204)
    def remove_bookmark(id: str):
        store.remove_bookmark(id)

    def changed(found) -> None:
        if not found:
            raise HTTPException(404, "This folder no longer exists.")
        notes.wake()  # the files follow

    @app.get("/api/folders")
    def folders():
        return store.folders()

    @app.post("/api/folders")
    def add_folder(body: NewFolder):
        id = store.add_folder(body.name, body.parent)
        changed(id)
        return {"id": id}

    @app.patch("/api/folders/{id}", status_code=204)
    def rename_folder(id: int, body: Name):
        changed(store.rename_folder(id, body.name))

    @app.put("/api/folders/{id}/place", status_code=204)
    def move_folder(id: int, body: Place):
        changed(store.move_folder(id, body.folder_id))

    @app.delete("/api/folders/{id}", status_code=204)
    def remove_folder(id: int):
        store.remove_folder(id)
        notes.wake()

    @app.put("/api/items/{id}/place", status_code=204)
    def place_item(id: str, body: Place):
        changed(store.set_folder(id, body.folder_id))

    @app.get("/api/notes")
    def notes_state():
        return notes.state()

    @app.put("/api/notes")
    def choose_notes(body: NotesChoice):
        notes.choose(body.on, body.folder, body.in_folders)
        return notes.state()

    @app.get("/api/queue")
    def queue():
        now, paused = jobs.current(), store.queue_paused()
        return {"busy": jobs.busy(), "current": now and {"video_id": now, "progress": jobs.progress(now)}, "items": store.queue(),
                "paused": paused is not None, "reason": paused or "", "model": store.model(), "speeds": {name: speed for name, (_, speed) in MODELS.items()}}

    @app.post("/api/queue")
    def add_several(body: Several):
        added = jobs.add_lessons(body.video_ids, body.model)
        return {"added": added, "skipped": len(set(body.video_ids)) - added}

    @app.put("/api/queue", status_code=204)
    def pause_queue(body: Pause):
        jobs.pause(body.paused)

    @app.put("/api/queue/{id}/first", status_code=204)
    def put_first(id: int):
        store.put_first(id)

    @app.delete("/api/queue/{id}", status_code=204)
    def leave_queue(id: int):
        store.remove_from_queue(id)

    @app.get("/api/home")
    def home():
        return {"done": store.work_done(), "notes": {**notes.state(), "files": notes.files()}}

    @app.get("/api/about")
    def about():
        return {"version": version("lesson-stt")}

    @app.get("/api/fonts")
    def fonts():
        return korean_fonts()

    @app.get("/api/lessons")
    def lessons():
        return store.list()

    @app.get("/api/lessons/{video_id}")
    def lesson(video_id: str, captions_only: bool = False, revision: str = ""):
        opened = find(video_id)
        if opened.is_new:
            store.seen(video_id)
        if opened.status == "new":
            loader.load(video_id)
        progress = jobs.progress(video_id)
        now = f"{store.revision(video_id)}-{captions_only}"
        return {"lesson": store.get(video_id), "progress": progress, "revision": now,
                "check": checker.state(video_id), "fixes": store.fixes(video_id), "polish": polisher.state(video_id), "refining": polisher.refining,
                "waiting": [{"id": x.id, "place": n, "problem": x.problem} for n, x in enumerate(store.queue(), 1) if x.video_id == video_id],
                "audio": jobs.audio(video_id) is not None, "task": jobs.task(video_id),
                "sections": store.sections(video_id), "breaks": store.breaks(video_id),
                "outline_missing": store.outline_missing(video_id),
                "lines": None if revision == now else store.lines(video_id, captions_only)}

    @app.post("/api/lessons/{video_id}/recognize")
    def recognize(video_id: str, part: Part):
        find(video_id)
        return {"waiting": jobs.start(video_id, part.start, part.end, part.replace)}

    @app.post("/api/lessons/{video_id}/resume", status_code=204)
    def resume(video_id: str):
        find(video_id)
        if store.pending(video_id):
            jobs.resume(video_id)
        else:
            loader.load(video_id)

    @app.post("/api/lessons/{video_id}/stop", status_code=204)
    def stop(video_id: str):
        jobs.stop(video_id)

    @app.patch("/api/lessons/{video_id}/lines/{line_id}", status_code=204)
    def edit(video_id: str, line_id: int, body: Correction):
        if not (store.edit_readable if body.readable else store.edit)(video_id, line_id, body.text):
            raise HTTPException(404, "This line no longer exists.")

    @app.put("/api/lessons/{video_id}/lines/{line_id}/checked", status_code=204)
    def confirm(video_id: str, line_id: int, body: Text):
        if not store.confirm(video_id, line_id, body.text):
            raise HTTPException(404, "This line no longer exists.")

    @app.get("/api/lessons/{video_id}/audio")
    def audio(video_id: str):
        find(video_id)
        path = jobs.audio(video_id)
        if not path:
            raise HTTPException(404, "This lesson's audio isn't on this computer.")
        return FileResponse(path, media_type="audio/webm" if path.suffix == ".webm" else "audio/mp4")

    @app.post("/api/lessons/{video_id}/audio", status_code=204)
    def fetch_audio(video_id: str):
        find(video_id)
        jobs.fetch_audio(video_id)

    @app.get("/api/lessons/{video_id}/accuracy")
    def accuracy(video_id: str):
        lesson, pieces = find(video_id), store.checked_pieces(video_id)
        right = {(p[0].start, p[-1].end): " ".join(x.text for x in p) for p in pieces}
        rows: dict[tuple[str, str], list] = {}
        for t in store.trials(video_id):
            if (t.start, t.end) in right:
                rows.setdefault((t.model, t.terms), []).append(t)
        captions = store.sent_captions(video_id) if lesson.recognized else []
        said = {(a, b): [text for start, end, text in captions if a <= (start + end) / 2 < b] for a, b in right}
        said = {k: " ".join(texts) for k, texts in said.items() if None not in texts}
        spoken = lambda parts: sum(b - a for a, b in parts)
        return {
            "seconds": spoken(right), "terms": store.terms(video_id), "model": store.model(),
            "speeds": {name: MODELS[name][1] for name in ("accurate", "fast")},
            "before": score((x.text, x.original) for p in pieces for x in p if x.original is not None),
            "captions": score((right[k], text) for k, text in said.items()) if any(said.values()) else None,
            "captions_seconds": spoken(said),
            "trials": sorted(({"model": model, "terms": terms, "seconds": spoken((t.start, t.end) for t in some),
                               "score": score((right[t.start, t.end], t.text) for t in some)}
                              for (model, terms), some in rows.items()), key=lambda r: -(r["score"] or 0))}

    @app.post("/api/lessons/{video_id}/compare", status_code=204)
    def compare(video_id: str, body: Comparison):
        find(video_id)
        terms = store.terms(video_id)
        jobs.compare(video_id, [(m, t) for m in dict.fromkeys(body.models)
                                for t in ([terms, ""] if terms and body.without_terms else [terms])])

    @app.post("/api/lessons/{video_id}/check", status_code=204)
    def check(video_id: str):
        find(video_id)
        checker.start(video_id)

    @app.post("/api/lessons/{video_id}/check/stop", status_code=204)
    def stop_check(video_id: str):
        checker.stop()

    @app.post("/api/lessons/{video_id}/polish", status_code=204)
    def polish(video_id: str, body: Polish):
        find(video_id)
        if body.slides and jobs.busy():
            raise LessonError("busy", "Speech is being recognized, which needs all of the processor. Read the slides "
                              "when that has finished, or leave them out.")
        polisher.start(video_id, body.slides, body.style == "fluent")

    @app.post("/api/lessons/{video_id}/refine", status_code=204)
    def refine(video_id: str):
        find(video_id)
        polisher.refine(video_id)

    @app.post("/api/lessons/{video_id}/polish/stop", status_code=204)
    def stop_polish(video_id: str):
        polisher.stop()

    @app.post("/api/lessons/{video_id}/fixes", status_code=204)
    def settle(video_id: str, body: Decision):
        store.settle(video_id, body.ids, body.accept)

    @app.post("/api/lessons/{video_id}/suggest-terms")
    def suggest_terms(video_id: str):
        lesson = find(video_id)
        return {"terms": assistant.suggest_terms(lesson.title, lesson.playlist, store.lines(video_id), ask)}

    @app.get("/api/lessons/{video_id}/export")
    def export(video_id: str, format: Literal["md", "txt", "srt"] = "md", smooth: bool = False):
        lesson = find(video_id)
        name = md_name(lesson.title, video_id) if format == "md" else f"{lesson.title.replace('/', '_')}.{format}"
        lines = store.lines(video_id)
        if smooth:
            lines = [replace(x, text=x.readable) for x in lines if x.readable]
        if format == "srt":
            text = to_srt(lines)
        elif format == "txt":
            text = to_txt(lines, store.sections(video_id), store.breaks(video_id))
        else:
            text = to_md(lesson, lines, store.sections(video_id), store.breaks(video_id))
        kind = "markdown" if format == "md" else "plain"
        return Response(text, media_type=f"text/{kind}; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    @app.get("/api/search")
    def search(q: str):
        return store.search(q)

    @app.get("/api/lessons/{video_id}/settings")
    def settings(video_id: str):
        find(video_id)
        return {"terms": store.terms(video_id), "model": store.model(),
                "speeds": {name: speed for name, (_, speed) in MODELS.items()}}

    @app.put("/api/lessons/{video_id}/settings", status_code=204)
    def save_settings(video_id: str, body: Settings):
        find(video_id)
        store.set_terms(video_id, body.terms.strip())
        store.set_model(body.model)

    static = Path(__file__).parent / "static"
    if static.exists():
        app.mount("/", StaticFiles(directory=static, html=True))
    return app


def _already_running() -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/api/lessons", timeout=2) as r:
            return r.headers.get("X-App") == "lesson-stt"
    except OSError:
        return False


def main() -> None:
    give_output()
    add_tool_folders()
    logging.basicConfig(level=logging.WARNING)
    desktop = "--app" in sys.argv  # started from the app menu, so there is no terminal
    if _already_running():
        open_window(URL)
        return
    home = data_folder()
    store = Store(home / "lessons.db")
    jobs, loader = Jobs(store, home / "audio"), CaptionLoader(store)
    pages, notes = Pages(), Notes(store)
    app = create_app(store, jobs, loader, pages=pages, notes=notes)
    server = uvicorn.Server(uvicorn.Config(app, "127.0.0.1", PORT,
                                           log_level="warning", timeout_graceful_shutdown=2))

    def stop() -> None:
        server.should_exit = True

    def when_ready() -> None:
        while not server.started:
            if server.should_exit:
                return
            threading.Event().wait(0.1)
        jobs.resume_interrupted()  # only once the port is ours, so two copies never share a job
        loader.enqueue_new()
        notes.start()
        threading.Thread(target=keep_awake, args=(app.state.busy,), daemon=True).start()
        if "--no-browser" not in sys.argv:
            open_window(URL)
        if desktop:
            quit_when_closed(pages, app.state.busy, stop)
        else:
            print(f"GaNaDa-Scribe is open at {URL}. Press Ctrl+C here to quit.")

    threading.Thread(target=when_ready, daemon=True).start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass  # Ctrl+C is a normal way to quit
    except SystemExit:
        if desktop:
            notify(f"The app couldn't start, because another program is using port {PORT}.")
        raise
