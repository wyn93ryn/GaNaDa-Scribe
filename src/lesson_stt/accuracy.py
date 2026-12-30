"""How much of recognized text is right, against the text that the user has checked."""
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

from .english import to_english

PIECE = 300.0    # seconds; the most that is recognized and scored at once
SHORTEST = 60.0  # seconds of checked lines in a row that count
SILENCE = 30.0   # a longer gap ends a stretch


@dataclass
class Checked:
    """A line the user has confirmed. `original` is what stood there before, if that is known."""
    start: float
    end: float
    text: str
    original: str | None


@dataclass
class Trial:
    """What one quality, with these course terms, made of one piece of checked speech."""
    start: float
    end: float
    model: str
    terms: str
    text: str


def letters(text: str) -> str:
    """Only what is spoken: spacing, punctuation and the script of English words vary between correct texts."""
    return "".join(c for c in to_english(unicodedata.normalize("NFC", text)).lower() if c.isalnum())


def mistakes(right: str, other: str) -> int:
    """How many characters must be changed, added or removed (Myers' bit-parallel edit distance)."""
    if not right:
        return len(other)
    where: dict[str, int] = {}
    for i, c in enumerate(right):
        where[c] = where.get(c, 0) | 1 << i
    full, last = (1 << len(right)) - 1, 1 << len(right) - 1
    plus, minus, count = full, 0, len(right)
    for c in other:
        same = where.get(c, 0)
        cross = (((same & plus) + plus) ^ plus) | same | minus
        up, down = minus | ~(cross | plus) & full, plus & cross
        count += bool(up & last) - bool(down & last)
        up, down = up << 1 | 1, down << 1
        same |= minus
        plus, minus = (down | ~(same | up)) & full, up & same & full
    return count


def score(pairs: Iterable[tuple[str, str]]) -> float | None:
    """The share of characters that are right, from 0 to 1. Pairs are the right text and the other one."""
    wrong = total = 0
    for right, other in pairs:
        right = letters(right)
        wrong, total = wrong + mistakes(right, letters(other)), total + len(right)
    return max(0.0, 1 - wrong / total) if total else None


def pieces(checked: list[Checked], unchecked: list[tuple[float, float]]) -> list[list[Checked]]:
    """Stretches in which every line is checked, cut into pieces that can be recognized one by one."""
    middles = [(a + b) / 2 for a, b in unchecked]
    stretches: list[list[Checked]] = []
    for x in checked:
        before = stretches[-1][-1] if stretches else None
        if before and x.start - before.end <= SILENCE and not any(before.start < m < x.end for m in middles):
            stretches[-1].append(x)
        else:
            stretches.append([x])
    out = []
    for stretch in stretches:
        if stretch[-1].end - stretch[0].start < SHORTEST:
            continue
        piece: list[Checked] = []
        for x in stretch:
            if piece and x.end - piece[0].start > PIECE:
                out.append(piece)
                piece = []
            piece.append(x)
        out.append(piece)
    return out
