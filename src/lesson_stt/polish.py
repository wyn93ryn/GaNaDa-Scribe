"""Makes a readable version of a lesson with Claude: smooth sentences, topics and an outline. Refining goes over it again.

This sends all of the lesson's text, and text read from the slides, only when the user asks for it.
"""
import logging
import threading
from bisect import bisect_right

from .assistant import DATA, STRING, Background, _object, ask, sample
from .slides import read_slides, screen_text
from .store import Line, Section
from .types import Segment

log = logging.getLogger(__name__)
CHUNK = 6000     # characters of transcript in one question
WORKERS = 2      # questions at the same time; each needs some memory
TOPICS = 20      # most topics in an outline

NEAR = 10        # seconds between a caption and the recognized line it can still belong to
DOUBTS = 8       # most words looked up on the web for one piece
REFINE_CHUNK = 4000    # characters in one question when refining, which looks closer
REFINE_MODEL = "opus"  # the most careful one, as this is about being right
MAX_WORDS = 100  # most terms worked out for a lesson

CONTEXT = DATA + f"""You prepare the correction of an automatic transcript of a Korean lecture. Work out what the lecture is
about from its title, a sample of its transcript, and text read from the slides and code on screen. The transcript has
many misheard words; the screen text is more reliable but has small reading errors, and may show menus, chats or names
of people, which don't matter. Search the web when a term is uncertain. Return "subject", one or two Korean sentences on
the field and what is taught, and "terms", up to {MAX_WORDS} technical terms, library, model and function names that
the lecturer uses or probably says, each spelled correctly."""
ENGLISH = """- The lecturer mixes in English with a Korean accent, and recognizers often write it as it sounds, in Hangul. Write what is surely
  English in English, with its usual spelling and capitals: names (레즈넷 is ResNet, 파이토치 is PyTorch), technical terms
  (러닝 레이트 is learning rate, 풀리 커넥티드 is fully connected), abbreviations (씨엔엔 is CNN), code as it is typed (리콰이어즈
  그래드 is requires_grad), and phrases or sentences said in English (니드 투 고 디퍼 is need to go deeper). Korean particles follow
  directly: ResNet을, learning rate가. Keep in Hangul the loanwords that are everyday Korean (컴퓨터, 데이터, 모델, 이미지, 파일,
  프로그램, 테스트), and never translate Korean words (합성곱, 전이학습, 학습률) into English. When it isn't clear which English word was
  said, or whether it is English at all, leave it in Hangul. Write the same word the same way everywhere."""
