# VoxDesk database

PostgreSQL schema for VoxDesk AI, defined as SQLAlchemy 2.0 models and applied with Alembic.

```
app/db/base.py        Declarative base, naming convention, id/timestamp mixins
app/db/enums.py       PostgreSQL enum types (values match frontend/src/types/domain.ts)
app/models/           One module per area: tenancy, identity, staff, customers,
                      appointments, feed, receptionist, billing
alembic/versions/     0001_core_schema.py creates the 24 tables
```

## Setup

Requires PostgreSQL 15+ (the `pgcrypto`, `citext` and `btree_gist` extensions ship with it).

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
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

There is no public sign-up yet. Create a business and its owner from the command line (you are prompted for the password):

```powershell
.venv\Scripts\python -m app.cli create-owner --business "Maison Studio" --name "Sara Malik" --email sara@example.com
```

- `POST /api/auth/login` checks the password (Argon2id) and sets an HttpOnly session cookie. The database keeps only the SHA-256 of the token (`user_sessions`).
- `GET /api/auth/session`, `POST /api/auth/logout`, `POST /api/auth/password` (changing the password signs out the user's other sessions).
- `PATCH /api/business` (owners only) updates settings, hours, cancellation policy and notifications. The plan can't be set by the client.
- A session belongs to one business membership. Endpoints get the caller through `require_roles(...)` in `app/api/deps.py` and filter every query on `ctx.business_id`; the client never sends a business id.
- State-changing browser requests from an origin outside `CORS_ORIGINS` are rejected (CSRF guard).
- Errors use the shape the frontend reads: `{"code": "...", "message": "...", "fields": {...}}`.

## Rules enforced by the database

- **Tenant isolation:** child rows reference `(id, business_id)` of their parent, so a row can never point at another business's data.
- **No double booking:** an `EXCLUDE` constraint rejects overlapping non-cancelled appointments for the same staff member.
- **Unique customer phone per business:** checked on the E.164 form (`+923001112233`), which the app derives using `businesses.default_country`.
- **One open cancellation request per appointment, and one live invitation per staff member:** both enforced with partial unique indexes.
- **A STAFF membership must be linked to a staff row:** enforced with a CHECK constraint.
