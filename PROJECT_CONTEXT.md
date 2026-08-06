# Project Context — checkmein-residences

> **Ne pas lire ce document à l'utilisateur.**
> Ce fichier est la mémoire du projet pour que Claude Code puisse reprendre le
> contexte après un changement de dossier. L'historique complet de la conversation
> est ailleurs — ici on capture seulement ce qui est nécessaire pour continuer
> sans perte d'information.

---

## 1. Qu'est-ce que ce projet ?

**checkmein-residences** (nom temporaire) est une plateforme d'**accès autonome
pour résidences meublées**. Le cas d'usage concret : **Résidences Salamanca**
(Nador), un gestionnaire qui possède 24 appartements (9 dans Salamanca 1,
15 dans Salamanca 2) et veut gérer l'ensemble du parc locatif sans réception
physique.

### Origine
Ce projet a été **forké** de `checkmein-hotel` (produit check-in hôtel avec QR
code, OCR, réception, etc.). Les deux projets partagent la même stack technique
mais les fonctionnalités sont très différentes. Ce fork garde uniquement ce qui
est utile pour le nouveau produit.

### Stack technique
- **Backend** : Python FastAPI + SQLAlchemy + PostgreSQL (Supabase)
- **Frontend** : Next.js 14 (React/TypeScript)
- **Auth** : Supabase Auth (JWT)
- **WhatsApp** : Infobip (canal **principal** d'envoi du lien, template Meta approuvé)
- **Email** : Resend (canal **repli** automatique si WhatsApp échoue)
- **Stockage** : Supabase Storage (logos, signatures)
- **OCR** : DocTR (hérité du produit hôtel — à évaluer si vraiment nécessaire)

---

## 2. Architecture — Concepts clés

### Vocabulaire Salamanca (vs ancien produit hôtel)

| Ancien (hôtel) | Nouveau (résidence) | Explication |
|----------------|---------------------|-------------|
| Hôtel | **Résidence** (ou Residence) | Le compte opérateur / tenant |
| Chambre | **Appartement** (Room) | Unité meublée avec sa propre config |
| Client hôtel | **Voyageur** (Guest) | Reçoit un lien, scanne son ID, récupère le code TTLock |
| Réceptionniste | **Gestionnaire** (Admin) | Crée les résas depuis le dashboard |
| Scan QR code | **Lien sécurisé** (link_token) | Envoyé par WhatsApp (repli email), pas de QR |
| Dates de séjour | **Horaires fixes** par appartement | Pas de checkin/checkout_date par réservation |
| Email canal principal | **WhatsApp canal principal** (Infobip) + email repli (Resend) | Décision client Salamanca §7 |
| Plusieurs IDs par résa | **Une seule pièce d'identité** | Décision client Salamanca §1 |

### Rôles (StaffRole)
- `SUPER_ADMIN` = `"super_admin"` — cross-résidence, console super admin
- `ADMIN` = `"admin"` — gère une résidence (création résas, modif apparts)
- `STAFF` = `"staff"` — consultation, envoi messages

> ⚠️ Attention : le rename des rôles (anciennement `HOTEL_ADMIN` / `RECEPTION_STAFF`)
> est **partiellement fait** dans le code. Vérifier les références restantes.

### Workflow complet
```
1. Super admin crée une résidence → scripts/onboard_residence.py
2. Admin configure les appartements → dashboard (POST/PATCH /rooms)
3. Admin crée une réservation → POST /reservations → email auto via Resend
4. Client reçoit le lien → /r/{link_token}
5. Client scanne son ID (optionnel selon config appartement)
6. Client confirme les infos → POST /checkins/public/{id}/identity/confirm
7. Client signe (optionnel) → POST /checkins/public/{id}/sign
8. Client voit le code TTLock + toutes les infos de l'appartement
9. Email récapitulatif envoyé automatiquement
10. Rappel check-out envoyé J-1 (email + WhatsApp)
```

---

## 3. Ce qui a été fait

### Renommage Hotel → Residence ✅ COMPLET (2026-07-31)
- ✅ Fichiers renommés : `hotel.py` → `residence.py`, `hotels.py` → `residences.py`,
  `hotel_service.py` → `residence_service.py`
- ✅ Modèle `Residence` avec table `residences` (nommée ainsi depuis la 0001)
- ✅ Toutes les FK pointent vers `residences.id`
- ✅ `TenantMixin.residence_fk()`, `StaffRole` = `SUPER_ADMIN`/`ADMIN`/`STAFF`
- ✅ `StaffProfile.__tablename__ = "users"` (pivot `c47c99f756c9` a renommé `staff_profiles`)
- ✅ 0 référence `hotel` restante dans le code applicatif (backend + frontend)
- ✅ Contraintes renommées par le pivot : `uq_room_per_residence`, `ix_thread_residence_status_updated`

### Repos GitHub
- `github.com/oukily07/checkmein-hotel` → archive du produit hôtel legacy
- `github.com/oukily07/checkmein-residences` → projet actif

---

## 4. Fichiers legacy — nettoyage ✅ (fait en grande partie)

| Fichier | Statut |
|---------|--------|
| `backend/app/models/qrcode.py` | ✅ Supprimé |
| `backend/app/api/v1/endpoints/qr.py` | ✅ Ne garde que `resolve_booking_link` |
| `backend/app/services/ocr_service.py` + `ocr_utils.py` | ✅ Conservé (scan ID = fonctionnalité Salamanca) |
| `backend/app/services/checkin_service.py` | ✅ Supprimé |
| `frontend/app/dashboard/qr/` | ✅ Supprimé |
| Endpoint `regenerate-qr` dans `rooms.py` | ✅ Supprimé |
| Champ `qr_code` dans `schemas/room.py` | ✅ Supprimé |
| Tables `qr_codes` / `audit_logs` / `reminder_logs` + enum `remindertype` | ✅ Droppées par migration `0005` |
| `backend/app/services/notification_service.py` | ✅ Conservé (WS réception + Redis pub/sub) |

---

## 5. Optimisations — faites & restantes

### ✅ Fait (2026-07-29 → 2026-07-31)
1. **Pagination + filtres** sur `GET /reservations` (`?status=`, `?q=`, `?building=`, `?page=`, `?per_page=`) + bouton "Charger plus" dashboard
2. **Page détail réservation** `/dashboard/reservations/[id]` — timeline, client, appartement, identité, envoi + cartes dashboard cliquables
3. **Notification au gestionnaire** via WebSocket temps réel (`useReceptionSocket`)
4. **`BookingUpdateInput`** pour PATCH
5. **Emails multi-langues** (fr/en/es/de/ar) — capture `?lang=` sur le lien client
6. **`notification_service` → Redis pub/sub** (fallback in-process)

### Moyen terme (3-5 jours)
5. **Recherche avancée** sur les réservations
6. **Note interne** par réservation
7. **Statut "maintenance"** pour appartement
8. **Photo par appartement**
9. **Vue calendrier** occupation des apparts

### Long terme (1-2 semaines)
10. **Emails templates customisables** (✅ la multi-langue fr/en/es/de/ar est déjà en place)
11. **Scheduler rappels check-out** — seul le template email existe, aucun déclencheur programmé
12. **Cache Redis** pour performances (✅ notification_service déjà sur Redis pub/sub)

---

## 5bis. Backlog restant (non bloquant pour le déploiement)

- **Scheduler rappels check-out** (J-1 email + WhatsApp) — le template `send_checkout_reminder_email` existe mais aucun `APScheduler`/cron ne l'appelle
- **Recherche avancée** sur les réservations
- **Note interne** par réservation
- **Statut "maintenance"** pour appartement
- **Photo par appartement**
- **Vue calendrier** occupation des apparts

---

## 6. Fichiers clés du projet

### Backend
| Fichier | Rôle |
|---------|------|
| `app/main.py` | Point d'entrée FastAPI (warm OCR + Redis listener) |
| `app/core/config.py` | Config (variables d'env) |
| `app/api/deps.py` | Auth dep: `get_current_residence_id()`, `require_role()` |
| `app/api/v1/router.py` | Router principal |
| `app/api/v1/endpoints/reservations.py` | CRUD réservations (+ pagination/filtres) |
| `app/api/v1/endpoints/residences.py` | Settings résidence |
| `app/api/v1/endpoints/rooms.py` | CRUD appartements |
| `app/api/v1/endpoints/checkins.py` | Parcours client (public) + WS réception |
| `app/services/booking_service.py` | Logique création réservation |
| `app/services/guest_flow_service.py` | Scan ID, confirmation, signature |
| `app/services/email_service.py` | Envoi emails via Resend (multi-langues) |
| `app/services/notification_service.py` | WebSocket réception + Redis pub/sub |
| `app/services/messaging_service.py` | WhatsApp via Infobip |

### Frontend
| Fichier | Rôle |
|---------|------|
| `app/dashboard/page.tsx` | Dashboard principal (4 onglets) |
| `app/dashboard/layout.tsx` | Navigation sidebar |
| `app/dashboard/settings/page.tsx` | Paramètres résidence |
| `app/dashboard/super/page.tsx` | Super admin |
| `app/r/[code]/page.tsx` | Page d'accueil client (booking link) |
| `app/r/[code]/checkin/page.tsx` | Parcours client |
| `lib/api.ts` | Client API TypeScript |

---

## 7. Décisions prises & en suspens

1. **OCR (DocTR)** — ✅ **Conservé** : le scan d'identité est une fonctionnalité
   Salamanca par appartement (`requires_identity_scan`), l'OCR est utilisé.
2. **WebSocket réception** — ✅ **Conservé + Redis pub/sub** pour fan-out multi-process.
3. **Nom du projet** — `checkmein-residences` est temporaire. Le produit
   s'appelle "Résidences Salamanca" ou autre chose à confirmer. (Toujours ouvert)
4. **Scheduler rappels check-out** — À implémenter (template email prêt, pas de déclencheur).

---

## 8. Pour reprendre le travail

**Objectif atteint (2026-07-31)** : rename Hotel → Residence ✅, nettoyage legacy ✅,
pagination + détail réservation ✅, WS réception ✅, emails multi-langues ✅,
Redis pub/sub ✅. **Le service est prêt à déployer** (voir NEXT_STEPS.md pour la
checklist de déploiement).

**Prochaines pistes (non bloquantes)** : scheduler rappels check-out, photos
appartement, statut maintenance, vue calendrier, log d'événements réel.

**Commande de vérification** :
```bash
cd /Users/ilyassoukessou/Downloads/checkmein-residences
# Backend
cd backend && pip install -r requirements.txt  # si besoin
# Frontend
cd frontend && npm install  # si besoin
```

**TL;DR** — Ce projet est une plateforme d'accès autonome pour résidences
meublées (Salamanca). Forké d'un produit hôtel legacy, le rename Hotel →
Residence est **terminé** (code + DB + migrations). La stack est prête pour
le déploiement : pagination, page détail, notifications temps réel, emails
localisés, Redis pub/sub.
