"""Everything that talks to YouTube."""
import functools
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yt_dlp
from yt_dlp.networking.exceptions import RequestError

from .system import HIDDEN
from .types import LessonError, Playlist, Segment, VideoInfo

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
PLAYLIST_ID = re.compile(r"(PL|UU|OL)[A-Za-z0-9_-]+")

ERRORS = [
    ("private", ("private video",), "This video is private, so it can't be read."),
    ("age_restricted", ("confirm your age", "age-restricted", "inappropriate for some users"),
     "This video is age-restricted. YouTube only shows it to signed-in adults."),
    ("network", ("name resolution", "timed out", "connection", "network is unreachable", "failed to resolve"),
     "Couldn't reach YouTube. Check your internet connection and try again."),
    ("unavailable", ("unavailable", "not available", "removed", "terminated", "does not exist"),
     "This video or playlist isn't available. It may have been removed, or the link may be wrong."),
]


def map_error(message: str) -> LessonError:
    lowered = message.lower()
    for code, needles, text in ERRORS:
        if any(n in lowered for n in needles):
            return LessonError(code, text)
    return LessonError("download_failed", "YouTube didn't allow the download. Try again later. "
                       "If it keeps failing, update yt-dlp as described in the README.")


def _split(url: str):
    """The link's parts, or None when it isn't a YouTube link."""
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    if host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com"):
        return host, parts.path, parse_qs(parts.query)
    return None


def parse_video_id(url: str) -> str:
    split = _split(url)
    if split:
        host, path, query = split
        pieces = [p for p in path.split("/") if p]
        candidate = ""
        if host == "youtu.be":
            candidate = pieces[0] if pieces else ""
        elif pieces == ["watch"]:
            candidate = query.get("v", [""])[0]
        elif len(pieces) >= 2 and pieces[0] in ("shorts", "live", "embed"):
            candidate = pieces[1]
        if VIDEO_ID.fullmatch(candidate):
            return candidate
    raise LessonError("bad_link", "That isn't a YouTube video or playlist link. "
                      "Copy the link from YouTube and paste it here.")


def parse_playlist_id(url: str) -> str | None:
    split = _split(url)
    candidate = split[2].get("list", [""])[0] if split else ""
    return candidate if PLAYLIST_ID.fullmatch(candidate) else None


def _korean_url(tracks: dict | None) -> str | None:
    keys = [k for k in (tracks or {}) if k == "ko" or k.startswith("ko-")]
    for key in sorted(keys, key=lambda k: k != "ko-orig"):
        for f in tracks[key]:
            # A tlang parameter marks a machine translation from another language.
            if f.get("ext") == "json3" and "tlang" not in parse_qs(urlsplit(f["url"]).query):
                return f["url"]
    return None


def _channel(raw: dict) -> dict:
    url = raw.get("channel_url") or ""
    return {"channel": raw.get("channel"), "channel_url": url if url.startswith("https://www.youtube.com/") else None}


def info_from_ytdlp(raw: dict) -> VideoInfo:
    if raw.get("is_live") or not raw.get("duration"):
        raise LessonError("live", "This video is live or hasn't started yet. Try again once it has ended.")
    return VideoInfo(
        video_id=raw["id"], title=raw.get("title") or raw["id"], duration=float(raw["duration"]),
        manual_url=_korean_url(raw.get("subtitles")), auto_url=_korean_url(raw.get("automatic_captions")),
        embeddable=raw.get("playable_in_embed") is not False, **_channel(raw),
    )


def playlist_from_ytdlp(raw: dict) -> Playlist:
    videos = [VideoInfo(e["id"], e.get("title") or e["id"], float(e["duration"]), **_channel(e))
              for e in raw.get("entries") or [] if e and e.get("duration")]
    return Playlist(raw["id"], raw.get("title") or raw["id"], videos)


def _node_version(path: str) -> list[int]:
    try:
        result = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10, **HIDDEN)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [int(n) for n in re.findall(r"\d+", result.stdout)]


@functools.cache
def node_options() -> dict:
    """The newest Node.js, as yt-dlp refuses old ones. Apps started from the app menu don't see nvm's on the path."""
    paths = [shutil.which("node"), *map(str, (Path.home() / ".nvm/versions/node").glob("v*/bin/node"))]
    version, newest = max(((_node_version(p), p) for p in paths if p), default=([], ""))
    return {"path": newest} if version else {}


def _ydl(**options) -> yt_dlp.YoutubeDL:
    return yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
                             "js_runtimes": {"node": node_options()}, **options})


def _extract(url: str, download: bool = False, **options) -> dict:
    try:
        with _ydl(**options) as ydl:
            info = ydl.extract_info(url, download=download)
            for unused in ("formats", "requested_formats", "fragments"):
                info.pop(unused, None)  # listing the fragments of a long stream that has just ended takes a minute
            return ydl.sanitize_info(info)
    except yt_dlp.utils.YoutubeDLError as e:
        raise map_error(str(e)) from e


def fetch_info(video_id: str) -> VideoInfo:
    # Formats aren't needed for captions, so a missing one must not be an error.
    return info_from_ytdlp(_extract(f"https://www.youtube.com/watch?v={video_id}",
                                    ignore_no_formats_error=True))


def fetch_playlist(playlist_id: str) -> Playlist:
    return playlist_from_ytdlp(_extract(f"https://www.youtube.com/playlist?list={playlist_id}",
                                        extract_flat=True, noplaylist=False))


def parse_json3(data: dict) -> list[Segment]:
    rows = []
    for event in data.get("events", []):
        text = " ".join("".join(s.get("utf8", "") for s in event.get("segs") or []).split())
        if text:
            start = event["tStartMs"] / 1000
            rows.append((start, start + event.get("dDurationMs", 0) / 1000, text))
    rows.sort(key=lambda r: r[0])
    return [Segment(start, min(end, rows[i + 1][0]) if i + 1 < len(rows) else end, text)
            for i, (start, end, text) in enumerate(rows)]


def fetch_captions(url: str) -> list[Segment]:
    try:
        with _ydl() as ydl:
            return parse_json3(json.loads(ydl.urlopen(url).read()))
    except (yt_dlp.utils.YoutubeDLError, RequestError, OSError) as e:
        raise map_error(str(e)) from e
    except ValueError as e:
        raise LessonError("download_failed", "YouTube sent captions that couldn't be read. Try again later.") from e


def video_stream(video_id: str) -> str:
    """The address of the video without sound, large enough to read slides."""
    size = "[height<=720][protocol=https]"
    return _extract(f"https://www.youtube.com/watch?v={video_id}",
                    format=f"bestvideo{size}[vcodec^=avc1]/bestvideo{size}/best{size}")["url"]


# Small is enough for speech. Korean comes first, then the original, because YouTube adds dubbed tracks to many videos.
AUDIO = "/".join(f"bestaudio{size}{language}" for language in ("[language^=ko]", "[language_preference>=10]", "")
                 for size in ("[abr<=64]", ""))


def download_audio(video_id: str, dest: Path, check: Callable[[], None] = lambda: None) -> Path:
    """`check` is called throughout the download, and stops it by raising."""
    dest.mkdir(parents=True, exist_ok=True)
    info = _extract(f"https://www.youtube.com/watch?v={video_id}", download=True,
                    format=AUDIO, outtmpl=str(dest / "%(id)s.%(ext)s"),
                    progress_hooks=[lambda _: check()])
    return Path(info["requested_downloads"][0]["filepath"])
