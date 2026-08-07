# CheckMeIn Résidences — État & checklist de déploiement

> Mise à jour le 2026-08-07 — **WhatsApp vérifié en RÉEL de bout en bout** :
> message reçu sur téléphone (template + bouton URL), 157 tests, fix SDK v6
> poussé (`b9bcbc6`). Bug livraison corrigé : expéditeur SANS le « + » (voir §2).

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
| **WhatsApp = canal principal** (Infobip, template Meta) + repli email Resend | ✅ **VÉRIFIÉ EN RÉEL** (2026-08-07) : message reçu sur téléphone, template + bouton URL. Fix SDK v6 (`models`, destinations oneOf, réponse pydantic) + expéditeur sans « + » |
| Envoi du lien différé en arrière-plan (POST rapide, `delivery_status` posé après) | ✅ |
| **Audit latence** : auth JOIN+cache 30s, `expire_on_commit=False`, FOR UPDATE partagé, `COUNT(*) OVER()`, index composites 0009, GZip ≥500B | ✅ |
| Page welcome `/r/[code]` rendue **serveur** (SSR, HTML complet sans JS) | ✅ |
| Tests backend | ✅ 157 passed |

---

## 🔧 Checklist de déploiement

### 1. Base de données (Supabase Postgres)
```bash
cd backend
alembic upgrade head        # applique 0001 → … → 0009
```
La chaîne est : `0001 → 27fefa → c47c99 (pivot) → 0002 → 0003 → 0004 (language) → 0005 (drop legacy) → 0006 → 0007 → 0008 → 0009 (index perf)`.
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
FRONTEND_URL=https://www.yourhouseishere.com
# ^ DOIT être le domaine enregistré dans le template Meta (le bouton URL pointe
#   vers https://www.yourhouseishere.com/{{1}}) — pas localhost en production.

# WhatsApp (Infobip) = CANAL PRINCIPAL — les 4 variables suivantes SONT REQUISES :
INFOBIP_API_KEY=…              # dashboard Infobip → API key management
INFOBIP_BASE_URL=…             # région, ex. https://xxxx.api.infobip.com
INFOBIP_SENDER_ID=…            # n° WhatsApp Business SANS le « + », ex. 212719933300
#                                # ⚠️ CRITIQUE : avec le « + », Infobip rejette la source
#                                #   (EC_SOURCE_ADDRESS_IS_BLOCKED) et le message n'est JAMAIS
#                                #   livré alors que delivery_status = whatsapp_sent (vérifié 2026-08-07).
INFOBIP_BOOKING_TEMPLATE_NAME=… # nom EXACT du template approuvé Meta
INFOBIP_BOOKING_URL_BUTTON=true # template = BOUTON URL : corps « {{1}} = nom » +
#                                #   bouton « Accéder à mon séjour » = https://www.yourhouseishere.com/{{1}}
#                                #   (le {{1}} du bouton = suffixe r/{token}, distinct du {{1}} du corps)
INFOBIP_BOOKING_TEMPLATE_LANG=fr # langue du template (approuvé QU'EN FRANÇAIS)
INFOBIP_WEBHOOK_SECRET=…       # secret partagé → AUSSI en header X-Webhook-Secret
#                                #   sur les 2 webhooks Infobip (inbound + delivery)

# Email (Resend) = REPLI automatique si WhatsApp échoue — requis par défaut
RESEND_API_KEY=re_…
REDIS_URL=…                    # optionnel — absent → mode in-process
```
> ⚠️ Sans les 4 `INFOBIP_*` requis, `is_whatsapp_configured()` = False → le lien
> part par **email uniquement** (repli). Avec elles, WhatsApp envoie en premier, et
> bascule sur email seulement si Infobip échoue.
>
> **Webhooks à configurer dans le portail Infobip** (Channel → WhatsApp → Settings
> → Webhooks), pour que les réponses/delivery reports du client arrivent dans le
> dashboard hôte :
> - **Inbound** → `https://<api>/api/v1/messaging/webhooks/infobip/inbound`
> - **Delivery** → `https://<api>/api/v1/messaging/webhooks/infobip/delivery`
> - Ajouter le header `X-Webhook-Secret: <INFOBIP_WEBHOOK_SECRET>` sur les DEUX.
>   Sans lui, les webhooks sont refusés en 401 (fail-closed).
>
> 🎯 Template approuvé (intégration faite 2026-08-06) : corps français
> « {{1}}, votre réservation est confirmée. Cliquez sur le bouton ci-dessous… »
> + bouton URL « Accéder à mon séjour » (base `https://www.yourhouseishere.com/{{1}}`).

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
cd backend && python -m pytest tests/ -q   # 157 passed attendus
cd frontend && npx tsc --noEmit            # 0 erreur
```

---

## 👤 Ajouter un hôte / admin à une résidence (vérifié 2026-08-07)

Le mécanisme existe **déjà et est complet** (backend + UI + script) :

1. **UI super admin** : `/dashboard/super` → bouton « Inviter » sur la carte de la
   résidence → email + nom + rôle (`admin` = hôte) → l'invité reçoit l'email
   Supabase, choisit son mot de passe sur `/accept-invite` puis accède au dashboard.
   - Backend : `POST /auth/staff/invite` (super admin uniquement) →
     `staff_service.invite_staff_member` (email d'invitation Supabase + ligne
     `users` avec rôle/residence pré-créée).
2. **CLI** : `python -m scripts.onboard_residence "Résidences Salamanca" host@email.com "Full Name"`
   (réutilise la résidence par nom ou `--residence-id`, ou la crée).
3. **Note produit** : un hôte (`admin`) ne peut PAS inviter de staff — seul le
   super admin. `Résidences Salamanca` (id `b20f0853-…`) a déjà 2 admins de démo.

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
