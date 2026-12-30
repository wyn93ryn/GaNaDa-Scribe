import asyncio
import subprocess
import sys
import threading

import pytest

from lesson_stt import window
from lesson_stt.window import Pages, open_window, quit_when_closed


class Jobs:
    def __init__(self, busy=False):
        self.working = busy

    def busy(self):
        return self.working


@pytest.fixture
def notices(monkeypatch):
    sent = []
    monkeypatch.setattr(window, "notify", sent.append)
    return sent


def watch(pages, jobs):
    stopped = threading.Event()
    threading.Thread(target=quit_when_closed, args=(pages, jobs.busy, stopped.set, 0.1, 0.01), daemon=True).start()
    return stopped


def test_a_page_counts_while_it_is_connected():
    async def visit():
        pages = Pages()
        stream = pages.watch()
        await anext(stream)
        assert pages.open == 1
        await stream.aclose()
        assert pages.open == 0
    asyncio.run(visit())


def test_quits_after_the_window_closes(notices):
    pages = Pages(start_up=0)
    pages.joined()
    stopped = watch(pages, Jobs())
    assert not stopped.wait(0.4)
    pages.left()
    assert stopped.wait(5)
    assert notices == []


def test_waits_for_the_browser_to_start(notices):
    assert not watch(Pages(start_up=60), Jobs()).wait(0.4)


def test_recognition_finishes_before_quitting(notices):
    jobs = Jobs(busy=True)
    stopped = watch(Pages(start_up=0), jobs)
    assert not stopped.wait(0.4)
    jobs.working = False
    assert stopped.wait(5)
    assert len(notices) == 1


def test_opens_its_own_window_in_chrome(monkeypatch):
    started = []
    monkeypatch.setattr(window.system, "browser", lambda: "/bin/chromium")
    monkeypatch.setattr(subprocess, "Popen", lambda command, **k: started.append(command))
    open_window("http://localhost:1")
    assert started == [["/bin/chromium", "--app=http://localhost:1"]]


def test_other_browsers_open_a_tab(monkeypatch):
    opened = []
    monkeypatch.setattr(window.system, "browser", lambda: None)
    monkeypatch.setattr(window.webbrowser, "open", opened.append)
    open_window("http://localhost:1")
    assert opened == ["http://localhost:1"]


def keep(monkeypatch, jobs, command):
    """Run keep_awake with this command. Returns the processes it starts."""
    started, popen = [], subprocess.Popen

    def start(*args, **kwargs):
        started.append(popen(*args, **kwargs))
        return started[-1]
    monkeypatch.setattr(window, "KEEP_AWAKE", command)
    monkeypatch.setattr(window.subprocess, "Popen", start)
    threading.Thread(target=window.keep_awake, args=(jobs.busy, 0.01), daemon=True).start()
    return started


def wait_for(true):
    for _ in range(500):
        if true():
            return True
        threading.Event().wait(0.01)
    return False


def test_keeps_the_computer_awake_only_while_working(monkeypatch):
    jobs = Jobs()
    started = keep(monkeypatch, jobs, (sys.executable, "-c", "import sys; sys.stdin.read()"))
    threading.Event().wait(0.1)
    assert started == []
    jobs.working = True
    assert wait_for(lambda: started)
    threading.Event().wait(0.1)
    assert len(started) == 1 and started[0].poll() is None
    jobs.working = False
    assert wait_for(lambda: started[0].poll() is not None)
    jobs.working = True
    assert wait_for(lambda: len(started) == 2)
    jobs.working = False
    assert wait_for(lambda: started[1].poll() is not None)


def test_a_keep_awake_request_that_fails_is_not_repeated(monkeypatch):
    started = keep(monkeypatch, Jobs(busy=True), (sys.executable, "-c", "raise SystemExit(1)"))
    assert wait_for(lambda: started and started[0].poll() is not None)
    threading.Event().wait(0.1)
    assert len(started) == 1


def test_works_without_the_keep_awake_program(monkeypatch):
    jobs = Jobs(busy=True)
    assert keep(monkeypatch, jobs, ("no-such-program",)) == []
    threading.Event().wait(0.1)
    assert window.hold_awake() is None
