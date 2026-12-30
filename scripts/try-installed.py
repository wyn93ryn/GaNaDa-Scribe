"""Starts the installed app as a user would, checks that it answers and quits after its window closes. For GitHub Actions."""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

URL = "http://localhost:8765"
MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
if "GITHUB_ACTIONS" not in os.environ:
    sys.exit("This closes every browser window, so it runs only on GitHub.")


def get(path: str):
    with urllib.request.urlopen(URL + path, timeout=60) as r:
        return json.loads(r.read())


def running() -> bool:
    try:
        get("/api/about")
        return True
    except OSError:
        return False


def wait(what: str, true, seconds: int) -> None:
    end = time.monotonic() + seconds
    while not true():
        if time.monotonic() > end:
            log = Path.home() / "Library/Logs/GaNaDa-Scribe.log"
            print(log.read_text() if log.exists() else "no log")
            sys.exit(f"FAILED: {what}")
        time.sleep(1)
    print("ok:", what)


def window_open() -> bool:
    command = (["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Process).CommandLine"] if WINDOWS else ["ps", "-axww", "-o", "command"])
    listed = subprocess.run(command, capture_output=True, text=True, errors="replace").stdout
    return f"--app={URL}" in listed


tool = Path(subprocess.run(["uv", "tool", "dir"], capture_output=True, text=True, check=True).stdout.strip()) / "lesson-stt"
python = tool / ("Scripts/python.exe" if WINDOWS else "bin/python")
subprocess.run([python, "-c", """
import numpy, sherpa_onnx, rapidocr
from faster_whisper import WhisperModel
from lesson_stt import window
list(WhisperModel("tiny", device="cpu", compute_type="int8").transcribe(numpy.zeros(32000, "float32"), language="ko", vad_filter=True)[0])
print("ok: the recognizers load")
print("notification taken:", window.notify("Test"))
"""], check=True)

if MAC:
    subprocess.run(["open", "--env", f"LESSON_STT_HOME={os.environ['LESSON_STT_HOME']}", Path.home() / "Applications/GaNaDa-Scribe.app"], check=True)
elif WINDOWS:
    os.startfile(Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/GaNaDa-Scribe.lnk")
else:
    subprocess.Popen([Path.home() / ".local/bin/lesson-stt", "--app"])
wait("the app answers", running, 60)
print("version", get("/api/about"), "fonts", get("/api/fonts"), "notes", get("/api/notes"))
if MAC or WINDOWS:  # the Ubuntu computers of GitHub have no screen
    wait("its own window opens", window_open, 60)
    time.sleep(15)  # for the page to connect
    assert running()
    for name in ("msedge.exe", "chrome.exe") if WINDOWS else ("Google Chrome", "Microsoft Edge"):
        subprocess.run(["taskkill", "/F", "/IM", name] if WINDOWS else ["pkill", "-f", name], capture_output=True)
wait("the app quits after its window closes", lambda: not running(), 120)
