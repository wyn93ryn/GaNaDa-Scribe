# Faster correcting, measured accuracy, comparing recognizers

**Why:** no correct transcript has ever existed to score against, so choices between settings were made by reading.
Approved 2026-12-30: all three parts, in the order 3 (correcting), 1 (measuring), 2 (comparing).

- **Correct**: goes line by line, through unclear lines or every line, and plays each from the lesson's own audio file.
  Enter confirms a line, changed or not. It always shows the original text, never the readable version.
- **Checked text** is kept apart from the lines (`truth`), with what recognition had written, so recognizing again never loses it.
- **Accuracy** is the share of characters that are right, ignoring spaces, punctuation and case. It counts only stretches of a
  minute or more where every line is checked: unclear lines alone would make recognition look worse than it is.
- **Compare** recognizes only the checked stretches, with each quality, with and without course terms. It never changes the
  lesson. Each piece (up to 5 minutes) is saved, so a stopped comparison continues. Best isn't listed: its text is Accurate's.

Rejected: scoring against YouTube's captions (they have mistakes of their own), and changing settings automatically (the user picks).

**Known limit:** text corrected from one recognizer's version leans slightly towards that recognizer.
