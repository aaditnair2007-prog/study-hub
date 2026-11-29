---
description: Build or refresh the exam sheet for a subject (max 3 A4 pages) plus 10 likely exam questions
argument-hint: "<subject>"
allowed-tools: Bash(python3 _study-hub/scripts/hub.py:*), Read, Write, Edit, Glob, Grep
---

Build or refresh the exam sheet for: `$ARGUMENTS`

1. Match the argument to one subject from the settings block in CLAUDE.md (loose names are fine: "stats", "matsci"). If it is empty or unclear, ask which subject.
2. Run `python3 _study-hub/scripts/hub.py list --subject <slug> --sources`. Read the subject's `MASTER.md` and **every** summary of the subject (both parts). If the subject has sample exams or old exams (kind `exam`), read those summaries first: they show what the lecturer asks and how.
3. If files of this subject are not summarized yet (`hub.py scan --dry-run`), tell him the sheet will miss them and suggest `/update` first. Continue unless he stops you.
4. Write `_study-hub/subjects/<slug>/EXAM.md`:

   ```markdown
   # PART A: PAPER VERSION

   **<Subject> | Exam sheet | covers L1 to L8 | <today DD.MM.YYYY>**

   ## Must-know terms
   ## Models, frameworks, formulas
   ## How the topics connect
   ## Typical tasks and how to solve them
   ## Traps

   # PART B: LIKELY EXAM QUESTIONS

   ## 1. <question>
   Model answer: ...
   ```

   - PART A is copied by hand like every summary: **max 3 A4 pages, at most 1050 words**, short bullets, `term = definition`, text diagrams and tables with max 3 columns, no paragraphs, no emojis. Choose what matters most; this is the must-know core, not everything. Weight it by what the lecturer stressed, what sample exams ask, and what appears in "Exam check" across the summaries.
   - PART B: exactly 10 likely exam questions with short model answers (3 to 6 lines each), in the lecturer's style if sample exams exist. Mix: definitions, apply a model to a case, compare, calculate. Give the lecture label each one comes from.
   - Only what is in the material. Mark general knowledge with `[extra]`. Keep the original technical terms.
5. Write the German twin `EXAM.de.md` with `# TEIL A: PAPIERVERSION` and `# TEIL B: WAHRSCHEINLICHE PRÜFUNGSFRAGEN`, same content. Keep the English technical terms in brackets.
6. Check both: `python3 _study-hub/scripts/hub.py lint subjects/<slug>/EXAM.md subjects/<slug>/EXAM.de.md --exam`. Shorten until it passes.
7. Optionally add figures for the exam sheet to `subjects/<slug>/figures.json` under the key `"EXAM"`. Run `python3 _study-hub/scripts/hub.py build`: it renders `98 Exam sheet.pdf` (and the German twin). Open page 1 with the Read tool to check it.
8. Report in a few lines: what the sheet covers, anything left out and why, his weak topics in this subject from the quiz log (`hub.py status`), and where to find it (dashboard, subject page, "Exam sheet", and the PDF in `_study-hub/pdf/<subject>/`).
