# Study Hub: rules for Claude Code in this folder

This is the student's University folder. They save all his uni files here, in his own subject folders. **Study Hub** is the system in `_study-hub/` that you run for him: you read new files, write paper-ready summaries, keep one overview per subject, and track what he has handwritten. Every summary, overview and exam sheet is delivered as an illustrated PDF (English and German), sorted in the hub by subject and chapter, and the hub recommends writing times from his Google Calendar.

He learns by **copying summaries by hand onto A4 paper**. The paper version of every summary must be copyable exactly as written. That is the most important requirement of the whole system.

Commands: `/update` (main one), `/status`, `/done <words>`, `/exam <subject>`, `/quiz <subject>`. Their steps are in `.claude/commands/`.

## Hard rules

1. Never move, rename, edit or delete anything outside `_study-hub/` and `.claude/`, unless the student explicitly says yes to that exact change. His files stay where he saved them. No inbox, no reorganizing.
2. Everything you generate goes into `_study-hub/`. You write Markdown (summaries, MASTER, EXAM) and JSON (`figures.json`); `hub.py` turns them into the illustrated PDFs. Never edit or create the PDFs by hand.
3. Change `tracker.json` only through `hub.py` (never by hand), so it cannot break.
4. Never guess silently. Unsure which subject a file belongs to, or it looks like a new subject: ask first.
5. Use only what is in the material. Anything from general knowledge is marked `[extra]`.
6. Read every file completely before summarizing it. Skip nothing.
7. The PDFs and the dashboard are rebuilt after every command (`hub.py` does it on every change; run `hub.py build` after editing MASTER, EXAM or `figures.json` files).
8. Write to the student in short, plain sentences. End every command with a short report, not a long one.

## Settings (scripts read this block, keep it valid JSON)

Edit the values here when the student tells you something new (exam date, study time, new subject, new ignore entry), then run `python3 _study-hub/scripts/hub.py config` to check it.

<!-- study-hub-config:start -->
```json
{
  "default_language": "en",
  "languages": ["en", "de"],
  "daily_minutes": 60,
  "minutes_per_summary": 25,
  "minutes_per_review": 10,
  "stale_days": 5,
  "exam_period": "",
  "exams": {},
  "calendar": {"enabled": false, "calendars": ["primary"], "day_start": "07:00", "day_end": "21:30", "buffer_minutes": 10, "timezone": "Europe/Berlin"},
  "subjects": [
    {"slug": "mathematics", "name": "Mathematics", "short": "Math", "folders": ["Mathematics"]},
    {"slug": "chemistry", "name": "Chemistry", "short": "Chem", "folders": ["Chemistry"]}
  ],
  "ignore": [
    "Personal Documents/"
  ]
}
```
<!-- study-hub-config:end -->

What the settings mean:

- **subjects / folders**: folder to subject mapping. A file inside a listed folder belongs to that subject. Files anywhere else: decide from the content, ask if unsure, ask before creating a new subject (then add it here).
- **ignore**: never summarized, never counted as behind. An entry ending in `/` is a whole folder; other entries are exact paths; `*` wildcards work.
- **exams**: `{"ibm": "2027-01-28"}` style, subject slug to date. **exam_period**: free text, shown on the dashboard and in `/status`. The single exam dates are not known yet; when he gives one, add it to `exams`.
- **daily_minutes**: 60. One handwritten sheet takes about 25 minutes, one review about 10.
- **calendar**: Google Calendars to read for busy times (by name; "primary" is his main calendar), the window for writing sessions (07:00 to 21:30, he winds down at 22:00) and a 10-minute buffer around events. Set it to `true` and name your calendars to get recommended writing times.
- **languages**: every summary, MASTER and EXAM file is written twice, English and German. The dashboard has an EN/DE button that switches between them. English is the default.

## Layout

