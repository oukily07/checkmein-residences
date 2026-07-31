# Dashboard build prompt — host-facing app for Salamanca Residences

This is written as a single prompt block your AI builder can consume
directly. It assumes the backend/API described in
`RENTAL_CLIENT_ADAPTATION.md` and `CLIENT_DECISIONS.md` already exists —
this covers **only the host-facing dashboard**, not the guest-facing
page, not the backend.

---

## Context to give the builder

You are building the host-facing web dashboard for **CheckMeIn Résidences**,
a self-service check-in tool for a short-term-rental operator running two
furnished-apartment residences (Salamanca 1: 9 units, Salamanca 2: 15
units) booked via Airbnb/Booking.com, with zero on-site staff. The single
host using this dashboard needs to onboard a new guest — pick the
apartment, paste in a TTLock access code, enter the guest's name/phone/
email, and send — in **under 30 seconds**. Everything else (wifi,
address, house rules, arrival instructions) is pre-configured per
apartment and never retyped. This is a one-person operation: **no team
management, no roles, no permissions UI** — build for a single
authenticated user.

---

## Design system

Match the existing sister product's visual language exactly — warm,
boutique-hospitality, not generic SaaS:

- **Background:** warm ivory/off-white, approx `#F7F4EE` — not pure
  white. Cards sit on this in pure white (`#FFFFFF`) with a soft, low
  elevation shadow (`shadow-sm`/`shadow-md` equivalent, no heavy drop
  shadows) and large rounded corners (`rounded-2xl`, ~16–20px radius).
- **Typography:** a serif display font (Playfair Display, Lora, or
  Cormorant — pick one, use consistently) for page titles and the
  wordmark ("CheckMeIn Résidences" in the top nav, italicized or
  small-caps styling optional). Body text, labels, buttons, and form
  inputs use a clean sans-serif (Inter or system font stack). This
  serif/sans pairing is the core of the brand's "quiet luxury" feel —
  don't substitute a single font family for both.
- **Color for actions:** primary buttons are solid near-black/dark navy
  (`#0F172A`-ish) pill-shaped (`rounded-full`), white text, no gradients,
  no shadows on the button itself. Secondary buttons are white with a
  thin border, same pill shape. Destructive actions (cancel/delete) use
  red text/border, not a filled red button — keep it understated.
- **Status/identity badges:** small rounded-square or pill badges with a
  muted background (light grey/lavender-grey, e.g. `#EEF0F5`) and dark
  navy bold text — used for apartment numbers, residence tags, and
  booking status indicators.
- **Top nav:** a slim header bar, hamburger menu icon top-left, wordmark
  centered, nothing top-right except the current-residence indicator (see
  below). No dense top nav with many links — navigation lives in the
  hamburger/side drawer.
- **Spacing:** generous whitespace, single-column content max-width
  (~700–800px) centered on the page for forms and settings, wider
  (full-bleed grid) only for card grids like the apartment list.
- **Tone of copy:** French, calm and plain — "Envoyer", "Créer",
  "Modifier", "Annuler" — no exclamation-heavy marketing tone inside the
  working dashboard (save that register for the guest-facing page, not
  the tool the host uses daily).

---

## Information architecture

```
Login (single user, email + password)
  └── Residence switcher (landing screen after login)
        ├── Salamanca 1  ─┐
        └── Salamanca 2  ─┴─→ scoped dashboard for the selected residence:
              ├── Nouveau client   (default/landing page within a residence)
              ├── Réservations     (bookings list)
              ├── Appartements     (apartment management)
              └── Paramètres       (account-level, not residence-level)
```

**Critical constraint from the client:** once a residence is selected,
every list/picker inside that context (apartment picker, apartment list,
bookings list) shows **only that residence's apartments** — nothing from
the other residence leaks in. The residence switcher must be reachable
from anywhere (top nav or hamburger drawer), not just at login.

---

## Page 1 — Login

Single form: email, password, "Se connecter" button. No "create account"
/ "invite team member" flow anywhere in this dashboard — that's out of
scope per the client's decision (one host, no team). Keep it as close to
the existing sister product's login screen as possible (same card style,
same centered layout) but drop any team-related copy.

