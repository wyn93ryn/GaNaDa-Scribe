"""What differs between Ubuntu, macOS and Windows."""
import os
import shutil
import sys
from pathlib import Path

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
# For every program we start: without this, Windows shows a black console window each time.
HIDDEN = {"creationflags": 0x08000000} if WINDOWS else {}

# These can show a page as an app, in a window without tabs or an address bar.
LINUX_BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")
MAC_BROWSERS = ("Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser")
WINDOWS_BROWSERS = ("Google/Chrome/Application/chrome.exe", "Chromium/Application/chrome.exe",
                    "Microsoft/Edge/Application/msedge.exe", "BraveSoftware/Brave-Browser/Application/brave.exe")


def data_folder() -> Path:
    if chosen := os.environ.get("LESSON_STT_HOME"):
        return Path(chosen)
    if MAC:
        return Path.home() / "Library/Application Support/GaNaDa-Scribe"
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "GaNaDa-Scribe"
    return Path.home() / ".local/share/korean-lesson-stt"


def documents() -> Path:
    if WINDOWS:  # it may have been moved, for example into OneDrive
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                return Path(os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0]))
        except OSError:
            pass
    return Path.home() / "Documents"


def browser() -> str | None:
    if MAC:
        places = [Path(root) / f"{name}.app/Contents/MacOS/{name}" for name in MAC_BROWSERS
                  for root in ("/Applications", Path.home() / "Applications")]
    elif WINDOWS:
        roots = [os.environ[x] for x in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if os.environ.get(x)]
        places = [Path(root) / name for name in WINDOWS_BROWSERS for root in roots]
    else:
        return next(filter(None, map(shutil.which, LINUX_BROWSERS)), None)
    return next((str(p) for p in places if p.is_file()), None)


def add_tool_folders() -> None:
    """Apps opened from the Dock don't get the PATH of the terminal, so ffmpeg, Node.js and Claude Code aren't found."""
    if MAC:
        have = os.environ.get("PATH", "").split(os.pathsep)
        usual = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin", str(Path.home() / ".local/bin")]
        os.environ["PATH"] = os.pathsep.join([*filter(None, have), *(x for x in usual if x not in have)])


def give_output() -> None:
    """Without a console, Windows gives a program no output at all, and libraries that write to it would fail."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
