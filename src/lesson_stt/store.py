"""Saved lessons. Captions are the base text; recognized ranges are laid over them."""
from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .lines import sentence_lines
from .accuracy import Checked, Trial, pieces
from .types import LessonError, Playlist, Segment, Source, VideoInfo

Status = Literal["new", "ready", "no_captions", "running", "interrupted", "failed"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS lessons (
    video_id TEXT PRIMARY KEY, title TEXT NOT NULL, duration REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'new', error TEXT, embeddable INTEGER NOT NULL DEFAULT 1,
    playlist_id TEXT, playlist TEXT, position INTEGER NOT NULL DEFAULT 0,
    channel TEXT, channel_url TEXT, is_new INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS ranges (
    id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES lessons,
    start REAL NOT NULL, end REAL NOT NULL, done_to REAL NOT NULL);
CREATE TABLE IF NOT EXISTS lines (
    id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES lessons,
    source TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL, text TEXT NOT NULL,
    edited INTEGER NOT NULL DEFAULT 0, confidence REAL, smooth TEXT, refined INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS lines_by_video ON lines (video_id, start);
CREATE TABLE IF NOT EXISTS fixes (
    id INTEGER PRIMARY KEY, line_id INTEGER NOT NULL REFERENCES lines,
    wrong TEXT NOT NULL, right TEXT NOT NULL, reason TEXT NOT NULL, source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sections (
    video_id TEXT NOT NULL REFERENCES lessons, start REAL NOT NULL, title TEXT NOT NULL,
    summary TEXT NOT NULL, draft INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS slides (
    video_id TEXT NOT NULL REFERENCES lessons, start INTEGER NOT NULL, text TEXT NOT NULL,
    PRIMARY KEY (video_id, start));
CREATE TABLE IF NOT EXISTS heard (
  video_id TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS heard_by_video ON heard (video_id, start);
CREATE TABLE IF NOT EXISTS truth (
    video_id TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL, text TEXT NOT NULL, original TEXT,
    PRIMARY KEY (video_id, start));
CREATE TABLE IF NOT EXISTS trials (
    video_id TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL, model TEXT NOT NULL, terms TEXT NOT NULL,
    text TEXT NOT NULL, PRIMARY KEY (video_id, start, end, model, terms));
CREATE TABLE IF NOT EXISTS bookmarks (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, parent INTEGER REFERENCES folders);
CREATE TABLE IF NOT EXISTS folder_items (
    item_id TEXT PRIMARY KEY, folder_id INTEGER NOT NULL REFERENCES folders);
CREATE TABLE IF NOT EXISTS notes (
  video_id TEXT PRIMARY KEY, path TEXT NOT NULL, hash TEXT NOT NULL, saved TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS queue (
    id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES lessons, start REAL, end REAL, again INTEGER NOT NULL,
    model TEXT NOT NULL, place REAL NOT NULL, problem TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# A caption is hidden once recognition has covered the moment it starts.
VISIBLE = """(l.source = 'stt' OR NOT EXISTS (
    SELECT 1 FROM ranges r WHERE r.video_id = l.video_id AND l.start >= r.start AND l.start < r.done_to))"""


# Recognition was unsure of this line, and the user hasn't settled it yet. See docs/benchmark.md for the number.
UNCLEAR_BELOW = -0.4
BREAK = 5 * 60  # seconds of silence shown as a pause
CHECKED = "EXISTS (SELECT 1 FROM truth t WHERE t.video_id = l.video_id AND t.start = l.start AND t.text = l.text)"
UNCLEAR = f"(NOT l.edited AND coalesce(l.confidence < {UNCLEAR_BELOW}, 0) AND NOT {CHECKED})"


@dataclass
class Lesson:
    video_id: str
    title: str
    duration: float
    status: Status
    error: str | None
    embeddable: bool
    playlist: str | None
    position: int
    has_captions: bool
    recognized: list[tuple[float, float]]
    playlist_id: str | None = None
    channel: str | None = None
    channel_url: str | None = None
    pending: list[tuple[float, float]] = field(default_factory=list)  # asked for, but not recognized yet
    is_new: bool = False  # found by refreshing its playlist, and not opened yet


@dataclass
class Line:
    id: int
    start: float
    end: float
    text: str
    source: Source
    unclear: bool = False
    smooth: str | None = None  # the readable version; "" when it became part of the line before
    edited: bool = False
    checked: bool = False  # the user has listened and confirmed the text
    refined: int = 0  # whether the readable text has been gone over again; 2 is the user's own wording

    @property
    def readable(self) -> str:
        return self.text if self.smooth is None or self.edited else self.smooth


@dataclass
class Bookmark:
    """A playlist or video saved for later. `video_id` is the lesson it opens, once it has been added."""
    id: str
    kind: Literal["playlist", "video"]
    title: str
    video_id: str | None


@dataclass
class Folder:
    """The user's own folder in the lesson list. `items` are ids of playlists and videos."""
    id: int
    name: str
    parent: int | None
    items: list[str]


@dataclass
class Section:
    """A topic of the lesson, from its start to the next one."""
    start: float
    title: str
    summary: str


@dataclass
class Fix:
    """A suggested correction of one or more words in a line."""
    id: int
    line_id: int
    wrong: str
    right: str
    reason: str
    source: str


@dataclass
class Range:
    id: int
    start: float
    end: float
    done_to: float


@dataclass
class Waiting:
    """A part of a lesson that waits to be recognized. Without a start, what is left of a stopped job."""
    id: int
    video_id: str
    start: float | None
    end: float | None
    again: bool  # the user agreed to lose what is there
    model: str
    problem: str | None  # why it was passed over


@dataclass
class Hit:
    video_id: str
    title: str
    line: Line


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)  # only for this user
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.RLock()
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)
        self._upgrade()

    def _upgrade(self) -> None:
        """Bring a database made by an older version up to date."""
        with self._db:
            for table, name, kind in (("lines", "confidence", "REAL"), ("lines", "smooth", "TEXT"), ("lines", "refined", "INTEGER NOT NULL DEFAULT 0"), ("lessons", "channel", "TEXT"),
                                      ("lessons", "channel_url", "TEXT"), ("lessons", "is_new", "INTEGER NOT NULL DEFAULT 0")):
                if name not in [c[1] for c in self._db.execute(f"PRAGMA table_info({table})")]:
                    self._db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
            if self._db.execute("PRAGMA user_version").fetchone()[0] < 1:  # lines used to hold several sentences
                for line_id, start, end, text, sure in self._db.execute(
                        """SELECT id, start, end, text, confidence FROM lines
                           WHERE NOT edited AND id NOT IN (SELECT line_id FROM fixes)""").fetchall():
                    first, *others = list(sentence_lines([Segment(start, end, text, sure)])) or [None]
                    if others:
                        self._db.execute("UPDATE lines SET end = ?, text = ? WHERE id = ?", (first.end, first.text, line_id))
                        self._db.executemany(
                            """INSERT INTO lines (video_id, source, start, end, text, confidence)
                               SELECT video_id, source, ?, ?, ?, ? FROM lines WHERE id = ?""",
                            [(x.start, x.end, x.text, x.confidence, line_id) for x in others])
                self._db.execute("PRAGMA user_version = 1")
            if self._db.execute("SELECT 1 FROM sqlite_master WHERE name = 'categories'").fetchone():  # before folders, there was one level
                self._db.execute("INSERT INTO folders (id, name) SELECT id, name FROM categories")
                self._db.execute("INSERT INTO folder_items SELECT item_id, category_id FROM category_items")
                self._db.execute("DROP TABLE category_items")
                self._db.execute("DROP TABLE categories")

    def _write(self, sql: str, args=()) -> sqlite3.Cursor:
        with self._lock, self._db:
            return self._db.execute(sql, args)

    def _read(self, sql: str, args=()) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def add_playlist(self, p: Playlist) -> list[str]:
        """Add a playlist's lessons, or bring it up to date. Returns the titles that are new in a playlist added before."""
        with self._lock, self._db:
            known = {r[0] for r in self._db.execute("SELECT video_id FROM lessons")}
            again = self._db.execute("UPDATE lessons SET playlist = ? WHERE playlist_id = ?", (p.title, p.playlist_id)).rowcount > 0
            new = [v for v in p.videos if again and v.video_id not in known]
            for position, v in enumerate(p.videos):
                self._db.execute(
                    """INSERT INTO lessons (video_id, title, duration, playlist_id, playlist, position, channel, channel_url, is_new)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (video_id) DO UPDATE SET
                       channel = coalesce(excluded.channel, channel), channel_url = coalesce(excluded.channel_url, channel_url),
                       playlist_id = excluded.playlist_id, playlist = excluded.playlist,
                       position = excluded.position""",
                    (v.video_id, v.title, v.duration, p.playlist_id, p.title, position, v.channel, v.channel_url, v in new))
            return [v.title for v in new]

    def retry_captions(self, playlist_id: str) -> None:
        """YouTube often adds captions some time after a video. Have the loader look again where there were none."""
        self._write("UPDATE lessons SET status = 'new' WHERE playlist_id = ? AND status = 'no_captions'", (playlist_id,))

    def seen(self, video_id: str) -> None:
        self._write("UPDATE lessons SET is_new = 0 WHERE video_id = ?", (video_id,))

    def add_lesson(self, info: VideoInfo) -> Lesson:
        self._write(
            """INSERT INTO lessons (video_id, title, duration, embeddable, channel, channel_url) VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT (video_id) DO UPDATE SET title = excluded.title,
               duration = excluded.duration, embeddable = excluded.embeddable,
               channel = coalesce(excluded.channel, channel), channel_url = coalesce(excluded.channel_url, channel_url)""",
            (info.video_id, info.title, info.duration, info.embeddable, info.channel, info.channel_url))
        return self.get(info.video_id)

    def set_captions(self, video_id: str, source: Source, segments: list[Segment]) -> None:
        with self._lock, self._db:
            if self._db.execute("SELECT 1 FROM lines WHERE video_id = ? AND source != 'stt'", (video_id,)).fetchone():
                return
            self._db.executemany(
                "INSERT INTO lines (video_id, source, start, end, text) VALUES (?, ?, ?, ?, ?)",
                [(video_id, source, s.start, s.end, s.text) for s in segments])

    def _lessons(self, where: str = "", args=()) -> list[Lesson]:
        with self._lock:
            rows = self._read(
                f"""SELECT video_id, title, duration, status, error, embeddable, playlist, position,
                    EXISTS (SELECT 1 FROM lines l WHERE l.video_id = lessons.video_id AND l.source != 'stt'), playlist_id, channel, channel_url, is_new
                    FROM lessons {where} ORDER BY playlist IS NULL, playlist, playlist_id, position, rowid DESC""",
                args)
            done: dict[str, list] = {}
            for vid, start, end in self._read(
                    "SELECT video_id, start, done_to FROM ranges WHERE done_to > start ORDER BY start"):
                done.setdefault(vid, []).append((start, end))
            left: dict[str, list] = {}
            for vid, start, end in self._read("SELECT video_id, done_to, end FROM ranges WHERE done_to < end ORDER BY done_to"):
                left.setdefault(vid, []).append((start, end))
        return [Lesson(*r[:5], bool(r[5]), r[6], r[7], bool(r[8]), done.get(r[0], []), *r[9:12], left.get(r[0], []), bool(r[12])) for r in rows]

    def get(self, video_id: str) -> Lesson | None:
        return next(iter(self._lessons("WHERE video_id = ?", (video_id,))), None)

    def list(self) -> list[Lesson]:
        return self._lessons()

    def lines(self, video_id: str, captions_only: bool = False) -> list[Line]:
        shown = "l.source != 'stt'" if captions_only else VISIBLE
        return [Line(*r[:5], bool(r[5]), r[6], bool(r[7]), bool(r[8]), r[9]) for r in self._read(
            f"SELECT id, start, end, text, source, {UNCLEAR}, smooth, edited, {CHECKED}, refined FROM lines l WHERE video_id = ? AND {shown} ORDER BY start, id",
            (video_id,))]

    def replaced_captions(self, video_id: str) -> list[Line]:
        """The captions that recognized text is shown instead of: a second version of the same speech."""
        return [Line(*r) for r in self._read(
            f"SELECT id, start, end, text, source FROM lines l WHERE video_id = ? AND NOT {VISIBLE} ORDER BY start, id",
            (video_id,))]

    def set_heard(self, video_id: str, start: float, end: float, words: list[Segment]) -> None:
        """What the second listener heard from start to end."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM heard WHERE video_id = ? AND start >= ? AND start < ?", (video_id, start, end))
            self._db.executemany("INSERT INTO heard VALUES (?, ?, ?, ?)", [(video_id, x.start, x.end, x.text) for x in words])

    def heard(self, video_id: str) -> list[Segment]:
        return [Segment(*r) for r in self._read("SELECT start, end, text FROM heard WHERE video_id = ? ORDER BY start", (video_id,))]

    def whole_lines(self, video_id: str, start: float, end: float) -> tuple[float, float]:
        """The part, widened so that it doesn't cut through a visible line."""
        lines = self.lines(video_id)
        return (min([start, *(x.start for x in lines if x.start < start < x.end)]),
                max([end, *(x.end for x in lines if x.start < end < x.end)]))

    def add_ranges(self, video_id: str, start: float, end: float) -> list[Range]:
        """Queue what isn't recognized yet in this part. What is left of older parts outside it stays pending."""
        with self._lock, self._db:
            gaps, pos = [], start
            for a, b in self._db.execute(
                    "SELECT start, done_to FROM ranges WHERE video_id = ? AND done_to > max(start, ?) AND start < ? ORDER BY start",
                    (video_id, start, end)).fetchall():
                if a > pos:
                    gaps.append((pos, a))
                pos = max(pos, b)
            if end > pos:
                gaps.append((pos, end))
            if gaps:
                left = [(x, y) for a, b in self._db.execute(
                    "SELECT done_to, end FROM ranges WHERE video_id = ? AND done_to < end", (video_id,)).fetchall()
                    for x, y in ((a, min(b, start)), (max(a, end), b)) if y > x]
                self._db.execute("DELETE FROM ranges WHERE video_id = ? AND done_to = start", (video_id,))
                self._db.execute("UPDATE ranges SET end = done_to WHERE video_id = ?", (video_id,))
                self._db.executemany("INSERT INTO ranges (video_id, start, end, done_to) VALUES (?, ?, ?, ?)",
                                     [(video_id, a, b, a) for a, b in left])
            return [Range(self._db.execute(
                "INSERT INTO ranges (video_id, start, end, done_to) VALUES (?, ?, ?, ?)",
                (video_id, a, b, a)).lastrowid, a, b, a) for a, b in gaps]

    def corrected_captions(self, video_id: str, start: float, end: float) -> int:
        """How many captions the user corrected would be hidden by recognizing this part."""
        return self._read(f"""SELECT count(*) FROM lines l WHERE video_id = ? AND edited AND source != 'stt'
                              AND start >= ? AND start < ? AND {VISIBLE}""", (video_id, start, end))[0][0]

    def clear_part(self, video_id: str, start: float, end: float) -> None:
        """Forget the recognized lines in this part, so it can be recognized again."""
        with self._lock, self._db:
            self._db.execute("""DELETE FROM fixes WHERE line_id IN (SELECT id FROM lines
                                WHERE video_id = ? AND source = 'stt' AND start >= ? AND start < ?)""",
                             (video_id, start, end))
            self._db.execute("DELETE FROM lines WHERE video_id = ? AND source = 'stt' AND start >= ? AND start < ?",
                             (video_id, start, end))
            for rid, a, done, last in self._db.execute(
                    "SELECT id, start, done_to, end FROM ranges WHERE video_id = ? AND done_to > ? AND start < ?",
                    (video_id, start, end)).fetchall():
                self._db.execute("DELETE FROM ranges WHERE id = ?", (rid,))
                self._db.executemany("INSERT INTO ranges (video_id, start, end, done_to) VALUES (?, ?, ?, ?)",
                                     [(video_id, x, y, y) for x, y in ((a, start), (end, done)) if y > x] +
                                     [(video_id, done, last, done)] * (last > done))

    def pending(self, video_id: str) -> list[Range]:
        return [Range(*r) for r in self._read(
            "SELECT id, start, end, done_to FROM ranges WHERE video_id = ? AND done_to < end ORDER BY start",
            (video_id,))]

    def append(self, range_id: int, seg: Segment) -> None:
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO lines (video_id, source, start, end, text, confidence)
                   SELECT video_id, 'stt', ?, ?, ?, ? FROM ranges WHERE id = ?""",
                (seg.start, seg.end, seg.text, seg.confidence, range_id))
            self._db.execute("UPDATE ranges SET done_to = min(end, max(done_to, ?)) WHERE id = ?",
                             (seg.end, range_id))

    def finish_range(self, range_id: int) -> None:
        self._write("UPDATE ranges SET done_to = end WHERE id = ?", (range_id,))

    def set_caption_status(self, video_id: str, status: Status, error: str | None = None) -> None:
        """Like set_status, but a recognition job that has started meanwhile wins."""
        self._write("UPDATE lessons SET status = ?, error = ? WHERE video_id = ? AND status != 'running'",
                    (status, error, video_id))

    def set_status(self, video_id: str, status: Status, error: str | None = None) -> None:
        self._write("UPDATE lessons SET status = ?, error = ? WHERE video_id = ?", (status, error, video_id))

    def edit(self, video_id: str, line_id: int, text: str) -> bool:
        with self._lock, self._db:
            found = self._db.execute("UPDATE lines SET text = ?, edited = 1, smooth = NULL WHERE id = ? AND video_id = ?",
                                     (text, line_id, video_id)).rowcount == 1
            if found:
                self._show_joined(video_id, {line_id})
                self._db.execute("DELETE FROM fixes WHERE line_id = ?", (line_id,))
            return found

    def edit_readable(self, video_id: str, line_id: int, text: str) -> bool:
        """Correct the readable version only. What was recognized stays as it is."""
        return self._write("UPDATE lines SET smooth = ?, refined = 2 WHERE id = ? AND video_id = ? AND smooth IS NOT NULL AND NOT edited",
                           (text, line_id, video_id)).rowcount == 1

    def _show_joined(self, video_id: str, ids: set[int]) -> None:
        """These lines have lost their readable text. Lines whose words had moved into it show their own again."""
        joined, lost = [], False
        for x in self.lines(video_id):
            lost = x.id in ids or lost and x.smooth == ""
            if lost and x.smooth == "":
                joined.append((x.id,))
        self._db.executemany("UPDATE lines SET smooth = text, refined = 0 WHERE id = ?", joined)

    def confirm(self, video_id: str, line_id: int, text: str) -> bool:
        """The user has listened to this line, and this is what was said. Kept even if the line is recognized again."""
        with self._lock, self._db:
            line = self._db.execute("SELECT start, end, text, edited FROM lines WHERE id = ? AND video_id = ?",
                                    (line_id, video_id)).fetchone()
            if not line:
                return False
            start, end, before, edited = line
            known = self._db.execute("SELECT original FROM truth WHERE video_id = ? AND start = ?", (video_id, start)).fetchone()
            original = before if not edited else known[0] if known else None
            # Recognizing again may have cut the lines elsewhere: this one takes the place of those it covers.
            self._db.execute("""DELETE FROM truth WHERE video_id = :id AND ((start + end) / 2 BETWEEN :a AND :b
                                OR (:a + :b) / 2 BETWEEN start AND end)""", {"id": video_id, "a": start, "b": end})
            self._db.execute("INSERT OR REPLACE INTO truth VALUES (?, ?, ?, ?, ?)", (video_id, start, end, text, original))
            if text != before:
                self._db.execute("UPDATE lines SET text = ?, edited = 1, smooth = NULL WHERE id = ?", (text, line_id))
                self._show_joined(video_id, {line_id})
            self._db.execute("DELETE FROM fixes WHERE line_id = ?", (line_id,))
            return True

    def checked_pieces(self, video_id: str) -> list[list[Checked]]:
        checked = [Checked(*r) for r in self._read(
            "SELECT start, end, text, original FROM truth WHERE video_id = ? ORDER BY start", (video_id,))]
        middle = "(l.start + l.end) / 2"
        unchecked = self._read(
            f"""SELECT start, end FROM lines l WHERE video_id = ? AND {VISIBLE} AND NOT EXISTS (
                SELECT 1 FROM truth t WHERE t.video_id = l.video_id AND {middle} BETWEEN t.start AND t.end)""", (video_id,)) if checked else []
        return pieces(checked, unchecked)

    def sent_captions(self, video_id: str) -> list[tuple[float, float, str | None]]:
        """YouTube's captions before any correction. None where that text isn't known any more."""
        return self._read(
            """SELECT start, end, CASE WHEN NOT edited THEN text ELSE (SELECT original FROM truth t
                   WHERE t.video_id = l.video_id AND t.start = l.start AND t.text = l.text) END
               FROM lines l WHERE video_id = ? AND source != 'stt' ORDER BY start, id""", (video_id,))

    def add_trial(self, video_id: str, t: Trial) -> None:
        self._write("INSERT OR REPLACE INTO trials VALUES (?, ?, ?, ?, ?, ?)", (video_id, t.start, t.end, t.model, t.terms, t.text))

    def trials(self, video_id: str) -> list[Trial]:
        return [Trial(*r) for r in self._read(
            "SELECT start, end, model, terms, text FROM trials WHERE video_id = ? ORDER BY start", (video_id,))]

    def fixes(self, video_id: str) -> list[Fix]:
        return [Fix(*r) for r in self._read(
            """SELECT f.id, f.line_id, f.wrong, f.right, f.reason, f.source FROM fixes f
               JOIN lines l ON l.id = f.line_id WHERE l.video_id = ? ORDER BY l.start, f.id""", (video_id,))]

    def suggest(self, checked: list[Line], fixes: list[Fix]) -> None:
        """Replace the suggestions for these lines, except where the user has changed or confirmed the line since."""
        with self._lock, self._db:
            for line in checked:
                if not self._db.execute(f"SELECT 1 FROM lines l WHERE id = ? AND start = ? AND text = ? AND NOT edited AND NOT {CHECKED}",
                                        (line.id, line.start, line.text)).fetchone():
                    continue
                self._db.execute("DELETE FROM fixes WHERE line_id = ?", (line.id,))
                self._db.executemany(
                    "INSERT INTO fixes (line_id, wrong, right, reason, source) VALUES (?, ?, ?, ?, ?)",
                    [(f.line_id, f.wrong, f.right, f.reason, f.source) for f in fixes if f.line_id == line.id])

    def settle(self, video_id: str, ids: list[int], accept: bool) -> None:
        """Accept or reject suggestions. Either way the user has looked at the line, so it is no longer unclear."""
        with self._lock, self._db:
            changed = set()
            for f in self.fixes(video_id):
                if f.id not in ids:
                    continue
                if accept:
                    text, edited = self._db.execute("SELECT text, edited FROM lines WHERE id = ?", (f.line_id,)).fetchone()
                    if text.count(f.wrong) != 1:  # another fix changed the line, so it isn't certain which words are meant
                        continue
                    if not edited:
                        self._db.execute("UPDATE lines SET text = ?, smooth = NULL WHERE id = ?", (text.replace(f.wrong, f.right), f.line_id))
                        changed.add(f.line_id)
                self._db.execute("UPDATE lines SET confidence = NULL WHERE id = ?", (f.line_id,))
                self._db.execute("DELETE FROM fixes WHERE id = ?", (f.id,))
            self._show_joined(video_id, changed)

    def search(self, query: str, limit: int = 200) -> list[Hit]:
        query = query.strip()
        if not query:
            return []
        pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return [Hit(r[0], r[1], Line(*r[2:])) for r in self._read(
            f"""SELECT v.video_id, v.title, l.id, l.start, l.end,
                       CASE WHEN NOT l.edited AND l.smooth LIKE :words ESCAPE '\\' THEN l.smooth ELSE l.text END, l.source
                FROM lines l JOIN lessons v USING (video_id)
                WHERE (l.text LIKE :words ESCAPE '\\' OR NOT l.edited AND l.smooth LIKE :words ESCAPE '\\') AND {VISIBLE}
                ORDER BY v.playlist IS NULL, v.playlist, v.playlist_id, v.position, v.rowid, l.start LIMIT :most""",
            {"words": pattern, "most": limit})]

    def revision(self, video_id: str) -> str:
        """Changes whenever recognition adds to the visible lines, or a piece of the readable version is made or refined."""
        return "-".join(str(x) for x in self._read(
            """SELECT (SELECT count(*) FROM lines WHERE video_id = ?),
               (SELECT coalesce(sum(done_to - start), 0) FROM ranges WHERE video_id = ?),
               (SELECT count(smooth) FROM lines WHERE video_id = ?), (SELECT count(*) FROM lines WHERE video_id = ? AND refined)""",
            (video_id,) * 4)[0])

    def save_smooth(self, video_id: str, lines: list[Line], smooth: dict[int, str], topics: list[Section]) -> None:
        """Keep one finished piece, except for lines that have changed since they were read."""
        with self._lock, self._db:
            kept = {x.id for x in lines if not self._db.execute(
                "UPDATE lines SET smooth = ?, refined = 0 WHERE id = ? AND start = ? AND text = ? AND NOT edited",
                (smooth[x.id], x.id, x.start, x.text)).rowcount}
            self._show_joined(video_id, kept)
            self._db.execute("DELETE FROM sections WHERE video_id = ? AND draft AND start BETWEEN ? AND ?",
                             (video_id, lines[0].start, lines[-1].start))
            self._add_sections(video_id, topics, True)

    def clear_smooth(self, video_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE lines SET smooth = NULL, refined = 0 WHERE video_id = ?", (video_id,))
            self._db.execute("DELETE FROM sections WHERE video_id = ? AND draft", (video_id,))

    def save_refined(self, lines: list[Line], better: dict[int, str]) -> int:
        """Keep one refined piece, and tell how many lines it changed. What the user changed meanwhile stays."""
        with self._lock, self._db:
            return sum([self._db.execute(
                """UPDATE lines SET smooth = ?, refined = 1
                   WHERE id = ? AND start = ? AND text = ? AND smooth = ? AND NOT refined AND NOT edited""",
                (better.get(x.id, x.smooth), x.id, x.start, x.text, x.smooth)).rowcount and x.id in better for x in lines])

    def clear_refined(self, video_id: str) -> None:
        """Have the readable text gone over again, except where the user has worded it."""
        self._write("UPDATE lines SET refined = 0 WHERE video_id = ? AND refined = 1", (video_id,))

    def add_slide(self, video_id: str, start: int, text: list[str]) -> None:
        self._write("INSERT OR REPLACE INTO slides VALUES (?, ?, ?)", (video_id, start, "\n".join(text)))

    def slides(self, video_id: str) -> list[tuple[int, list[str]]]:
        """The text on screen, by time."""
        return [(at, text.split("\n") if text else []) for at, text in self._read(
            "SELECT start, text FROM slides WHERE video_id = ? ORDER BY start", (video_id,))]

    def set_outline(self, video_id: str, sections: list[Section]) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM sections WHERE video_id = ? AND NOT draft", (video_id,))
            self._add_sections(video_id, sections, False)

    def _add_sections(self, video_id: str, sections: list[Section], draft: bool) -> None:
        self._db.executemany("INSERT INTO sections VALUES (?, ?, ?, ?, ?)",
                             [(video_id, s.start, s.title, s.summary, draft) for s in sections])

    def sections(self, video_id: str, draft: bool = False) -> list[Section]:
        return [Section(*r) for r in self._read(
            "SELECT start, title, summary FROM sections WHERE video_id = ? AND draft = ? ORDER BY start", (video_id, draft))]

    def outline_missing(self, video_id: str) -> bool:
        """Topics were found, but the run ended before the outline was made from them."""
        return bool(self.sections(video_id, draft=True)) and not self.sections(video_id)

    def breaks(self, video_id: str) -> list[tuple[float, float]]:
        """Long silences. Without captions, only inside what was recognized, as the rest is simply unknown."""
        lesson, lines = self.get(video_id), self.lines(video_id)
        ends = [0.0]
        for x in lines:
            ends.append(max(ends[-1], x.end))
        return [(a, x.start) for a, x in zip(ends, lines) if x.start - a >= BREAK and
                (lesson.has_captions or any(s <= a and x.start <= e for s, e in lesson.recognized))]

    def add_bookmark(self, id: str, kind: str, title: str) -> None:
        self._write("INSERT INTO bookmarks VALUES (?, ?, ?) ON CONFLICT (id) DO UPDATE SET title = excluded.title", (id, kind, title))

    def remove_bookmark(self, id: str) -> None:
        self._write("DELETE FROM bookmarks WHERE id = ?", (id,))

    def bookmarks(self) -> list[Bookmark]:
        return [Bookmark(*r) for r in self._read(
            """SELECT id, kind, title, (SELECT video_id FROM lessons l
                   WHERE CASE b.kind WHEN 'playlist' THEN l.playlist_id ELSE l.video_id END = b.id ORDER BY position LIMIT 1)
               FROM bookmarks b ORDER BY rowid DESC""")]

    def folders(self) -> list[Folder]:
        with self._lock:
            found = [Folder(*r, []) for r in self._read("SELECT id, name, parent FROM folders ORDER BY id")]
            by_id = {f.id: f for f in found}
            for item, folder in self._read("SELECT item_id, folder_id FROM folder_items ORDER BY rowid"):
                by_id[folder].items.append(item)
        return found

    def places(self) -> dict[str, list[str]]:
        """For each playlist and video in a folder, the names of the folders that lead to it."""
        folders = {f.id: f for f in self.folders()}

        def path(id: int | None) -> list[str]:
            return [*path(folders[id].parent), folders[id].name] if id is not None else []
        return {item: path(f.id) for f in folders.values() for item in f.items}

    def _check_name(self, name: str, parent: int | None, but: int | None = None) -> None:
        if any(f.parent == parent and f.id != but and f.name.casefold() == name.casefold() for f in self.folders()):
            raise LessonError("duplicate", f"There is already a folder called “{name}” there.")

    def add_folder(self, name: str, parent: int | None) -> int | None:
        with self._lock:
            if parent is not None and parent not in [f.id for f in self.folders()]:
                return None
            self._check_name(name, parent)
            return self._write("INSERT INTO folders (name, parent) VALUES (?, ?)", (name, parent)).lastrowid

    def rename_folder(self, id: int, name: str) -> bool:
        with self._lock:
            folder = next((f for f in self.folders() if f.id == id), None)
            if folder:
                self._check_name(name, folder.parent, id)
                self._write("UPDATE folders SET name = ? WHERE id = ?", (name, id))
            return folder is not None

    def move_folder(self, id: int, parent: int | None) -> bool:
        with self._lock:
            folders = {f.id: f for f in self.folders()}
            if id not in folders or parent is not None and parent not in folders:
                return False
            above = parent
            while above is not None:
                if above == id:
                    raise LessonError("inside_itself", "A folder can't be moved into itself.")
                above = folders[above].parent
            self._check_name(folders[id].name, parent, id)
            self._write("UPDATE folders SET parent = ? WHERE id = ?", (parent, id))
            return True

    def remove_folder(self, id: int) -> None:
        """What is in it moves up one level. A folder whose name is taken there gets a number."""
        with self._lock, self._db:
            folders = self.folders()
            folder = next((f for f in folders if f.id == id), None)
            if not folder:
                return
            taken = {f.name.casefold() for f in folders if f.parent == folder.parent and f.id != id}
            for f in folders:
                if f.parent != id:
                    continue
                name, n = f.name, 2
                while name.casefold() in taken:
                    name, n = f"{f.name} {n}", n + 1
                taken.add(name.casefold())
                self._db.execute("UPDATE folders SET parent = ?, name = ? WHERE id = ?", (folder.parent, name, f.id))
            if folder.parent is None:
                self._db.execute("DELETE FROM folder_items WHERE folder_id = ?", (id,))
            else:
                self._db.execute("UPDATE folder_items SET folder_id = ? WHERE folder_id = ?", (folder.parent, id))
            self._db.execute("DELETE FROM folders WHERE id = ?", (id,))

    def set_folder(self, item_id: str, folder_id: int | None) -> bool:
        with self._lock:
            if folder_id is None:
                self._write("DELETE FROM folder_items WHERE item_id = ?", (item_id,))
                return True
            return self._write("INSERT OR REPLACE INTO folder_items SELECT ?, id FROM folders WHERE id = ?",
                               (item_id, folder_id)).rowcount == 1

    def _setting(self, key: str, default: str) -> str:
        rows = self._read("SELECT value FROM settings WHERE key = ?", (key,))
        return rows[0][0] if rows else default

    def _set(self, key: str, value: str) -> None:
        self._write("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))

    def _terms_key(self, video_id: str) -> str:
        # Kept per course: another course's terms make recognition worse.
        rows = self._read("SELECT coalesce(playlist_id, video_id) FROM lessons WHERE video_id = ?", (video_id,))
        return f"terms:{rows[0][0]}"

    def terms(self, video_id: str) -> str:
        return self._setting(self._terms_key(video_id), "")

    def set_terms(self, video_id: str, text: str) -> None:
        self._set(self._terms_key(video_id), text)

    def changes(self) -> int:
        """Grows whenever anything is written."""
        return self._db.total_changes

    def notes_on(self) -> bool:
        return self._setting("notes", "on") == "on"

    def notes_folder(self) -> str:
        return self._setting("notes-folder", "")

    def notes_in_folders(self) -> bool:
        """Whether files go in the user's folders. Off at first: Patio up to 0.6.0 looks only one folder deep."""
        return self._setting("notes-in-folders", "off") == "on"

    def set_notes(self, on: bool, folder: str, in_folders: bool = False) -> None:
        self._set("notes", "on" if on else "off")
        self._set("notes-folder", folder)
        self._set("notes-in-folders", "on" if in_folders else "off")

    def note(self, video_id: str) -> tuple[str, str, str] | None:
        """The lesson's Markdown file as this app last wrote it: path, hash and the day it was first saved."""
        return next(iter(self._read("SELECT path, hash, saved FROM notes WHERE video_id = ?", (video_id,))), None)

    def queue(self) -> list[Waiting]:
        return [Waiting(*r[:4], bool(r[4]), *r[5:]) for r in self._read(
            "SELECT id, video_id, start, end, again, model, problem FROM queue ORDER BY place, id")]

    def add_to_queue(self, video_id: str, start: float | None, end: float | None, again: bool, model: str) -> None:
        self._write("""INSERT INTO queue (video_id, start, end, again, model, place)
                       VALUES (?, ?, ?, ?, ?, (SELECT coalesce(max(place), 0) + 1 FROM queue))""", (video_id, start, end, again, model))

    def remove_from_queue(self, id: int) -> None:
        self._write("DELETE FROM queue WHERE id = ?", (id,))

    def put_first(self, id: int) -> None:
        self._write("UPDATE queue SET place = (SELECT min(place) - 1 FROM queue) WHERE id = ?", (id,))

    def pass_over(self, id: int, problem: str) -> None:
        self._write("UPDATE queue SET problem = ? WHERE id = ?", (problem, id))

    def queue_paused(self) -> str | None:
        """Why the waiting list is paused: "" if the user did it, None if it isn't."""
        return self._setting("queue-paused", "no").removeprefix("yes:") if self._setting("queue-paused", "no") != "no" else None

    def pause_queue(self, reason: str | None) -> None:
        self._set("queue-paused", "no" if reason is None else f"yes:{reason}")

    def running_model(self) -> str:
        """The quality of the job that runs, for going on with it after a restart."""
        return self._setting("running-model", self.model())

    def set_running_model(self, name: str) -> None:
        self._set("running-model", name)

    def note_paths(self) -> dict[str, str]:
        return dict(self._read("SELECT video_id, path FROM notes"))

    def work_done(self) -> dict[str, dict]:
        """For each lesson with a readable version or corrections: how many of its lines have each."""
        return {id: {"readable": smooth, "corrected": edited} for id, smooth, edited in self._read(
            "SELECT video_id, count(smooth), sum(edited) FROM lines GROUP BY video_id HAVING count(smooth) OR sum(edited)")}

    def set_note(self, video_id: str, path: str, hash: str, saved: str) -> None:
        self._write("INSERT OR REPLACE INTO notes VALUES (?, ?, ?, ?)", (video_id, path, hash, saved))

    def model(self) -> str:
        return self._setting("model", "accurate")

    def set_model(self, name: str) -> None:
        self._set("model", name)
