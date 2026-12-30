import threading
import time
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lesson_stt import youtube as real
from lesson_stt.accuracy import Trial
from lesson_stt.jobs import CaptionLoader, Jobs
from lesson_stt.notes import Notes
from lesson_stt.server import create_app
from lesson_stt.store import Store
from lesson_stt.types import LessonError, Playlist, Segment, VideoInfo

V, W = "aaaaaaaaaaa", "bbbbbbbbbbb"
FIRST = "사전학습 <b>모델</b>을 가져와서 우리 데이터로 다시 학습합니다."
SECOND = "두 번째 문장도 서른 글자가 넘도록 충분히 길게 적어 둡니다."
LINK = f"https://www.youtube.com/watch?v={V}"


class YouTube:
    parse_video_id = staticmethod(real.parse_video_id)
    parse_playlist_id = staticmethod(real.parse_playlist_id)

    def __init__(self):
        self.captions, self.duration, self.fetched = True, 60, []

    def fetch_info(self, vid):
        self.fetched.append(vid)
        return VideoInfo(vid, "딥/러닝 1", self.duration, None, "u" if self.captions else None)

    def fetch_captions(self, url):
        return [Segment(0, 2, FIRST), Segment(2, 4, SECOND)]

    def fetch_playlist(self, pid):
        if pid == "PLbroken":
            raise LessonError("unavailable", "없음")
        return Playlist(pid, "강의", [VideoInfo(W, "1강", 60), VideoInfo(V, "2강", 60)])


class FakeJobs:
    audio = task = staticmethod(lambda video_id: None)

    def __init__(self):
        self.calls, self.error, self.working = [], None, False

    def busy(self):
        return self.working

    def start(self, *a):
        if self.error:
            raise self.error
        self.calls.append(("start", *a))

    def resume(self, vid):
        self.calls.append(("resume", vid))

    def stop(self, vid):
        self.calls.append(("stop", vid))

    def progress(self, vid):
        return None


@pytest.fixture
def yt():
    return YouTube()


@pytest.fixture
def jobs():
    return FakeJobs()


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "l.db")


@pytest.fixture
def client(store, jobs, yt):
    loader = CaptionLoader(store, yt, delay=0)
    loader.enqueue_new = lambda: None
    return TestClient(create_app(store, jobs, loader, yt), base_url="http://localhost")


def add(client, url=LINK):
    return client.post("/api/links", json={"url": url})


def test_about(client):
    project = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert client.get("/api/about").json() == {"version": project["version"]}
    page = client.get("/").text
    assert 'href="https://github.com/wyn93ryn/GaNaDa-Scribe"' in page and 'src="repo-qr.svg"' in page
    assert client.get("/repo-qr.svg").headers["content-type"].startswith("image/svg+xml")


def test_captions_shown_without_starting_job(client, jobs):
    assert add(client).json() == {"video_id": V}
    body = client.get(f"/api/lessons/{V}").json()
    assert body["lesson"]["status"] == "ready"
    assert [x["text"] for x in body["lines"]] == [FIRST, SECOND]
    assert jobs.calls == []


def test_unchanged_lines_are_not_sent_again(client, store):
    add(client)
    rev = client.get(f"/api/lessons/{V}").json()["revision"]
    assert client.get(f"/api/lessons/{V}", params={"revision": rev}).json()["lines"] is None
    r, = store.add_ranges(V, 0, 2)
    store.append(r.id, Segment(0, 1, "새"))
    assert client.get(f"/api/lessons/{V}", params={"revision": rev}).json()["lines"]


@pytest.mark.parametrize("duration,calls", [(1800, [("start", V, 0, 1800)]), (1801, [])])
def test_only_short_videos_without_captions_start_by_themselves(client, yt, jobs, duration, calls):
    yt.captions, yt.duration = False, duration
    add(client)
    assert jobs.calls == calls
    assert client.get(f"/api/lessons/{V}").json()["lesson"]["status"] == "no_captions"


def test_no_captions_while_busy_still_adds_lesson(client, yt, jobs):
    yt.captions, jobs.error = False, LessonError("busy", "바쁨")
    assert add(client).status_code == 200


