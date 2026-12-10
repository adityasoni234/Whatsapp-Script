# WhatsApp Web Sequential Messenger

A local desktop-style web app for sending **personalised WhatsApp messages, one contact at a time, through your own
logged-in WhatsApp Web session** — no Meta Cloud API, no third-party messaging service. A visible Chromium window
(driven by Playwright) is the only thing that talks to WhatsApp; you log in by scanning the QR code yourself.

> **Read this first.** WhatsApp's Terms of Service restrict automated and bulk messaging, and accounts that send
> unsolicited or high-volume messages can be restricted or banned. This tool is built to be conservative (consent
> required, fixed slow interval, daily limit, stops on any warning, no stealth or evasion), but it cannot make
> automation "allowed". Only message people who have opted in, keep volumes small, and use it at your own risk.

## Quick start

```bash
./start.sh          # first run installs everything (Python venv, Chromium, npm), then serves http://127.0.0.1:8000
./start.sh dev      # hot-reload UI on :5173 + API on :8000
./start.sh test     # run all automated tests
```
Requirements: Python 3.10–3.14 (3.12 recommended), Node.js 18+, macOS/Linux (Windows: use WSL or run the commands in
`start.sh` manually).

## Workflow

1. **Connect WhatsApp** → *Launch WhatsApp Web*, scan the QR code with your phone. The login persists in
   `data/browser_profile/`, so you stay connected across restarts.
2. **Contacts** → import CSV/XLSX (columns are auto-detected and editable) or add manually. Numbers are validated and
   normalised to E.164 using a default country; duplicates and invalid numbers are reported (invalid ones can be exported).
   A **consent** column is honoured; **without recorded consent a contact is never messaged**.
3. **Message Templates** → write messages with `{{name}}`, `{{first_name}}`, `{{company}}`, `{{email}}`, `{{phone}}`,
   `{{custom_field_1}}`, `{{custom_field_2}}`; live preview per contact.
4. **Campaigns** → pick a template; the app *validates* (unknown variables, empty values, invalid numbers, consent,
   already-messaged duplicates), shows a preview, and waits in **AWAITING_APPROVAL**. Only your explicit approval starts sending.
5. Watch live progress; **Pause / Resume / Stop**, and a global red **STOP** in the header.
6. **Campaign History** → search, filter, see the UI evidence for every attempt, export CSV/XLSX, spot duplicate sends.

## How it stays safe

| Concern | Behaviour |
|---|---|
| Wrong recipient | After opening the chat the adapter verifies it using (1) message JIDs in the open conversation, (2) the header phone number, or (3) the contact-info panel. No proof ⇒ nothing is typed, campaign pauses. |
| Duplicate / uncertain sends | `SEND_ATTEMPTED` is committed **before** the click. If the UI does not prove the result the contact becomes `UNCERTAIN` and is **never retried automatically**. Same number + same message is skipped by default. |
| Retries | "Retry failed" only re-queues failures that provably happened *before* the click, and re-requires approval. |
| UI changes | All selectors are isolated in `backend/app/automation/selectors.py`. Missing elements, unknown dialogs, stale drafts, or text that doesn't read back identically ⇒ halt. |
| WhatsApp warnings | Restriction / CAPTCHA / "too many" style dialogs ⇒ campaign `FAILED`, nothing more is sent. |
| Pacing | Fixed interval (default 30 s, minimum 15 s) + daily attempt limit (default 100). No randomisation or evasion. |
| Crashes | Progress is persisted. On restart `RUNNING` campaigns become `PAUSED`; `SEND_ATTEMPTED → UNCERTAIN`; `IN_PROGRESS → PENDING`. Resume re-checks the live WhatsApp state first. |
| Evidence levels | `SENT_CONFIRMED` (new outgoing bubble with the exact text and a non-clock tick) · `DELIVERED_VISIBLE` / `READ_VISIBLE` (only if those ticks were visible at that moment; no later polling) · `UNCERTAIN`. Delivery/read are never inferred. |

### Campaign states
`IDLE → VALIDATING → AWAITING_APPROVAL → RUNNING ⇄ PAUSED → COMPLETED | STOPPED | FAILED`; leaving a terminal state
(e.g. retry) always goes back through `AWAITING_APPROVAL`.

## Privacy & security
* Everything is local: SQLite at `data/app.db` (mode 0600), browser profile in `data/browser_profile/` (0700), logs in `data/logs/`.
* API binds to `127.0.0.1`, checks the `Host` header, restricts CORS, and requires a random per-install token
  (`data/.api_token`) that is injected into the page the backend serves; the API never returns cookies or session data.
* Logs are structured JSON; phone numbers and tokens are redacted and message bodies are never logged.
* Uploads are validated (type, magic bytes, size ≤ 5 MB, ≤ 10 000 rows, zip-bomb check); exports neutralise spreadsheet formulas.
* *Settings → Delete all data* wipes the database and (optionally) the saved WhatsApp session. A "mask phone numbers" toggle hides numbers on screen.

## Project layout
```
backend/app/{api,automation,services,models,database,schemas,core}   FastAPI + engine + Playwright adapter
backend/app/database/migrations                                      Alembic migrations (run automatically on start)
frontend/src/{pages,components,hooks,services,layouts,utils}         React + Vite + Tailwind
tests/{backend,automation,frontend}                                  pytest / pytest+Playwright(mock WhatsApp) / vitest
docs/ARCHITECTURE.md                                                 design and state machine
```
Using PostgreSQL later: set `WA_DATABASE_URL=postgresql+psycopg://…` (install a driver); schema/migrations are portable SQLAlchemy/Alembic.

## Configuration
`WA_PORT` (8000) · `WA_DATA_DIR` (`./data`) · `WA_DATABASE_URL` · `WA_BROWSER_CHANNEL` (e.g. `chrome` to use installed Google Chrome instead of bundled Chromium) · `WA_API_TOKEN`.

## Limitations (please read)
* **Selectors are best effort.** WhatsApp Web's markup is undocumented and changes. The adapter is tested against a local mock
  that follows the selector contract, *not* against live WhatsApp. On a new install, run one campaign with a single contact
  you own first. If a step cannot be matched the app halts instead of guessing; fix `selectors.py` / the JS snippets in
  `playwright_adapter.py`.
* For saved contacts with no message history the recipient check relies on the contact-info panel; if that panel isn't
  recognised, verification fails and the campaign pauses (by design).
* Each chat is opened via WhatsApp's own click-to-chat URL (`/send?phone=…`, no pre-filled text), which reloads the page; that
  is slower but keeps state clean.
* Delivery/read ticks are recorded only if visible immediately after sending; they are not tracked afterwards.
* WhatsApp may still restrict accounts that message people who don't expect it. Consent is your responsibility.
