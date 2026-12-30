from dataclasses import dataclass
from typing import Literal

Source = Literal["manual", "auto", "stt"]


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    confidence: float | None = None  # from speech recognition: average log probability, 0 is certain


@dataclass(frozen=True)
class VideoInfo:
    video_id: str
    title: str
    duration: float
    manual_url: str | None = None
    auto_url: str | None = None
    embeddable: bool = True
    channel: str | None = None
    channel_url: str | None = None


@dataclass(frozen=True)
class Playlist:
    playlist_id: str
    title: str
    videos: list[VideoInfo]


class LessonError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
