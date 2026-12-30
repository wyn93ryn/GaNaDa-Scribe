"""Transcript lines: one complete sentence each."""
import re
from collections.abc import Iterable, Iterator

from .types import Segment

SHORT = 5         # a shorter sentence, such as "네.", shares a line with the next one
MAX_CHARS = 200   # where a line without any sentence end is cut
MIN_CUT = 30      # but never cut one shorter than this
PAUSE = 10.0      # seconds of silence that end a line, so none stretches across a break

# A mark before a space or the end, or between Korean letters where the space was left out. Not the one in 3.5.
END = re.compile(r"""[.!?。！？]+["'”’)\]]*(?=\s|$)|(?<=[가-힣])[.!?]+(?=[가-힣])""")
# How Korean sentences end. "우리 거에 맞게." has a mark but isn't finished, so it continues into the next one.
COMPLETE = re.compile(r"""([?!？！]|[요죠다야어지까아냐네돼왜해나줘라와든자군래니걸거][.。]+)["'”’)\]]*$""")


def _pieces(seg: Segment) -> Iterator[Segment]:
    """The segment cut after each mark. Times inside it are estimated."""
    text = seg.text.strip()
    ends = [m.end() for m in END.finditer(text)]
    cuts = [0, *ends] if ends and ends[-1] == len(text) else [0, *ends, len(text)]
    for a, b in zip(cuts, cuts[1:]):
        start, end = (seg.start + (seg.end - seg.start) * at / len(text) for at in (a, b))
        yield Segment(start, seg.end if b == len(text) else end, text[a:b].strip(), seg.confidence)


def _join(a: Segment | None, b: Segment) -> Segment:
    if not a:
        return b
    known = [x.confidence for x in (a, b) if x.confidence is not None]
    return Segment(a.start, b.end, f"{a.text} {b.text}", min(known, default=None))


def sentence_lines(segments: Iterable[Segment]) -> Iterator[Segment]:
    line: Segment | None = None
    for seg in segments:
        for piece in _pieces(seg):
            if line and (piece.start - line.end > PAUSE or
                         len(line.text) >= MIN_CUT and len(line.text) + len(piece.text) >= MAX_CHARS):
                yield line
                line = None
            line = _join(line, piece)
            if len(line.text) >= SHORT and COMPLETE.search(line.text):
                yield line
                line = None
    if line:
        yield line