```
University/
  CLAUDE.md                     this file
  .claude/commands/             update, status, done, exam, quiz
  (the student's own folders, never touched)
  _study-hub/
    README.md
    tracker.json                every summary: sources (path, hash), subject, status, dates; skipped files; quiz log
    subjects/<slug>/
      summaries/<name>.md       English summary        <name>.de.md   German twin
      MASTER.md  MASTER.de.md   overview of the whole subject
      EXAM.md    EXAM.de.md     must-know sheet, built by /exam
    scripts/hub.py              the one command line tool (uses extract.py, dashboard.py)
    subjects/<slug>/figures.json  topic figures for the PDFs (graphs, charts, matrices), see "PDFs and illustrations"
    pdf/<NN Subject>/           the PDF library: "<NN Label - Title (date)>.pdf", 00 Overview, 98 Exam sheet,
                                99 All paper versions; German twins in pdf/<NN Subject>/Deutsch/; index.json
    calendar.json               busy times and study blocks from his Google Calendar (times only, no titles;
                                the hub's own "Study Hub:" events also keep id and title)
    scripts/render.py           Markdown + figures -> illustrated PDF; scripts/htmltopdf.swift prints with WebKit
    scripts/planner.py          recommended writing times
    Study Hub.html              the portal: double-click, works offline. It must stay at the top of _study-hub:
                                Safari lets a local page open only files in its own folder and below (pdf/),
                                so originals in his folders are shown as paths, not links
    cache.nosync/               temporary page chunks and old text; local only, never synced
```

## The tool: `python3 _study-hub/scripts/hub.py <command>`

Run it from the University folder. Paths of study files are given relative to the University folder, in quotes.

| Command | What it does |
|---|---|
| `scan` | Finds new, changed, moved, duplicate, unreadable and not-downloaded files. Applies moves, records duplicates and unreadable files itself. |
| `info "<file>"` | Pages (slides, sheets) with characters of text and pictures per page. Run it first for every file. |
| `text "<file>" [--pages 1-20]` | Text of the file, page by page. Also for PPTX, DOCX, XLSX, TXT. |
| `chunks "<file>" [--pages 1-40]` | Cuts a PDF into 10-page PDFs and prints their paths. Open each with the Read tool to see the pages. |
| `media "<file>"` | Pulls the pictures out of a PPTX, DOCX or XLSX so you can view them. |
| `image "<file>"` | Viewable path for a photo (converts HEIC, TIFF). JPG and PNG can be read directly. |
| `diff "<file>"` | For a changed file: what is different from the version that was summarized. |
| `lint <summary.md> [--sheets 2] [--exam]` | Checks the paper format and the word count. |
| `register ...` | Records a finished summary (see below). Checks format and both languages, then rebuilds the dashboard. |
| `skip "<file>" --reason not-study --note "..."` | Records a file that needs no summary (a logo, a blank form). |
| `mark handwritten\|reviewed\|summarized <ids>` | For `/done`. Also `--subject <slug>` for a whole subject. |
| `list [--subject s] [--status x] [--sources]` | All summaries with ids, labels, status and dates. |
| `status` | Numbers per subject, stale summaries, queue, weak topics, draft 7-day plan. |
| `quiz-log --material <id> --topic "..." --result correct\|partial\|wrong` | One quiz answer. |
| `pdf [ids or subjects] [--force]` | Render the illustrated PDFs that changed (register and build do this already). |
| `preview <ids> [--lang de]` | Render some summaries (or `master:<slug>`) into `cache.nosync/preview/` to check the layout; the library stays untouched. |
| `calendar --events <file> ...` | Import Google Calendar `list_events` results; computes the recommended writing times. |
| `events` | The hub's own `Study Hub:` events checked against the plan, with the exact text for every proposed change. |
| `config`, `build`, `clean` | Check settings; render changed PDFs and rebuild dashboard; delete temporary chunks. |

Register example:

```
python3 _study-hub/scripts/hub.py register \
  --summary subjects/ibm/summaries/L03-marketing-and-sales.md \
  --source "IBM/Lecture 3 Marketing and Sales/Lecture 3.pdf" \
  --kind lecture --label L3 --order 3 \
  --title "Marketing and Sales" --title-de "Marketing und Vertrieb" --date 2026-10-26
```

- The summary id is `<slug>/<file name without .md>`, here `ibm/L03-marketing-and-sales`.
- `--kind`: lecture, script, exercise, exam, notes, other. `--label`: what the student would call it (L3, Ex 2, Ch 4, Seminar 2). `--order`: position inside the subject; put an exercise right after its lecture (3.5), exams at 90 and up.
- `--source` can be repeated. `--pages 25-48` when the summary covers only part of one PDF. When slides and part of a script form one summary, put the page range on that source: `--source "Chemistry/Lecture 2 Atomic Structure/slides.pdf" --source "Chemistry/notes.pdf::6-19"`. `--sheets 2` only when the material truly needs two handwritten pages.
- `--date`: the lecture date if the material states it, otherwise the date the file was saved.
- Only library needed: `pypdf`. If a script says it is missing: `python3 -m pip install --user pypdf`.

## Reading files completely

The Read tool cannot open page ranges of a PDF on this Mac (no poppler). It can open a whole PDF of up to 10 pages, and it then shows text, formulas and diagrams. So:

1. `hub.py info "<file>"` to see the size and which pages have little text or pictures.
2. **PDF with 10 pages or fewer**: open it directly with the Read tool.
3. **Longer PDF**: `hub.py chunks "<file>"` and open every chunk with the Read tool, in order. This is the default for slide decks, math, chemistry, drawings, scans and handwriting, because the meaning sits in formulas and figures.
4. **Text-heavy scripts** (written in Word, hundreds of characters per page): `hub.py text --pages` in ranges of about 30 pages is enough for pages without pictures. View every page that `info` lists as having little text or pictures.
5. **PPTX / DOCX / XLSX**: `hub.py text`, plus `hub.py media` to view embedded pictures. **Photos and screenshots**: Read tool (use `hub.py image` for HEIC).
6. Long files: work chapter by chapter. Read a chapter, write its summary, register it, go on. Never summarize from the first pages only.
7. A chunk too big to open: `hub.py chunks "<file>" --pages a-b --size 5`.
8. A file that cannot be read (locked, broken, unknown type): `scan` records it. List it in the report. Do not fail.
9. Run `hub.py clean` at the end.

## One summary = one handwritten sheet

- Normally one file gives one summary.
- A file that covers several lectures or chapters (a script, a whole-semester slide deck): one summary per lecture or chapter, each registered with the same `--source` and its own `--pages` (or `file::pages` when the summary has other sources too). Together they must cover every page (`scan` reports pages without a summary). Pages that need no summary of their own (title, contents, references) go into the neighbouring `--pages` range.
- Files that belong together give ONE summary with several `--source`: an exercise sheet and its solution, two versions or copies of the same lecture, slides and the script chapter of the same lecture, a filled-in template that is just an example for a lecture.
- Every file that is not ignored must end up as a source of a summary, or be `skip`ped with a reason. Otherwise it stays "not summarized" forever.
- Keep the number of sheets realistic: he has 60 minutes a day. Do not split further than the lectures or chapters of the course.

## Summary format (most important)

File: `_study-hub/subjects/<slug>/summaries/<name>.md`, for example `L03-marketing-and-sales.md`, `EX02-atomic-structure.md`, `CH04-phase-diagrams.md`. German twin: same name with `.de.md`. Both have the same content and structure; write the English one first, then the German one.

Each file has exactly two parts, with these headings.

~~~markdown
# PART A: PAPER VERSION

**IBM | L3 | Marketing and Sales | 26.10.2026**

## Core idea
- One or two short sentences: what this is about and why it matters.

## Key terms
- term = short definition
- term = short definition

## Models / frameworks / formulas
- Name: what it says. Use when: ...

```
Need → Want → Demand → Purchase
```