def test_playlist_link_opens_linked_lesson(client):
    assert add(client, LINK + "&list=PL1").json() == {"video_id": V}
    assert [x["title"] for x in client.get("/api/lessons").json()] == ["1강", "2강"]
    assert add(client, "https://www.youtube.com/playlist?list=PL1").json() == {"video_id": W}


def test_broken_playlist_still_opens_the_video(client):
    body = add(client, LINK + "&list=PLbroken").json()
    assert body["video_id"] == V
    assert "playlist couldn't be loaded" in body["warning"] and "없음" in body["warning"]
    assert add(client, "https://www.youtube.com/playlist?list=PLbroken").json()["code"] == "unavailable"


def test_same_video_other_link_is_not_fetched_again(client, yt):
    add(client)
    assert add(client, f"https://youtu.be/{V}?t=5").json() == {"video_id": V}
    assert yt.fetched == [V]


def test_errors(client, jobs):
    r = add(client, "hello")
    assert (r.status_code, r.json()["code"]) == (400, "bad_link")
    assert client.get("/api/lessons/zzz").status_code == 404
    add(client)
    jobs.error = LessonError("busy", "바쁨")
    assert client.post(f"/api/lessons/{V}/recognize", json={"start": 0, "end": 9}).status_code == 409


def test_confirmed_replacement_reaches_the_job(client, jobs):
    add(client)
    client.post(f"/api/lessons/{V}/recognize", json={"start": 0, "end": 9, "replace": True})
    assert jobs.calls == [("start", V, 0, 9, True)]


def test_edit(client):
    add(client)
    line = client.get(f"/api/lessons/{V}").json()["lines"][0]
    assert client.patch(f"/api/lessons/{V}/lines/{line['id']}", json={"text": " 고침 "}).status_code == 204
    assert client.get(f"/api/lessons/{V}").json()["lines"][0]["text"] == "고침"
    assert client.patch(f"/api/lessons/{V}/lines/{line['id']}", json={"text": "  "}).status_code == 422
    assert client.patch(f"/api/lessons/{V}/lines/999", json={"text": "x"}).status_code == 404


def test_search_route(client):
    add(client)
    hit, = client.get("/api/search", params={"q": "사전"}).json()
    assert (hit["video_id"], hit["line"]["start"]) == (V, 0)


def test_settings(client):
    add(client)
    path = f"/api/lessons/{V}/settings"
    s = client.get(path).json()
    assert (s["terms"], s["model"]) == ("", "accurate")
    assert s["speeds"].keys() == {"best", "accurate", "fast"}
    assert client.put(path, json={"terms": "VGG16", "model": "fast"}).status_code == 204
    s = client.get(path).json()
    assert (s["terms"], s["model"]) == ("VGG16", "fast")
    assert client.put(path, json={"terms": "", "model": "x"}).status_code == 422


def test_resume_retries_captions_when_no_range_is_pending(client, store, jobs, yt):
    store.add_lesson(VideoInfo(V, "a", 60))
    store.set_status(V, "failed", "x")
    client.post(f"/api/lessons/{V}/resume")
    assert store.get(V).status == "ready" and jobs.calls == []
    store.add_ranges(V, 0, 5)
    client.post(f"/api/lessons/{V}/resume")
    assert jobs.calls == [("resume", V)]


def test_export_korean_filename(client):
    add(client)
    r = client.get(f"/api/lessons/{V}/export", params={"format": "srt"})
    assert r.text.startswith("1\n00:00:00,000 --> 00:00:02,000\n사전학습")
    assert "filename*=UTF-8''%EB%94%A5_%EB%9F%AC%EB%8B%9D%201.srt" in r.headers["content-disposition"]
    assert client.get(f"/api/lessons/{V}/export", params={"format": "pdf"}).status_code == 422
    note = client.get(f"/api/lessons/{V}/export")  # Markdown unless another format is asked for
    assert note.headers["content-type"].startswith("text/markdown") and note.headers["content-disposition"].endswith("1.md")
    assert note.text.startswith("---\ntitle:") and "사전학습" in note.text


