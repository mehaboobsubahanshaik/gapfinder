# GapFinder - Find What the Student Doesn't Know

GapFinder is a full-stack, AI-powered **diagnostic study assistant**. Instead of waiting for questions, it works like a study doctor: it ingests a student's syllabus, notes and past papers, **tests** the student with questions grounded in their own material, **diagnoses** weak topics, and prescribes a **time-bound revision plan that updates after every re-test**.

> **Core loop:** Upload -> Topic map -> Diagnostic quiz -> Gap report -> Revision plan -> Re-test -> plan updates

| | |
|---|---|
| **Live app** | <https://gapfinder-theta.vercel.app> |
| **Backend API** | <https://web-production-27e6c805.up.railway.app> (interactive docs at `/docs`, status at `/health`) |
| **Repository** | <https://github.com/mehaboobsubahanshaik/gapfinder> |
| **Demo logins** (password `demo123`) | student `student@demo.com` (pre-loaded Biology materials), teacher `teacher@demo.com` (class `BIO101` with the demo student), parent `parent@demo.com` (linked to the demo student) |
| **Sign-up** | Anyone can create a student, teacher or parent account; every user's uploads, quizzes and progress are stored separately |
| **Demo walkthrough** | [DEMO_SCRIPT.md](DEMO_SCRIPT.md) - the order to show things in, with timings |

**Hosting:** React frontend on Vercel, FastAPI backend on Railway, accounts and results in PostgreSQL on Neon, uploads and the vector index on a Railway volume.

---

## 1. What it does (mapped to the problem statement)

| Expected feature | Where it lives |
|---|---|
| 1. Material upload (syllabus, notes, past papers; PDF or text) | **Materials** page -> `POST /api/documents/upload` -> `backend/ingestion.py` |
| 2. Topic map from the syllabus (+ exam weightage from past papers) | **Materials & Topics** page (the landing page, with the core-loop tracker) -> `POST /api/topics/build` -> `backend/topic_map.py` |
| 3. Diagnostic quiz with **citations to the source section** | **Diagnostic Quiz** page -> `POST /api/quiz/start` -> `backend/diagnostic.py::generate_quiz` |
| 4. Gap report: Weak / Medium / Strong **with reasons** | **Gap Report** page -> `GET /api/gap-report` |
| 5. Revision plan ordered by priority and available time | **Revision Plan** page -> `POST /api/plan` |
| 6. "Explain this topic" assistant answering **only from uploads** | Side panel on every page -> `POST /api/chat` |
| 7. Progress dashboard across attempts | **Progress** page -> `GET /api/dashboard` |
| 8. Login with demo credentials and saved data | Login / Register pages (student, teacher or parent role), JWT auth, SQLite persistence |

| Mandatory AI feature | How it is met |
|---|---|
| RAG over the student's own material, with citations | ChromaDB collection per user; every chunk carries `filename, chapter, section, page`; citations look like `Life_Processes_Notes.pdf, Chapter 3: Transportation > Section 3.1: The Human Circulatory System, Page 2` |
| Question generation grounded in retrieved content | Quiz prompts contain **only** the retrieved chunks; citations are validated against the retrieved labels |
| Answer evaluation that explains why | `POST /api/quiz/attempts/{id}/submit` -> model grades each answer against its source chunk; MCQ correctness is also checked deterministically |
| Gap analysis -> topic-level weaknesses | Deterministic thresholds + an LLM-written diagnosis sentence per topic built from the missed questions |
| Plan generation that adapts | Priority = (1 − accuracy) × exam weightage; after each graded attempt an existing plan is **rebuilt automatically** |
| Clear explanation of retrieval vs generation | Section 2 below, `GET /api/meta/pipeline`, and the **Trace** button on every quiz question (shows the retrieved chunks and the exact prompt) |

---

## 2. Architecture: where retrieval is used, where generation is used, and how they are kept separate

