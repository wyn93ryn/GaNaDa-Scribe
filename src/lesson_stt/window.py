"""Running as a desktop app: its own window, and quitting when that window closes."""
import asyncio
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from collections.abc import AsyncIterator, Callable

from . import system

TITLE = "GaNaDa-Scribe"
WINDOWS_ID = "GaNaDaScribe"  # the installer registers it, with the title

# Asks the system not to go to sleep by itself. The user can still choose to. It lasts until the last program has no more
# input, which is when we close the pipe or this app ends in any way.
if system.MAC:
    KEEP_AWAKE = ("caffeinate", "-i", "cat")
elif system.WINDOWS:
    KEEP_AWAKE = (sys.executable, "-c", "import ctypes, sys; ctypes.windll.kernel32.SetThreadExecutionState(0x80000001); sys.stdin.read()")
else:
    KEEP_AWAKE = ("gnome-session-inhibit", "--app-id", "korean-lesson-stt", "--reason", "Working on a lesson",
                  "--inhibit", "suspend", "cat")

# The message goes in the environment, so that nothing in it is read as a command.
TOAST = """
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$toast = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent('ToastText02')
$texts = $toast.GetElementsByTagName('text')
$null = $texts.Item(0).AppendChild($toast.CreateTextNode($env:NOTICE_TITLE))
$null = $texts.Item(1).AppendChild($toast.CreateTextNode($env:NOTICE))
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:NOTICE_ID).Show([Windows.UI.Notifications.ToastNotification]::new($toast))
"""


def open_window(url: str) -> None:
    browser = system.browser()
    if browser:
        subprocess.Popen([browser, f"--app={url}"], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)


def notify(message: str) -> bool:
    """Whether the system took it."""
    if system.MAC:
        command = ["osascript", "-e", "on run {message, title}", "-e", "display notification message with title title", "-e", "end run", message, TITLE]
    elif system.WINDOWS:
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference = 'Stop'" + TOAST]
    else:
        command = ["notify-send", f"--app-name={TITLE}", "--icon=korean-lesson-stt", TITLE, message]
    try:
        return subprocess.run(command, env={**os.environ, "NOTICE": message, "NOTICE_TITLE": TITLE, "NOTICE_ID": WINDOWS_ID},
                              stdin=subprocess.DEVNULL, timeout=30, **system.HIDDEN).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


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
    return subprocess.Popen(KEEP_AWAKE, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **system.HIDDEN)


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
