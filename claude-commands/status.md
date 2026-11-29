---
description: Where am I? Progress per subject, what is behind, and a realistic plan for the next 7 days
allowed-tools: Bash(python3 _study-hub/scripts/hub.py:*), Read, Edit, Write, mcp__eceb0ab7-3c1f-4821-9cff-5381bd02497a__list_calendars, mcp__eceb0ab7-3c1f-4821-9cff-5381bd02497a__list_events
---

## Calendar first

Refresh the recommended writing times (see "Recommended writing times" in CLAUDE.md): with the Google Calendar connector run `list_calendars`, then `list_events` (next 7 days, `pageSize` 250, `orderBy` startTime) for each calendar named in the settings, and pass the results to `python3 _study-hub/scripts/hub.py calendar --events <file> ...`. If the connector is not available, say so in one line and continue with the stored times.

If the status output lists STUDY HUB EVENTS THAT NO LONGER FIT THE PLAN or SESSIONS NOT IN THE CALENDAR YET, run `python3 _study-hub/scripts/hub.py events` and end the answer with one short question proposing the exact changes (rule 5 in CLAUDE.md). Change nothing in the calendar before his yes.

Then show the student where he stands. Run `python3 _study-hub/scripts/hub.py status --limit 30` and turn its output into a short, clear answer. Do not paste the raw output.

Give him, in this order:

1. **Per subject**, as a small table: materials total / summarized / handwritten / reviewed. Mark subjects that are behind.
2. **Behind**: every summary that was summarized more than 5 days ago and is not handwritten yet, oldest first. If there are files that are not summarized yet, say how many and tell him to run `/update`.
3. **Weak topics** from his quizzes, if there are any.
4. **Plan for the next 7 days**, one line per day with the weekday, date and the recommended time from his calendar (RECOMMENDED WRITING TIMES in the output; "(in your calendar)" means it is already a Study Hub event). Base it on those times, his daily study time and the exam dates in CLAUDE.md, and improve it with judgment:
   - Oldest and stale sheets first, but rotate through the subjects so none falls behind again.
   - A subject with an exam date coming up gets priority, and its last days before the exam are for review, not new sheets.
   - Keep each day inside his daily minutes (about 25 minutes per handwritten sheet, 10 per review). Put a short review on days with spare minutes.
   - Be honest. If the backlog does not fit into the time he has, say how many days it would take at this pace and suggest what to do (which subjects first, or more minutes on some days). Do not pretend it fits.
5. **Do first**: the one thing to handwrite today, with its time slot.

If the exam period or exam dates are not set in CLAUDE.md, ask him for them in one line at the end. When he answers, write them into the settings block and run `hub.py config`.

The script has already rebuilt the dashboard.
