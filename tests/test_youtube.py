import sys
import pytest

from lesson_stt import youtube
from lesson_stt.types import LessonError, Segment
from lesson_stt.youtube import (info_from_ytdlp, map_error, parse_json3,
                                parse_playlist_id, parse_video_id, playlist_from_ytdlp)


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abcdefghijk&list=PL1&t=30s",
    "https://youtu.be/abcdefghijk?si=x",
    "https://m.youtube.com/watch?v=abcdefghijk",
    "https://www.youtube.com/shorts/abcdefghijk",
    "https://www.youtube.com/live/abcdefghijk",
    "youtube.com/embed/abcdefghijk",
])
def test_video_id(url):
    assert parse_video_id(url) == "abcdefghijk"


@pytest.mark.parametrize("url", [
    "", "hello", "https://evil.com/watch?v=abcdefghijk",
    "https://notyoutube.com/watch?v=abcdefghijk", "https://youtube.com/watch?v=short",
    "https://[bad/watch?v=abcdefghijk",
])
def test_bad_link(url):
    with pytest.raises(LessonError) as e:
        parse_video_id(url)
    assert e.value.code == "bad_link"


def test_playlist_id():
    assert parse_playlist_id("https://www.youtube.com/watch?v=abcdefghijk&list=PLabc123") == "PLabc123"
    assert parse_playlist_id("https://www.youtube.com/playlist?list=PLabc123") == "PLabc123"
    assert parse_playlist_id("https://youtu.be/abcdefghijk") is None
    assert parse_playlist_id("https://www.youtube.com/watch?v=abcdefghijk&list=RDabc") is None
    assert parse_playlist_id("https://evil.com/playlist?list=PLabc123") is None


def raw(**kw):
    return {"id": "abcdefghijk", "title": "문법", "duration": 60, **kw}


def fmt(url):
    return [{"ext": "vtt", "url": "v"}, {"ext": "json3", "url": url}]


def test_manual_korean():
    assert info_from_ytdlp(raw(subtitles={"ko-KR": fmt("m")})).manual_url == "m"


def test_original_auto():
    assert info_from_ytdlp(raw(automatic_captions={"ko": fmt("https://y/t?lang=ko")})).auto_url


def test_translated_auto_is_ignored():
    info = info_from_ytdlp(raw(automatic_captions={"ko": fmt("https://y/t?lang=en&tlang=ko")}))
    assert info.auto_url is None


def test_embedding_disabled():
    assert info_from_ytdlp(raw(playable_in_embed=False)).embeddable is False
    assert info_from_ytdlp(raw()).embeddable is True


def test_live_is_rejected():
    with pytest.raises(LessonError) as e:
        info_from_ytdlp(raw(duration=None, is_live=True))
    assert e.value.code == "live"


def test_playlist_skips_private_and_deleted():
    p = playlist_from_ytdlp({"id": "PL1", "title": "강의", "entries": [
        {"id": "aaaaaaaaaaa", "title": "1강", "duration": 10},
        {"id": "bbbbbbbbbbb", "title": "[Private video]", "duration": None},
        {"id": "ccccccccccc", "title": "[Deleted video]", "duration": None},
        {"id": "ddddddddddd", "title": "2강", "duration": 20}]})
    assert (p.playlist_id, p.title) == ("PL1", "강의")
    assert [v.title for v in p.videos] == ["1강", "2강"]


def test_json3():
    data = {"events": [
        {"tStartMs": 0, "dDurationMs": 9000},
        {"tStartMs": 0, "dDurationMs": 5000, "segs": [{"utf8": "안녕"}, {"utf8": "하세요"}]},
        {"tStartMs": 1000, "dDurationMs": 10, "aAppend": 1, "segs": [{"utf8": "\n"}]},
        {"tStartMs": 3000, "dDurationMs": 2000, "segs": [{"utf8": "여러\n분"}]}]}
    assert parse_json3(data) == [Segment(0, 3, "안녕하세요"), Segment(3, 5, "여러 분")]


