# VoxDesk database

PostgreSQL schema for VoxDesk AI, defined as SQLAlchemy 2.0 models and applied with Alembic.

```
app/db/base.py          Declarative base, naming convention, id/timestamp mixins
app/db/enums.py         PostgreSQL enum types (values match frontend/src/types/domain.ts)
app/db/errors.py        Constraint violation -> frontend ApiError code/message/fields
app/db/idempotency.py   Idempotency-Key handling for booking writes
app/contract.py         DB values <-> frontend JSON shapes (money, HH:mm, "", WeeklyHours, FAQs)
app/models/             One module per area: tenancy, identity, staff, customers,
                        appointments, feed, receptionist, billing
alembic/versions/       0001 creates the 24 tables; 0002 applies the review fixes; 0003 adds input guards
tests/                  Unit tests, plus database tests when TEST_DATABASE_URL is set
```

## Setup

Requires **Python 3.11+** (for `enum.StrEnum`) and **PostgreSQL 15+** (the `pgcrypto`,
`citext` and `btree_gist` extensions ship with it).

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
createdb voxdesk
$env:DATABASE_URL = "postgresql+psycopg://postgres:<password>@localhost:5432/voxdesk"
.venv\Scripts\alembic upgrade head      # create everything
.venv\Scripts\alembic check             # models and database match
.venv\Scripts\alembic downgrade base    # remove everything
```

Instead of setting `$env:DATABASE_URL` every time, copy `.env.example` to `.env` and put the real password in it; the app and Alembic both load it. On Windows, `psql` and `createdb` are in `C:\Program Files\PostgreSQL\17\bin` if they are not on PATH.

Preview the SQL without a database: `.venv\Scripts\alembic upgrade head --sql`.

## Test the connection

```powershell
.venv\Scripts\python -c "from app.db import check_connection; print(check_connection())"
```

App code gets a session with `get_db()` (a FastAPI dependency) or `new_session()` from `app.db`.

## Run the API

```powershell
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

- `GET http://localhost:8000/api/health` returns `{"status":"ok","database":"ok"}`, or 503 when PostgreSQL is unreachable.
- Interactive docs: http://localhost:8000/api/docs
- All routes live under `/api`, which is what the frontend's Vite dev proxy (`VITE_DEV_API_PROXY`) forwards to.
- `CORS_ORIGINS` (comma-separated) lists browser origins allowed to call the API with cookies; it only matters when the frontend is served from another origin.

## Sign-in and tenancy

**Owners sign up on the website** (`/signup`): `POST /api/auth/signup` creates the salon (Free plan, Asia/Karachi, PKR, Mon–Sat 10:00–20:00) and its owner, then emails a confirmation link (`/verify-email/<token>`, 24 hours, single use). The owner can't sign in until it's used (`403 EMAIL_NOT_VERIFIED`; `POST /api/auth/resend-verification` sends a new one). Sign-up and resend always give the same answer, so they can't reveal which emails are registered; a registered address gets a "you already have an account" email instead.

**Owners invite their team by email** (Settings → Team for receptionists, Staff page for staff logins). `POST /api/team/invitations` emails a link (`/invite/<token>`, 7 days, single use) where the person sets their own password, or confirms with the password of the VoxDesk account they already have. Re-inviting or "Resend" replaces the old link; owners can cancel invitations and remove or restore a member's access (removal signs them out at once). All `/api/team` routes are owner-only and scoped to the owner's salon.

**Email** goes through SMTP (Brevo by default; see `.env.example`). With `MAIL_BACKEND=console` (the default) nothing is sent: each email, links included, is printed to the API log, so the flows can be tried locally. Sign-in, sign-up, resend and invite acceptance are rate limited (in memory, per API process).

**From the command line** (accounts you create here are already confirmed). A new business and its first owner (you are prompted for the password twice, without echo):

```powershell
.venv\Scripts\python -m app.cli create-owner --business "Maison Studio" --name "Sara Malik" --email sara@example.com
```

**Emergency only, a login without an email invitation** (the business id is printed by `create-owner`; a STAFF login is tied to an existing staff row in that business):

```powershell
.venv\Scripts\python -m app.cli add-member --business-id <uuid> --role RECEPTIONIST --name "Ali Khan" --email ali@example.com
.venv\Scripts\python -m app.cli add-member --business-id <uuid> --role STAFF --staff-id <uuid> --name "Hina" --email hina@example.com
```

