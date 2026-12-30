"""Keeps a Markdown file of every lesson in a folder, for note apps to read."""
import hashlib
import os
import threading
import time
from dataclasses import replace
from datetime import date
from pathlib import Path

from .export import md_name, to_md
from .store import Lesson, Store
from .system import WINDOWS, documents
from .types import LessonError

FOLDER = documents() / "Korean Lessons"


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _on_disk(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


class Notes:
    """Files that were changed or put there by anyone else are never written over or removed."""

    def __init__(self, store: Store, folder: Path = FOLDER):
        self._store, self._default = store, folder
        self._lock, self._wake, self._ended = threading.Lock(), threading.Event(), False
        self._thread: threading.Thread | None = None
        self._seen = -1
        self.error: str | None = None
        self.kept: list[str] = []  # lessons whose file was left alone

    def folder(self) -> Path:
        return Path(self._store.notes_folder() or self._default)

    def state(self) -> dict:
        return {"on": self._store.notes_on(), "folder": str(self.folder()), "in_folders": self._store.notes_in_folders(), "error": self.error, "kept": self.kept}

    def files(self) -> list[dict]:
        """The lessons' files that are there, the ones changed last first."""
        found = []
        for id, path in self._store.note_paths().items():
            try:
                found.append({"video_id": id, "name": Path(path).stem, "changed": Path(path).stat().st_mtime})
            except OSError:  # moved or deleted by the user
                pass
        return sorted(found, key=lambda x: -x["changed"])

    def choose(self, on: bool, folder: str, in_folders: bool = False) -> None:
        path = Path(folder.strip() or self._default).expanduser()
        if on:
            if not path.is_absolute():
                raise LessonError("folder", "Enter the whole path of the folder, beginning with " + (r"a drive, such as C:\, or ~." if WINDOWS else "/ or ~."))
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise LessonError("folder", f"This folder can't be used: {e.strerror}.") from None
            if not os.access(path, os.W_OK):
                raise LessonError("folder", "This app isn't allowed to write in this folder.")
        self._store.set_notes(on, str(path), in_folders)
        self._wake.set()

    def wake(self) -> None:
        """Look for changes now, not at the next regular time."""
        self._wake.set()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread:
            self._ended = True
            self._wake.set()
            self._thread.join()
            self.update()  # what changed last

    def _run(self) -> None:
        while not self._ended:
            began = time.monotonic()
            self.update()
            # A long job changes a lesson all the time: spend at most about 3% of the time on this.
            self._wake.wait(max(10.0, 30 * (time.monotonic() - began)))
            self._wake.clear()

    def update(self) -> None:
        """Write the files of the lessons that changed."""
        with self._lock:
            changes = self._store.changes()
            if changes == self._seen and not self.error:
                return
            self.error, kept = None, []
            if self._store.notes_on():
                folder, used, places = self.folder(), set(), self._store.places() if self._store.notes_in_folders() else {}
                for lesson in self._store.list():
                    try:
                        if not self._save(lesson, folder, used, places):
                            kept.append(lesson.title)
                    except OSError as e:
                        self.error = f"The files couldn't be saved in {folder}: {e.strerror}."
                        break
            self.kept, self._seen = kept, changes

    def _save(self, lesson: Lesson, folder: Path, used: set[str], places: dict[str, list[str]]) -> bool:
        """False if someone else's file is in the way."""
        inside = places.get(lesson.video_id)  # moved out of its playlist by the user
        if inside is None:
            inside = places.get(lesson.playlist_id, []) + ([lesson.playlist] if lesson.playlist else [])
        place = folder.joinpath(*(md_name(name, "folder")[:-3] for name in inside))
        path = place / md_name(lesson.title, lesson.video_id)
        if str(path).casefold() in used:
            path = path.with_name(f"{path.stem} {lesson.video_id}.md")
        used.add(str(path).casefold())
        if lesson.status == "running":
            return True  # once it has ended
        store, id = self._store, lesson.video_id
        lines = [replace(x, text=x.readable) for x in store.lines(id) if x.readable]
        if not lines:
            return True
        old, wrote, day = store.note(id) or (None, None, str(date.today()))
        text = to_md(lesson, lines, store.sections(id), store.breaks(id), date.fromisoformat(day))
        new = _hash(text)
        if old == str(path) and wrote == new:
            return True  # even if the file was deleted or edited since
        there = _on_disk(path)
        if there is not None and there != new and not (old == str(path) and there == wrote):
            return False
        before = Path(old) if old and old != str(path) and Path(old).is_relative_to(folder) else None
        if before and _on_disk(before) not in (None, wrote):
            return False  # the lesson was renamed, but its file has been edited
        if there != new:
            place.mkdir(parents=True, exist_ok=True)
            part = path.with_name(f".{id}.part")  # note apps skip names that begin with a dot
            part.write_text(text, encoding="utf-8", newline="\n")
            part.replace(path)
        if before:
            before.unlink(missing_ok=True)
            for left in before.parents:
                if left == folder:
                    break
                try:
                    left.rmdir()
                except OSError:  # something else is in it
                    break
        store.set_note(id, str(path), new, day)
        return True