@pytest.mark.parametrize("msg,code", [
    ("Private video. Sign in", "private"),
    ("Video unavailable", "unavailable"),
    ("Sign in to confirm your age", "age_restricted"),
    ("Temporary failure in name resolution", "network"),
    ("anything else", "download_failed"),
])
def test_errors(msg, code):
    assert map_error(msg).code == code


def test_audio_download_can_be_stopped(monkeypatch, tmp_path):
    class Stop(Exception):
        pass

    def check():
        raise Stop

    def extract(url, download, progress_hooks, **options):
        progress_hooks[0]({"status": "downloading"})
    monkeypatch.setattr(youtube, "_extract", extract)
    with pytest.raises(Stop):
        youtube.download_audio("abcdefghijk", tmp_path, check)


unix = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a shell script")


def fake_node(path, version):
    path.parent.mkdir(parents=True)
    path.write_text(f"#!/bin/sh\necho {version}\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def nodes(monkeypatch, tmp_path):
    """Apps started from the app menu see Ubuntu's Node.js, but not a newer one installed with nvm."""
    on_path = []
    monkeypatch.setattr(youtube.shutil, "which", lambda name: on_path[0] if on_path else None)
    monkeypatch.setattr(youtube.Path, "home", lambda: tmp_path)
    youtube.node_options.cache_clear()
    yield on_path, tmp_path
    youtube.node_options.cache_clear()


def test_no_node(nodes):
    assert youtube.node_options() == {}


@unix
def test_newest_node_is_used(nodes):
    on_path, home = nodes
    on_path.append(fake_node(home / "usr/node", "v18.19.1"))
    fake_node(home / ".nvm/versions/node/v9.1.0/bin/node", "v9.1.0")
    newest = fake_node(home / ".nvm/versions/node/v26.13.1/bin/node", "v26.13.1")
    assert youtube.node_options() == {"path": newest}


@unix
def test_node_on_the_path_is_used_when_newest(nodes):
    on_path, home = nodes
    on_path.append(fake_node(home / "usr/node", "v24.0.0"))
    fake_node(home / ".nvm/versions/node/v20.0.0/bin/node", "v20.0.0")
    assert youtube.node_options() == {"path": on_path[0]}


def test_broken_node_is_skipped(nodes):
    on_path, home = nodes
    on_path.append(str(home / "missing"))
    assert youtube.node_options() == {}


@pytest.mark.parametrize("tracks,wanted", [
    ([("ko", 10, 48), ("en-US", 5, 58), ("ko", 10, 129)], 0),     # not the smaller English dub
    ([("en-US", 5, 58), ("ko", 10, 129)], 1),                      # Korean, even if large
    ([("en", 10, 58), ("ko", 5, 50)], 1),
    ([("ja", 5, 50), ("zz", 10, 58)], 1),                          # the original, when none is Korean
    ([(None, -1, 50), (None, -1, 129)], 0)])
def test_korean_audio_is_chosen(tracks, wanted):
    formats = [{"format_id": str(i), "language": lang, "language_preference": preference, "abr": abr, "ext": "m4a",
                "acodec": "mp4a", "vcodec": "none", "url": "u"} for i, (lang, preference, abr) in enumerate(tracks)]
    chosen = youtube._ydl().build_format_selector(youtube.AUDIO)({"formats": formats, "incomplete_formats": False})
    assert next(iter(chosen))["format_id"] == str(wanted)


def test_channel():
    raw = {"id": "aaaaaaaaaaa", "title": "1강", "duration": 10, "channel": "채널", "channel_url": "https://www.youtube.com/channel/UC1"}
    v, = playlist_from_ytdlp({"id": "PL1", "entries": [raw]}).videos
    assert (v.channel, v.channel_url) == ("채널", raw["channel_url"])
    assert playlist_from_ytdlp({"id": "PL1", "entries": [{**raw, "channel_url": "javascript:x"}]}).videos[0].channel_url is None
