# HotelCheck Backend

FastAPI + Supabase (Postgres + Storage + Auth) multi-tenant backend.

## Setup

1. Create a Supabase project.
2. `cp .env.example .env`, fill in:
   - `DATABASE_URL` — pooled connection string (Project Settings -> Database -> Connection string -> Transaction pooler, port 6543)
   - `DATABASE_URL_MIGRATIONS` — **direct** connection (same page, port 5432). Alembic must use this one — pgbouncer transaction-mode pooling on the pooled connection breaks `CONCURRENTLY` index builds and `CREATE FUNCTION` + `DO $$` blocks.
   - `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET` — all from Project Settings -> API
3. `python -m venv venv && source venv/bin/activate && pip install -r requirements.txt`
4. `alembic upgrade head` — creates `hotels`, `rooms`, `staff_profiles`, etc.
5. Run `backend/supabase/schema.sql` against the Supabase SQL Editor **one section at a time** (see the comment at the top of the file — this project has hit silent failures pasting multi-statement blocks in one go before). Creates storage buckets, RLS policy, and the `auth.users -> staff_profiles` sync trigger.
6. `uvicorn app.main:app --reload`

## Auth model

HotelCheck no longer issues its own JWTs. The frontend authenticates
directly against Supabase Auth (`supabase.auth.signInWithPassword`) and
sends the resulting access token as a bearer token. The backend only
**verifies** that token (`core/security.py`, using `SUPABASE_JWT_SECRET`)
and looks up a `staff_profiles` row for role/hotel_id — see `api/deps.py`.

New staff accounts are created via `POST /auth/staff/invite` (hotel_admin
only), which calls the Supabase Auth Admin API to send an invite email and
pre-creates the `staff_profiles` row so the account is scoped to the right
hotel/role from the moment it's accepted.

Guests never authenticate — the public check-in routes (`/checkins/public/*`,
`/r/{code}`) are scoped by the QR code itself, not a session.

## Storage

`services/storage_service.py` uploads to Supabase Storage buckets via the
service-role client (`core/supabase_client.py`). Identity documents and
signatures are private buckets — reads go through short-lived signed URLs
(`get_signed_url`), never a public path. Hotel logos are a public bucket
since they're just branding.

## Structure

- `app/models` — SQLAlchemy ORM models. `staff_profile.py` mirrors Supabase's `auth.users` (id matches 1:1) rather than owning credentials itself.
- `app/schemas` — Pydantic request/response schemas
- `app/services` — business logic, one service per domain
- `app/api/v1/endpoints` — FastAPI routers, thin — call services, don't contain logic
- `app/core` — config, Supabase JWT verification, shared Supabase admin client
- `supabase/schema.sql` — everything Alembic can't manage: buckets, RLS, the signup trigger

## Next steps to wire up for real

1. Swap the in-memory OCR stub in `services/ocr_service.py` for DocTR (see docstring)
2. Add WebSocket JWT verification (currently accepts any connection — see `api/v1/endpoints/checkins.py`)
3. Denormalize staff email onto `staff_profiles` (or fetch via Admin API) if the Staff dashboard page needs to display it — Supabase Auth owns email, we don't store it locally right now
