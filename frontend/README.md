# CheckMeIn Frontend

Next.js (App Router) + TypeScript + Tailwind + Supabase Auth.

## Setup

```bash
npm install
cp .env.local.example .env.local
# fill NEXT_PUBLIC_SUPABASE_URL + NEXT_PUBLIC_SUPABASE_ANON_KEY from the same
# Supabase project as the backend, and NEXT_PUBLIC_API_URL pointing at it
npm run dev
```

You'll need at least one staff account to log into `/dashboard` — either
invite one via `POST /auth/staff/invite` from an existing hotel_admin, or
for the very first account, create a user directly in the Supabase
dashboard (Authentication -> Users -> Invite) and manually set its
`staff_profiles.role` to `hotel_admin` in the table editor, since the
invite endpoint itself requires an existing hotel_admin to call it.

## Structure

- `app/r/[code]/` — the guest QR flow: welcome → registration → identity → signature → done. Public, no auth — resolved server-side against `/api/v1/r/{code}`.
- `app/login/` — staff login via Supabase Auth (`supabase.auth.signInWithPassword`)
- `app/dashboard/` — hotel admin / reception, gated by `middleware.ts` (redirects to `/login` if no Supabase session)
- `lib/supabase.ts` — browser Supabase client (anon key only, safe to expose)
- `lib/api.ts` — typed fetch wrapper for the FastAPI backend; attaches the Supabase session token automatically on authenticated calls
- `middleware.ts` — the actual auth guard on `/dashboard/*`

## Not wired up yet

- Role-based UI (e.g. hiding "Staff" nav item from reception_staff) — middleware only checks "logged in", not role; the backend enforces role via `require_role()` regardless, so this is a UX nicety, not a security gap
- shadcn/ui isn't installed as components — run `npx shadcn@latest init` when building out the dashboard tables/forms
- `@zxing/browser` in-app camera scanning is optional — the primary flow assumes the guest's phone camera app scans the printed QR directly
