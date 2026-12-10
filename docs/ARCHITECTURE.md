# Architecture & Implementation Plan

## Goals (in priority order)
1. **Safety** – never message an unintended recipient; fail closed on anything unexpected.
2. **Honesty** – record exactly what the UI evidenced (attempted / confirmed / delivered-visible / read-visible / uncertain). Never infer delivery.
3. **Privacy** – everything stays on the local machine; the API is token-protected and bound to loopback.
4. **Usability** – a clean dashboard for the contacts → template → preview → approve → send workflow.

## Components

```
React (Vite, Tailwind)  ──HTTP + SSE──▶  FastAPI (127.0.0.1:8000)
                                           │
                    ┌──────────────────────┼─────────────────────────┐
                    │                      │                         │
              Services layer         Campaign engine           EventBus (SSE)
        (import, phone, templates,   (state machine, one          │
         reports, campaigns)          recipient at a time)        │
                    │                      │                         │
                SQLAlchemy ◀──────  WhatsAppAdapter (interface) ─────┘
                (SQLite→PG)          ├─ PlaywrightWhatsAppAdapter  (real, visible Chromium,
                                     │     persistent profile in data/browser_profile)
                                     └─ FakeAdapter (tests only)
```

* **Adapter boundary** (`automation/base.py`): the engine knows nothing about the DOM. All selectors live in
  `automation/selectors.py`; all DOM logic lives in `automation/playwright_adapter.py`.
* **Engine** (`automation/engine.py`): owns the campaign state machine; exactly one campaign runs at a time and
  exactly one contact is processed at a time.
* **Persistence**: every recipient transition is committed *before* the next side-effect. The row is moved to
  `SEND_ATTEMPTED` and committed *before* the send click, so a crash can never lose the fact that a send may have
  happened. On restart `SEND_ATTEMPTED → UNCERTAIN` (never auto-retried) and `IN_PROGRESS → PENDING`.

## Campaign state machine

```
IDLE → VALIDATING → AWAITING_APPROVAL → RUNNING ⇄ PAUSED
                          ▲                │  │
                          │                │  └→ COMPLETED
      (STOPPED / FAILED / COMPLETED)  ─────┘  └→ STOPPED / FAILED
      → AWAITING_APPROVAL again (re-approval is always required, e.g. after "retry failed")
```

## Recipient statuses
`PENDING, IN_PROGRESS, SEND_ATTEMPTED, SENT_CONFIRMED, DELIVERED_VISIBLE, READ_VISIBLE, FAILED, SKIPPED, UNCERTAIN`

* `SENT_CONFIRMED` – a new outgoing bubble with matching text appeared and the clock icon cleared.
* `DELIVERED_VISIBLE` / `READ_VISIBLE` – only if the tick icons were visible when we looked; no later polling.
* `UNCERTAIN` – the click happened (or may have) but the UI did not prove the outcome. **Never retried automatically.**
* `FAILED` carries `safe_to_retry` – true only when the failure provably happened *before* the send click.

## Per-recipient pipeline (all steps guarded; any unexpected error halts)
1. adapter readiness + blocker scan (restriction / CAPTCHA / unexpected dialog) → halt
2. open chat via WhatsApp's click-to-chat URL (`/send?phone=…`, no pre-filled text)
3. invalid-number dialog → mark FAILED (`INVALID_NUMBER`, no halt, not retryable)
4. **verify recipient** (message JIDs → header number → contact-info panel) → else halt
5. composer must be empty (no stale draft); insert text; read back and compare → else clear + halt
6. checkpoint: stop/pause requested → revert recipient to PENDING, nothing sent
7. daily-limit guard
8. commit `SEND_ATTEMPTED`, click send
9. confirm outgoing bubble + tick state; anything short of proof ⇒ `UNCERTAIN` + halt

## Safe-failure policy
| Condition | Recipient | Campaign |
|---|---|---|
| Invalid / non-WhatsApp number | FAILED (no retry) | continues |
| Recipient unverified, composer missing, UI changed, draft present, text mismatch, network, disconnected, browser closed | FAILED (safe retry) | PAUSED + halt_reason |
| Restriction / CAPTCHA / warning detected | FAILED | FAILED |
| Send outcome not proven | UNCERTAIN | PAUSED |
| Emergency stop | in-flight recipient reverted if not yet sent | STOPPED |

## Security
* Loopback bind, `Host` header allow-list (DNS-rebinding), CORS restricted to local origins.
* Random per-install API token (`data/.api_token`, mode 0600) required on every `/api` call; injected into the
  served page / dev proxy. SSE uses `fetch` streaming so the token is never in a URL.
* No cookies/session data are ever returned by the API; the browser profile stays in `data/browser_profile` (0700).
* Logs are JSON, redact phone numbers and tokens, and never contain message bodies.
* Uploads: extension + magic-byte + size + row-count + zip-bomb checks; exports neutralise spreadsheet formulas.
* Templates are rendered by a strict `{{var}}` substitution (no eval / no Jinja) over a whitelist of variables.
* `Settings → Delete all data` wipes DB rows and the browser profile.

## Phases
1. Architecture (this doc) → 2. UI shell → 3. API/DB → 4. Playwright adapter → 5. Contacts → 6. Templates →
7. Sequential engine + approval → 8. Live tracking (SSE) → 9. Recovery + history → 10. Tests, docs, packaging.