```
                 ┌──────────────── STAGE A: RETRIEVAL (deterministic, no LLM) ────────────────┐
 topic / question│  embed query ──► ChromaDB nearest-neighbour search (filter: user, doc_type)  │──► top-k chunks
                 │  backend/rag_engine.py::retrieve_context   backend/vector_store.py            │    + metadata
                 └──────────────────────────────────────────────────────────────────────────────┘
                                                        │ (only these chunks)
                 ┌──────────────── STAGE B: GENERATION (constrained synthesis) ────────────────┐
                 │  prompt = STRICT RULES + "[Source: <citation>] <chunk>" ... ──► Gemini        │──► JSON validated
                 │  backend/rag_engine.py::generate_*          backend/llm.py                    │    by Pydantic schema
                 └──────────────────────────────────────────────────────────────────────────────┘
```

**Retrieval** (`retrieve_context`) embeds the topic name (or chat question), queries the student's own ChromaDB collection filtered by `doc_type` (study material by default), and returns the top-k chunks with their metadata. No language model is involved.

**Generation** (`generate_quiz_questions`, `evaluate_answers`, `generate_gap_reasons`, `generate_plan_notes`, `answer_grounded`) receives those chunks **as a function argument**, pastes them into a prompt under `[Source: …]` labels together with strict grounding rules, and asks Gemini for JSON matching a Pydantic schema (`response_schema`). Any citation that is not one of the retrieved labels is replaced; the chat is instructed to answer *"The uploaded material does not cover this"* when the context is insufficient.

**Separation guarantees**

* Generation functions never touch the vector store; retrieval never calls the model. They live in clearly labelled halves of `backend/rag_engine.py`.
* Every quiz question stores the chunks it was generated from and the exact prompt. The **Trace** button (and `GET /api/quiz/questions/{id}/trace`) shows both halves side by side.
* The topic map uses the LLM only to structure the syllabus; mapping past-paper questions to topics is pure embedding similarity (no LLM).
* Gap classification and time allocation are deterministic Python (`backend/diagnostic.py`), unit-tested; the LLM only writes the human-readable reasons and focus notes.

| Step | Retrieval | Generation |
|---|---|---|
| Topic map | - (whole syllabus text) | Gemini -> `{topics[{name, description, subtopics}]}` |
| Past-paper weightage | Embedding similarity question ↔ topic | - |
| Quiz | top-4 study-material chunks per topic | 2 cited questions per topic (MCQ + short answer) |
| Evaluation | source chunk stored with the question | verdict + explanation per answer |
| Gap report | - | one diagnostic sentence per weak/medium topic from the missed questions |
| Revision plan | top-3 chunks per topic -> section citations | per-topic focus + tips referencing those sections |
| Explain-this-topic chat | top-5 chunks for topic + question | constrained answer with `[Source: …]` citations |

---

## 3. Tech stack

| Layer | Choice |
|---|---|
| Frontend | React 18 + Vite + Tailwind CSS v4, Recharts, React Router |
| Backend API | FastAPI + Uvicorn (Python 3.11) |
| Database | SQLAlchemy 2: SQLite by default (`storage/study_app.db`, auto-created) or PostgreSQL via `DATABASE_URL` (Neon, Railway Postgres) |
| Vector store | ChromaDB (local persistent mode, one collection per user) |
| LLM | Google Gemini `gemini-3.5-flash` (automatic fallbacks `gemini-3.5-flash-lite`, `gemini-3.7-flash`, `gemini-3.8-flash` with per-model cooldown) via the official `google-genai` SDK, structured JSON output |
| Embeddings | Gemini `gemini-embedding-001` (default); ChromaDB's built-in local model also supported |
| PDF parsing | PyMuPDF (`fitz`) with font-size/bold heading detection for chapter/section citations |
| Auth | bcrypt password hashes + JWT bearer tokens |
| Hosting | Vercel (frontend) + Railway with a persistent volume (backend). No Docker. |

---

## 4. Project structure

The repository root is `intellina_assignment/`; all application code lives in `gapfinder/`.

