# MailPilot AI

MailPilot AI is a local-first email intelligence workspace. Gmail remains the
source of truth; SQLite holds the local archive, classifications, knowledge,
rules, and search index.

## Implemented foundation

The Phase 1 foundation, read-only Gmail synchronization, and the first
AI/knowledge workflow are implemented:

- React, TypeScript, Vite, Tailwind CSS, React Router, and TanStack Query frontend.
- Responsive navigation shell with all ten planned destinations.
- Light, dark, and system themes, saved in browser local storage.
- FastAPI `/api/v1` foundation and typed dashboard response.
- SQLAlchemy models for messages, classifications, categories, entities, keywords,
  knowledge history, jobs, cleanup proposals, and audit records.
- Alembic initial schema and SQLite FTS5 maintenance triggers.
- Gmail Desktop OAuth using `gmail.readonly` by default; `gmail.modify` is
  requested only when explicitly enabled for approved archive actions.
- Background initial sync with page checkpoints, message parsing, attachment
  metadata, deduplication, and resumable progress.
- Incremental sync through Gmail History API, including fallback to a full sync
  when Gmail history has expired, with each History API page checkpoint saved.
- Settings controls for incremental sync, full refresh, and continuing saved
  sync work after an interruption.
- When Gemini is configured, each committed Gmail batch is analyzed before the
  next batch continues. Analysis progress is saved per email, and Settings can
  continue pending work or start a confirmed full reanalysis.
- Configurable Gemini structured extraction and validated Pydantic responses.
- Semantic knowledge matching against a small set of relevant local concepts;
  aliases, high-confidence subcategories, entities, keywords, and document types
  can be reused or created while new main categories require review.
- Knowledge candidate approval/merge/reject workflow and stored user corrections.
- Explicit user rules run before Gemini and override its predictions.
- Analysis can also be started separately when wanted; email content is sent to
  Gemini only when Gemini configuration is present.
- Dashboard statistics come from SQLite. The empty archive state is real and
  does not insert sample messages.
- An optional fixture dashboard is available in an explicitly labeled demo mode.
- Paginated local archive search with Gmail labels preserved in the archive, FTS5
  indexing, sender/category/read/attachment filters, score sorting, and a LIKE
  fallback for databases without the FTS index.
- Priority inbox filtered by the independent importance score, plus email detail
  with stored body, attachment metadata, AI reasoning, extracted fields, and
  classification history.
- Category, keyword, sender, and document explorers with message and unread
  counts, linked to the matching local email filters.
- Email detail renders stored HTML in a sandbox, supports remote and available
  inline images, and shows best-effort sender favicons with initials fallback.
- Cleanup Center can scan local Gmail labels for older read Promotions groups,
  dismiss recommendations, and archive a reviewed group with explicit confirmation
  when the Gmail modification scope is enabled.

## Requirements

- Python 3.11 or newer.
- Node.js 20.19 or newer and npm.

