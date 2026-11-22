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

Preview the SQL without a database: `.venv\Scripts\alembic upgrade head --sql`.

## Rules enforced by the database

- **Tenant isolation:** child rows reference `(id, business_id)` of their parent, so a row can never point at another business's data.
- **No double booking:** an `EXCLUDE` constraint rejects overlapping non-cancelled appointments for the same staff member.
- **Unique customer phone per business:** checked on the E.164 form (`+923001112233`), which the app derives using `businesses.default_country`.
- **One open cancellation request per appointment, and one live invitation per staff member:** both enforced with partial unique indexes.
- **A STAFF membership must be linked to a staff row:** enforced with a CHECK constraint.
