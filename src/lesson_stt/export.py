import re
from datetime import date

from .store import Lesson, Line, Section
from .system import WINDOWS

PARAGRAPH = 5  # lines
STEP = 10 * 60  # seconds between headings when the lesson has no topics yet


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}"


def to_txt(lines: list[Line], sections: list[Section] = (), breaks: list[tuple[float, float]] = ()) -> str:
    """The outline first, then the text with topic headings and breaks."""
    out = ["목차\n", *(f"{clock(s.start)}  {s.title}: {s.summary}\n" for s in sections)] if sections else []
    marks = sorted([(s.start, 1, f"\n[{clock(s.start)}] {s.title}\n") for s in sections] +
                   [(b, 0, f"\n(휴식 {round((b - a) / 60)}분, {clock(a)}~{clock(b)})\n") for a, b in breaks])
    for line in lines:
        while marks and marks[0][0] <= line.start:
            out.append(marks.pop(0)[2])
        out.append(line.text + "\n")
    return "".join(out)


def _stamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def to_srt(lines: list[Line]) -> str:
    return "".join(f"{n}\n{_stamp(x.start)} --> {_stamp(x.end)}\n{x.text}\n\n" for n, x in enumerate(lines, 1))


def _md(text: str) -> str:
    """Speech as Markdown that shows the same words, on one line."""
    text = " ".join(text.split())
    return re.sub(r"[\\`<$]|(?<!\s)\*|\*(?!\s)|(?<!\w)_|_(?!\w)|~(?=~)|\[(?=\[)|\](?=\()", r"\\\g<0>", text)


def _paragraph(text: str) -> str:
    """The same, where a first "1." or "-" would begin a list."""
    return re.sub(r"^(\d+)([.)])(?=\s|$)", r"\1\\\2", re.sub(r"^([#>+=-])", r"\\\1", _md(text)))


def _link(label: str, url: str) -> str:
    """Brackets in the label or address would end the link early in simple readers."""
    label = _md(label.replace("[", "(").replace("]", ")"))
    return f"[{label}]({url.replace('(', '%28').replace(')', '%29')})"


def _field(name: str, value: str) -> str:
    value = " ".join(value.split()).replace("\\", "/").replace('"', "'")
    return f'{name}: "{value}"\n'


DEVICE = re.compile(r"con|prn|aux|nul|com\d|lpt\d", re.I)


def md_name(title: str, video_id: str) -> str:
    """A file name that [[links]] can hold. Names beginning with . or _ would be skipped as hidden."""
    name = " ".join(re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', " ", title).split()).lstrip("._ ")
    name = name.encode()[:200].decode(errors="ignore").strip()  # a file name holds 255 bytes, and Korean takes 3 a letter
    if WINDOWS:  # it drops dots at the end, and keeps some names for devices
        name = name.rstrip(". ")
        if DEVICE.fullmatch(name.split(".")[0].strip()):
            name = f"{name} {video_id}"
    return f"{name or video_id}.md"


def to_md(lesson: Lesson, lines: list[Line], sections: list[Section] = (), breaks: list[tuple[float, float]] = (),
          saved: date | None = None) -> str:
    """A note for Argo Notes and Patio of Comprehension: flat header, one # title, a ## for each topic, and
    the sources under ## References, the name Patio looks for. Headings begin with their time, so each is unique.
    Each paragraph begins with the time of its first line, in bold."""
    video = f"https://www.youtube.com/watch?v={lesson.video_id}"
    head = (_field("title", lesson.title) + "type: transcript\n" + _field("url", video)
            + (_field("channel", lesson.channel) if lesson.channel else "")
            + (_field("playlist", lesson.playlist) if lesson.playlist else "")
            + f"retrieved: {saved or date.today()}\n")
    about = "YouTube 강의를 자동으로 받아쓴 글이라 틀린 곳이 있을 수 있습니다."
    if lesson.pending:
        about += " 아직 음성 인식을 마치지 않은 부분: " + ", ".join(f"{clock(a)}–{clock(b)}" for a, b in lesson.pending) + "."
    out = [f"---\n{head}---", f"# {_md(lesson.title)}", about]
    if sections:
        out.append("## 목차\n\n" + "\n".join(f"- {clock(s.start)} {_md(s.title)}: {_md(s.summary)}" for s in sections))

    marks = [(s.start, f"## {clock(s.start)} {_md(s.title)}") for s in sections]
    if lines and not sections:
        marks = [(at, f"## {clock(at)}") for at in sorted({x.start // STEP * STEP for x in lines})]
    elif lines and lines[0].start < sections[0].start:
        marks.insert(0, (lines[0].start, f"## {clock(lines[0].start)}"))
    marks = sorted([(at, 1, text) for at, text in marks] +
                   [(b, 0, f"(휴식 {round((b - a) / 60)}분, {clock(a)}–{clock(b)})") for a, b in breaks])
    paragraph = []

    def close():
        if paragraph:
            out.append(f"**{clock(paragraph[0].start)}** {_paragraph(' '.join(x.text for x in paragraph))}")
            paragraph.clear()
    for line in lines:
        while marks and marks[0][0] <= line.start:
            close()
            out.append(marks.pop(0)[2])
        paragraph.append(line)
        if len(paragraph) == PARAGRAPH:
            close()
    close()

    links = [_link(lesson.title, video)] + ([_link(lesson.channel, lesson.channel_url)] if lesson.channel and lesson.channel_url else [])
    out.append("## References\n\n" + "\n".join(f"- {x}" for x in links))
    return "\n\n".join(out) + "\n"
