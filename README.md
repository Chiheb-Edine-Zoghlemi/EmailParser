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
- Import and analysis are separate steps in Settings. **Email import** only
  copies emails from Gmail; **Email analysis** reads imported emails with
  Gemini. Both can be paused: they stop after the current page or batch, and
  Continue resumes from the saved position. Full refresh and Reanalyze all are
  available too.
- Configurable Gemini structured extraction and validated Pydantic responses.
  Each email gets a category, a short summary, general keywords, a document
  type, entities, and importance and urgency scores.
- The category, keywords, and document type are stored exactly as extracted
  (`extracted_labels`). The Knowledge Center maps these raw labels onto a short
  list of concepts: a label belongs to a concept when you assigned it, when it
  has the concept's name, or when AI organization placed it there.
- **Organize with AI** groups every raw label of one kind into a small list,
  merges duplicates, and reassigns all emails. After each analysis, new labels
  are placed into the existing list automatically. Concepts you created or
  edited, and labels you assigned by hand, are never changed by the AI.
- Knowledge is **per account**: every Gmail account has its own categories,
  keywords, document types, entities, and aliases (each starts with the
  starter categories and document types). A label in one mailbox never maps
  onto, or creates, a concept of another.
- Knowledge Center tabs for categories, keywords, document types, and entities.
  **New discoveries** is a table of unassigned labels with multi-select and
  select-all: confirm them (each becomes its own concept), add them to an
  existing concept, or reject them (rejected labels leave New discoveries and
  AI organization until restored). The concept list is an editable table:
  click a name or description to edit it in place, and delete one, several,
  or all selected concepts (their labels return to New discoveries).
- Several Gmail accounts can be connected. Settings lists each account with
  its email count and import status, and can import, continue, fully refresh,
  or remove each one (removing deletes that account's emails from the archive,
  never from Gmail). Each account has its own sign-in token and import
  position. The account chosen in the sidebar (remembered between visits)
  limits every page, and every Knowledge Center change, to that account.
- Entities (companies, brands, people, services, organizations) go through the
  same raw-label pipeline as categories and keywords, with an Entities tab in
  the Knowledge Center. Organizing entities only merges names of the same thing
  (Amazon.de and Amazon EU into Amazon) and never groups different entities.
  New names are placed automatically after each analysis. The AI marks which
  entity sent each email and which are only mentioned. The Entities page replaces the former Companies & Senders
  page: each entity has its own page with its sender addresses, its emails
  (filterable, most important first), categories, documents with attachments,
  and keywords, plus an AI recap of why you receive these emails (a purchase, a
  subscription, an account, and so on). The recap is written the first time
  the entity is opened and can be refreshed when new emails arrive.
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
- Category, keyword, and document explorers with message and unread
  counts, linked to the matching local email filters. The Documents page lists
  only emails with attachments, grouped by document type (invoice, receipt,
  flight ticket, bank statement, contract, and so on).
- Attachments: images shown inside an email (logos, signatures) are not
  counted as attachments, so Documents lists only emails with real files.
  Files are fetched from Gmail when you open or download them and are not
  stored locally. PDFs, images, and plain text open in the browser; every other
  type (including HTML and SVG, which could run scripts) is always downloaded.
- Email detail renders stored HTML in a sandbox. Inline images always show;
  remote images (which can act as read receipts) load only after **Show
  images**. Sender favicons are best effort with an initials fallback.
- Cleanup suggests old newsletters (emails with List-Unsubscribe or List-Id
  headers) and Gmail Promotions, read or ignored, grouped by the sender entity,
  with their impact (email count, share of the inbox, how many you opened).
  Emails are protected when starred or marked important in Gmail, with real
  attachments, needing an action or reply, important, in a category marked
  Protected in the Knowledge Center, or not analyzed; this is checked again
  right before any action. Groups can be reviewed email by email and archived,
  marked read, or moved to trash (also several groups at once). Every action
  can be undone for 30 days from History. Unsubscribe uses the sender's
  one-click link when offered (only public internet hosts are contacted) or
  opens their unsubscribe page or mail link. Suggestions can be snoozed for 90
  days or hidden for good, and restored later. "Always archive after 30 days"
  rules run after every import. Cleanup actions are allowed per account in
  Settings, which asks Google for the modify permission for that account.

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

