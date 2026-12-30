"""The last tests ask the real system, so they show whether this works on the computer they run on."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from lesson_stt import export, fonts, system, window


def pretend(monkeypatch, mac=False, windows=False):
    monkeypatch.setattr(system, "MAC", mac)
    monkeypatch.setattr(system, "WINDOWS", windows)
    monkeypatch.delenv("LESSON_STT_HOME", raising=False)


def test_where_lessons_are_kept(monkeypatch):
    home = Path.home()
    pretend(monkeypatch)
    assert system.data_folder() == home / ".local/share/korean-lesson-stt"  # as before, so nobody loses lessons
    pretend(monkeypatch, mac=True)
    assert system.data_folder() == home / "Library/Application Support/GaNaDa-Scribe"
    pretend(monkeypatch, windows=True)
    monkeypatch.setenv("LOCALAPPDATA", str(home / "Local"))
    assert system.data_folder() == home / "Local/GaNaDa-Scribe"
    monkeypatch.setenv("LESSON_STT_HOME", str(home / "other"))
    assert system.data_folder() == home / "other"


def test_windows_browser(monkeypatch, tmp_path):
    pretend(monkeypatch, windows=True)
    for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / name))
    assert system.browser() is None
    edge = tmp_path / "ProgramFiles(x86)/Microsoft/Edge/Application/msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.touch()
    assert system.browser() == str(edge)


def test_mac_apps_find_the_tools_of_homebrew(monkeypatch):
    pretend(monkeypatch, mac=True)
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/bin", "/usr/local/bin"]))
    system.add_tool_folders()
    folders = os.environ["PATH"].split(os.pathsep)
    assert folders[:2] == ["/usr/bin", "/usr/local/bin"] and "/opt/homebrew/bin" in folders and folders.count("/usr/local/bin") == 1


def test_a_program_without_a_console_can_write(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    system.give_output()
    print("goes nowhere")
    assert sys.stdout.isatty() is False and sys.stderr.write("x") == 1


def test_file_names_that_windows_keeps_for_itself(monkeypatch):
    monkeypatch.setattr(export, "WINDOWS", True)
    assert export.md_name("Con", "abc") == "Con abc.md"
    assert export.md_name("1강...", "abc") == "1강.md"
    assert export.md_name("Console", "abc") == "Console.md"
    monkeypatch.setattr(export, "WINDOWS", False)
    assert export.md_name("1강...", "abc") == "1강....md"


@pytest.mark.skipif("GITHUB_ACTIONS" not in os.environ, reason="needs a computer known to have these")
def test_this_system_has_a_browser_and_korean_fonts():
    assert system.browser()
    assert fonts.korean_fonts()


def test_this_system_can_be_kept_awake():
    process = window.hold_awake()
    if process is None:
        pytest.skip("no program for it here")
    with pytest.raises(subprocess.TimeoutExpired):
        process.wait(3)  # it holds on
    process.stdin.close()
    process.wait(10)
