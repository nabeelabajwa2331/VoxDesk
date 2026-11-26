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

Preview the SQL without a database: `.venv\Scripts\alembic upgrade head --sql`.

## Tests

```powershell
.venv\Scripts\python -m pytest                       # unit tests only
$env:TEST_DATABASE_URL = $env:DATABASE_URL           # a database at `alembic upgrade head`
.venv\Scripts\python -m pytest                       # also runs tests/test_database.py
```

Database tests run inside a transaction that is rolled back. The parallel-request test has to
commit a business, and deletes it at the end. Use a test database, not a live one.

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
- **Idempotency:** `POST /appointments` and `/reschedule` follow the flow in `app/db/idempotency.py`: `claim()` the key **before** the write, in the same transaction. The same key with a different body or appointment is rejected.
- **Clearing a field:** `PATCH` sends `""` to clear an optional field and leaves the field out to keep it. Store `""` as NULL with `nullable_text()`.
- **Session expiry:** return `401` from any endpoint. The frontend then calls `GET /auth/session`, and sends the user to sign in if that is also `401`.
- **Contact details:** `users.email` and `users.phone` are the login. `staff.email` and `staff.phone` are what the business sees. When a linked member edits their profile, update both. A taken email is `409 CONFLICT` via `uq_users_email`.
