# CheckMeIn Résidences — code audit

Reviewed the actual `checkmein-residences.zip` against
`RENTAL_CLIENT_ADAPTATION.md` and `CLIENT_DECISIONS.md`. Overall: the
core booking engine (`booking_service.py`) is genuinely well-built —
sensible conflict detection, correct N+1 fixes, clean error types. The
issues below are real and specific, not nitpicks. Ordered by how likely
each one is to cause a visible problem at launch.

---

## 🔴 Critical

### 1. Two apartment settings default to the opposite of what the client decided

`backend/app/models/room.py`:

```python
requires_signature: Mapped[bool] = mapped_column(Boolean, default=False)
access_code_reveal_mode: Mapped[str] = mapped_column(String(20), default="immediate")
```

The client's confirmed answers (`CLIENT_DECISIONS.md` §2 and §5):
signature is **required**, access code is revealed **after** the ID
scan, not immediately. These defaults are the opposite of both. The
docstring on `requires_signature` even says *"À confirmer avec le
client — laissé en False par défaut en attendant sa réponse"* — the
answer came back, the code wasn't updated to match.

**Real consequence:** any apartment created without explicitly setting
these two fields will silently accept the wrong behavior — guests could
see their access code immediately (confirmed in `qr.py`'s
`resolve_booking_link`, which correctly *reads* `access_code_reveal_mode`
but inherits whatever the row defaulted to), and no signature step would
be enforced. This is the kind of bug that doesn't throw an error or crash
anything — it just quietly does the wrong thing for every apartment until
someone notices a guest saw a code they shouldn't have.

**Fix:** flip both defaults — `requires_signature=True`,
`access_code_reveal_mode="after_identity"`. Then check whatever apartment
records already exist in the dev/staging DB and update them too; a
migration default change doesn't retroactively fix existing rows.

---

### 2. Old hotel-product endpoints are still live, not removed

Three separate leftover routes from the original hotel product are still
mounted and reachable, alongside the new booking-centric ones:

- `POST /checkins/public/{code}/start` (`checkins.py`) — the old
  guest-initiated, QR-scan-triggered check-in start. Nothing in the new
  business model has a guest starting anything themselves; the host
  always initiates via `POST /reservations`.
- `GET /r/{code}` (`qr.py`, `resolve_room_code`) — the old QR-code
  resolver, sitting right next to the new `GET /r/{code}/booking` that
  actually does the job now.
- The QR-code generation flow behind it (`room_service.resolve_qr_code`,
  and presumably `rooms.py`'s regenerate-QR endpoint — worth checking
  that one specifically, wasn't fully reviewed here).

**Why this matters beyond tidiness:** these aren't just unused code —
they're live, unauthenticated, publicly reachable endpoints that create
data through a path that was never updated for the new business rules
(no access code requirement, no guest name/email requirement, no
duplicate-booking check, no email send). Anyone who guesses/finds a
QR-style code — however unlikely, since nothing currently generates one
in this business — hits an endpoint answering to a fork that no longer
matches how the product actually works. This is exactly the kind of
thing that gets rediscovered mid-way through some future feature and
causes real confusion about which flow is "the real one."

**Fix:** delete `checkins.py`'s `/public/{code}/start` and `qr.py`'s
`resolve_room_code` (and the `QRCode` model/`room_service.resolve_qr_code`
if unused elsewhere), unless there's a reason to keep them that isn't
visible from the code alone — if so, at minimum gate them off (feature
flag or remove from the router) rather than leaving them silently
reachable.

---

## 🟠 High

### 3. Guest's full name gets stuffed entirely into `first_name`

`booking_service.create_booking`:

```python
first_name=payload.guest_name,  # rempli par l'hôte, personnalise l'email
```

The host types a full name ("Jean Dupont") into one field
(`BookingCreateInput.guest_name`), and it's stored whole in
`Guest.first_name`, leaving `last_name` empty. But
`BookingListOut`/`BookingDetailOut` expose `guest_first_name` and
`guest_last_name` as **separate** fields — meaning the dashboard's
bookings list will show a full name jammed into the first-name slot and
a blank last name, for every booking, until (if) the guest later
completes the ID scan and OCR re-splits the name from the document. This
will be visible on literally the first booking created after launch.

**Fix:** either split `guest_name` into first/last at creation time
(simple `.rsplit(" ", 1)` with a sane fallback for single-word names), or
add a dedicated `Guest.full_name` / `CheckIn`-level field instead of
overloading `first_name`, and have the dashboard display that field
directly for pre-ID-scan bookings.

### 4. "Salamanca 1" / "Salamanca 2" are hardcoded on the frontend, not fetched

`frontend/app/dashboard/page.tsx`:

```ts
const RESIDENCES = [
  { name: "Salamanca 1", apartmentCount: 9 },
  { name: "Salamanca 2", apartmentCount: 15 },
] as const;
```

This matches a deeper backend issue: there's no real `Residence`-per-
building entity — "Salamanca 1/2" only exists as a free-text
`Room.building_name` string (filterable via `?building=` on
`GET /reservations`, per `reservations.py`). The frontend papers over
this by hardcoding the two names and counts as a constant.

**Consequence:** apartment counts are just wrong the moment a unit is
added/removed (still says "9" and "15" forever), and if anyone ever
creates a `Room` with a typo'd `building_name` ("Salamanca1" without the
space, extra whitespace, etc.), it silently vanishes from both filtered
views with no error anywhere — nothing enforces that
`building_name` matches one of the two expected values.

