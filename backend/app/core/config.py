from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "ResidencesSalamanca"
    API_V1_PREFIX: str = "/api/v1"

    # SQLAlchemy talks to the pooled connection at runtime.
    DATABASE_URL: str
    # Alembic must use the direct connection — pgbouncer transaction-mode
    # pooling breaks CONCURRENTLY / DO $$ blocks. See alembic/env.py.
    DATABASE_URL_MIGRATIONS: str

    SUPABASE_URL: str
    SUPABASE_SERVICE_ROLE_KEY: str
    SUPABASE_ANON_KEY: str
    SUPABASE_JWT_SECRET: str

    SUPABASE_BUCKET_IDENTITY: str = "identity-documents"
    SUPABASE_BUCKET_SIGNATURES: str = "signatures"
    SUPABASE_BUCKET_LOGOS: str = "residence-logos"

    FRONTEND_URL: str = "http://localhost:3000"

    # --- Infobip WhatsApp Messaging (CANAL PRINCIPAL) ---
    # Canal d'envoi principal des liens de réservation (le client a choisi
    # WhatsApp/Infobip plutôt que l'email). L'email (Resend) ne sert que de
    # repli automatique si WhatsApp échoue ou si Infobip n'est pas configuré.
    MESSAGING_PROVIDER: str = "infobip"
    INFOBIP_BASE_URL: str | None = None  # e.g. "https://xxxx.api.infobip.com"
    INFOBIP_API_KEY: str | None = None
    INFOBIP_SENDER_ID: str | None = None  # N° WhatsApp Business SANS le « + » (ex. 212719933300).
    # ⚠️ Avec le « + », Infobip rejette la source (EC_SOURCE_ADDRESS_IS_BLOCKED)
    #    et le message n'est JAMAIS livré (vérifié en réel 2026-08-06).
    # Template Meta approuvé dans Infobip, corps avec {{1}} = nom du client et
    # {{2}} = lien de réservation. Si le template échoue, un texte contenant
    # l'URL est envoyé à la place (jamais un message sans le lien).
    INFOBIP_BOOKING_TEMPLATE_NAME: str | None = None  # e.g. "booking_welcome"
    # True si le template de réservation utilise un BOUTON URL (recommandé par
    # Meta pour les liens : l'URL de base est enregistrée dans le template, le
    # suffixe dynamique `/r/{token}` remplit le bouton). False = lien dans le
    # corps ({{2}}). Meta approuve beaucoup plus facilement les boutons URL que
    # les URL profondes dans le corps du message.
    INFOBIP_BOOKING_URL_BUTTON: bool = False
    # Langue du template de réservation Meta (ex. "fr"). Le template n'est
    # approuvé QUE dans cette langue (français pour Salamanca) → on l'envoie
    # toujours dans cette langue, quel que soit `?lang=` choisi par le guest
    # (cette préférence ne concerne que l'email repli et la page client).
    # Si d'autres langues sont approuvées plus tard, mapper ici
    # (checkin.language → code template Infobip).
    INFOBIP_BOOKING_TEMPLATE_LANG: str = "fr"
    # Shared secret configured as a custom header on the Infobip webhook
    # subscription (Infobip has no HMAC body-signing for these webhooks —
    # their own docs recommend securing the endpoint via an authorization
    # header instead). We check this on every inbound/delivery webhook call.
    # Set the same value in the Infobip portal's webhook config as e.g.
    # `X-Webhook-Secret: <this value>`.
    INFOBIP_WEBHOOK_SECRET: str | None = None

    # --- Resend Email (REPLI) ---
    # Canal de repli (fallback) : utilisé uniquement si l'envoi WhatsApp
    # échoue ou si Infobip n'est pas configuré. Obtenir une clé sur
    # https://resend.com
    RESEND_API_KEY: str | None = None
    # L'email expéditeur DOIT être sur un domaine VÉRIFIÉ dans le dashboard
    # Resend. Domaine vérifié du client : yourhouseishere.com (utilisé aussi
    # dans l'intégration Supabase). NE PAS retomber sur un domaine placeholder
    # (salamanca-habitat.com, votre-domaine.com) : Resend rejette l'envoi et
    # l'email ne part JAMAIS.
    RESEND_FROM_EMAIL: str = "no-reply@yourhouseishere.com"
    RESEND_FROM_NAME: str = "Résidences Salamanca"

    # --- Rate limiting (public, unauthenticated guest endpoints) ---
    RATE_LIMIT_CHECKIN_START: str = "5/minute"
    RATE_LIMIT_CHECKIN_IDENTITY: str = "10/minute"
    # IP client réelle pour les rate limits : slowapi key sur request.client.host,
    # or derrière le proxy de Railway (edge) TOUS les clients partagent la même IP
    # → un bucket global partagé (un guest agressif 429 tous les autres, et le
    # plafond par IP ne protège plus rien). Railway écrase X-Forwarded-For à chaque
    # saut (le client ne peut pas forger la valeur), donc le premier élément EST
    # l'IP réelle. Définir TRUST_PROXY_FOR_RATE_LIMIT=true uniquement sur Railway ;
    # en dev local (pas de proxy), laisser à false → on garde le peer TCP.
    TRUST_PROXY_FOR_RATE_LIMIT: bool = False

    # --- Real-time notifications (Redis pub/sub) ---
    # Vide / absent → notifications en mémoire (mono-process). Définir une
    # URL Redis (ex. "redis://localhost:6379/0") dès que le backend tourne
    # avec plusieurs workers/processus, pour que les notifications WebSocket
    # traversent les frontières de processus (voir notification_service.py).
    REDIS_URL: str | None = None

    # --- OCR (DocTR/torch) ---
    # Plafond des threads CPU intra-opération torch pour une inference OCR.
    # Par défaut torch lance 1 thread par cœur, ce qui sur-subscriptionne le
    # CPU pour UNE petite inference (la détection + reconnaissance se battent
    # pour les cœurs et ça ralentit). Cap à 4 : suffisant, sans contention.
    OCR_TORCH_THREADS: int = 4
    # Pré-charger le modèle OCR au démarrage (tâche de fond) au lieu du
    # lazy-load à la première requête. DÉSACTIVÉ par défaut : sur le conteneur
    # Railway 2 Go, ce warm-up faisait planter le process au démarrage (crash
    # sans traceback — OOM ou segfault natif pendant le chargement des poids,
    # vu en réel 2026-08-07). Avec le lazy-load, l'app démarre léger et reste
    # debout ; le premier scan paie le cold start (~10-30 s). Réactiver
    # (true) uniquement sur une instance avec assez de RAM après torch.
    OCR_PREWARM: bool = False

    # --- OCR backend : Azure AI Document Intelligence (délégation cloud) ---
    # Au lieu d'héberger torch/DocTR dans le conteneur Railway 2 Go (cold
    # start + OOM, voir mémoire ocr-railway-coldstart), l'extraction de texte
    # est déléguée à Azure Document Intelligence `prebuilt-read` (créer la
    # ressource Azure AI Document Intelligence dans une région UE —
    # francecentral / westeurope — pour que les images de CNIE y soient
    # traitées sans rétention durable). Le parsing MRZ/héuristique du CNIE
    # reste LOCAL : seule l'étape « image → texte brut » change de moteur
    # (voir _run_ocr dans ocr_service.py).
    #   "auto" : Azure si la ressource est configurée (endpoint + clé), sinon
    #            DocTR in-process (dev/tests sans Azure).
    #   "azure": forcé (prod Railway — mettre OCR_BACKEND=azure).
    #   "doctr": forcé (contournement si Azure indisponible).
    OCR_BACKEND: str = "auto"
    # Endpoint + clé de la ressource Azure AI Document Intelligence, ex.
    # "https://checkmein-ocr.cognitiveservices.azure.com/" (+ clé primaire).
    # Le SDK les lit directement ici (source : variables d'env Railway).
    AZURE_OCR_ENDPOINT: str | None = None
    AZURE_OCR_KEY: str | None = None

    # --- Booking link lifetime ---
    # Le lien de réservation expire après cette durée fixe depuis sa création.
    # Comme il n'y a pas de dates de séjour (horaires fixes par appartement),
    # on utilise une fenêtre coulissante configurable — suffisamment longue
    # pour couvrir un séjour type en location courte durée (7 jours par défaut).
    # Décompté depuis CheckIn.created_at, pas depuis une date de check-out.
    RESERVATION_LINK_VALIDITY_DAYS: int = 7


settings = Settings()
