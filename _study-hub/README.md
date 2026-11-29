# Study Hub

1. Save your uni files in your University folder as always. Nothing here moves or changes them.
2. Open Claude Code in the University folder and run `/update`. It finds new files, writes summaries with drawings and graphs, renders them as PDFs, and updates each subject's overview.
3. Open `Study Hub.html` (double-click; it opens in Safari). Every summary opens as its PDF; "Open PDF" and "Download" are on every sheet. The EN/DE button switches language. The original lecture files are named with their folder; open those in Finder.
4. Copy page 1 of a PDF (the paper version) by hand. "99 All paper versions" in each subject prints them all at once. The pages after it are the study sheet for the exam: the method step by step, worked examples, tables, sketches, traps and a checklist.
5. The Library page lists every PDF, grouped by subject, status, type or month and sorted by chapter, lecture date or date done.
6. The PDFs are also in `pdf/`: one folder per subject, files numbered by chapter, German versions in `Deutsch/`.
7. "Recommended writing times" on the home page come from your Google Calendar: free gaps for the next sheets. `/status` refreshes them. Sessions you approved are "Study Hub: write ..." events in your calendar (✓ on the home page). When the plan moves, Claude asks before changing them.
8. Tell Claude what you did: `/done wrote IBM L3 and L4` or `/done reviewed all of chemistry`.
9. `/status` shows where you are behind and a plan for the next 7 days with times. `/exam <subject>` builds an exam sheet with 10 likely questions, `/quiz <subject>` quizzes you.
10. Settings (study time, exam dates, subjects, ignore list, calendar window) are in `CLAUDE.md` in the University folder. Just tell Claude to change them.
11. The sources stay plain text: summaries in `subjects/<subject>/summaries/`, figures in `subjects/<subject>/figures.json`, overview in `MASTER.md`, progress in `tracker.json`. Only times from your calendar are stored (`calendar.json`), no event titles.
12. Needs Python 3 and the Xcode command line tools (both already on your Mac) and one library: `python3 -m pip install --user pypdf`. `cache.nosync/` holds temporary files and the PDF tool, stays on this Mac only, and is safe to delete.