**Fix:** at minimum, add a small `GET /rooms/buildings` (or similar)
endpoint that returns `SELECT DISTINCT building_name` for the current
residence, and have the frontend fetch that instead of hardcoding it.
Better (matches `CLIENT_DECISIONS.md` §4 as originally resolved): a real
lightweight `Building` table with a proper FK from `Room`, so a typo is a
foreign-key error at creation time instead of a silent data-loss bug
later.

### 5. Email is now a single point of failure with no automatic retry

`booking_service._send_booking_link_email` catches any exception, marks
the booking `LINK_FAILED`, and stops — no retry, no fallback channel. The
original plan had WhatsApp as a fallback for email failures (or vice
versa); this build made email the sole channel (a reasonable call per
`CLIENT_DECISIONS.md` §7, which was genuinely ambiguous about which
channel is primary vs fallback — worth explicitly confirming with the
client that email-only, no WhatsApp at all, is really what they want,
since it wasn't unambiguous in their answer). Given it's the only
channel now, a transient Resend hiccup (rate limit, momentary outage)
silently strands a booking in `LINK_FAILED` with nothing automatic
recovering it — the host has to notice and manually hit "Renvoyer."

**Fix:** at minimum, a simple retry-once-after-a-few-seconds on
transient errors before giving up. Longer term, worth deciding whether
WhatsApp should actually be a fallback rather than fully retired —
confirm with the client rather than assuming the current implementation
guessed right.

Also worth checking: `messaging_service` (WhatsApp) is still imported in
`booking_service.py` but never called — either dead import (remove it,
it's confusing to a future reader) or a sign the WhatsApp path was meant
to be wired in and wasn't finished.

---

## 🟡 Medium

### 6. Leftover reminder infrastructure for a business with no meals or gym

`reminder_log.py`'s `ReminderType` enum still has
`BREAKFAST/LUNCH/DINNER/GYM`, and a whole migration
(`27fefa96ca35_add_gym_reminder_type.py`) exists to add `GYM` to it. This
client has no restaurant, no breakfast service, no gym (`Comprendre
notre client.pdf`: explicitly "Non" on all of these). This is dead
weight carried over from the hotel product and, based on the migration
name, actively extended rather than pruned.

**Fix:** drop `ReminderLog`/`reminder_service.py`/`apscheduler` from this
fork entirely, per `RENTAL_CLIENT_ADAPTATION.md` §4 ("drop entirely").
Low urgency (it's inert, not wired to anything active), but worth
cleaning up before it causes confusion or — worse — someone activates a
scheduler that sends a "your breakfast is ready" message to a guest in
an apartment with no breakfast service.

### 7. `page.tsx.bak` committed alongside the real file, and a 1,834-line single-file dashboard

`frontend/app/dashboard/page.tsx.bak` sitting next to the real
`page.tsx` — a stray backup file in the repo, easy to accidentally edit
the wrong one or ship confusion for the next person touching this code.
Separately, `page.tsx` itself is 1,834 lines handling every dashboard
view (`nouveau-client`/`reservations`/`appartements`/`parametres`) as
client-side tab state in one file, rather than separate route files or
extracted components.

**Fix:** delete the `.bak` file. Split `page.tsx` into per-view
components (doesn't need separate Next.js routes if the single-page-tab
pattern is intentional, but each view's ~400+ lines should be its own
component file for maintainability).

### 8. Orphaned `/dashboard/staff` page

`frontend/app/dashboard/staff/page.tsx` still exists (133 lines) but
isn't in `NAV_ITEMS` in `page.tsx` — matches the client's decision (§8,
single host, no team management needed) in spirit, but the page itself
is still there, unlinked, presumably still reachable by direct URL.

**Fix:** delete the route entirely rather than leaving it reachable-but-
unlinked — an unlinked page is still live, and "invite team member" UI
reachable by anyone who guesses the URL isn't harmless if the backend
endpoint behind it still works.

---

## 🟢 Worth double-checking, not confirmed as bugs

- **`StaffRole.ADMIN` required on all `/reservations` write endpoints** —
  confirm the single host's account is actually seeded/invited with
  `ADMIN`, not `STAFF`. If it's ever created with the wrong role, the one
  person using this product is locked out of the core "Nouveau client"
  flow on day one.
- **`RESEND_API_KEY` is optional in config** (`None` default) — not a
  bug (it fails gracefully into `LINK_FAILED` per finding #5 above rather
  than crashing), but worth a deploy-checklist line item since a missing
  key means *every* booking silently fails to send with no obvious error
  to anyone until the host checks the dashboard.
- **`rooms.py`** wasn't fully reviewed in this pass — given the QR
  leftovers found in `qr.py` and `checkins.py`, worth checking whether
  `rooms.py` still has a QR-regeneration endpoint that no longer makes
  sense either.

---

## What's genuinely solid — no action needed

- `has_conflicting_booking`'s sliding-window approach to preventing
  double-bookings on a system with no check-in/check-out dates is a
  thoughtful solution to a real constraint (`CLIENT_DECISIONS.md` §3)
- N+1 query fix already applied in `list_reservations` (bulk-loads
  Room/Guest instead of per-row queries)
- Clean exception-type-per-failure-mode pattern throughout
  `booking_service.py` (`DuplicateBookingError`,
  `BookingNotFoundError`, etc.) makes the endpoint error handling
  straightforward and correct
- The access-code reveal gating logic in `qr.py`'s
  `resolve_booking_link` correctly reads the per-apartment flag and
  withholds sensitive fields server-side (not just hidden client-side) —
  the *logic* is right, it's only the *default value* that's wrong
  (finding #1)
- No leaked credentials in this zip — clean on that front