@pytest.mark.parametrize("origin", ["https://evil.com", "http://localhost:9999", "null"])
def test_other_websites_cannot_control_jobs(client, jobs, origin):
    add(client)
    for action in ("stop", "resume"):
        assert client.post(f"/api/lessons/{V}/{action}", headers={"origin": origin}).status_code == 403
    assert jobs.calls == []


def test_own_page_can_control_jobs(client, jobs):
    add(client)
    assert client.post(f"/api/lessons/{V}/stop", headers={"origin": "http://localhost"}).status_code == 204
    assert jobs.calls == [("stop", V)]


def test_unknown_host_rejected(client):
    assert client.get("/api/lessons", headers={"host": "evil.com"}).status_code == 400


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Search all lessons" in r.text


def test_page_tells_the_app_it_is_open(client):
    assert "/api/alive" in client.get("/app.js").text
    assert client.app.url_path_for("alive") == "/api/alive"


def test_page_never_injects_html(client):
    js = client.get("/app.js")
    assert js.status_code == 200
    for name in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert name not in js.text


def test_theme_is_set_before_the_page_is_drawn(client):
    page = client.get("/").text
    head = page[:page.index("</head>")]
    assert '<script src="theme.js"></script>' in head  # not deferred, so dark mode never flashes white
    assert client.get("/theme.js").status_code == 200
    for choice in ("system", "light", "dark"):
        assert f'<option value="{choice}">' in page


def test_unclear_words_can_be_checked_and_settled(store, jobs, yt):
    def ask(instructions, data, schema, check=None):
        if "terms" in schema["properties"]:
            return {"terms": ["전이학습"]}
        return {"fixes": [{"line": 0, "wrong": "전의학습", "right": "전이학습", "reason": "", "source": ""}]}
    client = TestClient(create_app(store, jobs, CaptionLoader(store, yt, delay=0), yt, ask=ask), base_url="http://localhost")
    store.add_lesson(VideoInfo(V, "딥러닝", 60))
    store.append(store.add_ranges(V, 0, 60)[0].id, Segment(0, 60, "전의학습입니다.", -3.0))
    store.set_status(V, "ready")
    assert client.post(f"/api/lessons/{V}/suggest-terms").json() == {"terms": ["전이학습"]}
    assert client.get(f"/api/lessons/{V}").json()["lines"][0]["unclear"]
    assert client.post(f"/api/lessons/{V}/check").status_code == 204
    for _ in range(100):
        data = client.get(f"/api/lessons/{V}").json()
        if not data["check"]["running"]:
            break
        time.sleep(0.02)
    body = {"ids": [data["fixes"][0]["id"]], "accept": True}
    assert client.post(f"/api/lessons/{V}/fixes", json=body).status_code == 204
    assert client.get(f"/api/lessons/{V}").json()["lines"][0]["text"] == "전이학습입니다."


def test_readable_version_is_made_shown_and_exported(store, jobs, yt):
    def ask(instructions, data, schema, check=None, tools="WebSearch"):
        if "transcript" in data:
            return {"subject": "딥러닝", "terms": []}
        return {"lines": [{"n": 0, "text": "매끄러운 문장으로 고친 아주 긴 첫 번째 문장입니다."}, {"n": 1, "text": ""}],
                "doubts": [], "topics": [{"n": 0, "title": "소개", "summary": "인사"}]}
    store.add_lesson(VideoInfo(V, "딥러닝", 60))
    store.set_captions(V, "auto", [Segment(0, 5, FIRST), Segment(5, 9, SECOND)])
    store.set_status(V, "ready")
    with TestClient(create_app(store, jobs, CaptionLoader(store, yt, delay=0), yt, ask=ask), base_url="http://localhost") as client:
        assert client.post(f"/api/lessons/{V}/polish", json={"slides": False}).status_code == 204
        for _ in range(100):
            data = client.get(f"/api/lessons/{V}").json()
            if not data["polish"]["running"]:
                break
            time.sleep(0.02)
        assert (data["sections"][0]["title"], data["breaks"], data["lines"][1]["smooth"]) == ("소개", [], "")
        smooth = client.get(f"/api/lessons/{V}/export", params={"format": "txt", "smooth": True}).text
        assert smooth.startswith("목차\n0:00:00  소개: 인사") and SECOND not in smooth
        assert SECOND in client.get(f"/api/lessons/{V}/export", params={"format": "txt"}).text