```
intellina_assignment/
└── gapfinder/
    ├── backend/
    │   ├── main.py            # FastAPI app, CORS, routers, /health, /api/meta/pipeline
    │   ├── config.py          # Settings from .env
    │   ├── database.py        # SQLAlchemy models: users, documents, topics, past_questions, quiz_attempts,
    │   │                      #   quiz_questions, topic_gaps, revision_plans, chat_messages, usage_events
    │   ├── models.py          # Pydantic schemas (LLM structured outputs + API request/response)
    │   ├── auth.py            # bcrypt + JWT, get_current_user dependency
    │   ├── ingestion.py       # PDF/text extraction, heading detection, chunking, metadata, indexing
    │   ├── embeddings.py      # gemini | local | fake embedding providers
    │   ├── vector_store.py    # ChromaDB storage/search (no generation here)
    │   ├── rag_engine.py      # STAGE A retrieve_context / STAGE B generate_* (the core RAG split)
    │   ├── topic_map.py       # Syllabus -> topics; past-paper questions -> topic frequency
    │   ├── diagnostic.py      # Quiz generation, grading, gap classification, planner, dashboard
    │   ├── analytics.py       # Spaced repetition, class analytics, parent overview, gradebook export
    │   ├── llm.py             # Gemini client wrapper (retries, key and model fallback, structured output)
    │   ├── migrate_sqlite_to_postgres.py  # One-off copy of the SQLite data into DATABASE_URL
    │   ├── mock_llm.py        # Offline stand-in used by tests / LLM_PROVIDER=mock
    │   ├── limits.py          # Per-user daily caps
    │   ├── seed_demo.py       # Demo user + sample Biology syllabus / notes PDF / past paper
    │   ├── pdf_render.py      # Text -> PDF with real headings (demo notes, sample_pdfs)
    │   ├── make_sample_pdfs.py# Writes the three test PDFs into sample_pdfs/
    │   ├── sample_data/       # syllabus.txt, notes.txt (rendered to PDF), past_paper.txt
    │   ├── routes/            # auth, documents, topics, quiz, report, chat, classes, family, reviews, lms
    │   └── tests/test_core.py # Unit tests for thresholds, chunking, headings, planner
    ├── frontend/
    │   ├── src/pages/         # Login, Register, Upload, Quiz, GapReport, RevisionPlan, Dashboard, Settings, Classes, ClassDetail, Family, ChildOverview
    │   ├── src/components/    # Layout, TopicChat (grounded chat panel), TraceModal, ui
    │   ├── src/lib/           # api.js (fetch wrapper), auth.jsx
    │   └── vercel.json        # SPA rewrite for Vercel
    ├── sample_pdfs/           # Ready-made PDFs to test the upload flow (syllabus, study material, past paper)
    ├── storage/               # runtime data: uploads/, chroma_db/, study_app.db (git-ignored)
    ├── .env.example           # all configuration keys
    ├── requirements.txt
    ├── railway.json, Procfile                # Railway start command and health check (no Docker)
    └── run_dev.ps1            # starts backend + frontend locally
```

---

## 5. Run locally

Prerequisites: **Python 3.10+**, **Node.js 18+**, a **Gemini API key** from <https://aistudio.google.com>.

All commands below run inside the `gapfinder` folder:

```powershell
cd gapfinder
```

```powershell
# 1. Backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env        # then open .env and set GEMINI_API_KEY=...

# 2. Frontend
cd frontend
npm install
cd ..

# 3. Start both (two windows)
.\run_dev.ps1
```

Or start them by hand:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

```powershell
cd frontend; npm run dev
```

Open <http://localhost:5173> and click **Use demo credentials**. You land on **Materials & Topics**, which shows the core loop (Upload -> Topic map -> Diagnostic quiz -> Gap report -> Revision plan -> Re-test) with each step ticked as you complete it. On first start the server seeds the demo user and indexes the sample Biology materials (needs the API key for embeddings).

**Test the upload flow with real PDFs.** The folder `sample_pdfs/` holds three ready-made PDFs (regenerate them with `python -m backend.make_sample_pdfs`). Create a new account, upload `Life_Processes_Syllabus.pdf` as *Syllabus*, `Life_Processes_Study_Material.pdf` as *Study Material* and `Life_Processes_Past_Paper_2024.pdf` as *Past Papers*, click **Build topic map**, then take the quiz.