SMOOTH = DATA + f"""You turn the automatic transcript of a Korean lecture into text that reads smoothly. For every
numbered line return the same number and its improved text, in Korean.
- Every word must make sense in this lecture. "subject" says what it is about, "terms" lists its vocabulary, and "screen"
  is text that was on the slides or in the code at about this time. A word that doesn't fit is probably misheard: replace
  it with the word that sounds like it and does fit, first from "screen", then "terms", then the field in general
  (in a lecture on AI, 댄스 is Dense, 폴스 is False, 구글 앱 next to layer counts is 구글넷).
- Some lines have a "caption": YouTube's captions of about the same moment, made by a different recognizer. Both
  versions have mistakes, but often different ones. Compare them word by word and take what is right in this lecture;
  where both are wrong, work out the word from how the two sound. A caption can begin or end some words earlier or later
  than its line, so never repeat words that a neighbouring line already has. Add words that only the caption has
  when the sentence needs them.
- Some lines have "second": what another recognizer, trained on everyday Korean speech, heard at that moment. It is often
  right about ordinary words and endings and words the others left out, but it has no sentence marks and writes English
  terms and names as they sound (엘에스티엠 for LSTM). Use it the same way as the caption.
{ENGLISH}
- Look hardest at lines marked "unclear". But the lecturer also chats, jokes and gives everyday examples: when a passage
  makes sense as it is, don't force it into the subject. Never add something only because it is on screen.
{{style}}
  Drop filler (어, 이제, 그냥, 이렇게, 요거 when they add nothing), stammering, false starts and words said twice,
  and untangle broken word order. Fix particles, spacing and sentence marks.
  "그냥 이게 그냥 이렇게 적어 줬네요 이거를" becomes "이렇게 적어 줬네요."
- Keep every fact, number, example, question and step, and the speaker's polite spoken style. Never summarize,
  explain or add anything. If you can't tell what was said, leave the words as they are.
- No line may end in the middle of a sentence. When a sentence runs over into the next lines, finish it in the line
  where it begins and leave it out of the others; use "" for a line with nothing left. Never move text further.
- Lines marked "fixed" were written by the user. Return them unchanged, and never move words into or out of them: a sentence
  before one ends there, and a sentence after one begins there.
Also list the lines where the lecture clearly turns to a new topic, at most 3 and often none: the line number,
a short Korean title of at most 20 characters, and a one-sentence Korean summary of at most 50 characters.
Last, list up to {DOUBTS} "doubts", to be looked up on the web: the line number and the words exactly as you wrote them.
These are words or expressions that still make no sense in this lecture, and every name of a model, dataset, method,
library or product that you don't firmly know by that exact spelling, such as one you wrote as it sounds because you
didn't recognize it. Leave out everyday talk and names of people."""
CLOSE = "- Make it read like a carefully edited transcript: complete, natural sentences that follow from each other."
FLUENT = """- Every line must read as complete, natural Korean, understandable without hearing the lecture. Finish a broken-off sentence
  from what is said around it; if nothing there tells how it ends, drop the unfinished words. Join fragments of one
  thought into one sentence, in the line where it begins ("엄청 간단한 애라 그랬죠. 엄청 간단한." becomes "엄청 간단한 모델이라고
  그랬죠."). Replace a vague word (애, 얘네, 요거) with what it refers to when that is certain, and connect sentences with
  the word that shows how they relate when the speaker's meaning makes it plain.
- Take numbers with care: when the versions differ, keep the one that agrees with the sums and numbers around it, written
  one way ("1,400만 개"). Never work out a number that nobody said."""
LOOKUP = DATA + """In the edited transcript of a Korean lecture, some words are doubtful: they were probably misheard.
"subject" and "terms" say what the lecture is about. Each doubt has its line, the line's original versions and the
lines around it. Work out which term or expression of the field was really said, and search the web for each doubt to
confirm it. Search for terms only, never for people or for whole sentences. Return a fix only when a page confirms
that the term exists, it sounds like what was said, and it fits the sentence: "wrong" is copied exactly from the
line and long enough to occur in it only once, "right" replaces it, with the Korean particle adjusted when needed. Return nothing for the others."""
REFINE = DATA + f"""You are the last proofreader of the edited transcript of a Korean lecture, which is saved as study notes. Make every
sentence correct. "subject" and "terms" say what the lecture is about, and "screen" is text that was on the slides or in
the code at about this time. Each line has its "text"; "heard" is the raw speech recognition of the same moment, and
"caption" and "second" are what other recognizers heard. All of them have mistakes.
Read the lines in order, as one text, and look for:
- Words that are still misheard: anything that makes no sense here, contradicts the lines around it, or isn't the usual
  term of the field. Work out what was really said from how all versions sound and what fits.
- Names of models, libraries, functions, datasets, methods and people in the field, and their spelling. Search the web for
  each one that you don't firmly know, and for technical statements whose wording looks wrong. At most 10 searches; search
  for terms only, never for private people or whole sentences.
{ENGLISH}
- Korean spelling, spacing, particles, endings and sentence marks, and sentences that are broken or don't read naturally.
Don't change what the speaker says: if a statement itself is wrong but was clearly said, keep it. Never add facts,
explanations or examples, never summarize, and keep the polite spoken style. When you can't tell what was said, leave the
line as it is. Never move words from one line to another. Lines marked "fixed" are the user's own: never return them.
Return only the lines that you change, each with its number and its whole new text."""
OUTLINE = DATA + f"""These are possible topics of one Korean lecture, in order, with their times. Make its outline:
choose the ones where a main part begins, 10 to {TOPICS} for a full day and fewer for a short lecture, spread as the
content is. Merge neighbours about the same thing into the first. Return each chosen topic's number, with a short
Korean title of at most 20 characters and a one-sentence Korean summary of at most 50 characters for the whole part."""

