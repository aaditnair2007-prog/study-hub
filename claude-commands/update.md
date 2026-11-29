---
description: Find new or changed files in the University folder, summarize them, update each subject's overview and the dashboard
argument-hint: "[subject or folder, optional]"
allowed-tools: Bash(python3 _study-hub/scripts/hub.py:*), Read, Write, Edit, Glob, Grep, mcp__eceb0ab7-3c1f-4821-9cff-5381bd02497a__list_calendars, mcp__eceb0ab7-3c1f-4821-9cff-5381bd02497a__list_events
---

Run the Study Hub update. Follow the rules and the summary format in CLAUDE.md exactly. Optional filter from the user: `$ARGUMENTS` (if given, only process files of that subject or folder, and say what you left for later).

## 1. Scan

Run `python3 _study-hub/scripts/hub.py scan` and read the whole report.

- Moved, duplicate, unreadable and not-downloaded files are already handled by the scan. Keep them for the final report.
- If nothing is new, changed or partly summarized: say so in one or two lines (plus anything from the bullet above) and stop.
- If there are more than 10 files or more than 150 pages to process: show the count per subject and ask which subjects to do now, before reading anything.

## 2. Decide subject and summary units

- Subject: the scan gives it from the folder mapping. For a file marked `?`, look at the content. If you are not sure, ask. If it looks like a new subject, ask before creating it; after a yes, add it to the settings block in CLAUDE.md, run `hub.py config`, and continue.
- Units (see "One summary = one handwritten sheet" in CLAUDE.md): group files that belong together into one summary, split whole-semester files by lecture or chapter. A file that is clearly not study material (logo, empty form): `hub.py skip "<file>" --reason not-study --note "..."` and mention it in the report.
- Before writing, read the subject's `MASTER.md` and run `hub.py list --subject <slug>` so you know what already exists and how lectures are labelled.

## 3. For each summary unit, one at a time

1. Read the material completely, following "Reading files completely" in CLAUDE.md. Start with `hub.py info "<file>"`.
2. Write the English summary to `_study-hub/subjects/<slug>/summaries/<name>.md` and the German twin to `<name>.de.md`, both in the exact format from CLAUDE.md. PART A is what he copies by hand: 250 to 350 words, fixed sections, short bullets. PART B is the study sheet (numbered sections, tables first, worked example, boxes for the exam format, traps and the checklist); `techdraw-cad/EX02` is the model.
3. Add the figures the study sheet places with `{{fig:id}}` to `subjects/<slug>/figures.json` (see "PDFs and illustrations" in CLAUDE.md): only what is in the material, numbers checked, `[extra]` for anything schematic.
4. Run `hub.py preview <id>` and open the PDF with the Read tool. Check every page: tables readable, figures in place and the right size, nothing raw (`|---|`, `{{fig:`, `:::`). Fix and preview again.
5. Register it with `hub.py register ...`. It checks the format and renders the illustrated PDFs (English and German) into the library. Fix every error it reports and register again. Never use `--force` to get past the word limit.
6. Only then go to the next unit. This way nothing is lost if the run stops.

For a **changed** file: run `hub.py diff "<file>"`, re-read the file, rewrite the summary (both languages), and register with `--note "<what is new compared with the old version, one or two sentences>"`. Use `--keep-status` only if the paper version did not need to change.

## 4. Update the subject overview

For every subject that got new or changed summaries: rewrite `MASTER.md` and `MASTER.de.md` so the new content is integrated by topic and connected to earlier lectures (structure in CLAUDE.md). Rewrite sections, do not append. Also update the "Connections" of earlier summaries only if they are now wrong.

## 5. Finish

Run `python3 _study-hub/scripts/hub.py scan` once more to confirm nothing is left (new, changed or partly summarized), then refresh the calendar (`list_events` for the calendars in the settings, then `hub.py calendar --events ...`), then `hub.py build` (renders any PDF that changed, including the overviews) and `hub.py clean`.

## 6. Report (short)

- Per subject: what was added (label and title of each new summary), and what changed in updated files.
- Skipped files: duplicates (which two), moved files, files that could not be read or are not downloaded, and what he can do about each.
- Anything listed under "Unclear" that he should check with the lecturer.
- "Handwrite next": the next 3 sheets, oldest first across subjects (`hub.py status` shows the queue).
- "Write next": the next recommended writing times from the calendar (`hub.py status`). If it lists Study Hub events that no longer fit, or sessions not in the calendar yet, end with one short question proposing the change (`hub.py events`; rule 5 in CLAUDE.md).
- One line: the hub is `_study-hub/Study Hub.html` (double-click), the PDFs are in `_study-hub/pdf/` (by subject and chapter).
