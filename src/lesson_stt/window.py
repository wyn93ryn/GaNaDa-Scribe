"""Running as a desktop app: its own window, and quitting when that window closes."""
import asyncio
import shutil
import subprocess
import time
import webbrowser
from collections.abc import AsyncIterator, Callable

# These can show a page as an app, in a window without tabs or an address bar.
BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")

# Asks GNOME not to go to sleep by itself. The user can still choose Suspend. It lasts until `cat` has no more input,
# which is when we close the pipe or this app ends in any way.
KEEP_AWAKE = ("gnome-session-inhibit", "--app-id", "korean-lesson-stt", "--reason", "Working on a lesson",
              "--inhibit", "suspend", "cat")


def open_window(url: str) -> None:
    browser = next(filter(None, map(shutil.which, BROWSERS)), None)
    if browser:
        subprocess.Popen([browser, f"--app={url}"], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def notify(message: str) -> None:
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--app-name=Korean Lesson STT", "--icon=korean-lesson-stt",
                        "Korean Lesson STT", message], check=False)


class Pages:
    """How many pages are open. Each keeps one connection open for as long as it exists."""

    def __init__(self, start_up: float = 60.0):
        self.open = 0
        self._closed_at = time.monotonic() + start_up  # the browser may be slow to start

    def joined(self) -> None:
        self.open += 1

    def left(self) -> None:
        self.open -= 1
        self._closed_at = time.monotonic()

    def closed_for(self) -> float:
        return 0.0 if self.open else time.monotonic() - self._closed_at

    async def watch(self) -> AsyncIterator[str]:
        self.joined()
        try:
            while True:
                yield ": open\n\n"
                await asyncio.sleep(5)
        finally:
            self.left()


def quit_when_closed(pages: Pages, busy: Callable[[], bool], stop: Callable[[], None], grace: float = 10.0, every: float = 1.0) -> None:
    """Stop the app once no page has been open for `grace` seconds (a reload is shorter) and no job is running."""
    worked = False
    while True:
        time.sleep(every)
        if pages.closed_for() < grace:
            worked = False
        elif busy():
            worked = True
        else:
            if worked:
                notify("The work on your lesson has ended. Open the app to see the transcript.")
            stop()
            return


def hold_awake() -> subprocess.Popen | None:
    if not shutil.which(KEEP_AWAKE[0]):
        return None
    return subprocess.Popen(KEEP_AWAKE, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def keep_awake(busy: Callable[[], bool], every: float = 5.0) -> None:
    """Keep the computer from going to sleep by itself while there is work."""
    holding, worked = None, False
    while True:
        working = busy()
        if working and not worked:
            holding = hold_awake()
        elif holding and not working:
            holding.stdin.close()
            holding.wait()
            holding = None
        worked = working
        time.sleep(every)