NUMBER = {"type": "integer"}
CONTEXT_SCHEMA = _object(subject=STRING, terms={"type": "array", "items": STRING})
SMOOTH_SCHEMA = _object(
    lines={"type": "array", "items": _object(n=NUMBER, text=STRING)},
    topics={"type": "array", "items": _object(n=NUMBER, title=STRING, summary=STRING)},
    doubts={"type": "array", "items": _object(n=NUMBER, words=STRING)})
REFINE_SCHEMA = _object(lines={"type": "array", "items": _object(n=NUMBER, text=STRING)})
LOOKUP_SCHEMA = _object(fixes={"type": "array", "items": _object(n=NUMBER, wrong=STRING, right=STRING)})
OUTLINE_SCHEMA = _object(topics={"type": "array", "items": _object(n=NUMBER, title=STRING, summary=STRING)})


def _clean(text: str) -> str:
    return " ".join(text.split())


def _sections(topics: list[dict], starts: dict[int, float]) -> list[Section]:
    found = {t["n"]: Section(starts[t["n"]], _clean(t["title"])[:60], _clean(t["summary"])[:150])
             for t in topics if t["n"] in starts and _clean(t["title"])}
    return [found[n] for n in sorted(found)]


def chunks(lines: list[Line], most: int | None = None) -> list[list[Line]]:
    most = most or CHUNK
    out, size = [[]], 0
    for line in lines:
        if out[-1] and size + len(line.text) > most:
            out.append([])
            size = 0
        out[-1].append(line)
        size += len(line.text)
    return [c for c in out if c]


def match_captions(lines: list[Line], captions: list[Line] | list[Segment]) -> dict[int, str]:
    """For each recognized line, by id, YouTube's captions of the same moment. Each caption is used once."""
    lines = [x for x in lines if x.source == "stt"]
    starts, found = [x.start for x in lines], {}
    for c in captions:
        near = lines[max(0, bisect_right(starts, c.start) - 1):bisect_right(starts, c.end) + 1]
        shared = lambda x: min(x.end, c.end) - max(x.start, c.start)  # below zero: the silence between them
        best = max(near, key=shared, default=None)
        if best and shared(best) > -NEAR:
            found.setdefault(best.id, []).append(c.text)
    return {i: " ".join(texts) for i, texts in found.items()}


def work_out(title: str, playlist: str | None, terms: str, lines: list[Line], screen: list[str],
             check=lambda: None, ask=ask) -> dict:
    """What the lesson is about, and its vocabulary. The user's own terms come first."""
    answer = ask(CONTEXT, {"lesson": title, "course": playlist, "known_terms": terms, "screen": screen,
                           "transcript": sample(lines)}, CONTEXT_SCHEMA, check)
    known = [t.strip() for t in terms.split(",")]
    found = [_clean(t)[:60] for t in answer["terms"]][:MAX_WORDS]
    return {"lesson": title, "subject": _clean(answer["subject"])[:500], "terms": [t for t in dict.fromkeys(known + found) if t]}


def look_up(context: dict, lines: list[Line], captions: dict[int, str], smooth: dict[int, str], doubts: list[dict],
            check=lambda: None, ask=ask) -> None:
    """Search the web for the doubtful words, and correct `smooth` where that settles them."""
    doubts = [d for d in doubts if 0 <= d["n"] < len(lines) and d["words"].strip() and d["words"] in smooth[lines[d["n"]].id]][:DOUBTS]
    if not doubts:
        return
    answer = ask(LOOKUP, {**context, "doubts": [
        {"n": d["n"], "words": d["words"], "line": smooth[lines[d["n"]].id], "heard": lines[d["n"]].text,
         "caption": captions.get(lines[d["n"]].id, ""),
         "around": [smooth[x.id] for x in lines[max(0, d["n"] - 2):d["n"] + 3]]} for d in doubts]}, LOOKUP_SCHEMA, check)
    asked = {d["n"] for d in doubts}
    for f in answer["fixes"]:
        wrong, right = f["wrong"].strip(), _clean(f["right"])
        if f["n"] in asked and wrong and right:
            line = lines[f["n"]].id
            if smooth[line].count(wrong) == 1:
                smooth[line] = smooth[line].replace(wrong, right)