Useful commands:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q        # unit tests
.\.venv\Scripts\python.exe -m backend.seed_demo --reset       # re-seed the demo account
```

**Offline development without an API key:** set `LLM_PROVIDER=mock` and `EMBEDDING_PROVIDER=fake` in `.env`. Every feature works end to end with deterministic stand-ins (questions are cloze-style and lower quality). This mode is for development and tests only.

---

## 6. Configuration (`.env`)

| Key | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | - | Required for quizzes, plans and chat |
| `GEMINI_API_KEYS_FALLBACK` | empty | Extra keys, comma-separated; used automatically when the primary key is rate-limited, out of quota or rejected |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Generation model |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash-lite,gemini-3.7-flash,gemini-3.8-flash` | Tried in order when the primary model is retired (404), overloaded (503/504) or times out |
| `GEMINI_TIMEOUT_SECONDS` / `GEMINI_COOLDOWN_SECONDS` | 60 / 600 | Hard timeout per call; a slow model is skipped for the cooldown period and re-probed in the background |
| `GEMINI_THINKING_LEVEL` | `low` | Thinking level for Gemini 3.x (`minimal`/`low`/`medium`/`high`) |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Embedding model (768 dims) |
| `GEMINI_THINKING_BUDGET` | `0` | Only for Gemini 2.5 models (token budget) |
| `LLM_PROVIDER` | `gemini` | `gemini` or `mock` (offline) |
| `EMBEDDING_PROVIDER` | `gemini` | `gemini`, `local` (ChromaDB built-in model) or `fake` (tests) |
| `JWT_SECRET` | random per start | Set a long random string in deployment |
| `INVITE_CODE` | empty | Set a value to make registration invite-only |
| `STORAGE_DIR` | `./storage` | ChromaDB index, uploads, and the SQLite file when no `DATABASE_URL` is set |
| `DATABASE_URL` | empty | PostgreSQL connection URL. Empty = SQLite. Example: `postgresql://user:pass@host/db?sslmode=require` |
| `FRONTEND_ORIGINS` | `http://localhost:5173` | Comma-separated CORS origins (your Vercel URL) |
| `MAX_UPLOADS_PER_DAY` / `MAX_QUIZZES_PER_DAY` / `MAX_CHAT_PER_DAY` | 10 / 10 / 60 | Per-user daily caps |
| `MAX_UPLOAD_MB` / `MAX_PDF_PAGES` | 15 / 80 | Upload limits |
| `SEED_DEMO_ON_STARTUP` | `true` | Seed demo user + sample data when the server starts |

**Model availability.** Google retires and throttles models per project: on the key used for development, `gemini-2.5-flash` returned *"no longer available to new users"* and the larger 3.x Flash models were frequently overloaded (503/504). The backend therefore probes the primary model at startup, puts a slow or retired model on a cooldown, answers from the next model in `GEMINI_FALLBACK_MODELS` (typically `gemini-3.5-flash-lite`, which answered in 2-6 s) and re-probes in the background. `GET /health` shows which model is in use and any cooldowns. To force a specific model, set `GEMINI_MODEL` and empty `GEMINI_FALLBACK_MODELS`.

---

## 7. Deploy (Vercel frontend + Railway backend, no Docker)

### Database choice

* **SQLite (default).** Nothing to set up; the file lives on the Railway volume with the uploads and the vector index.
* **PostgreSQL (Neon, Railway Postgres, Supabase).** Set `DATABASE_URL`. Tables are created on first start. To carry existing SQLite data across (user ids are preserved so the per-user vector collections still match):

```powershell
.\.venv\Scripts\python.exe -m backend.migrate_sqlite_to_postgres
```

With PostgreSQL only uploads and the ChromaDB index remain on the volume, and the backend could run as more than one instance if the vector store were also moved to a Chroma server.

### Backend on Railway

1. Push this repository to GitHub.
2. Railway -> **New Project -> Deploy from GitHub repo** -> pick the repo. In the service **Settings -> Root Directory** enter `gapfinder`. Railway then detects Python from `requirements.txt` and uses `railway.json` / `Procfile` for the start command.
3. **Variables** (Settings -> Variables; the Raw Editor accepts the whole `.env` file pasted at once, then click **Deploy** to apply the staged change):
   * `GEMINI_API_KEY` = your key, and optionally `GEMINI_API_KEYS_FALLBACK` = extra keys
   * `DATABASE_URL` = your PostgreSQL URL (omit to use SQLite on the volume)
   * `JWT_SECRET` = a long random string
   * `STORAGE_DIR` = `/app/storage`
   * `FRONTEND_ORIGINS` = your Vercel URL (add after step "Frontend"; previews on `*.vercel.app` are allowed automatically)
   * optional: `INVITE_CODE`, limits, `GEMINI_MODEL`