Vite's current Node.js requirement and Tailwind's Vite integration are based on
their official guides: [Vite Getting Started](https://vite.dev/guide/) and
[Tailwind CSS with Vite](https://tailwindcss.com/docs/installation/using-vite).

## Setup

Copy `.env.example` to `.env`. The default database is `data/mailpilot.db` and
will remain local and ignored by Git.

Install backend dependencies in a virtual environment:

```powershell
py -3.11 -m venv backend\.venv
.\backend\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
```

Both `npm run dev` and `npm run prod` prefer `backend\.venv` for backend
commands. A project-root `.venv` is also accepted as a fallback.

Install frontend dependencies once:

```powershell
npm.cmd install --prefix frontend
```

For Gmail, enable the Gmail API in a Google Cloud project and create an OAuth
client for a Desktop app. Place the downloaded client JSON at
`credentials/credentials.json`; this directory is excluded from Git. The first
connection starts the local browser consent flow. The API asks only for
`gmail.readonly`. Gmail's message list excludes Spam and Trash, while sync reads
message payloads and uses history records for incremental changes. See Google's
[message list guide](https://developers.google.com/workspace/gmail/api/guides/list-messages),
[sync guide](https://developers.google.com/workspace/gmail/api/guides/sync), and
[installed-app OAuth guide](https://googleapis.github.io/google-api-python-client/docs/oauth-installed.html).

For AI analysis, set `GEMINI_API_KEY` and `GEMINI_MODEL` in `.env`. The model is
required from configuration and is not hardcoded. The official Google Gen AI SDK
uses Pydantic structured output; see the [Gemini structured output guide](https://ai.google.dev/gemini-api/docs/structured-output).

## Run locally

Run development mode from the repository root:

```powershell
npm.cmd run dev
```

This starts FastAPI with reload and Vite together. Press `Ctrl+C` to stop both.
The frontend runs at `http://127.0.0.1:5173`. The API is at
`http://127.0.0.1:8000/api/v1`, with interactive documentation at
`http://127.0.0.1:8000/api/v1/docs`. The backend applies Alembic migrations
before it starts.

`npm.cmd run test` is also configured as an alias for this same development
startup command. Frontend unit tests remain available with
`npm.cmd --prefix frontend test`.

Build the frontend and serve it from FastAPI with one command:

```powershell
npm.cmd run prod
```

This builds `frontend/dist`, applies database migrations, enables FastAPI's
static frontend serving for that process, and starts the backend at
`http://127.0.0.1:8000`. Open that URL to use the production build. The API docs
remain at `http://127.0.0.1:8000/api/v1/docs`.

## Demo preview

Demo content is disabled by default. Set `VITE_DEMO_MODE=true` in `.env` and
restart Vite to show a clearly labeled sample dashboard. The demo fixture is
frontend-only and is never written to SQLite.

## API reference

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Check API and SQLite availability |
| `GET` | `/api/v1/dashboard` | Read archive statistics, categories, sync time, and latest job |
| `GET` | `/api/v1/emails` | Search and filter the local archive (query, sender, category, keyword, read state, attachments, date, scores, page) |
| `GET` | `/api/v1/emails/{id}` | Read local message body, attachment metadata, extraction, and classification history |
| `GET` | `/api/v1/gmail/status` | Read local Gmail connection status |
| `POST` | `/api/v1/gmail/connect` | Start local Desktop OAuth |
| `POST` | `/api/v1/gmail/sync` | Start incremental or full sync (`{"full_resync": true}` for full) |
| `GET` | `/api/v1/jobs/{job_id}` | Poll background job progress |
| `GET` | `/api/v1/settings/status` | Read non-secret configuration status |
| `POST` | `/api/v1/ai/classify` | Start classification of unprocessed local messages |
| `GET` | `/api/v1/knowledge/summary` | Read taxonomy and review counts |
| `GET` | `/api/v1/knowledge/candidates` | List concepts awaiting review |
| `POST` | `/api/v1/knowledge/candidates/{id}/review` | Create, merge, or reject a candidate |
| `POST` | `/api/v1/emails/{id}/feedback` | Save a user correction |

The frontend API client is in `frontend/src/services/api.ts`. SQLite is only
accessed by the backend. CORS is limited to the local Vite origin by default.

## Database and migrations

The initial migration creates the database tables and the `emails_fts` SQLite
FTS5 index. Triggers keep the index in sync as message content changes. Run or
inspect migrations from the repository root:

```powershell
python -m alembic -c backend\alembic.ini upgrade head
python -m alembic -c backend\alembic.ini history
```

SQLite FTS5 must be available in the local Python SQLite build. Email attachments
are represented as metadata only; attachment downloading is not implemented.

## Tests

Tests cover dashboard and email search/detail responses, Gmail MIME parsing,
mocked sync behavior, flat category and semantic alias resolution, and user-rule
precedence. They have not been run in this implementation pass.

```powershell
python -m pytest
cd frontend
npm.cmd test
```

## Remaining phases

1. Phase 4 refinement: richer entity profiles and natural-language search.
2. Phase 5 refinement: bulk review, more candidate groups, additional Gmail
   label/read-state actions, and broader audit-history tools.

Gmail access remains read-only by default. Set `ENABLE_GMAIL_MODIFICATIONS=true`
and reconnect to grant `gmail.modify`; the implemented archive action still
requires an explicit per-group confirmation. Trash and permanent deletion are not
implemented. Full resync rebuilds only the local archive from Gmail.