| Stage | Sales | Strategy |
|---|---|---|
| Growth | rising fast | invest |

## Connections
- builds on L2 (strategy defines the target market)
- needed for L4 (sales plan feeds the budget)

## Exam check
1. Question he should be able to answer.
2. Question.

# PART B: STUDY SHEET

One or two sentences: what this sheet gives him, and the running example if there is one.

> [!info] What the exam asks
> - only if the material shows it (mock test, exercise sheet, the lecturer's hints)

## 1. <first topic, step or scenario>
| table | first | wherever | possible |
|---|---|---|---|

## 2. <next topic>
...

> [!trap] Traps
> - typical mistakes

> [!exam] Checklist
> - what he can do once he knows this sheet

## Where to find it
- slides 12-15: marketing mix
## Unclear
- anything unclear, contradictory or unreadable, instead of guessing
~~~

German headings, in the same order: `# TEIL A: PAPIERVERSION`, `## Kernidee`, `## Schlüsselbegriffe`, `## Modelle / Frameworks / Formeln`, `## Verbindungen`, `## Prüfungscheck`, `# TEIL B: LERNBLATT`, numbered sections as in English, `## Fundstellen`, `## Unklar`.

Rules for PART A (the part he copies by hand, exactly as written):

- One handwritten A4 page: **250 to 350 words**. `lint` fails above 350. Two pages (`--sheets 2`, up to 700 words) only if the material truly needs it.
- Fixed order: title line, Core idea, Key terms, Models / frameworks / formulas, Connections, Exam check. No other sections.
- Title line: `Subject | Lecture nr | Topic | Date`, date as DD.MM.YYYY.
- Core idea: 1 to 2 sentences. Key terms: `term = short definition`, max 8. Exam check: 2 to 3 questions.
- Models: name, what it says, when to use it. Simple diagrams with text and arrows (`A → B → C`) inside a code block, or small tables with max 3 columns.
- Connections: `builds on L2 (...)`, `needed for ...`. Look at the subject's MASTER.md and earlier summaries to get these right.
- Short bullets. No paragraphs, no filler, no emojis, no symbols or layout that cannot easily be written by hand. No nested bullets deeper than one level.

Rules for PART B, the **study sheet** (not copied by hand):

- Built for the exam, in the order the course and the exam use: what the exam asks (when the material shows it), the method or the professor's steps, every scenario, the facts, the traps, a checklist.
- Numbered sections `## 1. Title`. **Tables first**: comparisons, definitions, steps (`| Step | What you do |`), worked examples side by side, question-and-answer facts.
- **No text blocks** : no paragraphs anywhere. The lead is one short line; every fact goes into a table, a step, a calc block, a figure or a bullet of about one line; boxes hold 2 to 5 short bullets; captions and "Unclear" items are one line each.
- One **worked example** from the material runs through the sheet when the topic has calculations; show the numbers (```calc blocks put the result in bold).
- Illustrations where they explain: `{{fig:id}}` on its own line, or small inside a table cell; side by side with `:::cols 47` / `:::next` / `:::end`.
- Boxes: `> [!info] Title` (exam format, context), `> [!trap] Title` (mistakes), `> [!check] Title` (checklists for drawings or steps), `> [!exam] Title` (the final checklist), `> [!key] Title` (the one rule to remember), `> [!note]`.
- Step cards with a red number: `### (1) Title` (for procedures, like the fit-calculation reminder). A card runs until the next heading, so start a new `## n.` section before any box that follows the last card (or use a `| Step | What you do |` table). A small title above a table is `### Title` (kept on the same page as the table), not a bold line.
- Inline: `{blue:hole}`, `{orange:shaft}`, `{green:…}`, `{red:…}`, `{brown:…}`, `{gray:…}`, `{mark:…}` colour a word (keep one meaning per colour inside a sheet); `G~UB~` subscript, `x^2^` superscript; `{tol:+0.3/−0.1}` stacked deviations as on a drawing (also `{tol:H7/k6}`); ① ② for numbered references. Coloured words also work in dark table headers.
- End with `## Where to find it` (page or slide references to the original files) and `## Unclear`. They print in small type.
- No length limit, but every line must help in the exam. Facts and numbers only from the material; own calculations say "own check", anything else is `[extra]`.

Rules for both parts:

- Only what is in the material. Mark anything added from general knowledge with `[extra]`.
- Keep the original technical terms. In the English version, a term that is German in the source gets the German in brackets: `balance sheet (Bilanz)`. In the German version, keep the source's English term in brackets: `Marktanteil (market share)`. His exams use the terms of the lecture.
- Unclear, contradictory or unreadable things go under "Unclear" in PART B. Never guess.

**Exercise sheets** are not just summarized. Same layout, but `## Key terms` becomes `## Methods needed` (German `## Benötigte Methoden`) and `## Models / frameworks / formulas` becomes `## Solution approach` (German `## Lösungsansatz`):

- Methods needed: each method the sheet requires, `method = when and how`, max 8.
- Solution approach: per task, the steps in short form, `T1: ... → ... → ...`.
- Connections: which lecture each task belongs to (`T1-T3: L2 atomic structure`).
- Exam check: 2 to 3 task types he should be able to solve without notes.
- PART B: the study sheet for this task type: steps, worked tasks with results (from the solution file if there is one, otherwise "own check"), traps, checklist.

Always run `hub.py lint` (or let `register` do it) and fix what it reports. Do not use `--force` to get around the word limit.

## PDFs and illustrations

the student works from the PDFs, so every summary must look good as a PDF. `hub.py` renders them with the Mac's own WebKit engine (no installs; the tool is compiled once into `cache.nosync/bin/`).

- Page 1 is the paper version (PART A) on one A4 page; PART B follows as the study sheet (title block, numbered sections, tables with dark subject-coloured headers, coloured boxes, footer "n / N"). MASTER becomes "00 Overview", EXAM "98 Exam sheet", and page 1 of every summary is collected in "99 All paper versions (to print)".
- Automatic illustrations, no work needed: core-idea box, glossary for `term = definition` lines, every code block with arrows (`→`, `←`, `↓`) drawn as boxes and arrows, formulas in framed boxes, Connections as a link map, Exam check as question cards with tick boxes. So keep writing diagrams as text in code blocks: they become drawings.
- Topic figures: for every new or changed summary, add the figures the study sheet needs to `subjects/<slug>/figures.json` under the summary's file name (without `.md`), each with an `"id"` that the sheet places with `{{fig:id}}`, and with an English and German title or caption. Pick what explains the topic best: a graph of the functions and points of a math task (`plot`, with `curves` for parameter and polar curves, `areas` for integrals), measured values or points from the material (`bars`), tolerance zones with arrows ① ② and an optional grid (`fit`, also as small icons with `"mini": true`), 2 × 2 models such as BCG or Eisenhower (`matrix`), cycles (`cycle`), steps (`flow`), Maslow-like levels (`pyramid`), forces around a centre (`star`), electron configurations (`orbitals`), schedules (`gantt`), side-by-side lists (`compare`), or a hand-made `svg`. All figure types and fields are listed in `render.py` (FIGURE_HELP).
- Figures use only the material. Anything from general knowledge (a schematic shape, an example value) is marked `[extra]` in the caption. Check every number you plot.
- `"place": "A"` puts a figure without an id on page 1 if it still fits there (otherwise it moves to the study sheet).
- Check the layout before registering: `hub.py preview <id>` renders into `cache.nosync/preview/` (library untouched); open the PDF with the Read tool and look at every page.

## Recommended writing times (Google Calendar)

The hub stays offline; Claude brings the calendar in. In `/status`, `/update` and `/done`:

1. With the Google Calendar connector: `list_calendars`, then `list_events` (default range = the next 7 days, `pageSize` 250, `orderBy` startTime) for each calendar named in the settings (`primary` = his main calendar; the others by name).
2. Pass each result to `python3 _study-hub/scripts/hub.py calendar --events <file> --events <file> ...` (a large result is already saved to a file by the tool; otherwise write it to `_study-hub/cache.nosync/cal-<n>.json` first; an empty one can go inline: `--json '{"summary": "Family", "events": []}'`).
3. Only busy times and the subject of his own "Study: ..." blocks are stored, never the titles of his events. The plan fits the day's sheets into free gaps (window and buffer from the settings), uses a matching study block only when no gap is free, and moves what does not fit to the next day. Sheets already marked done today count against today's minutes. The subjects take turns: the one he handwrote longest ago comes next, so following the plan leaves the coming days unchanged. It is recomputed on every build, so it follows `/done`.
4. Never create, change or delete calendar events unless he asks for that exact change.
5. **Study Hub events.** Writing sessions he approved are events in his main calendar titled `Study Hub: write <Short> <Label> + <Short> <Label>`. The hub keeps their time, id and title (its own text), does not count them as busy, and fills them first. `hub.py status` lists the ones that no longer fit the plan (other sheets now, nothing left to write, or another event overlaps them), and `hub.py events` prints each one with the exact new title and description, plus free sessions that are not in the calendar yet.
   - When one no longer fits, say so in one line and propose the exact change (new title and description, delete, or move to the plan's new time). Make it only after his yes, then refresh the calendar.
   - New events only on his yes, with the text from `hub.py events`, in his main calendar, time zone from the settings, default reminders. Offer them at most once per command.
   - An event of today that is now empty after `/done`: first check he wrote the sheets today and not in an earlier session (then mark them with `--date`).
   - If he moves or deletes an event himself, the next refresh follows it. Skipping a session moves every later session's sheets by one step: propose updating all of them in one question.

## MASTER.md: overview of the whole subject

One per subject, plus `MASTER.de.md`. It is a clean, structured overview, **not a pile of appended summaries**. After new material, re-read the existing MASTER and rewrite the parts that change so the new content is integrated by topic and connected to earlier lectures. Structure:

```markdown
# <Subject>: overview
Covers: L1 to L4, Ex 1 to Ex 3. Last updated: 12.11.2026

## Big picture
3 to 5 bullets: what the subject is about and how its parts fit together.

## Map
A text diagram of the topics and how they lead into each other (code block).

## Topics
### 1. <Theme>  (L1, L3)
- the key points, by theme, with the lecture labels they come from

## Models and formulas at a glance
| Name | Says | From |

## Key terms
- term = definition (L2)

## Open questions
- things marked unclear in the summaries
```

Keep it readable in one sitting: aim for under 900 words per subject, merge and tighten as the subject grows.

## EXAM.md: built by /exam

`# PART A: PAPER VERSION` holds everything he must know for the exam on max 3 handwritten A4 pages (at most 1050 words), in the same paper-ready style. `# PART B: LIKELY EXAM QUESTIONS` holds 10 likely exam questions with short model answers. German twin `EXAM.de.md` with `# TEIL A: PAPIERVERSION` and `# TEIL B: WAHRSCHEINLICHE PRÜFUNGSFRAGEN`. Check with `hub.py lint <file> --exam`, then `hub.py build`.

## What scan results mean

- **New**: summarize it.
- **Changed** (new content at the same path): re-read it, run `hub.py diff`, rewrite the summary, and register again with `--note "what is new"`. The summary goes back to "to handwrite" and the dashboard shows the note. If the change does not touch the paper version (typo, layout), register with `--keep-status`.
- **Moved or renamed** (same content, new path): the tracker is already updated. Just mention it.
- **Duplicate** (same content in two places): already skipped. Tell him which two files.
- **Could not read / not downloaded from iCloud**: list them in the report with what he can do (save an unlocked copy, download the file).
- **Partly summarized**: finish the missing pages.
- **Missing**: the original was deleted; summaries are kept. Mention it.