4. **Volume**: right-click the service -> **Add Volume** -> mount path `/app/storage`. This keeps SQLite, the ChromaDB index and uploads across deploys.
5. **Networking -> Generate Domain**. Check `https://<service>.up.railway.app/health` returns `"llm_ready": true`.

### Frontend on Vercel

1. Vercel -> **Add New Project** -> import the same GitHub repo. When Vercel lists two deployable directories, pick **frontend** (Vite); the FastAPI one belongs on Railway.
2. **Root Directory**: `gapfinder/frontend`. Framework preset: **Vite** (build `npm run build`, output `dist`).
3. **Settings -> Environment Variables**: add `VITE_API_URL` = the Railway URL, no trailing slash, as a plain (non-secret) variable, e.g. `https://web-production-27e6c805.up.railway.app`.
4. **Redeploy** after adding or changing that variable. Vite bakes it in at build time; without it the login page posts to Vercel itself and shows "Request failed (405)".
5. Copy the Vercel URL into Railway's `FRONTEND_ORIGINS` (any `*.vercel.app` origin is already allowed, so this matters mainly for a custom domain).


### Accounts: how everyone logs in with their own credentials

* The Vercel URL opens the login page. **Create an account** asks for name, email and a password (6+ characters); the backend stores the email and a **bcrypt hash** of the password in the `users` table of `study_app.db`. The password itself is never stored or logged.
* Logging in returns a signed **JWT** (valid for `JWT_EXPIRE_HOURS`, default 7 days). The browser keeps it in local storage and sends it as a Bearer token on every request; the backend looks up the user from the token.
* Everything a student creates is keyed by that user id: documents, the per-user ChromaDB collection, quiz attempts, gap rows, plans and chat history. One student can never read another's data.
* The database file and the vector index live on the Railway **volume** (`/app/storage`), so accounts and progress survive restarts and redeploys. Without the volume they would be wiped on every deploy.
* The demo account `student@demo.com / demo123` is created automatically for judges; it is an ordinary account like any other.
* Set `INVITE_CODE` on Railway to make registration invite-only; leave it empty for open sign-up. There is no email verification or password reset (out of scope for the hackathon).
* SQLite serialises writes but serves concurrent readers; it comfortably handles a class or a hackathon audience. Moving to PostgreSQL later is a connection-string change through SQLAlchemy.

### Cost note

Railway's trial runs the backend free for 30 days; after that the Hobby plan (about $5/month) keeps it online permanently. Vercel's Hobby plan hosts the frontend for free.

---

## 8. API overview

| Method & path | Purpose |
|---|---|
| `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me` | Accounts (JWT bearer) |
| `GET/POST /api/documents`, `POST /api/documents/upload`, `DELETE /api/documents/{id}` | Materials |
| `GET /api/topics`, `POST /api/topics/build`, `GET /api/topics/{id}/past-questions` | Topic map & weightage |
| `POST /api/quiz/start`, `GET /api/quiz/attempts`, `GET /api/quiz/attempts/{id}`, `POST /api/quiz/attempts/{id}/submit` | Diagnostic quiz |
| `GET /api/quiz/questions/{id}/trace` | Retrieval + generation trace for one question |
| `GET /api/gap-report` | Weak / Medium / Strong diagnosis |
| `POST /api/plan`, `GET /api/plan`, `GET /api/plan/history` | Revision plan |
| `POST /api/chat`, `GET /api/chat/{topic_id}` | Grounded "Explain this topic" |
| `GET /api/dashboard` | Attempt-over-attempt progress |
| `GET /api/documents/subjects`, `?subject=` on topics / quiz / gap-report | Multi-subject support |
| `GET/POST /api/classes`, `POST /api/classes/join`, `GET /api/classes/{id}`, `GET /api/classes/{id}/gradebook(.csv)` | Teacher classes and class-level analytics |
| `GET /api/family/share-code`, `POST /api/family/link`, `GET /api/family/children[/{id}]` | Parent progress views |
| `GET /api/reviews`, `POST /api/reviews/{topic_id}/done`, `GET /api/reviews/calendar.ics?token=` | Spaced-repetition reminders |
| `POST /api/lms/key`, `GET /api/lms/classes`, `GET /api/lms/gradebook(.csv)?class_code=` (header `X-API-Key`) | LMS integration |
| `GET /health`, `GET /api/meta/pipeline` | Status and the RAG explanation |

