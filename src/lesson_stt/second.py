"""A second listener: a small model trained only on everyday Korean speech.

It has no sentence marks and writes English terms as they sound, so its text isn't shown. Its mistakes differ
from Whisper's, which lets Claude work out more words when it makes the readable version. See docs/benchmark.md.
"""
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .transcriber import RATE, download, memory_error
from .types import Segment

MODEL = "kangkyu/icefall-asr-ko-streaming-zipformer-174m"
REVISION = "43f2ae25ceec9110d80b58d38419f02d618305b2"
PARTS = {x: f"{x}-epoch-99-avg-1-chunk-64-left-128.int8.onnx" for x in ("encoder", "decoder", "joiner")}
FILES = [*PARTS.values(), "tokens.txt"]
FETCH = "import sys, huggingface_hub as h; h.snapshot_download(sys.argv[1], revision=sys.argv[2], allow_patterns=sys.argv[3:])"
STEP = 10 * RATE  # samples between looks at whether to stop

Listen = Callable[[np.ndarray], list[Segment]]


def _downloaded() -> Path | None:
    from huggingface_hub import try_to_load_from_cache
    found = [try_to_load_from_cache(MODEL, name, revision=REVISION) for name in FILES]
    return Path(found[0]).parent if all(isinstance(x, str) for x in found) else None


def words(tokens: list[str], times: list[float]) -> list[Segment]:
    """The model writes syllables, with a space between words."""
    out, new = [], True
    for token, at in zip(tokens, times):
        text = token.strip(" ▁")
        new = new or token[:1] in (" ", "▁")
        if text and new:
            out.append(Segment(at, at + 0.2, text))
            new = False
        elif text:
            out[-1] = Segment(out[-1].start, at + 0.2, out[-1].text + text)
    return out


def make_listener(check: Callable[[], None] = lambda: None) -> Listen:
    if not _downloaded():
        download(FETCH, [MODEL, REVISION, *FILES], check)
    import sherpa_onnx  # only needed for a job
    folder = _downloaded()
    try:
        model = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(folder / "tokens.txt"), num_threads=4, decoding_method="modified_beam_search",
            **{part: str(folder / name) for part, name in PARTS.items()})
    except (MemoryError, RuntimeError) as e:
        raise memory_error() from e

    def listen(audio: np.ndarray) -> list[Segment]:
        stream = model.create_stream()
        # The silence at the end lets it finish the last words.
        audio = np.concatenate([audio, np.zeros(3 * RATE, np.float32)])
        for at in range(0, len(audio), STEP):
            check()
            stream.accept_waveform(RATE, audio[at:at + STEP])
            while model.is_ready(stream):
                model.decode_stream(stream)
        heard = model.get_result_all(stream)
        return words(heard.tokens, heard.timestamps)

    return listen
