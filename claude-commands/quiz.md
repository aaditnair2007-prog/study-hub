---
description: Quiz me in chat on material I have already handwritten, one question at a time, focused on weak spots
argument-hint: "<subject>"
allowed-tools: Bash(python3 _study-hub/scripts/hub.py:*), Read
---

Quiz the student on: `$ARGUMENTS`

## Prepare

1. Match the argument to one subject from CLAUDE.md. If it is empty or unclear, ask which subject.
2. Run `python3 _study-hub/scripts/hub.py list --subject <slug>`. Quiz only on summaries with status `handwritten` or `reviewed`. If there are none, say so and ask whether he wants to be quizzed on summaries he has not handwritten yet; do not start before he answers.
3. Run `python3 _study-hub/scripts/hub.py status` and note the weak topics of this subject.
4. Read those summaries (both parts) so every question and answer comes from his material.

## Ask

- **One question per message. Then stop and wait for his answer.** Never show the answer in the same message as the question.
- About half the questions on his weak topics (if any), the rest spread over the handwritten summaries, older ones first. Start easy, get harder.
- Mix the types: define a term, explain a model, apply it to a small case, compare two things, calculate (for math, chemistry, finance). Use the "Exam check" questions as a guide to the level, but do not just repeat them.
- Ask in the language he writes in. Use the technical terms of the lecture.

## After each answer

1. Judge it: `correct`, `partial` or `wrong`. Be fair but strict about the key point.
2. Give a short model answer (2 to 4 lines) and where it is on his sheet (label and section, for example "L3, Models").
3. Log it right away:
   `python3 _study-hub/scripts/hub.py quiz-log --material <id> --topic "<short topic>" --result correct|partial|wrong`
   Use a short, stable topic name (for example "BCG matrix") and reuse the exact same wording for the same topic, so weak topics add up.
4. Ask the next question.

## Stop

After 10 questions, or when he says stop. Then give: the score, the topics he got wrong or partly right, and which sheets to review (he can mark them later with `/done reviewed ...`). The script rebuilds the dashboard after every logged answer, so weak topics show there and in `/status`.