---

## Page 2 — Residence switcher

Shown immediately after login (and reachable afterward via the nav).
Two large cards, one per residence, each showing:
- Residence name ("Salamanca 1")
- Apartment count (e.g. "9 appartements")
- A single click/tap enters that residence's scoped dashboard, landing on
  **Nouveau client** (not the apartment list — the booking flow is the
  primary daily task, put it first).

Build this to read residences dynamically from the API (`GET
/residences`), not hardcoded — the client could add a third residence
later without a redeploy.

---

## Page 3 — Nouveau client (the core screen, get this right first)

This is the screen the host uses dozens of times a day. Every field and
interaction here is scoped to hit the 30-second target.

**Layout:** single centered card, one column, in this order:

1. **Apartment picker** — searchable/filterable select (not a long plain
   dropdown; 9–15 items is small but should still be type-to-filter),
   scoped to the current residence only. Show apartment number/name and
   nothing else in the list (full details live on the Apartments page,
   not needed here).
2. **Code d'accès** — plain text input. Placeholder text should hint
   "Code généré dans TTLock" since the host is copying this from another
   app, not generating it here.
3. **Nom du client** — text input, required.
4. **Téléphone** — tel input, required, ideally with a country-code
   affordance (default +212 for Morocco, but don't hard-restrict to one
   country — Airbnb guests are often international).
5. **Email** — email input, **required** (not optional) — this is the
   fallback delivery channel if WhatsApp fails, so it must always be
   collected.
6. **"Envoyer" button** — primary, full-width, disabled until all
   required fields are valid. On click: `POST /bookings`, show a loading
   state on the button itself (not a full-page spinner — keep the form
   visible), then transition to a success state in place, not a redirect.

**Success state (same page, replaces the form):**
- Confirmation message ("Lien envoyé à {guest_name}")
- The generated guest link shown with a "Copier" button (host may need
  to manually forward it if something goes wrong)
- A visible delivery status indicator that updates once the backend
  confirms: "Envoyé par WhatsApp" / "Envoyé par email (WhatsApp a
  échoué)" / "En cours d'envoi..." — poll or use whatever real-time
  mechanism the backend exposes (reuse the WebSocket pattern from the
  sister product if the backend supports it here; otherwise poll `GET
  /bookings/{id}` every few seconds until a terminal delivery state)
- A "Nouvelle réservation" button to reset the form and start over
  immediately — the host is doing this repeatedly, don't force a
  navigation round-trip back to this page each time

**Validation/error states:** if `POST /bookings` fails, show the error
inline above the button, keep the form's filled values intact (never
clear a host's typed input on failure — re-typing an access code and
phone number because of a transient network error is exactly the kind of
friction this whole product exists to eliminate).

---

## Page 4 — Réservations (bookings list)

Scoped to the current residence. Table or card-list (table is fine here,
this is a management/scanning view, not a showcase):

**Columns/fields per row:**
- Apartment (number/name)
- Guest name
- Phone / email (both, small text)
- **Status badge**: "Lien envoyé" / "Échec d'envoi" / "Identité vérifiée"
  / "Terminé" — color-code subtly (muted, not traffic-light garish;
  e.g. neutral grey for sent, muted amber for failed, muted green for
  complete)
- **Delivery channel indicator**: small icon or label showing whether
  WhatsApp or email actually delivered it (per the Resend fallback
  logic) — this is the host's only visibility into whether the guest
  actually got their link, make it genuinely visible, not buried in a
  detail view
- Created date/time (relative, e.g. "il y a 2h")

**Row actions** (menu or inline icon buttons):
- **Renvoyer** — re-trigger delivery on the same link, don't create a
  new booking
- **Modifier** — edit guest name/phone/email/access code, only while the
  booking hasn't been completed yet (disable/hide this action once
  status is "Terminé")
- **Annuler** — invalidate the link (confirm before executing — this is
  destructive, follow the same confirm-before-destructive-action pattern
  used elsewhere in the product)
- **Copier le lien**

