# GaNaDa-Scribe

Korean transcripts for YouTube lessons, on your own computer: Ubuntu, Mac or Windows. It loads
YouTube's Korean captions, and re-recognizes the parts where they read badly.

**[한국어 사용 설명서](docs/user-guide.ko.md)** (user guide in Korean)

## Install

Needs [uv](https://docs.astral.sh/uv/), `ffmpeg` and Node.js. Get this folder with `git clone` first, then run in it:

**Ubuntu**

```sh
scripts/install-desktop.sh
```

**Mac** (Apple silicon, macOS 14 or newer; the tools are in [Homebrew](https://brew.sh): `brew install uv ffmpeg node`)

```sh
scripts/install-mac.sh
```

**Windows** 10 or 11, 64-bit, in PowerShell (for the tools: `winget install astral-sh.uv Gyan.FFmpeg OpenJS.NodeJS.LTS`, then open a new window)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-windows.ps1
```

This installs **GaNaDa-Scribe** in the app menu, the Applications folder in your home folder, or the Start menu, for your user only. Keep
this folder, because updates are built from it, and run the script again after
changing the code.
The same script with `--uninstall` (`-Uninstall` on Windows) removes the app and keeps your lessons.

With Chrome, Chromium, Edge or Brave it opens in its own window; otherwise in a
tab of your browser. Close it to quit. If recognition is running, that finishes
first in the background, and you get a notification.

While it works, the computer doesn't go to sleep by itself (on Ubuntu, with GNOME). The screen can
still turn off, and you can still choose Suspend; the work then goes on after waking up.

To run it from this folder while working on the code: `uv run lesson-stt`.

## Use

- The app opens on its home page: how much you have, the lessons you opened last, what needs a look, your folders and
  playlists, and the notes changed last. The app's name at the top left, or Alt+H, brings you back to it.
- Paste a video or playlist link and choose **Add**.
- The bookmark button, next to it, saves the link for later without loading its lessons: the
  playlist if the link has one, otherwise the video. Bookmarks have a folder of their own at the
  end of the list. Clicking a playlist there opens it in the list, and adds its lessons the first time.
  Clicking a video opens it. The star beside
  an open lesson's title saves that video, its playlist, or both; it is filled when one is saved.
- **↻** beside a playlist checks YouTube for new videos, adds them and loads their captions.
  It also looks again for captions that YouTube hadn't made yet.
  They are marked **New** until you open them. Lessons removed from the playlist stay in your list.
- The lesson list is a tree. Click a folder or playlist to open or close it; The arrows above it close everything. With the
  keyboard, use the arrow keys, Enter, and F2 for a row's menu. What you left open stays open.
- The folder button above the list makes a folder. Drag folders, playlists and lessons into it, or use **⋯** beside them, which also renames and
  deletes folders and makes folders inside them. Deleting a folder moves what is in it up one level; no lesson is deleted.
  A lesson that you moved goes back to its playlist when you drop it there or choose **In its playlist**.
- Click a time to play from there. If the owner doesn't allow playback in other
  apps, YouTube opens at that moment instead.
- Each line is one complete sentence. Very short ones and unfinished fragments share
  a line with the next.
- Silences of 5 minutes or more are shown as pauses.
- **Readable** has Claude smooth the whole text, replace misheard words
  with ones that fit the subject, and add topic headings with an outline beside the transcript. Untick
  **Smooth text** to see the original. Finished parts are saved, so you can stop
  and continue later. Read important parts against the original, as Claude can make mistakes.
- Where you recognized the speech, it compares that text with YouTube's captions of the same
  moment and keeps the right words from each. Doubtful terms are then looked up on the web,
  and changed only when a page confirms them.
- Its **Style** is **Fluent**, where every line is a complete, natural sentence, or **Close to the speech**, which only
  fixes mistakes and drops filler. Fluent changes more of the wording, so use Close when you want to quote the lecturer.
- **Refine**, beside the Markdown button, goes over every sentence of the readable text once more, with a more careful model and
  web searches for terms and names, and updates the Markdown. It makes the readable version first if there is none. It corrects
  what was misheard or reads badly, not what the lecturer got wrong. Lines you worded yourself stay. You can stop and continue
  later, and choosing it again takes another look. It takes more of your Claude plan than **Readable**.
- It can first read the slides and code shown in the video, one picture every 3 minutes
  (about an hour for a 7-hour lesson). The pictures stay on your computer; the words
  on them go to Claude, including any names or chats that are visible.
- Drag across the bar above the transcript, or choose **Recognize**, to run
  speech recognition on that stretch. Add course terms to get them spelled right;
  they are remembered for each playlist. The part is
  widened to whole lines. Choose a part again to redo it, for example with
  Accurate after Fast. It asks before replacing your corrections.
- **Quality** has three choices. **Best** listens with two recognizers: the text you see is the same as with Accurate,
  and what the second one heard helps **Readable** work out more words. **Accurate** uses one, and
  **Fast** a smaller one that makes more mistakes.
- English said with a Korean accent is written in English where it surely is English. Recognizing does this on your computer for
  common names and terms (파이토치 → PyTorch, 러닝 레이트 → learning rate); **Readable** and **Refine** do the rest from the sentences
  around a word. Everyday loanwords such as 컴퓨터 and 데이터 stay in Korean, and so does YouTube's own caption text.
- Lines that recognition was unsure of are underlined with dots. **Check**
  has Claude search the web for what was really said and suggest fixes, each with
  its reason. Nothing changes until you accept a fix. Mistakes in lines that
  recognition was sure of are not found this way.
- **Several lessons:** while one is being recognized, whatever else you start goes into the **Waiting list** on the home page and
  begins by itself. **Choose lessons** there, or **⋯ → Recognize…** on a folder or playlist, adds several at once. In the lesson list,
  Shift-click selects everything from the last row you clicked, Ctrl-click (Command on a Mac) adds or removes one, and Shift with the arrow keys works
  too. Then right-click the selection and choose **Recognize…**. They are recognized in the order of the list, from the top down.
  A closed folder stands for everything in it. Escape clears the selection. You can do one
  next, remove it, or pause the list. **Stop** ends only the lesson that runs; the next one then begins. The list is kept when the
  app or the computer is turned off. If a problem would stop the others too (no internet, too little memory), the list pauses.
- **Suggest terms**, in the Recognize window, has Claude fill in the course terms.
- **Settings**, the sliders at the top right, has a light and a dark theme, and whether to switch between
  them with your system (Tokyo Night and Rosé Pine are included); fonts and text sizes; and the
  layout: spacing, widths, and whether to show the lesson list and the video. The button at the top left also hides the list.
- **About**, the last button at the top right, shows the version, who made the app, and its repository with a QR code.
- **Keywords**, in Settings, shows words in colours you choose. Make a group, such as "Models" or "Exam", pick its colour and type its
  words, separated by commas. They are coloured in every transcript and in search results. The text and the Markdown files don't change.
- **Keyboard shortcuts** are listed in Settings. Click one to change it; Backspace removes it. They work while you type
  Korean too, but not while the video itself has the focus. Hover over a button to see its shortcut.
- When recognition is stopped, the app remembers where, even after you recognize other parts or
  restart it. **Resume** continues from there. On the time bar, what is still to do is outlined.
- Turn the mouse wheel over the time bar, or use **+** and **−**, to zoom in as far as one minute.
  Shift and the wheel, or the thin bar below, moves along the lesson. The button beside them shows all of it again.
  Striped parts are pauses, and solid ones have been recognized.
- **Markdown** saves the lesson as a note: its outline, a heading for each topic (or every 10 minutes
  until there are topics), the text in paragraphs that each begin with their time,
  and links to the video and channel. It is made to be read by Argo Notes and Patio of Comprehension.
  **TXT** and **SRT** are beside it.
- The app also keeps a Markdown file of every lesson in `~/Documents/Korean Lessons`, with a folder for each
  playlist, and updates it when the lesson changes. **Settings** changes the folder or turns this off. It can also put the files in
  your own folders. Argo Notes finds them there; Patio needs a version newer than 0.6.0. A file
  that you change yourself is never written over; move or rename it to get a new one.
- The search box at the top (Ctrl+K) looks through the original and the readable text. Click a sentence to open its lesson there; the
  video moves to it too. Click the search box to return to the results.
- In the find box above the transcript (Ctrl+F), click a sentence to see the ones around it. **Matches** hides them again.
- Double-click a line to correct it. Enter, or a click anywhere else, saves it and closes the box. Escape cancels.
- **Correct** goes through a lesson line by line and plays each one, so you can fix it by ear. **Enter** saves the line and
  opens the next, **Alt+Enter** plays it again, **Alt+↓** skips, **Alt+↑** goes back and **Escape** ends. Choose **Every line**
  or only the **Unclear lines**. It needs the lesson's audio; **Get audio** downloads it. The app keeps the audio of one lesson at a time.
- **Accuracy**, beside it, shows how much of the text was right before you checked it. Check every line of at least one
  minute, better ten. **Compare** then recognizes the same speech with each quality, with and without the course terms, and
  shows which makes the fewest mistakes. It doesn't change the lesson, and **Use** picks one for the next time. Write what
  was really said, not a tidied version. What you checked is kept even when you recognize the part again.

The buttons that use Claude need [Claude Code](https://claude.com/claude-code), signed in, and use
your Claude plan. On Windows, install it with its own installer, not with npm. **Readable** and **Refine** send all of the lesson's text and the words read from the screen; the others send its
title and some lines. Unless you press one, no transcript leaves your computer.

## Speed

Measured on a Celeron J4125 (see `docs/benchmark.md`). 10 minutes of speech takes:

| Quality | Time | Memory |
|---|---|---|
| Accurate | about 33 min | 2.1 GB |
| Fast | about 8 min | 0.9 GB |

Each speech model is downloaded once, the first time it's used (1.6 GB and 0.5 GB).

## Your data

Everything is in one folder: `~/.local/share/korean-lesson-stt/` on Ubuntu, `~/Library/Application Support/GaNaDa-Scribe/` on
a Mac and `%LOCALAPPDATA%\GaNaDa-Scribe\` on Windows. In it, `lessons.db` holds the
transcripts and corrections, `audio/` the audio of the last lesson recognized
(about 160 MB for 7 hours). It stays on your computer, except for what the
buttons that use Claude send, as described above. The app answers only to this
computer, not to others on your network, and other websites can't control it.

## If YouTube stops working

YouTube changes often. Update the downloader, then restart the app:

```sh
uv tool upgrade lesson-stt --upgrade-package yt-dlp
```

## Tests

`uv run pytest`. GitHub runs them on all three systems after each push, and also installs and starts the app there.

## License

[MIT](LICENSE)