Run every command below from the repository root. The SQLite path in
`DATABASE_URL` is relative to the current directory, so running from elsewhere
creates a different database.

### Backend only

Activate the virtual environment, apply migrations, then start FastAPI:

```powershell
.\backend\.venv\Scripts\Activate.ps1
python -m alembic -c backend\alembic.ini upgrade head
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Add `--reload` to the `uvicorn` command to restart automatically on code changes.
The backend also applies migrations automatically when it starts, so a new or
deleted database is created on the next start (empty, with the starter
categories; connect and import your accounts again). Set `AUTO_MIGRATE=false`
to run them only by hand.

The API is at `http://127.0.0.1:8000/api/v1`, with interactive documentation at
`http://127.0.0.1:8000/api/v1/docs`.

The backend also serves the built frontend. If `frontend/dist` exists when it
starts, opening `http://127.0.0.1:8000` loads the app. Any path outside `/api`
falls back to `index.html` so client-side routes work. Build or rebuild the
frontend with:

```powershell
npm.cmd run build
```

Then restart the backend so it picks up a build that did not exist before. Set
`SERVE_FRONTEND=false` in `.env` to serve the API only. Without a build, the
backend logs a warning and serves only the API.

### Frontend only (development server)

```powershell
npm.cmd run frontend
```

This starts Vite with hot reload at `http://127.0.0.1:5173`. Vite proxies
`/api` requests to `http://127.0.0.1:8000`, so start the backend in a second
terminal when the UI needs live data. To preview a production build without the
backend, run `npm.cmd --prefix frontend run preview`.

## Demo preview

Demo content is disabled by default. Set `VITE_DEMO_MODE=true` in `.env` and
restart Vite to show a clearly labeled sample dashboard. The demo fixture is
frontend-only and is never written to SQLite.

## API reference

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Check API and SQLite availability |
| `GET` | `/api/v1/dashboard` | Read archive statistics, categories, sync time, and latest job |
| `GET` | `/api/v1/emails` | Search and filter the local archive (query, sender, read state, attachments, date, scores, page; `category`, `keyword`, and `document_type` match exact names and can be repeated to match any of several) |
| `GET` | `/api/v1/emails/facets` | Categories, keywords, and document types in use, with email counts (the filter pick lists) |
| `GET` | `/api/v1/emails/{id}` | Read local message body, attachment metadata, extraction, and classification history |
| `GET` | `/api/v1/gmail/status` | Read local Gmail connection status |
| `GET` | `/api/v1/emails/{id}/attachments/{attachment_id}` | Open (or with `?download=true` download) an attachment, fetched from Gmail |
| `POST` | `/api/v1/gmail/connect` | Sign in with Google to add (or reconnect) an account |
| `GET` | `/api/v1/accounts` | List connected accounts with email counts and import status |
| `DELETE` | `/api/v1/accounts/{id}` | Remove an account and its emails from the archive |
| `POST` | `/api/v1/gmail/sync` | Start an import: new changes, `{"continue_sync": true}` to resume, or `{"full_resync": true}` to rebuild |
| `GET` | `/api/v1/jobs/{job_id}` | Poll background job progress |
| `POST` | `/api/v1/jobs/{job_id}/pause` | Pause a running import or analysis after its current batch |
| `GET` | `/api/v1/settings/status` | Read non-secret configuration status |
| `POST` | `/api/v1/ai/classify` | Start classification of unprocessed local messages |
| `GET` | `/api/v1/knowledge/summary` | Count concepts, entities, and unassigned labels |
| `GET` | `/api/v1/knowledge/sections/{section}` | List a section's concepts with their raw labels, plus new discoveries (`categories`, `keywords`, `documents`, `entities`) |
| `POST` | `/api/v1/knowledge/sections/{section}/organize` | Group raw labels with Gemini (`{"mode": "full"}` to rebuild, `"new"` to place unassigned labels only) |
| `POST` | `/api/v1/knowledge/sections/{section}/labels` | Assign a raw label to a concept, to a new concept, or back to new discoveries |
| `POST` | `/api/v1/knowledge/sections/{section}/labels/bulk` | `{"action": "confirm" \| "reject" \| "restore" \| "unassign", "labels": [...], "concept_id": null}` for many labels at once |
| `POST`, `PATCH`, `DELETE` | `/api/v1/knowledge/concepts/{section}[/{id}]` | Add, rename, or remove a concept |
| `POST` | `/api/v1/knowledge/concepts/{section}/bulk-delete` | Remove several concepts (`{"concept_ids": [...]}`) |
| `GET` | `/api/v1/knowledge/candidates?concept_type=entity` | List entities awaiting review |
| `POST` | `/api/v1/knowledge/candidates/{id}/review` | Create, merge, or reject a candidate |
| `GET` | `/api/v1/entities` | List entities with email, sender, and unread counts and aliases |
| `GET` | `/api/v1/entities/{id}` | Read one entity: senders, categories, documents, keywords, and recap (its emails come from `/api/v1/emails?entity={id}`) |
| `POST` | `/api/v1/entities/{id}/recap` | Write or refresh the AI recap of why you receive these emails |
| `POST` | `/api/v1/emails/{id}/feedback` | Save a user correction |

