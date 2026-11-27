# GapFinder demo video script

Target length: 6 to 8 minutes. Record on the deployed Vercel site if the Railway backend is healthy,
otherwise locally with `run_dev.ps1` (the interface is identical).

## Before you press record

1. Open `<backend>/health` and confirm `llm_ready: true` and the Neon host under `database`.
2. Warm up the model: log in as `student@demo.com`, start a one-topic quiz and submit it. The first
   call of the day can be slow while the backend finds a responsive model; later calls are fast.
3. Keep the three PDFs from `sample_pdfs/` on the desktop: syllabus, study material, past paper.
4. One browser window, no other tabs, zoom 110 percent, 1920x1080 or 1280x720 recording.
5. Log out, so the recording starts on the login page.

## Recording order

### 1. The problem (20 s)
Say: "Students revise everything equally and still miss what they do not know. GapFinder works like a
study doctor: it tests you, finds the weak topics, and prescribes a revision plan that updates as you
improve." Show the login page, then click Create an account.

### 2. Sign up as a new student (20 s)
Role Student, a fresh email, a password. You land on Materials & Topics. Point at the core loop strip:
Upload, Topic map, Diagnostic quiz, Gap report, Revision plan, Re-test.

### 3. Upload the material (60 s)
Upload the syllabus PDF as Syllabus, the study material PDF as Study Material, the past paper as Past
Papers. After each upload read the green line: pages, chunks and section headings detected. Say that
every chunk keeps its chapter, section and page so answers can be cited.

### 4. Build the topic map (20 s)
Click Build topic map. Show the topics with subtopics and the past-paper bars. Say: "Past-paper questions
are matched to topics by similarity search, so the plan knows which topics carry exam weight."

### 5. Diagnostic quiz (60 s)
Select two or three topics, Start quiz. While it generates, say the questions are built only from the
retrieved passages of the uploaded notes. Show the citation badge under a question. Answer a few right
and, on purpose, get one whole topic wrong. Click Trace on one question: left side is what was retrieved
from the files, right side is the exact prompt and the structured answer. This is the retrieval versus
generation separation.

### 6. Submit and feedback (30 s)
Submit. Show one correct and one wrong answer with the explanation and source. Click See gap report.

### 7. Gap report (30 s)
Read the tiers and one diagnosis sentence. Point at priority and the past-paper count. Show the spaced
repetition card: weak topics come back tomorrow, strong ones later.

### 8. Revision plan (30 s)
Enter 5 days and 2 hours, Generate plan. Show the priority order, Day 1 sessions with focus notes and
citations, and the budget box.

### 9. Explain this topic (30 s)
Open Explain a topic, pick the weak topic, ask "Explain this in simple words". Show the citations under
the answer and the retrieved chunks. Then ask something unrelated such as "Who won the world cup" and
show the refusal: the assistant answers only from the uploaded material.

### 10. Re-test and watch the plan update (60 s)
Gap report, Re-test this topic on the weak one, answer correctly this time, submit. Back on the gap
report the topic has moved up. Open Revision Plan: it says "updated after attempt #2" and the topic has
shrunk or disappeared. Open Progress: score per attempt and the per-topic line going up, plus the
biggest improvement tile. Say: "The plan adapts automatically after every re-test."

### 11. Scale features, kept for the end (90 s)
1. Settings: join class with code `BIO101`, show the parent share code and the reminders section with
   the calendar download.
2. Log out, log in as `teacher@demo.com`: My Classes, open Class 10 Biology, show the struggling topics,
   the per-student table, Gradebook CSV, then Settings with the LMS API key and endpoints.
3. Log out, log in as `parent@demo.com`: My Children, View progress, read-only tiers and attempts.
4. One sentence each on multi-subject (the Subject field on upload, each subject gets its own topic
   map) and reminders (calendar feed and browser notifications).

### 12. Close (15 s)
"FastAPI, React, PostgreSQL on Neon, ChromaDB and Gemini, deployed on Vercel and Railway. Repository and
live link in the description."

## Lines to avoid
Do not read error messages aloud if a model call is slow; pause the recording, retry, continue. Do not
show the Settings page of the teacher with a freshly generated API key for longer than needed.