def test_slides_wait_for_recognition(client, store, jobs):
    store.add_lesson(VideoInfo(V, "딥러닝", 60))
    jobs.working = True
    answer = client.post(f"/api/lessons/{V}/polish", json={"slides": True})
    assert (answer.status_code, answer.json()["code"]) == (409, "busy")


def mark(client, url):
    return client.post("/api/bookmarks", json={"url": url})


def test_bookmark_keeps_the_playlist_or_else_the_video(client):
    assert mark(client, LINK).json() == {"id": V}
    assert mark(client, LINK + "&list=PLx").json() == {"id": "PLx"}
    mark(client, "https://www.youtube.com/playlist?list=PLx")  # again
    assert client.get("/api/bookmarks").json() == [
        {"id": "PLx", "kind": "playlist", "title": "강의", "video_id": None},
        {"id": V, "kind": "video", "title": "딥/러닝 1", "video_id": None}]
    assert client.get("/api/lessons").json() == []
    add(client, LINK + "&list=PLx")
    assert [b["video_id"] for b in client.get("/api/bookmarks").json()] == [W, V]
    assert client.delete("/api/bookmarks/PLx").status_code == 204
    assert [b["id"] for b in client.get("/api/bookmarks").json()] == [V]
    assert len(client.get("/api/lessons").json()) == 2  # removing a bookmark keeps the lessons


def test_bookmark_falls_back_to_the_video_and_rejects_other_links(client):
    r = mark(client, LINK + "&list=PLbroken").json()
    assert r["id"] == V and "Only the linked video" in r["warning"]
    assert mark(client, "https://www.youtube.com/playlist?list=PLbroken").status_code == 400
    assert mark(client, "https://example.com/").json()["code"] == "bad_link"
    assert len(client.get("/api/bookmarks").json()) == 1


def test_known_lessons_are_bookmarked_without_asking_youtube(client, yt):
    add(client, LINK + "&list=PLx")
    yt.fetch_playlist = yt.fetch_info = None
    assert client.get("/api/lessons").json()[1]["playlist_id"] == "PLx"
    assert mark(client, LINK).json() == {"id": V} and mark(client, LINK + "&list=PLx").json() == {"id": "PLx"}
    assert [b["title"] for b in client.get("/api/bookmarks").json()] == ["강의", "2강"]


def test_folders(client):
    tree = lambda: {f["name"]: (f["parent"], f["items"]) for f in client.get("/api/folders").json()}
    new = lambda name, parent=None: client.post("/api/folders", json={"name": name, "parent": parent})
    put = lambda path, to: client.put(f"/api/{path}/place", json={"folder_id": to}).status_code
    ai = new(" AI ").json()["id"]
    week = new("Week 1", ai).json()["id"]
    assert new("ai").json()["code"] == "duplicate" and new("AI", week).status_code == 200  # only the same place counts
    assert new("x", 99).status_code == 404 and new("  ").status_code == 422
    assert put("items/PLx", ai) == put(f"items/{V}", ai) == put(f"items/{V}", week) == 204  # one folder each
    assert put(f"items/{V}", 99) == 404 and tree()["Week 1"] == (ai, [V])
    assert client.patch(f"/api/folders/{week}", json={"name": "1주"}).status_code == 204
    assert client.patch("/api/folders/99", json={"name": "x"}).status_code == 404
    assert put(f"folders/{ai}", week) == put(f"folders/{ai}", ai) == 400 and put(f"folders/{week}", 99) == 404
    assert client.delete(f"/api/folders/{week}").status_code == 204
    assert [(f["parent"], sorted(f["items"])) for f in client.get("/api/folders").json()] == [(None, sorted(["PLx", V])), (ai, [])]
    assert put("items/PLx", None) == 204


