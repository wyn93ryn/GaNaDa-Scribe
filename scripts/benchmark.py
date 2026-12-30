"""Time one speech model on one audio file: speed, peak memory, and its text."""
import argparse
import resource
import time
from pathlib import Path

from lesson_stt.transcriber import RATE, load_audio, make_recognizer

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("audio", type=Path)
parser.add_argument("--model", required=True)
parser.add_argument("--terms", default="")
args = parser.parse_args()

audio = load_audio(args.audio, 0, 300)
recognize = make_recognizer(args.model, args.terms)
started = time.monotonic()
text = [f"{s.start:6.1f}  {s.text.strip()}" for s in recognize(audio)]
speed = (time.monotonic() - started) / (len(audio) / RATE)
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
print(f"| {args.model} | {'yes' if args.terms else 'no'} | {speed:.2f} | {peak:.0f} |")
print("\n".join(text))
