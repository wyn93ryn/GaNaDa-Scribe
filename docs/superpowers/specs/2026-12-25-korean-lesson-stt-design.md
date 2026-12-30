# Korean Lesson STT: Design

Approved in conversation on 2026-12-25, then amended the same day (see Amendment). Items marked **(builder's call)** were
not discussed with the user and may be changed.

## Intent

Turn the spoken Korean in a YouTube lesson into text on an Ubuntu computer.
The user has not said what they do with the text afterwards. They approved a
design that shows the transcript beside the video, so that is what we build.

## What the user sees

1. Paste a YouTube link and press **Transcribe**.
2. If the video has human-written Korean captions, they appear right away.
   If it only has auto-generated Korean captions, those appear immediately,
   with a button to run speech recognition instead.
3. With no Korean captions, audio is transcribed on this computer. Text appears
   as it goes, with progress and a time estimate. An interrupted job resumes
   where it stopped.
4. The video sits beside the transcript. Clicking a line jumps to that moment;
   the current line is highlighted.
5. The text can be searched, corrected, and saved as TXT or SRT.
6. Past lessons stay in a list; nothing is transcribed twice.

## Amendment: long course lectures (approved)

The user's real material is a 13-lesson playlist of lectures of about 7 hours
each, mixing Korean with English technical terms. They have auto-generated
Korean captions, no human ones, and playback on other sites is disabled. Where
this section differs from the list above, this section wins.

1. **Captions come first.** YouTube's text loads straight away.
2. **Part of a lesson can be recognized**, by start and end time. Recognized
   text replaces the captions for that part only; the captions are kept and
   can still be shown.
3. **When a video can't play in the app**, clicking a line opens YouTube at
   that moment and the transcript uses the full width.
4. **A playlist link adds every lesson in it**, and search covers all lessons.
5. **A list of course terms** is given to the recognizer, if testing shows it
   helps.

(Builder's call) A single video without captions starts recognition by itself
only if it is 30 minutes or shorter; a longer one asks which part to recognize.

The lesson link, its text and its audio stay out of the repository, because the
videos are unlisted.

## Non-goals for the first version

Live subtitles, translation, summaries, accounts, more than one job at a time.

## Constraints

- Ubuntu 24.04, 4-core Intel Gemini Lake CPU, 7.6 GB RAM (about 1.8 GB available
  when checked), no NVIDIA GPU. Memory use matters as much as speed.
- Free, with no account. Speech recognition runs locally. Internet is needed to
  fetch captions and audio, play the video, and download the model once.
- Python 3.14, uv, ffmpeg and Node are installed; yt-dlp is not.

## Approaches

- **Captions first, local recognition as fallback (chosen).** Free and private;
  instant when captions exist. Slow on this machine when they do not.
- **Online recognition service.** Fast and accurate, but costs money and sends
  audio out. Not chosen.
- **Always recognize locally.** Simpler, but wastes a long wait on videos that
  already have good captions. Not chosen.

## How it is made (builder's call)

- Python backend serving a plain HTML/CSS/JS page, bound to 127.0.0.1 only.
- uv-managed environment, with a Python version the speech library supports.
- yt-dlp for metadata, captions and audio; faster-whisper (int8, CPU) for speech.
- SQLite for lessons, transcript lines and job progress, saved line by line so
  a job can resume.
- User corrections are never overwritten without confirmation.

## Choosing the speech model

Time a few model sizes on a 2-minute section of a real lesson on this machine,
recording speed and peak memory, with and without course terms. There is no
human-written reference, so the user judges the outputs side by side with
YouTube's captions.

## Errors to handle clearly

Invalid link; private, removed or age-restricted video; no network; embedding
disabled by the video owner (the transcript must still work); not enough memory
for the model.

## Done when

- A captioned video shows its transcript without running recognition.
- An uncaptioned Korean video is transcribed, and survives a restart mid-job.
- Click-to-jump, highlighting, search, correction, TXT and SRT export work.
- A playlist link lists all its lessons, and one search finds text in any of them.
- Recognizing 10 minutes of a 7-hour lesson changes only those 10 minutes.
- Reopening a past lesson does not transcribe it again.