def test_refresh_finds_new_videos(client, yt, store):
    X = "ccccccccccc"
    add(client, LINK + "&list=PLx")
    flags = lambda: {x["video_id"]: x["is_new"] for x in client.get("/api/lessons").json()}
    assert flags() == {W: False, V: False}
    refresh = lambda: client.post("/api/playlists/PLx/refresh")
    assert refresh().json() == {"new": []}
    yt.fetch_playlist = lambda pid: Playlist(pid, "새 이름", [VideoInfo(X, "3강", 60, channel="채널", channel_url="https://www.youtube.com/c"), VideoInfo(V, "2강", 60)])
    assert refresh().json() == {"new": ["3강"]} and refresh().json() == {"new": []}
    assert flags() == {W: False, V: False, X: True}
    assert {x.playlist for x in store.list()} == {"새 이름"}  # W, no longer in the playlist, stays in the group
    assert client.get(f"/api/lessons/{X}").json()["lesson"]["channel"] == "채널"  # fetch_info without a channel keeps it
    assert flags()[X] is False
    store.set_status(X, "no_captions")
    store.set_status(V, "ready")
    refresh()
    assert store.get(X).status == "new" and store.get(V).status == "ready"
    yt.fetch_playlist = lambda pid: Playlist(pid, "빈", [])
    assert refresh().json()["code"] == "empty" and len(flags()) == 3
    assert client.post("/api/playlists/PLnone/refresh").status_code == 404


def test_notes_folder_is_chosen_in_settings(client, tmp_path):
    assert client.get("/api/notes").json()["on"] is True
    body = {"on": True, "folder": str(tmp_path / "md")}
    assert client.put("/api/notes", json=body).json()["folder"] == body["folder"]
    assert client.put("/api/notes", json={**body, "folder": "md"}).status_code == 400


def test_correcting_by_ear_and_accuracy(store, yt, tmp_path):
    jobs = Jobs(store, tmp_path / "audio")
    client = TestClient(create_app(store, jobs, CaptionLoader(store, yt, delay=0), yt), base_url="http://localhost")
    assert client.get(f"/api/lessons/{V}/accuracy").status_code == 404
    store.add_lesson(yt.fetch_info(V))
    store.set_captions(V, "auto", [Segment(t, t + 10, f"문장 {t}.") for t in range(0, 80, 10)])
    store.set_status(V, "ready")
    lines, url = store.lines(V), f"/api/lessons/{V}"
    assert client.get(f"{url}/audio").status_code == 404 and client.get(url).json()["audio"] is False
    jobs.audio_dir.mkdir(parents=True, exist_ok=True)
    (jobs.audio_dir / f"{V}.m4a").write_bytes(b"0123456789")
    part = client.get(f"{url}/audio", headers={"Range": "bytes=2-4"})
    assert (part.status_code, part.content, part.headers["content-type"]) == (206, b"234", "audio/mp4")
    assert client.get(url).json()["audio"] is True

    empty = client.get(f"{url}/accuracy").json()
    assert (empty["seconds"], empty["before"], empty["trials"]) == (0, None, [])
    assert client.post(f"{url}/compare", json={"models": ["fast"]}).json()["code"] == "nothing"
    assert client.put(f"{url}/lines/999/checked", json={"text": "x"}).status_code == 404
    for x in lines:
        assert client.put(f"{url}/lines/{x.id}/checked", json={"text": x.text.replace("장 0", "단 0")}).status_code == 204
    assert client.get(url).json()["lines"][0]["checked"] is True
    store.add_trial(V, Trial(0, 80, "fast", "", " ".join(x.text for x in store.lines(V))))
    store.add_trial(V, Trial(0, 70, "accurate", "", "지금은 없는 부분"))
    result = client.get(f"{url}/accuracy").json()
    assert result["seconds"] == 80 and 0.9 < result["before"] < 1 and result["captions"] is None
    assert result["trials"] == [{"model": "fast", "terms": "", "seconds": 80, "score": 1}]