def polish_chunk(context: dict, screen: list[str], lines: list[Line], captions: dict[int, str],
                 check=lambda: None, ask=ask, second: dict[int, str] = {}, fluent: bool = True) -> tuple[dict[int, str], list[Section]]:
    """The smooth text by line id, and the topics that begin here. A line left out of the answer keeps its text."""
    answer = ask(SMOOTH.replace("{style}", FLUENT if fluent else CLOSE), {**context, "screen": screen, "lines": [
        {"n": i, "text": x.text, **({"unclear": True} if x.unclear else {}), **({"fixed": True} if x.edited else {}),
         **({"caption": captions[x.id]} if x.id in captions else {}),
         **({"second": second[x.id]} if x.id in second else {})} for i, x in enumerate(lines)]},
        SMOOTH_SCHEMA, check, tools="")
    given = {x["n"]: _clean(x["text"]) for x in answer["lines"]}
    smooth = {x.id: given.get(i, x.text) for i, x in enumerate(lines)}
    if sum(map(len, smooth.values())) < 0.3 * sum(len(x.text) for x in lines):  # summarized or cut short
        smooth = {x.id: x.text for x in lines}
    else:
        look_up(context, lines, captions, smooth, answer["doubts"], check, ask)
    return smooth, _sections(answer["topics"], {i: x.start for i, x in enumerate(lines)})


def refine_chunk(context: dict, screen: list[str], lines: list[Line], captions: dict[int, str], second: dict[int, str] = {},
                 check=lambda: None, ask=ask) -> dict[int, str]:
    """Better readable text by line id, only for the lines that need it."""
    given: list[tuple[Line, dict]] = []
    for x in lines:
        sources = {"heard": x.text, "caption": captions.get(x.id, ""), "second": second.get(x.id, "")}
        if x.readable:
            given.append((x, {"n": len(given), "text": x.readable, **sources, **({"fixed": True} if x.edited or x.refined == 2 else {})}))
        elif given:  # its words are in the line before
            before = given[-1][1]
            before.update({name: f"{before[name]} {text}".strip() for name, text in sources.items()})
    answer = ask(REFINE, {**context, "screen": screen, "lines": [
        {name: v for name, v in data.items() if v != "" and not (name == "heard" and v == data["text"])} for _, data in given]},
        REFINE_SCHEMA, check, model=REFINE_MODEL)
    better = {}
    for f in answer["lines"]:
        text = _clean(f["text"])
        if not 0 <= f["n"] < len(given) or not text:
            continue
        x, data = given[f["n"]]
        # Much longer or shorter is not a correction: something was added, left out or moved. English takes more letters than Hangul.
        if "fixed" not in data and text != x.readable and abs(len(text) - len(x.readable)) <= max(30, 0.6 * len(x.readable)):
            better[x.id] = text
    return better


def make_outline(title: str, topics: list[Section], check=lambda: None, ask=ask) -> list[Section]:
    if len(topics) < 4:
        return topics
    answer = ask(OUTLINE, {"lesson": title, "topics": [
        {"n": i, "minute": round(t.start / 60), "title": t.title, "summary": t.summary} for i, t in enumerate(topics)]},
        OUTLINE_SCHEMA, check, tools="")
    return _sections(answer["topics"], {i: t.start for i, t in enumerate(topics)})[:TOPICS] or topics[:TOPICS]


