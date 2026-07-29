# HotelCheck

Scaffold for the AI-powered hotel digital check-in platform, built against
Supabase (Postgres + Storage + Auth).

- `backend/` — FastAPI + SQLAlchemy, verifies Supabase Auth tokens, uses Supabase Storage
- `frontend/` — Next.js (App Router) + TypeScript + Tailwind + Supabase Auth (browser client + middleware guard)

Setup order: create a Supabase project → backend `.env` → `alembic upgrade
head` → run `backend/supabase/schema.sql` (buckets, RLS, signup trigger) →
create your first hotel_admin manually in the Supabase table editor →
frontend `.env.local` → log in. Full detail in each folder's README.

## What's actually wired up vs stubbed

**Wired (runs end to end against a real Supabase project once env vars are set):**
- Supabase Auth: staff log in via `supabase-js` on the frontend, backend verifies the JWT and looks up role/hotel via `staff_profiles`
- Staff invites (`POST /auth/staff/invite`) via Supabase Auth Admin API
- Supabase Storage for identity documents, signatures (private, signed URLs), hotel logos (public)
- Multi-tenant isolation via `get_current_hotel_id`
- Rooms + permanent QR code generation/regeneration
- Full guest check-in flow: start → identity upload → confirm → sign → complete
- Dashboard auth guard (`middleware.ts`, redirects to `/login` without a session)

**Stubbed — real logic needs to be dropped in:**
- `services/ocr_service.py` — returns empty fields; swap in real DocTR call (docstring shows exactly how)
- `services/notification_service.py` — WebSocket connection registry exists; the actual broadcast on check-in completion is a TODO, and the WS handshake doesn't verify the JWT yet
- Frontend dashboard pages (`Rooms`, `Guests`, `QR Codes`, `Check-Ins`, `Settings`) mostly still UI shells — `Staff` is wired to the real invite flow, the guest-facing QR flow (`/r/[code]/...`) is the fully built-out part since that's the core product loop