def test_app_stays_open_while_unclear_words_are_checked(store, yt, tmp_path):
    asked, gate = threading.Event(), threading.Event()

    def ask(*a, **k):
        asked.set()
        gate.wait(5)
        return {"fixes": []}
    jobs = Jobs(store, tmp_path / "audio")
    app = create_app(store, jobs, CaptionLoader(store, yt, delay=0), yt, ask=ask)
    client = TestClient(app, base_url="http://localhost")
    store.add_lesson(VideoInfo(V, "가", 60))
    store.append(store.add_ranges(V, 0, 60)[0].id, Segment(0, 60, "흐린 말", -2.0))
    assert not app.state.busy()
    assert client.post(f"/api/lessons/{V}/check").status_code == 204 and asked.wait(5)
    assert app.state.busy()
    gate.set()


def test_home_page_numbers(store, yt, tmp_path):
    notes = Notes(store, tmp_path / "md")
    client = TestClient(create_app(store, Jobs(store, tmp_path / "audio"), CaptionLoader(store, yt, delay=0), yt, notes=notes), base_url="http://localhost")
    for id in (V, W):
        store.add_lesson(VideoInfo(id, f"강의 {id[0]}", 60))
        store.set_captions(id, "auto", [Segment(0, 10, FIRST), Segment(10, 20, SECOND)])
    assert client.get("/api/home").json()["done"] == {} and client.get("/api/home").json()["notes"]["files"] == []
    a, b = store.lines(V)
    store.edit(V, a.id, "고침")
    store.save_smooth(V, [b], {b.id: "매끈하게"}, [])
    notes.update()
    (tmp_path / "md" / "강의 b.md").unlink()  # the user deleted it
    home = client.get("/api/home").json()
    assert home["done"] == {V: {"readable": 1, "corrected": 1}}
    assert [(f["video_id"], f["name"]) for f in home["notes"]["files"]] == [(V, "강의 a")] and home["notes"]["on"]


def test_waiting_list(store, yt, tmp_path):
    gate = threading.Event()

    def download(*a):
        gate.wait(5)
        raise LessonError("private", "비공개")
    jobs = Jobs(store, tmp_path / "audio", download)
    client = TestClient(create_app(store, jobs, CaptionLoader(store, yt, delay=0), yt), base_url="http://localhost")
    for id in (V, W):
        store.add_lesson(VideoInfo(id, id[0], 60))
        store.set_status(id, "ready")
    assert client.post(f"/api/lessons/{V}/recognize", json={"start": 0, "end": 60}).json() == {"waiting": 0}
    assert client.post("/api/queue", json={"video_ids": [V, W], "model": "fast"}).json() == {"added": 1, "skipped": 1}
    queue = client.get("/api/queue").json()
    assert queue["busy"] and queue["current"]["video_id"] == V and not queue["paused"]
    item, = queue["items"]
    assert (item["video_id"], item["model"], item["end"]) == (W, "fast", 60)
    assert client.get(f"/api/lessons/{W}").json()["waiting"] == [{"id": item["id"], "place": 1, "problem": None}]
    assert client.put("/api/queue", json={"paused": True}).status_code == 204 and client.get("/api/queue").json()["paused"]
    assert client.put(f"/api/queue/{item['id']}/first").status_code == 204
    assert client.delete(f"/api/queue/{item['id']}").status_code == 204 and client.get("/api/queue").json()["items"] == []
    gate.set()


def test_pages_only_load_what_the_app_uses(client):
    headers = client.get("/").headers
    policy = headers["content-security-policy"]
    assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy and "object-src 'none'" in policy
    assert "script-src 'self' https://www.youtube.com;" in policy  # no inline scripts
    assert headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_has_no_pages_for_developers(client, path):
    """They load scripts from another site."""
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("host", ["evil.com", "testserver", "192.168.0.5:8765"])
def test_only_answers_to_its_own_address(client, host):
    assert client.get("/api/lessons", headers={"host": host}).status_code == 400
