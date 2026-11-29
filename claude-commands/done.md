---
description: Tell Study Hub what you have handwritten or reviewed, in plain words
argument-hint: "<what you did, e.g. wrote IBM L3 and L4>"
allowed-tools: Bash(python3 _study-hub/scripts/hub.py:*), Read
---

the student says what he has done: `$ARGUMENTS`

1. If the text is empty, ask what he handwrote or reviewed, and stop.
2. Run `python3 _study-hub/scripts/hub.py list` to see all summaries with their ids, labels and titles.
3. Work out which summaries he means and whether he **handwrote** them ("wrote", "copied", "did") or **reviewed** them ("reviewed", "revised", "went over", "repeated"). "All of chemistry" means every summary of that subject. Subject names may be loose ("stats", "marketing", "matsci"): match them to the subjects and titles in the list.
4. If something could mean more than one summary, or matches nothing, ask one short question instead of guessing. Mark the clear ones first.
5. Mark them:
   - `python3 _study-hub/scripts/hub.py mark handwritten <id> <id> ...`
   - `python3 _study-hub/scripts/hub.py mark reviewed <id> ...`
   - whole subject: `python3 _study-hub/scripts/hub.py mark handwritten --subject <slug>`
   - he did it on another day: add `--date YYYY-MM-DD`
   - he says something was marked by mistake: `mark summarized <id>` sets it back.
6. Answer in three lines or fewer: what was marked, the new numbers for those subjects (handwritten x of y), and the next sheet to handwrite with its recommended time (RECOMMENDED WRITING TIMES in `hub.py status`; the plan updates itself from the stored calendar).
7. If `hub.py status` now lists STUDY HUB EVENTS THAT NO LONGER FIT THE PLAN, add one short question proposing the change (`hub.py events` has the text; rule 5 in CLAUDE.md). An event of today that is now empty: first ask whether he wrote the sheets today or in an earlier session (then mark them again with `--date`). Change nothing in the calendar before his yes.

The script rebuilds the dashboard itself.
