# checkmein-residences — Claude Context

## Identity
This is **checkmein-residences**, a platform for **autonomous access to furnished apartments** (Résidences Salamanca, Nador). 24 apartments, no physical reception desk.

## Pivots from checkmein-hotel (legacy)
- Forked from a hotel check-in product — the `Hotel` → `Residence` rename is **complete** (0 `hotel` refs in app code)
- `checkmein-hotel` repo at `oukily07/checkmein-hotel` is the LEGACY archive
- This repo (`oukily07/checkmein-residences`) is the active project

## Key vocabulary
| Term | Meaning |
|------|---------|
| Residence | Tenant/organization (was "Hotel") |
| Room | Furnished apartment with per-unit config |
| Guest | Traveler who receives booking link |
| Admin | Manager who creates reservations (was "hotel_admin") |
| Staff | Read-only role (was "reception_staff") |
| link_token | Secure URL token sent via WhatsApp (email fallback) — no QR codes |

## Architecture decisions
- **WhatsApp is PRIMARY channel** (Infobip), email is fallback (Resend)
- **No stay dates** per reservation — fixed check-in/out times per apartment
- **One identity document** per booking
- **Access code hidden** until ID verification on client page
- **Link validity** = fixed `RESERVATION_LINK_VALIDITY_DAYS` (7 days)
- **Sliding window** for duplicate detection (not overlapping dates)

## State (as of 2026-07-31)
- ✅ `Hotel` → `Residence` rename **complete** (code + DB; the `residences` table was already named so from 0001, pivot `c47c99f756c9` renamed the constraints)
- ✅ Legacy cleanup: `qrcode.py` model, `checkin_service.py`, `regenerate-qr` endpoint all removed; `qr.py` only keeps `resolve_booking_link`. OCR kept (identity scan is a Salamanca per-apartment feature)
- ✅ Migration `0005` drops orphaned tables (`qr_codes`, `audit_logs`, `reminder_logs`) + `remindertype` enum
- ✅ Pagination + filters on `GET /reservations` (`?page=&per_page=&status=&building=&q=`) + dashboard "Charger plus"
- ✅ Booking detail page `/dashboard/reservations/[id]` (timeline, guest, apartment, identity, delivery) — reachable from dashboard cards
- ✅ Live WebSocket check-in notifications, multi-language emails (fr/en/es/de/ar), Redis pub/sub notification fan-out
- ⏳ **Not done / optional**: checkout-reminder *scheduler* (only the email template exists, no trigger), apartment photos, maintenance mode, calendar view, real booking event log (detail page timeline is derived from status, not logged events)

## Reference files

## Staff roles
- `StaffRole.SUPER_ADMIN` = `"super_admin"`
- `StaffRole.ADMIN` = `"admin"` (was `HOTEL_ADMIN`)
- `StaffRole.STAFF` = `"staff"` (was `RECEPTION_STAFF`)

## Reference files
- `PROJECT_CONTEXT.md` — full project memory
- `backend/app/api/v1/router.py` — API routes
- `backend/app/services/booking_service.py` — booking logic
- `backend/app/services/guest_flow_service.py` — guest flow
- `frontend/app/dashboard/page.tsx` — host dashboard
- `frontend/lib/api.ts` — API client
