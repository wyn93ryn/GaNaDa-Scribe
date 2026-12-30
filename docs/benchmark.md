# Speech model benchmark

Celeron J4125 (no AVX), 60 seconds of a Korean lecture with English technical
terms, 2026-12-25. Speed is seconds of work per second of audio.

| Model | Course terms | Speed | Peak memory (MB) |
|---|---|---|---|
| base | no | 0.30 | 483 |
| small | no | 0.74 | 859 |
| large-v3-turbo | no | 3.23 | 2120 |
| large-v3-turbo | yes | 3.32 | 2120 |

- `base` garbles ordinary words, so it isn't offered.
- `small` is the **Fast** choice: readable, but it makes mistakes that YouTube's
  captions don't.
- `large-v3-turbo` is the **Accurate** choice and the default. With course terms
  it was the only one to get nearly every technical term right.
- Course terms helped both models clearly (전이학습, VGG16) and cost almost no time.

## Settings tried for speed

Same computer, `small` model, 2026-12-25. Encoding times vary by about 10% between
runs, and decoding times by more.

| Setting | Result | Used |
|---|---|---|
| One candidate per retry and at most 3 retries (library: 5 and 5) | 20 s clip that needed a retry: 19.1 s to 14.3 s, nearly the same text | yes |
| Load a downloaded model directly, without an online check | about 2 s less per job | yes |
| Show the model a punctuated sentence | Accurate then writes sentence marks, which it otherwise leaves out; no clear change in speed | yes |
| 3 threads instead of 4 | encoding about 10 to 20% slower | no |
| oneDNN instead of MKL | encoding and decoding slower | no |
| float32 instead of int8 | slower, and 2.1 GB instead of 0.8 GB | no |
| Packed matrix mode | no gain | no |
| Batched mode, or cutting shorter pauses | no gain: as many 30 s chunks to process | no |
| Word timestamps | about 10% slower | no |
| Not padding the last chunk to 30 s | 2 to 4 times faster on it, but lost or repeated text | no |

## Accuracy on a second lecture

Same computer, `large-v3-turbo`, 60 seconds of a Korean lecture on transfer learning, 2026-12-28.
Character error is against the video's own captions. These turned out to be nearly the same as YouTube's automatic
ones, mistakes included, so these numbers don't show which setting is more accurate.

| Setting | Character error | Speed | Used |
|---|---|---|---|
| One candidate, course terms | 0.571 | 2.82 | yes |
| Five candidates (beam search), course terms | 0.589 | 3.04 | no |
| One candidate, no course terms | 0.589 | 2.93 | no |

- With YouTube's English dub of the same lecture, which the app used to download, the text was useless.
- Lines count as unclear below -0.4: clean stretches scored -0.32 to -0.37, messier ones -0.41 to -0.49.
  Only these lines and their neighbors are sent to Claude, by the user's choice, so confident mistakes are missed.
- Confidence doesn't show which words are wrong. Misheard words scored high (산소 for 산수 0.81,
  파라멘트가 for 파라미터가 0.81) and correct ones low (거죠 0.37). Word confidence also made it about 10% slower.

## Other recognizers, and a second listener

Same computer and lecture, two 60-second parts, 2026-12-28. There is no correct transcript to measure against, so the texts
were compared by reading. Speeds vary with what else the computer was doing.

| Model | Speed | Peak memory (MB) | Result | Used |
|---|---|---|---|---|
| large-v3-turbo | 2.5 to 3.5 | 2120 | best overall; 산소계산 for 산술 계산, 구글 앱 for 구글넷 | Accurate |
| small | 0.9 to 1.3 | 860 | more mistakes, and repeats itself (천맹만 three times) | Fast |
| [Korean Zipformer, 156M](https://huggingface.co/kangkyu/icefall-asr-ko-streaming-zipformer-174m) | 0.6 to 0.9 | 280 | good everyday Korean, also where the others left words out; no sentence marks, English terms as they sound | second listener |
| Qwen3-ASR 0.6B, int8 | 3.3 to 5.7 | 2180 | the best on some hard words (파라미터, 구글넷), but wrong numbers, and too slow | no |
| Korean Zipformer 2024-06 | 0.2 | 420 | mostly nonsense | no |
| SenseVoice small, int8 | 0.3 | 380 | nearly nothing | no |

What Claude made of the same text, with the second listener's words and without them, twice each: 산수 계산 became 산술 계산,
보전 became 보존, and "1억, 1,000개?" a possible number. The rest was about the same. The gain is small but showed in every run.

Of the lines in 35 lessons, 99% already end with a sentence mark, so nothing was added to find where sentences end.

## Measuring on your own lessons

Since 2026-12-30 the app scores recognition against lines that the user has checked by ear (**Correct**, then **Accuracy**).
The score is the share of characters that are right, without spaces, punctuation and case. Text corrected from one
recognizer's version leans slightly towards that recognizer, so differences of a percent or two don't settle much.
A number written as a digit and as a word counts as a mistake.
