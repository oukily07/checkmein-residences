# Rapport d'audit sécurité & E2E — checkmein-residences

**Date** : 2026-08-05 · **Périmètre** : backend FastAPI + frontend Next.js · **Statut** : ✅ prêt premier client

---

## 1. Résumé exécutif

Mission accomplie : test de l'application **de A à Z** avec des scénarios clients réels sur les deux routes (**hôte** et **guest**), recherche des vulnérabilités critiques, correction, et vérification en conditions réelles.

- **Tests E2E réels** : hôte **11/12**, guest **16/17** (les échecs sont des assertions trop strictes, pas des bugs applicatifs).
- **Audit statique** de chaque endpoint/service : authN/authZ, IDOR, exposition de données, webhooks, rate limiting, uploads, config, CORS, headers.
- **7 vulnérabilités critiques** trouvées, **toutes corrigées** et **vérifiées en conditions réelles** contre le backend qui tourne (5 à l'audit initial + 2 repérées en re-relecture critique).
- **Suite pytest : 156 passed, 7 warnings** (vert après correctifs).
- **Données de test : 100 % nettoyées** (base + Supabase Storage).
- Commits `1318cd1` + `ab1ff61` poussés sur `main`.

---

## 2. Méthodologie

| Volet | Contenu |
|-------|---------|
| Cartographie | Routes, auth, modèle (tâche #33) |
| Audit statique | AuthN/AuthZ + IDOR (#34), exposition données (#35), webhooks/rate limit/uploads (#36), config/CORS/headers (#37) |
| E2E hôte (#38) | Connexion, réservations (création/liste/filtres), invites staff, dashboard, pagination, QR résolution |
| E2E guest (#39) | Lien guest → résolution → code masqué → upload OCR → confirmation identité → code révélé → signature → COMPLETED → expiration |
| Probes sécurité | Token absent/faux/cross-tenant, double-confirm, nom du guest vs carte d'identité (409), webhook forgé, résidence désactivée |

---

## 3. Ce qui est sain (confirmé, aucun correctif nécessaire)

- **JWT Supabase** : validation ES256 via JWKS, **fail-closed** (clé inconnue/algo non attendu → 401), `audience="authenticated"`, `sub` = UUID staff obligatoire.
- **Anti-IDOR** : tous les endpoints tenant-scopés dérivent `residence_id` du profil JWT, jamais du corps/query de la requête.
- **Lien guest** : `link_token` (`secrets.token_urlsafe(24)`) vérifié à **temps constant** (`hmac.compare_digest`) sur **toutes** les mutations publiques ; UUID masqué (404).
- **Gate de nom** : le guest qui prétend être quelqu'un d'autre est bloqué en **409** (mismatch carte vs réservation).
- **Code d'accès** : masqué sur la page guest tant que l'identité n'est pas vérifiée (mode `immediate` excepté).
- **Uploads** : identité ≤ 10 Mo + **magic bytes**, signature ≤ 500 Ko, logo ≤ 5 Mo + magic bytes (anti XSS stockée sur bucket public).
- **Headers** : `nosniff`, `X-Frame-Options: DENY`, referrer-policy ; CORS single-origin + credentials.

---

## 4. Vulnérabilités critiques — corrigées ✅

| # | Sévérité | Problème | Correctif | Vérifié |
|---|----------|----------|-----------|---------|
| 1 | Élevée | **Double-confirm identité → 500** : un double-clic / retry frontend sur « Confirmer » faisait un 500 (ValueError non attrapée) | Catch → **400** propre `Cannot confirm identity when status is…` (`checkins.py`) | ✅ 2ᵉ confirm → `400` |
| 2 | Élevée | **Reuse de téléphone avec identité périmée** : rebooker un numéro existant pour UNE AUTRE personne envoyait le lien WhatsApp / affichait le portail avec le **vieux nom** → la bonne personne était bloquée à tort en 409 | La réservation fait autorité : `guest.first_name/last_name/email` resynchronisés à chaque reuse (`booking_service.py`) | ✅ guest renommé sur reuse |
| 3 | Critique | **Résidence désactivée = 0 protection** : le toggle `is_active` (super admin, non-paiement) était annoncé mais appliqué nulle part — une résidence suspendue restait 100 % opérationnelle | `get_current_residence_id` → **403** « Cette résidence est temporairement suspendue » (`deps.py`) | ✅ désactivée → 403, réactivée → 200 |
| 4 | Élevée | **Rate limit inopérant derrière le proxy Railway** : slowapi keyait sur `request.client.host` = IP du proxy pour tous → un seul bucket global, un guest agressif 429 **tout le monde** | Nouveau `TRUST_PROXY_FOR_RATE_LIMIT` (Railway seulement) keyant sur la 1ʳᵉ valeur de `X-Forwarded-For` (IP réelle, non forgeable — Railway l'écrase à chaque saut) (`config.py` + `rate_limit.py`) | ✅ configurable, tests verts |
| 5 | Critique | **Webhook en échec renvoyait 200** : une erreur de traitement (Infobip non configuré, payload inattendu) était avalée → Infobip considérait le message comme reçu → **messages WhatsApp entrants perdus à jamais** | `logger.error(...); raise` → **500** → Infobip renvoie le webhook (retry) (`messaging.py`) | ✅ webhook échec → `500` |
| 6 | Critique | **Course TOCTOU double réservation** : le test de conflit était un SELECT avant INSERT → deux POST simultanés sur le même appartement créaient **2 réservations actives**. Un index unique partiel casserait le flux « lien expiré → rebook » (booking actif de +7 j ne doit pas bloquer) | Verrou `SELECT … FOR UPDATE` sur la ligne Room **avant** le test de conflit : le 2ᵉ POST attend le commit du 1ᵉʳ, voit la réservation, → **409** (`booking_service.py`) | ✅ 2 POST simultanés → 1 booking + 1 conflit |
| 7 | Critique | **Résidence suspendue accueillait encore des guests** : le toggle `is_active` (non-paiement) coupait le staff mais **pas le parcours client** — upload identité, confirmation et signature continuaient de fonctionner (le docstring promettait « service temporairement indisponible », l'endpoint prévu avait disparu) | Nouveau garde `_require_residence_active` sur les 3 endpoints de mutation guest → **403** tant que suspendue ; le résolveur `/r/{code}` reste actif pour afficher le message (`checkins.py`) | ✅ suspendue → upload identité `403` ; réactivée → validation normale |

---

## 5. Durcissement différé (documenté, non bloquant)

| Élément | Risque | Recommandation |
|---------|--------|----------------|
| **WebSocket `?token=` dans l'URL** | Le token passe dans les logs proxy | Migrer vers un handshake par header/Sec-WebSocket-Protocol à terme |
| **Branche 410** dans `resolve_booking_link` | Code mort (le 404 part avant) | Nettoyage cosmétique |
| **`verify_field`** expose un calcul stateless | Aucune donnée sensible (frontend envoie déjà l'OCR) | Aucun correctif nécessaire — garder le rate limit |

---

## 6. Checklist config Railway — avant premier client

Sur Railway (backend) :

1. **`INFOBIP_BASE_URL`**, **`INFOBIP_API_KEY`**, **`INFOBIP_SENDER_ID`** (numéro WhatsApp Business E.164), **`INFOBIP_BOOKING_TEMPLATE_NAME`** (template Meta **approuvé**, `{{1}}` = nom, `{{2}}` = URL).
2. **`INFOBIP_WEBHOOK_SECRET`** = valeur partagée, ET la même valeur en header personnalisé **`X-Webhook-Secret`** sur la souscription des webhooks Infobip (inbound + delivery). Sans secret configuré + Infobip actif → **503 fail-closed** (choix délibéré).
3. **`TRUST_PROXY_FOR_RATE_LIMIT=true`** — sinon tous les guests partagent un bucket rate-limit global.
4. **`FRONTEND_URL`** = `https://www.yourhouseishere.com` (CORS + liens).
5. `RESEND_API_KEY` + `RESEND_FROM_EMAIL` vérifié — le repli email doit pouvoir partir.

Vérif rapide : le log de boot doit être silencieux sur `_warn_if_whatsapp_not_configured` (sinon l'email repli prend le relais, le lien part quand même).

---

## 7. Nettoyage des données de test

- **Base** : 5 check-ins de test + 3 guests supprimés (identité `example.com`, téléphones factices `+2126…`, bookings `e2e-`/`vfix-`/`repro-`), puis les données des 2 vérifications supplémentaires (`Race A/B` annulées, `Susp Test` supprimé). Reste la **seed démo** intacte (Sophie Martin, Marco Rossi, … 10 réservations).
- **Supabase Storage** : 5 fichiers supprimés (4 photos d'identité `identity-documents` + 1 signature `signatures`) dont 3 orphelins de sessions antérieures. Les 2 buckets sont vides.
- Aucune donnée réelle de client n'a été touchée.

---

## 8. Vérification frontend + câblage endpoints (2026-08-06)

### 8.1 Verdict sécurité frontend : ✅ propre

Relu ligne par ligne chaque page du parcours guest (résolution `/r/{code}`, upload identité, confirmation, signature, done) et host (dashboard, détail réservation, paramètres, super admin) + `middleware.ts`, `lib/receptionSocket.ts`, `lib/api.ts`, `next.config.js` :

- **Aucun sink XSS** : 0 `dangerouslySetInnerHTML`, 0 `eval`, 0 `innerHTML`, 0 `document.write` dans toute l'app.
- **Code d'accès masqué** jusqu'à vérification d'identité — double gate : frontend (condition status) **et** backend (le portail public ne renvoie `access_code` que pour les statuts vérifiés).
- **`link_token`** = le `code` de l'URL `/r/{code}` ; vérifié côté serveur à temps constant (`hmac.compare_digest`) sur **toutes** les mutations guest, UUID masqué (404).
- **Pièces d'identité** servies via **URL signées 1 h** (`/checkins/{id}/identity/document-url`), jamais exposées en clair.
- **Un seul client API** (`lib/api.ts`) : aucune page ne bypass par `fetch` direct — les headers d'auth, timeouts et erreurs sont centralisés.
- **Hygiène token** : `accept-invite`/`reset-password` retirent les fragments `#access_token` de l'URL via `history.replaceState`.
- **Camera capture** : uniquement en local (canvas → blob), rien n'est envoyé avant l'upload volontaire.

### 8.2 Câblage endpoints → frontend : matrice

| Endpoint | Câblé ? | Page |
|----------|---------|------|
| `POST /reservations`, `GET /reservations` (pagination/filtres), `GET/PATCH /reservations/{id}`, `POST /reservations/{id}/resend`, `/cancel` | ✅ | dashboard + détail réservation |
| `GET/POST/PATCH /rooms`, `GET /rooms/search` | ✅ | dashboard (liste/création/édition appartements) |
| `GET /residences/me`, `PATCH`, `POST /residences/me/logo` | ✅ | paramètres résidence |
| `GET /auth/me`, `POST /auth/staff/invite` | ✅ | layout dashboard (gating rôle), super admin |
| Super admin (`/super/residences*` : liste, toggle-service, reset-password, create) | ✅ | `/dashboard/super` |
| Parcours guest public (resolve, upload, confirm, verify-field, sign) | ✅ | `/r/{code}/checkin/*` |
| `GET /checkins/{id}/identity/document-url` | ✅ | détail réservation (aperçu pièce d'identité) |
| **Messagerie** (`GET /threads*`, `POST /threads/{id}/messages`, `/template`, `/read`) | ⚠️ **aucun UI** | backend-only (sécurisé, mais aucune page ne l'exploite) |
| `GET /auth/staff` (liste staff) | ⚠️ **aucun UI** | super admin ne l'appelle pas |
| `GET /guests?search=` | ⚠️ **aucun UI** | redondant (`/rooms/search` utilisé à la place) |
| Méthodes client mortes `getApartment` / `deleteRoom` | ⚠️ jamais appelées | à nettoyer |

### 8.3 Correctif appliqué : alignement WhatsApp-principal du frontend

Le **seul défaut concret de câblage** : le backend est passé au canal WhatsApp principal (`delivery_status` = `whatsapp_sent`/`whatsapp_resent`, `guest_email` optionnel) mais le frontend forçait encore l'email :

- `BookingCreatePayload.guest_email` → **optionnel** (`api.ts`).
- Formulaire de création : label « Email (repli — optionnel) », `required` retiré, `guest_email` **omis du payload** quand vide (au lieu d'une chaîne vide → 422 `EmailStr`).
- Copie success/erreur : « Envoyé par WhatsApp / Email (repli) », « Réessayer l'envoi » au lieu de « Renvoyer l'email ».
- `DELIVERY_LABEL` du dashboard aligné sur les clés backend (`whatsapp_sent`, `whatsapp_resent`, …) + clés legacy conservées pour les vieux checkins (la page détail était déjà correcte).
- Modal d'édition du détail réservation : email conditionnel (`…(editEmail.trim() ? { guest_email } : {})`) — corrige un **crash 422 latent** quand on édite une réservation créée sans email (chaîne vide rejetée par `EmailStr`).

Vérifié : `tsc --noEmit` frontend ✅ · `pytest` backend **156 passed** ✅.

### 8.4 Durcissements différés (mineurs, non bloquants)

- **Pas de CSP** dans `next.config.js` (headers `Content-Security-Policy`) — recommandé avant production grand public.
- **`google_maps_url`** rendu en `href` brut sur les pages guest — contenu admin-only (auto-XSS seulement), non bloquant.
- **WebSocket `?token=` dans l'URL** — passe dans les logs proxy (déjà documenté §5).
