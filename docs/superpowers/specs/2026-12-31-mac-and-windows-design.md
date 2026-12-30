# Mac and Windows: Design

**Why:** so that people who don't use Ubuntu can use the app. For now, people who are comfortable with a terminal.

**Goals:** installs, opens in its own window, lists Korean fonts, notifies, and stays awake while working, on macOS 14 or newer
(Apple silicon) and Windows 10 or 11 (64-bit). Ubuntu stays as it is, including where the lessons are.

**Not now:** Intel Macs (onnxruntime 1.32 has no build for them), a `.dmg` or `.exe` to download, and signing.

**Approaches:** install scripts like Ubuntu's (chosen: little to maintain, no signing), or packaged downloads (for everyone, but
much more work, and unsigned ones bring security warnings).

**Design**
- `system.py` holds what differs: data and documents folders, where browsers and tools are, how to run a program without a console window.
- Lessons are in `~/Library/Application Support/GaNaDa-Scribe` on a Mac and `%LOCALAPPDATA%\GaNaDa-Scribe` on Windows.
- Mac: `scripts/install-mac.sh` makes `~/Applications/GaNaDa-Scribe.app`. It starts the app in the background and ends, so that opening it
  again shows the window again. Apps opened from the Dock have a short PATH, so the usual tool folders are added.
- Windows: `scripts/install-windows.ps1` makes a Start menu shortcut to `pythonw -m lesson_stt --app`, which has no console.
- Awake: `caffeinate` and `SetThreadExecutionState`, in a process that ends with the app. Notifications: `osascript` and a Windows toast.
- Fonts: AppKit through `osascript`, and WPF through PowerShell. Both ask for the same three syllables as on Ubuntu.
- Only `claude.exe` is used on Windows: `claude.cmd` would pass the questions through `cmd.exe`, which breaks their quotes.
- GitHub Actions runs the tests, the installers and the installed app on all three. The window itself must be tried by hand.
