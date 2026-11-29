# Study Hub

**Turn a whole semester of lecture files into handwritten-ready summaries, illustrated study sheets and an exam plan, run by Claude Code.**

Most study tools summarize one document at a time. A real semester is dozens of slide decks, scripts, exercise sheets and photos spread across many subjects. Study Hub watches your whole University folder and keeps everything up to date:

- **One summary per lecture**, sized to fit exactly one handwritten A4 page (250 to 350 words), because writing it out by hand is how a lot of people learn best.
- **An illustrated study sheet** behind every summary: steps, worked examples, tables, figures (graphs, matrices, cycles, tolerance zones), traps and a checklist.
- **One overview per subject** (`MASTER.md`) that gets rewritten by topic as new lectures arrive, instead of being a pile of appended notes.
- **Exam sheets and quizzes**: `/exam <subject>` builds a must-know sheet plus 10 likely questions, `/quiz <subject>` tests you and tracks weak topics.
- **Two languages**: every summary is written in English and German, with an EN/DE switch.
- **Recommended writing times** from your Google Calendar (optional), so the sheets fit into your free gaps.
- **An offline dashboard** (`Study Hub.html`) and a PDF library sorted by subject and chapter.

Your own files are never moved, renamed or changed. Everything generated lives in `_study-hub/`.

## How it works

Claude Code does the reading and writing, following the rules in `CLAUDE.md`. The Python tool `_study-hub/scripts/hub.py` does everything that has to be exact: it finds new, changed, moved and duplicate files, extracts text and pages, checks the paper format and word count, tracks progress in `tracker.json`, renders the PDFs, and plans writing sessions.

```
your lecture files → /update → summaries (EN + DE) → hub.py → illustrated PDFs + dashboard
                                                       ↓
                       /done, /status, /exam, /quiz ← tracker.json
```

## Setup

Requirements: macOS (the PDFs are printed with the Mac's built-in WebKit engine), Python 3, the Xcode command line tools, and [Claude Code](https://claude.com/claude-code).

1. Copy `CLAUDE.md`, `.claude/` and `_study-hub/` into the folder where you keep your uni files.
2. Install the one library: `python3 -m pip install --user pypdf`
3. Edit the settings block in `CLAUDE.md`: your subjects and their folders, study minutes per day, languages, files to ignore, exam dates. Then check it: `python3 _study-hub/scripts/hub.py config`
4. Open Claude Code in that folder and run `/update`.

See [`_study-hub/README.md`](_study-hub/README.md) for daily use.

## Commands

| Command | What it does |
|---|---|
| `/update` | Reads every new or changed file completely and writes its summary, study sheet and PDFs |
| `/status` | Where you are behind, plus a 7-day plan with times |
| `/done <what>` | Marks sheets as handwritten or reviewed, e.g. `/done wrote Math L3 and L4` |
| `/exam <subject>` | Must-know exam sheet (max 3 handwritten pages) and 10 likely questions |
| `/quiz <subject>` | Quiz with a log of weak topics |

## Privacy

Only what you put in your folder is read. From your calendar, only busy times are stored, never event titles. Your summaries, tracker and PDFs are excluded from git by `.gitignore`. Don't publish lecture material you don't have the rights to.

## Status and roadmap

Built by a first-year engineering student and already used by a few classmates. Planned next:

- Easier setup (one command instead of copying folders)
- Windows and Linux PDF rendering
- More languages and more figure types
- Example folder with sample material so you can try it in two minutes

Issues and pull requests are welcome.

## License

MIT, see [LICENSE](LICENSE).
