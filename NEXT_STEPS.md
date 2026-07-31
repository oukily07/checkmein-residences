# CheckMeIn Résidences — État & checklist de déploiement

> Mise à jour le 2026-07-31 — après finalisation du rename, du cleanup legacy,
> de la pagination, du détail réservation, du WebSocket, des emails multi-langues
> et de Redis pub/sub.

---

## ✅ Tout ce qui est fait (vérifié)

| Domaine | Statut |
|---------|--------|
| Rename `Hotel` → `Residence` (code + DB + migrations) | ✅ 0 réf `hotel` dans le code |
| Cleanup legacy (modèle qrcode, checkin_service, regenerate-qr, qr.py) | ✅ |
| Migration `0005` — drop tables orphelines (`qr_codes`, `audit_logs`, `reminder_logs`) | ✅ |
| Pagination + filtres `GET /reservations` (`page/per_page/status/building/q`) | ✅ |
| Dashboard « Charger plus » (per_page=50, cumul des pages) | ✅ |
| Page détail `/dashboard/reservations/[id]` + cartes cliquables | ✅ |
| WebSocket réception live (bannière check-in) | ✅ |
| Emails multi-langues fr/en/es/de/ar (lien, rappel, confirmation) | ✅ |
| `notification_service` → Redis pub/sub (fallback in-process) | ✅ |
| `BookingUpdateInput` pour PATCH | ✅ |
| Tests backend | ✅ 91 passed |

---

## 🔧 Checklist de déploiement

### 1. Base de données (Supabase Postgres)
```bash
cd backend
alembic upgrade head        # applique 0001 → … → 0005
```
La chaîne est : `0001 → 27fefa → c47c99 (pivot) → 0002 → 0003 → 0004 (language) → 0005 (drop legacy)`.
⚠️ Sur une base déjà migrée avant cette session, vérifier que `0005` s'applique proprement
(les tables `qr_codes`/`audit_logs`/`reminder_logs` peuvent déjà manquer — la migration
droppe ce qui existe).

### 2. Variables d'environnement backend (`.env`)
```
DATABASE_URL=…                 # poolé (pgbouncer OK)
DATABASE_URL_MIGRATIONS=…      # connexion directe (DDL)
SUPABASE_URL=…
SUPABASE_SERVICE_ROLE_KEY=…
SUPABASE_ANON_KEY=…
SUPABASE_JWT_SECRET=…
RESEND_API_KEY=re_…            # canal email principal — REQUIS
INFOBIP_API_KEY=…              # WhatsApp secondaire (optionnel)
FRONTEND_URL=https://…         # base des liens de réservation
REDIS_URL=…                    # optionnel — absent → mode in-process
```

### 3. Démarrage backend
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Au startup : warm OCR (`warm_model`) + listener Redis (si `REDIS_URL` défini).

### 4. Frontend
```bash
cd frontend
npx next build && npx next start
```
`NEXT_PUBLIC_API_URL` doit pointer vers l'API (schéma `wss://` dérivé pour le WS).

### 5. Tests avant mise en prod
```bash
cd backend && python -m pytest tests/ -q   # 91 passed attendus
cd frontend && npx tsc --noEmit            # 0 erreur
```

---

## ⏳ Backlog restant (non bloquant pour le déploiement)

1. **Scheduler rappels check-out** — le template `send_checkout_reminder_email`
   (email_service) est prêt mais aucun APScheduler/cron ne le déclenche. À brancher
   pour l'envoi J-1.
2. **Photos par appartement** (`photo_urls` sur Room + upload Supabase Storage)
3. **Statut « maintenance »** pour appartement (empêche la réservation)
4. **Vue calendrier** de l'occupation des appartements
5. **Log d'événements réel** par réservation (la timeline de la page détail est
   actuellement dérivée du statut, pas d'événements enregistrés)
6. **Recherche avancée** + **note interne** par réservation

---

## Références rapides
- `frontend/lib/receptionSocket.ts` — hook WebSocket réception
- `backend/app/services/email_service.py` — dict `EMAIL_I18N` (5 langues)
- `backend/app/services/notification_service.py` — Redis pub/sub + fallback
- `backend/alembic/versions/0005_drop_legacy_tables.py` — drop tables orphelines