Interactive docs: `/docs` on the backend.

---

## 9. Scoring rules

* **Chunking:** ~600 characters with 100 overlap, never crossing a page; each chunk tagged with `filename, doc_type, page, chapter, section`.
* **Gap tiers:** Weak < 50 %, Medium 50–79 %, Strong ≥ 80 %. Untested topics that appear in past papers count as Weak.
* **Exam weightage:** `1 + 0.2 × past_paper_frequency`.
* **Priority:** `(1 − accuracy) × exam_weightage`; the plan allocates minutes proportionally, Strong topics get at most a short review slot, sessions are capped at 60 minutes and laid out weakest-first across the days.
* **Adaptive plan:** after each graded attempt an existing plan is regenerated with the same time budget, so mastered topics shrink or drop out.

---

## 10. Safeguards for a public deployment

Passwords are bcrypt-hashed; tokens are signed JWTs; all data is scoped by `user_id` (separate ChromaDB collection per user). Daily per-user caps on uploads, quizzes, plans and chat protect the Gemini quota; uploads are limited by size and page count; an optional invite code can restrict registration.

## 11. Scaled-up features (teachers, parents, subjects, reminders, LMS)

The problem statement lists these as future scalability; they are built and demoable.

| Feature | What it does | Where |
|---|---|---|
| **Roles** | Accounts are students, teachers or parents (chosen at sign-up). Navigation and landing page follow the role. | Register page, `users.role` |
| **Teacher class analytics** | A teacher creates a class and shares its 6-character code; students join from Settings. The class page aggregates every member's latest per-topic result: topics ranked by the share of students who are Weak, average accuracy, Weak/Medium/Strong split, per-student summaries, exports. Topics are matched across students by name, so a class sharing a syllabus lines up automatically. Teachers never see files or answers. | **My Classes** -> class page; `backend/analytics.py::class_analytics` |
| **Parent progress view** | A student shows a share code in Settings; a parent account links it and gets a read-only overview: gap tiers with reasons, score per attempt, untested topics, upcoming reviews. | **My Children**; `backend/routes/family.py` |
| **Multi-subject** | Every upload carries a subject; each subject has its own topic map (`POST /api/topics/build?subject=`), retrieval is filtered to the subject's documents, quizzes can target one subject, and the gap report can be filtered per subject. One revision plan spans all subjects. | Materials page subject field, Gap Report subject chips |
| **Spaced-repetition reminders** | After each graded attempt every topic gets a review date: Weak -> 1 day, Medium -> 3 days, Strong -> 7 days doubling with each further Strong result (capped at 60). The Gap Report shows what is due now and what is coming; students can mark a topic revised, download an `.ics` calendar or subscribe to the feed, and opt in to browser notifications. No email service required. | `ReviewsCard`, `backend/analytics.py::next_review` |
| **LMS integration** | A teacher generates an API key in Settings. With the `X-API-Key` header an LMS or script can list classes and pull the gradebook (one row per student per topic with accuracy and tier) as JSON or CSV, or the full class analytics. The CSV columns (`student_email, topic, accuracy_pct, status, …`) import into Moodle, Canvas or Google Classroom grade tools. | Settings -> LMS integration; `backend/routes/lms.py` |

Try it with the demo accounts: log in as `teacher@demo.com` to see class `BIO101`, as `parent@demo.com` to see the demo student, and as `student@demo.com` to join classes, share a code and see reminders under Settings.

Still out of scope: email delivery, password reset and full LTI 1.3 launch (the REST + API-key route is the integration path offered).
#   g a p f i n d e r 
 
 