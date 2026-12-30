# Unclear words: design and plan

**Goal:** fewer wrong words in recognized Korean, by finding course terms beforehand and
checking unclear words with Claude and web search afterwards.

## Design (approved 2026-12-28)

- Approaches: **Claude Code with web search** (chosen: weighs sentence, topic and results); Wikipedia
  only (rejected: suggested 전문학교 for 전의학습); a bigger speech model (too slow on this computer).
- "Suggest terms" in the Recognize dialog fills in course terms; the user edits them before starting.
- Recognition keeps each line's confidence. Unclear lines are marked.
- "Check unclear words" sends the lesson title, unclear lines and their neighbors. Nothing is sent
  without pressing one of these two buttons.
- Fixes are suggestions with a reason and source. The user accepts or rejects; edited lines are never touched.
- Without Claude or internet, everything else works as before.

- Decided after measuring: never send the whole transcript, only low-confidence lines (below -0.4) and neighbors.

## Constraints

- Claude runs with WebSearch as its only tool, without the user's settings, hooks or MCP servers.
- Transcript text is passed on stdin and is data, never instructions; every answer is validated.

## Tasks (test first)

1. `Segment.confidence`, carried through `transcribe` and `sentence_lines` (joined lines keep the lowest).
2. Store: `confidence` column (existing databases are upgraded), `Line.unclear`, `fixes` table, accept/reject.
3. `assistant.py`: `ask`, `suggest_terms`, `find_fixes`, and `Checker` (background, one at a time).
4. Server routes and page: terms button, check button, suggestions under lines, accept all.
5. Measure decoding settings on a real lecture; record in `docs/benchmark.md`; set the unclear threshold.

## Review focus

- Old database opens and keeps its lines. - Line edited or re-recognized while a check runs is left alone.
- Claude missing, signed out, over its limit or slow gives a clear message. - Invented line numbers or
  words not in the line are dropped. - Two fixes in one line both apply.