**Empty state:** if no bookings exist yet for this residence, show a
friendly empty state pointing at "Nouveau client," not just a blank
table.

**Filtering:** a simple status filter (All / Sent / Failed / Completed)
is worth including given the host will accumulate many bookings over
time; not essential for a first version but cheap to add if time allows.

---

## Page 5 — Appartements

List view scoped to the current residence, card grid (reuse the visual
pattern of the sister product's room cards — badge with the apartment
number, name, quick actions).

**Each card shows:** apartment number/name, and a "Modifier" action.
**"+ Ajouter un appartement"** creates a new one, already scoped to the
current residence (no need to re-select the residence in the creation
form — it's implicit from context).

**The apartment edit/create form is the rich one** — this is where all
the "configured once" information lives, per the client's brief. Fields,
grouped into clear sections (mirror the sister product's settings-page
card-per-section pattern):

- **Identification:** apartment number/name
- **Localisation:** address (text), GPS coordinates (lat/lng inputs —
  if feasible, an embedded map preview or "Choisir sur la carte" picker
  is a nice-to-have, plain lat/lng number inputs are the acceptable
  minimum), parking info (free text)
- **WiFi:** network name, password
- **Accès:** check-in time, check-out time (simple time pickers, fixed
  daily hours, no date range — confirmed out of scope), and a toggle for
  when the access code is revealed to the guest — default to **"après
  le scan d'identité,"** with an option to override to "immédiatement"
  per apartment if the host ever needs an exception
- **Règles et guides:** house rules (long text), arrival guide (long
  text — how to physically get in, find the entrance, etc.),
  residence guide (long text — how things work once inside: appliances,
  trash, checkout process)
- **Contacts utiles:** free text (name/phone pairs — plain multi-line
  text is fine for v1, don't build a structured repeatable field group
  unless it's trivial)
- **Vérification d'identité:** a toggle "Scan de pièce d'identité requis"
  — default **on** (the client confirmed this is necessary), but keep it
  as a per-apartment toggle rather than hardcoding, since it's cheap to
  expose and the client may want an exception later

**Save button** at the bottom, standard form validation (required fields
clearly marked), success toast on save.

---

## Page 6 — Paramètres

Deliberately minimal — this is account-level, not residence-level:
- Account/business name
- Logo upload
- A small section for **guest-page language options** — the client
  wants to keep the dynamic i18n system from the sister product, with an
  optional manual switcher. If the backend exposes a way to
  enable/disable specific languages on the guest page, expose that here
  as a simple multi-select; if not, this section can just be a note/
  placeholder for now — don't invent backend capability that doesn't
  exist.

**Explicitly do not build:** a "Team" or "Inviter un membre" page. The
sister product has one; this one deliberately doesn't, per the client's
decision that it's a single-host operation.

---

## Cross-cutting requirements

- **Mobile-responsive.** The host may well be doing "Nouveau client" from
  their phone while physically not at a desk — this isn't optional
  polish, treat the Nouveau client page's mobile layout as first-class,
  not an afterthought.
- **Loading states everywhere data is fetched** — skeleton cards/rows,
  not blank screens or unstyled "Loading..." text.
- **Error handling on every mutation** (create/edit/cancel/resend
  booking, save apartment) — inline error messages, never a silently
  failed action with no feedback. This was a real bug class caught in the
  sister product's earlier review (actions that fail silently with the
  UI stuck in a loading state) — don't repeat it here.
- **Residence scoping is enforced by the backend, not just hidden in the
  UI** — the frontend should never rely on simply not-rendering another
  residence's data as its only protection; it's fetching from
  residence-scoped API endpoints/query params, and the backend is the
  actual authority. (Flag to the backend agent if any endpoint here
  doesn't already accept/enforce a `residence_id` scope.)

---

## Explicitly out of scope for this dashboard build

- Team management / role-based permissions (§8 of client decisions)
- Booking calendar / date-range picker (§3 of client decisions — fixed
  hours only)
- Multi-guest-per-booking ID upload (§1 — one scan per booking)
- Anything related to the guest-facing page itself — this prompt covers
  the host dashboard only