- Emails are trimmed and lowercased; one email is one account across all businesses. If the email already has an account, `add-member` only adds the role in that business and does not ask for or change the password.
- Duplicate users, duplicate memberships and a second login for the same staff row are refused, also when two commands race (the database's unique constraints back the checks).
- Passwords are never accepted as arguments (shell history, process list) and never printed. For scripts, pipe one line into `--password-stdin`.

- `POST /api/auth/login` checks the password (Argon2id) and sets an HttpOnly session cookie. The database keeps only the SHA-256 of the token (`user_sessions`).
- `GET /api/auth/session`, `POST /api/auth/logout`, `POST /api/auth/password` (changing the password signs out the user's other sessions).
- `PATCH /api/business` (owners only) updates settings, hours, cancellation policy and notifications. The plan can't be set by the client.
- A session belongs to one business membership. Endpoints get the caller through `require_roles(...)` in `app/api/deps.py` and filter every query on `ctx.business_id`; the client never sends a business id.
- State-changing browser requests from an origin outside `CORS_ORIGINS` are rejected (CSRF guard).
- Errors use the shape the frontend reads: `{"code": "...", "message": "...", "fields": {...}}`.

## API overview

Every route in `frontend/src/api/http.ts` is implemented; see http://localhost:8000/api/docs for the full list.

| Area | Code | Notes |
| --- | --- | --- |
| Staff, services, customers | `app/services/{staff,catalog,customers}.py` | Editing services needs a paid plan (402). Customer phones are stored as E.164, unique per business. STAFF see only their own customers, without contact details or prices. |
| Availability and booking | `app/services/{availability,booking}.py` | 15-minute grid in the business time zone; hours minus breaks, time off and bookings. The `ex_appointments_staff_no_overlap` constraint backs this up under concurrency (409 `SLOT_UNAVAILABLE`). Create/reschedule are idempotent per `Idempotency-Key`. |
| Cancellation requests | `app/services/cancellations.py` | Approve cancels the booking; retain obeys the business policy. |
| Staff portal | `app/services/me.py` | `/me/schedule`, `/me/profile`. |
| Feed, analytics | `app/services/{feed,analytics}.py` | Booking writes log activity and notify the assigned staff member in-app. |
| Receptionist | `app/services/receptionist.py`, `app/services/ai_receptionist.py`, `voice_agent/` | Settings and FAQs; `/receptionist/test` is a quick text preview. Voice calls: see "AI receptionist" below. |
| Integrations | `app/services/integrations.py` | Google Calendar `connect` returns 409 until Google OAuth keys and the sync worker are added. |
| Billing | `app/services/payments/` | Owners only. Starter / Pro / Professional are paid-up months with AI minutes; extra minutes on top; see "Billing" below. The earlier Stripe integration (`app/services/billing.py`, `POST /billing/webhook`, `/billing/portal-session`) is inactive and will be removed once Safepay is tested. |

## Rules enforced by the database

- **Tenant isolation:** child rows reference `(id, business_id)` of their parent, so a row can never point at another business's data.
- **No double booking:** an `EXCLUDE` constraint rejects overlapping non-cancelled appointments for the same staff member.
- **Unique customer phone per business:** checked on the E.164 form (`+923001112233`), which the app derives using `businesses.default_country`.
- **Unique service name per business,** ignoring case and surrounding spaces.
- **No blank names** for businesses, customers, services and staff, and **no negative or NaN prices.**
- **Time zones must be real IANA names** (trigger).
- **Staff must offer the service** when an appointment is created or moved (trigger). Dropping a service later does not affect existing appointments.
- **One open cancellation request per appointment, and one live invitation per staff member:** both enforced with partial unique indexes.
- **A STAFF membership must be linked to a staff row.** An OWNER or RECEPTIONIST *may* also be linked, which makes them bookable.
- **`updated_at` is set by a trigger** on every UPDATE, including raw SQL and bulk updates.
- **Businesses can't be deleted while they have customers, staff, services or appointments.** This is deliberate: account closure must be an explicit purge job, never a side effect.

## Rules for the API layer

The frontend contract is `frontend/src/api/contract.ts` and `frontend/src/types/domain.ts`.

- **Errors:** catch `DBAPIError` and pass it to `app.db.errors.api_error_from_db`. It returns the status and `{code, message, fields}` the frontend expects, e.g. a double booking becomes `409 SLOT_UNAVAILABLE`. `None` means a real server error (500).
- **Response shapes:** build responses with `app.contract`:
  - `money()` turns prices into JSON numbers. Plain Pydantic would send `"1500.00"`.
  - `hhmm()` turns times into `"10:00"`.
  - `text()` returns `""` instead of `null` for fields the frontend types as `string`.
  - `weekly_hours_out()` and `weekly_hours_in()` convert opening hours.
- **FAQs:** `PUT /receptionist` sends the whole list. Use `plan_faq_sync()`: an id the business doesn't own is always inserted as a new row, never used to update.
- **Idempotency:** `POST /appointments` and `/reschedule` store a fingerprint of the request (`request_fingerprint()` in `app/db/idempotency.py`) with the `Idempotency-Key`. A repeat with the same body replays the first result; the same key with a different body or appointment is rejected (422).
- **Clearing a field:** `PATCH` sends `""` to clear an optional field and leaves the field out to keep it. Store `""` as NULL with `nullable_text()`.
- **Session expiry:** return `401` from any endpoint. The frontend then calls `GET /auth/session`, and sends the user to sign in if that is also `401`.
- **Contact details:** `users.email` and `users.phone` are the login. `staff.email` and `staff.phone` are what the business sees. When a linked member edits their profile, update both. A taken email is `409 CONFLICT` via `uq_users_email`.

## Billing

Three monthly plans, each with AI receptionist minutes (prices in paisa in `.env`, set on the server only):

| Plan | Price (default) | AI minutes a month | Setting |
| --- | --- | --- | --- |
| Starter | Rs 6,999 | 300 | `STARTER_AMOUNT_PAISA` |
| Pro | Rs 10,999 | 500 | `PRO_AMOUNT_PAISA` |
| Professional | Rs 19,999 | 1000 | `PROFESSIONAL_AMOUNT_PAISA` |
| Extra minutes | Rs 25 each (30 to 5,000 at a time) | never expire | `EXTRA_MINUTE_PAISA` |

Every new business gets 10 free trial minutes once. Any paid plan unlocks the paid features (services and pricing). A business is on its plan while `subscriptions.current_period_end` plus `BILLING_GRACE_DAYS` (default 3) is in the future, so an unpaid period lapses by itself. `app/services/payments/entitlement.py` is the only code that grants a plan, and it does so only for:

- **a bank transfer the platform admin approved** after finding it on the real bank statement, or
- **a Safepay card payment** confirmed server-side (signed webhook plus re-fetching the payment from Safepay). *Not connected yet: needs a Safepay sandbox account (step B). Until then card checkout answers 503.*

Returning from a payment page never grants anything. Each plan payment adds one calendar month, starting from the current period end if it hasn't passed (paying early stacks; a different plan starts when the current month ends). Every step writes `billing_audit_log` and owners get in-app notifications.

| Route (owner only) | |
| --- | --- |
| `GET /api/billing/subscription` | Plan, paid-until date, method, any transfer under review, AI minutes left |
| `GET /api/billing/plans` | Plans, minutes and prices, and the extra-minute price |
| `GET /api/billing/payments` | Payment history |
| `GET /api/billing/bank-details` | Account details from `BANK_*` and a `VDX-…` reference to quote; 503 until `BANK_ACCOUNT_TITLE` and an IBAN or account number are set |
| `POST /api/billing/bank-transfers` | Owner reports a transfer for a plan month (`purpose: PLAN`, `plan`) or extra minutes (`purpose: MINUTES`, `minutes`), plus `transactionReference`, `paidOn`, `payerName`, `payerBank`; stays `PENDING_REVIEW`. One open transfer per business; a reference can't be reused unless rejected. The amount is never taken from the client. |
| `POST /api/billing/checkout-session` | Safepay card checkout (step B) |

**Reviewing bank transfers** (check each one against the bank statement first; screenshots are not proof):

```powershell
.venv\Scripts\python -m app.cli payments pending
.venv\Scripts\python -m app.cli payments approve <payment-id> --admin "Your name"
.venv\Scripts\python -m app.cli payments reject <payment-id> --admin "Your name" --reason "No matching credit on the statement"
```

Approve and reject show the payment and ask for confirmation (`--yes` skips it in scripts).

**Daily job** (schedule once a day with cron or Windows Task Scheduler; safe to re-run): renewal reminders `RENEWAL_REMINDER_DAYS` before the period ends, records plans that lapsed past grace and tells the owner, and closes card checkouts abandoned for 24 hours.

```powershell
.venv\Scripts\python -m app.cli billing daily
```

### AI minutes

Each call is charged once when it ends, per second: the plan's monthly minutes first, then extra minutes (`app/services/minutes.py`). Calls count in the period they end in. Plan minutes reset each paid month; extra minutes (trial, purchases, admin adjustments in `minute_grants`) never expire. Test calls use minutes like real calls.

- The test-call token carries how long the AI may talk (`allowed_seconds`) and whether it is out of minutes (`message_only`). When minutes run out, mid-call or before it starts, the AI only takes a message and hangs up about a minute later; seconds beyond the balance are recorded as `unbilled_seconds` and never make it negative.
- Owners get an in-app notification when plan minutes drop to 20% and when everything is used up.

```powershell
.venv\Scripts\python -m app.cli minutes show <business-id>
.venv\Scripts\python -m app.cli minutes grant <business-id> 30 --admin "Your name" --reason "Call dropped"   # negative takes minutes back
.venv\Scripts\python -m app.cli usage report --month 2026-12   # minutes, income and estimated AI cost per business
```

### Going live: paying the AI providers

The app can't top up provider credit by itself. Before real salons pay, put each provider account on pay-as-you-go with a card, set a monthly spending alert, and compare their bills with `usage report` (its cost uses `COST_PER_MINUTE_PAISA`, about Rs 9 a minute at list prices):

- **Deepgram** (speech to text): add a card under Billing; new accounts get free credit first.
- **Azure Speech** (voice): the free F0 tier gives 500,000 characters a month (roughly 1,000+ call minutes); switch the resource to Standard S0 when you need more.
- **Google AI Studio** (Gemini): enable billing on the project for the paid tier (much faster replies, no 20-requests-a-day limit).
- **LiveKit Cloud**: the free Build plan covers 1,000 agent minutes a month; move to Ship for more and for more calls at once.

## AI receptionist

A LiveKit Agents worker answers calls: Deepgram (speech to text) → Gemini or OpenAI (language model and tools; `LLM_PROVIDER`, Gemini by default) → Azure Speech or ElevenLabs (voice; `TTS_PROVIDER`, Azure by default, Urdu voice `ur-PK-UzmaNeural`). Its tools are in `app/services/ai_receptionist.py` and reuse the dashboard's booking code, so the AI can't book a slot the database wouldn't allow and only sees its own salon. Everything it does is recorded with source `AI_CALL` and actor `AI`; each conversation is saved in `calls` (transcript, outcome, usage).

Today calls come from the browser: Receptionist page → **Start test call** (`POST /api/receptionist/test-call` creates the call and a LiveKit token limited to that one room; the agent is dispatched with the call id in the signed token). Phone numbers (SIP) come next.

1. Fill in the "AI receptionist" block of `.env` (LiveKit Cloud project keys, Deepgram, Google AI Studio or OpenAI, Azure Speech or ElevenLabs). For Azure: portal.azure.com → Create a resource → Speech → pricing tier Free F0; copy Key 1 and the region into `AZURE_SPEECH_KEY` and `AZURE_SPEECH_REGION`.
2. Run the worker next to the API:

   ```powershell
   .venv\Scripts\python -m voice_agent dev
   ```

3. In the frontend (real API, not mock mode), open Receptionist and start a test call. Test calls work even while the receptionist is switched off, and the bookings they make are real.

The worker follows the receptionist settings: booking/cancellation rules, minimum notice and booking window, "require confirmation" (bookings are created as pending), after-hours mode, and the FAQs. Live call transfer comes with phone numbers; until then "speak to a person" notifies the owners to call back.

## Tests

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests
```

Tests use a separate database: `TEST_DATABASE_URL`, or `DATABASE_URL` with `_test` appended to the name (created and migrated automatically, then emptied at the start of each run). They refuse to run against a database whose name doesn't end in `_test`.

`tests/schema/` checks the database rules themselves (constraints, triggers, error mapping, the frontend contract). Each of those tests runs on one connection that is rolled back afterwards; the parallel-request test commits a business and deletes it at the end.

## Stripe billing (legacy, inactive)

Kept until the Safepay integration is tested, then removed. Leave the `STRIPE_*` settings empty.

1. In the Stripe dashboard (test mode), create a product with a recurring price for Pro and put its `price_...` id in `STRIPE_PRICE_PRO`, plus `STRIPE_SECRET_KEY` (`sk_test_...`), in `backend/.env`.
2. Forward webhooks with the Stripe CLI and copy the `whsec_...` it prints into `STRIPE_WEBHOOK_SECRET`:

   ```sh
   stripe listen --forward-to localhost:8000/api/billing/webhook      --events checkout.session.completed,customer.subscription.created,customer.subscription.updated,customer.subscription.deleted
   ```

3. Run the frontend against the API (`VITE_USE_MOCKS=false`), sign in as an owner, upgrade from Settings and pay with card `4242 4242 4242 4242`.

In production, add the same events to a dashboard webhook endpoint pointing at `https://<api>/api/billing/webhook`, and set `APP_BASE_URL` to the frontend's origin.