Endpoints for emails, the dashboard, explorers, entities, Knowledge, and
cleanup accept `?account_id=` to limit results to one account (the frontend
sends it on every request). Knowledge endpoints need it when several accounts
are connected; with one account it is optional.

The frontend API client is in `frontend/src/services/api.ts`. SQLite is only
accessed by the backend. CORS is limited to the local Vite origin by default.

The API only answers to the host names in `ALLOWED_HOSTS` (default
`127.0.0.1`, `localhost`, `[::1]`), which blocks DNS-rebinding attacks. Every
`POST`, `PUT`, `PATCH`, and `DELETE` must send the header
`X-MailPilot-Client: 1`; the UI does this, and other websites open in your
browser cannot. Add the header yourself when calling the API from scripts or
the interactive docs.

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

Backend tests cover dashboard and email search/detail responses, Gmail MIME
parsing, mocked sync behavior, entity alias resolution, user-rule precedence,
raw label storage and mapping, AI organization (with a scripted Gemini), the
Knowledge Center and Entities APIs, entity sender roles and recaps, pausing and
resuming import and analysis, the Documents explorer, and the API's host and
header checks.

```powershell
python -m pytest
npm.cmd test
```

## Online demo (Vercel)

`vercel.json` deploys **only the frontend, in demo mode** (`npm run
build:demo`, which reads `.env.demo`). It shows labeled sample data, and pages
that need a local archive show their empty states. Import the repository in
Vercel and keep the default settings; `vercel.json` sets the install command,
build command, output folder, and single-page-app routing.

Do not deploy the backend publicly. It holds your whole mailbox, has no user
accounts, and its Gmail sign-in only works on your own computer.
`.vercelignore` keeps the local database, OAuth credentials, and `.env` out of
CLI uploads.

## Remaining phases

1. Phase 4 refinement: richer entity profiles and natural-language search.
2. Phase 5 refinement: bulk review, more candidate groups, additional Gmail
   label/read-state actions, and broader audit-history tools.

Ideas for more email metadata (email kind, action items, money and
subscriptions, important dates, deliveries, travel, sensitive content, and
header-based signals) and the features they would enable are collected in
[docs/FUTURE_FEATURES.md](docs/FUTURE_FEATURES.md).

Gmail access is read-only by default. Turning on "Allow cleanup actions" for an
account in Settings asks Google for `gmail.modify` for that account only.
Cleanup can archive, mark as read, and move to trash (Gmail keeps trash for 30
days); every action can be undone for 30 days and nothing is deleted for good.
`ENABLE_GMAIL_MODIFICATIONS` is no longer needed; when it was on, migration 0011
kept cleanup allowed for existing accounts. Full refresh rebuilds only the local
archive from Gmail. Newsletter headers are read during import, so run a full
refresh once to fill them in for emails imported earlier.