class Polisher(Background):
    BUSY = "A readable version is already being made. Wait for it to finish, or stop it first."
    STOPPED = "Stopped. The finished part is saved, and the next try continues from there."

    def __init__(self, store, ask=ask, read_slides=read_slides):
        super().__init__(store, ask)
        self.read_slides = read_slides
        self.refining = False

    def start(self, video_id: str, slides: bool = False, fluent: bool = True) -> None:
        self._launch(video_id, 1, lambda step: self._polish(video_id, slides, fluent, step))
        self.refining = False

    def refine(self, video_id: str) -> None:
        """Go over the readable version again, sentence by sentence. Makes it first if it isn't there or isn't finished."""
        self._launch(video_id, 1, lambda step: self._refine(video_id, step))
        self.refining = True

    def _each(self, pieces: list[list[Line]], work, step) -> None:
        """Do `work` for each piece, a few at a time. The first problem stops the others."""
        waiting, lock, failed = iter(pieces), threading.Lock(), []

        def check() -> None:
            self._check()
            if failed:
                raise failed[0]

        def run() -> None:
            try:
                while True:
                    check()
                    with lock:
                        piece = next(waiting, None)
                    if piece is None:
                        return
                    work(piece, check)
                    with lock:
                        step(1)
            except Exception as e:
                failed.append(e)
        threads = [threading.Thread(target=run, daemon=True) for _ in range(min(WORKERS, len(pieces)))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        check()

    def _refine(self, video_id: str, step) -> str:
        if self.store.outline_missing(video_id) or any(x.smooth is None and not x.edited for x in self.store.lines(video_id)):
            self._polish(video_id, False, True, step)

        def left() -> list[list[Line]]:
            return [c for c in chunks(self.store.lines(video_id), REFINE_CHUNK) if any(x.smooth is not None and not x.refined and not x.edited for x in c)]
        todo = left()
        if not todo:  # it was complete, so the user wants another look
            self.store.clear_refined(video_id)
            todo = left()
        if not todo:
            return "You worded every line of this lesson yourself, so there is nothing to refine."
        lesson, lines, seen = self.store.get(video_id), self.store.lines(video_id), self.store.slides(video_id)
        captions = match_captions(lines, self.store.replaced_captions(video_id))
        second = match_captions(lines, self.store.heard(video_id))
        self._stage(video_id, "Working out the subject", 1)
        context = work_out(lesson.title, lesson.playlist, self.store.terms(video_id), lines,
                           screen_text(seen, 0, lesson.duration, 2 * CHUNK), self._check, self.ask)
        self._stage(video_id, "Checking every sentence", len(todo))
        changed = []

        def work(piece: list[Line], check) -> None:
            better = refine_chunk(context, screen_text(seen, piece[0].start, piece[-1].end), piece, captions, second, check, self.ask)
            changed.append(self.store.save_refined(piece, better))
        self._each(todo, work, step)
        n = sum(changed)
        return f"Refined. {n} {'sentence was' if n == 1 else 'sentences were'} corrected."

    def _polish(self, video_id: str, slides: bool, fluent: bool, step) -> str:
        lesson, lines = self.store.get(video_id), self.store.lines(video_id)
        if slides:
            self.read_slides(self.store, video_id, lines, lambda name, total: self._stage(video_id, name, total), step, self._check)

        def unfinished() -> list[list[Line]]:
            # A piece is done once every line in it is smooth, so an interrupted run continues where it stopped.
            return [c for c in chunks(self.store.lines(video_id)) if any(x.smooth is None and not x.edited for x in c)]
        todo = unfinished()
        if not todo and not self.store.outline_missing(video_id):  # it was complete, so the user wants it made again
            self.store.clear_smooth(video_id)
            todo = unfinished()
        seen = self.store.slides(video_id)
        captions = match_captions(lines, self.store.replaced_captions(video_id))
        second = match_captions(lines, self.store.heard(video_id))
        if todo:
            self._stage(video_id, "Working out the subject", 1)
            context = work_out(lesson.title, lesson.playlist, self.store.terms(video_id), lines,
                               screen_text(seen, 0, lesson.duration, 2 * CHUNK), self._check, self.ask)
        self._stage(video_id, "Improving the text", len(todo) + 1)

        def work(chunk: list[Line], check) -> None:
            smooth, topics = polish_chunk(context, screen_text(seen, chunk[0].start, chunk[-1].end), chunk, captions, check, self.ask,
                                          second, fluent)
            self.store.save_smooth(video_id, chunk, smooth, topics)
        self._each(todo, work, step)
        self.store.set_outline(video_id, make_outline(lesson.title, self.store.sections(video_id, draft=True), self._check, self.ask))
        step(1)
        return ""
