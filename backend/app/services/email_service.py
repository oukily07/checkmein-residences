"""Email service using Resend for transactional email delivery.

FALLBACK (repli) channel : utilisé pour les liens de réservation et les
rappels de check-out quand le canal principal WhatsApp/Infobip échoue ou
n'est pas configuré (voir booking_service._send_booking_link).
Environnement requis :
  RESEND_API_KEY=<re_xxxx>   # clé API Resend (https://resend.com)
  RESEND_FROM_EMAIL=no-reply@yourhouseishere.com  # domaine VÉRIFIÉ dans Resend

Tous les templates sont localisés (fr/en/es/de/ar). Chaque fonction d'envoi
accepte un paramètre ``lang`` — None retombe sur le français (langue par
défaut, cf. brief client).
"""

import html
import logging
from typing import Any, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailError(Exception):
    """Erreur d'envoi d'email."""


# Marqueurs de domaines de dev/hébergement d'essai. Un email de réservation
# pointant vers l'un d'eux est classé SPAM par Gmail (le lien ne correspond
# pas au domaine d'expéditeur) et le voyageur ne peut pas cliquer. Si
# FRONTEND_URL n'est pas défini sur Railway, le défaut "localhost" tombe ici.
_DEV_URL_MARKERS = ("localhost", "127.0.0.1", "0.0.0.0",
                    ".vercel.app", ".railway.app", ".onrender.com")


def _assert_prod_url(url: str) -> None:
    """Refuse un lien de réservation vers un domaine de dev/interne.

    Raises:
        EmailError: si l'URL contient un marqueur de domaine de dev.
    """
    if any(m in url.lower() for m in _DEV_URL_MARKERS):
        raise EmailError(
            f"URL de réservation invalide (domaine de dev/interne) : {url!r}. "
            "Définissez FRONTEND_URL (ex. https://www.yourhouseishere.com) "
            "sur Railway — sinon l'email part avec un lien localhost et "
            "atterrit en spam."
        )


# ---------------------------------------------------------------------------
#  i18n des emails — mêmes langues que le parcours client (fr/en/es/de/ar)
# ---------------------------------------------------------------------------

EMAIL_LANGS = ("en", "fr", "es", "de", "ar")
DEFAULT_LANG = "fr"


def _esc(value: object) -> str:
    """Échappe une valeur avant interpolation dans un HTML d'email.

    Anti-injection : un nom de guest, un mot de passe WiFi ou un numéro de
    téléphone ne doivent JAMAIS pouvoir injecter du markup/script dans
    l'email (``<img onerror=...>`` etc.). ``None`` → ``""``.
    """
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def _tr(lang: str | None, key: str, **params) -> str:
    """Retourne la traduction de ``key`` pour ``lang`` (fallback fr).

    Toutes les valeurs interpolées sont échappées HTML : elles proviennent de
    saisies hôte/guest (nom, téléphone, mot de passe wifi…) et seraient sinon
    injectées telles quelles dans le corps de l'email.
    """
    l = lang if lang in EMAIL_LANGS else DEFAULT_LANG
    template = EMAIL_I18N[key].get(l) or EMAIL_I18N[key][DEFAULT_LANG]
    if not params:
        return template
    escaped = {k: _esc(v) for k, v in params.items()}
    return template.format(**escaped)


def _tr_raw(lang: str | None, key: str, **params) -> str:
    """Comme :func:`_tr` mais SANS échappement.

    Réservé aux fragments localisés qui sont *ensuite* réinterpolés par
    ``_tr`` (l'échappement final a lieu une seule fois à la frontière HTML).
    Ne JAMAIS interpoler le résultat directement dans un HTML — uniquement
    comme paramètre d'un appel ``_tr`` qui l'échappera.
    """
    l = lang if lang in EMAIL_LANGS else DEFAULT_LANG
    template = EMAIL_I18N[key].get(l) or EMAIL_I18N[key][DEFAULT_LANG]
    return template.format(**params) if params else template


def _html_lang_attrs(lang: str | None) -> str:
    l = lang if lang in EMAIL_LANGS else DEFAULT_LANG
    rtl = ' dir="rtl"' if l == "ar" else ""
    return f'lang="{l}"{rtl}'


EMAIL_I18N: dict[str, dict[str, str]] = {
    # ── Greetings ──
    "greeting": {
        "fr": "Bonjour {name} !",
        "en": "Hello {name}!",
        "es": "¡Hola {name}!",
        "de": "Hallo {name}!",
        "ar": "مرحبًا {name}!",
    },
    "greeting_generic": {
        "fr": "Bonjour !",
        "en": "Hello!",
        "es": "¡Hola!",
        "de": "Hallo!",
        "ar": "مرحبًا!",
    },
    "guest_fallback": {
        "fr": "Cher voyageur",
        "en": "Dear traveller",
        "es": "Estimado viajero",
        "de": "Lieber Gast",
        "ar": "عزيزي المسافر",
    },

    # ── Email lien de réservation ──
    "subject_booking_link": {
        "fr": "Votre lien d'accès",
        "en": "Your access link",
        "es": "Su enlace de acceso",
        "de": "Ihr Zugangslink",
        "ar": "رابط الوصول الخاص بك",
    },
    "booking_intro": {
        "fr": "Voici votre lien pour accéder à votre hébergement.",
        "en": "Here is your link to access your accommodation.",
        "es": "Aquí tiene su enlace para acceder a su alojamiento.",
        "de": "Hier ist Ihr Link zum Zugang zu Ihrer Unterkunft.",
        "ar": "هذا هو الرابط الخاص بك للوصول إلى مكان إقامتك.",
    },
    "booking_cta": {
        "fr": "Accéder à mon logement",
        "en": "Access my accommodation",
        "es": "Acceder a mi alojamiento",
        "de": "Zugang zu meiner Unterkunft",
        "ar": "الوصول إلى مكان إقامتي",
    },
    "booking_fallback": {
        "fr": "Si le bouton ne fonctionne pas, copiez ce lien dans votre navigateur :",
        "en": "If the button doesn't work, copy this link into your browser:",
        "es": "Si el botón no funciona, copie este enlace en su navegador:",
        "de": "Wenn der Button nicht funktioniert, kopieren Sie diesen Link in Ihren Browser:",
        "ar": "إذا لم يعمل الزر، انسخ هذا الرابط في متصفحك:",
    },
    "access_code_label": {
        "fr": "Votre code d'accès",
        "en": "Your access code",
        "es": "Su código de acceso",
        "de": "Ihr Zugangscode",
        "ar": "رمز الوصول الخاص بك",
    },
    "access_code_hint": {
        "fr": "Ce code vous servira à déverrouiller la porte connectée de votre logement.",
        "en": "This code unlocks your accommodation's smart door.",
        "es": "Este código desbloqueará la puerta conectada de su alojamiento.",
        "de": "Mit diesem Code entriegeln Sie die Smart-Tür Ihrer Unterkunft.",
        "ar": "سيعمل هذا الرمز على فتح الباب الذكي لمكان إقامتك.",
    },
    "booking_ignore": {
        "fr": "Si vous n'avez pas réservé, ignorez cet email.",
        "en": "If you didn't make a booking, you can ignore this email.",
        "es": "Si no ha realizado una reserva, ignore este correo.",
        "de": "Wenn Sie keine Buchung vorgenommen haben, ignorieren Sie diese E-Mail.",
        "ar": "إذا لم تقم بالحجز، يمكنك تجاهل هذا البريد.",
    },

    # ── Email invitation admin/hôte ──
    "subject_admin_invite": {
        "fr": "Invitation à gérer votre résidence",
        "en": "Invitation to manage your residence",
        "es": "Invitación para gestionar su residencia",
        "de": "Einladung zur Verwaltung Ihrer Residenz",
        "ar": "دعوة لإدارة إقامتك",
    },
    "admin_invite_intro": {
        "fr": "Vous avez été invité à administrer une résidence sur la plateforme CheckMeIn Résidences.",
        "en": "You have been invited to administer a residence on the CheckMeIn Résidences platform.",
        "es": "Ha sido invitado a administrar una residencia en la plataforma CheckMeIn Résidences.",
        "de": "Sie wurden eingeladen, eine Residenz auf der Plattform CheckMeIn Résidences zu verwalten.",
        "ar": "لقد تمت دعوتك لإدارة إقامة على منصة CheckMeIn Résidences.",
    },
    "admin_invite_residence": {
        "fr": "Résidence : {residence}",
        "en": "Residence: {residence}",
        "es": "Residencia: {residence}",
        "de": "Residenz: {residence}",
        "ar": "الإقامة: {residence}",
    },
    "admin_invite_role": {
        "fr": "Votre rôle : {role}",
        "en": "Your role: {role}",
        "es": "Su función: {role}",
        "de": "Ihre Rolle: {role}",
        "ar": "دورك: {role}",
    },
    "admin_invite_cta": {
        "fr": "Activer mon compte",
        "en": "Activate my account",
        "es": "Activar mi cuenta",
        "de": "Mein Konto aktivieren",
        "ar": "تفعيل حسابي",
    },
    "admin_invite_fallback": {
        "fr": "Si le bouton ne fonctionne pas, copiez ce lien dans votre navigateur :",
        "en": "If the button doesn't work, copy this link into your browser:",
        "es": "Si el botón no funciona, copie este enlace en su navegador:",
        "de": "Wenn der Button nicht funktioniert, kopieren Sie diesen Link in Ihren Browser:",
        "ar": "إذا لم يعمل الزر، انسخ هذا الرابط في متصفحك:",
    },
    "admin_invite_ignore": {
        "fr": "Si vous n'attendiez pas cette invitation, ignorez cet email.",
        "en": "If you weren't expecting this invitation, you can ignore this email.",
        "es": "Si no esperaba esta invitación, ignore este correo.",
        "de": "Wenn Sie diese Einladung nicht erwartet haben, ignorieren Sie diese E-Mail.",
        "ar": "إذا لم تكن تتوقع هذه الدعوة، يمكنك تجاهل هذا البريد.",
    },
    "admin_invite_role_admin": {
        "fr": "Admin — gestion complète",
        "en": "Admin — full management",
        "es": "Admin — gestión completa",
        "de": "Admin — volle Verwaltung",
        "ar": "مدير — إدارة كاملة",
    },
    "admin_invite_role_staff": {
        "fr": "Staff — consultation seule",
        "en": "Staff — read only",
        "es": "Staff — solo lectura",
        "de": "Mitarbeiter — nur Lesen",
        "ar": "موظف — قراءة فقط",
    },

    # ── Email réinitialisation mot de passe admin ──
    "subject_admin_reset": {
        "fr": "Réinitialisation de votre mot de passe",
        "en": "Reset your password",
        "es": "Restablezca su contraseña",
        "de": "Passwort zurücksetzen",
        "ar": "إعادة تعيين كلمة المرور",
    },
    "admin_reset_intro": {
        "fr": "Une réinitialisation de mot de passe a été demandée pour votre compte admin sur la plateforme CheckMeIn Résidences.",
        "en": "A password reset was requested for your admin account on the CheckMeIn Résidences platform.",
        "es": "Se solicitó un restablecimiento de contraseña para su cuenta de administrador en la plataforma CheckMeIn Résidences.",
        "de": "Für Ihr Administratorkonto auf der Plattform CheckMeIn Résidences wurde ein Passwort-Reset angefordert.",
        "ar": "تم طلب إعادة تعيين كلمة المرور لحساب المسؤول الخاص بك على منصة CheckMeIn Résidences.",
    },
    "admin_reset_cta": {
        "fr": "Réinitialiser mon mot de passe",
        "en": "Reset my password",
        "es": "Restablecer mi contraseña",
        "de": "Passwort zurücksetzen",
        "ar": "إعادة تعيين كلمة المرور",
    },
    "admin_reset_fallback": {
        "fr": "Si le bouton ne fonctionne pas, copiez ce lien dans votre navigateur :",
        "en": "If the button doesn't work, copy this link into your browser:",
        "es": "Si el botón no funciona, copie este enlace en su navegador:",
        "de": "Wenn der Button nicht funktioniert, kopieren Sie diesen Link in Ihren Browser:",
        "ar": "إذا لم يعمل الزر، انسخ هذا الرابط في متصفحك:",
    },
    "admin_reset_ignore": {
        "fr": "Si vous n'avez pas demandé cette réinitialisation, vous pouvez ignorer cet email.",
        "en": "If you didn't request this reset, you can ignore this email.",
        "es": "Si no solicitó este restablecimiento, puede ignorar este correo.",
        "de": "Wenn Sie diesen Reset nicht angefordert haben, ignorieren Sie diese E-Mail.",
        "ar": "إذا لم تطلب إعادة التعيين هذه، يمكنك تجاهل هذا البريد.",
    },

    # ── Email rappel check-out ──
    "subject_reminder": {
        "fr": "Rappel : votre check-out est demain",
        "en": "Reminder: your check-out is tomorrow",
        "es": "Recordatorio: su check-out es mañana",
        "de": "Erinnerung: Ihr Check-out ist morgen",
        "ar": "تذكير: موعد خروجك غدًا",
    },
    "reminder_room": {
        "fr": "Appartement {number}",
        "en": "Apartment {number}",
        "es": "Apartamento {number}",
        "de": "Apartment {number}",
        "ar": "شقة {number}",
    },
    "reminder_room_generic": {
        "fr": "votre logement",
        "en": "your accommodation",
        "es": "su alojamiento",
        "de": "Ihre Unterkunft",
        "ar": "مكان إقامتك",
    },
    "reminder_intro": {
        "fr": "Ceci est un rappel amical : votre check-out pour {room} est prévu demain.",
        "en": "This is a friendly reminder: your check-out for {room} is scheduled for tomorrow.",
        "es": "Este es un recordatorio amable: su check-out para {room} está previsto para mañana.",
        "de": "Dies ist eine freundliche Erinnerung: Ihr Check-out für {room} ist für morgen geplant.",
        "ar": "هذا تذكير ودي: موعد خروجك من {room} مقرر غدًا.",
    },
    "reminder_departure_label": {
        "fr": "Heure limite de départ",
        "en": "Departure time limit",
        "es": "Hora límite de salida",
        "de": "Späteste Abreisezeit",
        "ar": "آخر موعد للمغادرة",
    },
    "reminder_departure_hint": {
        "fr": "Veuillez libérer {room} avant {time}.",
        "en": "Please vacate {room} before {time}.",
        "es": "Por favor, desaloje {room} antes de las {time}.",
        "de": "Bitte räumen Sie {room} vor {time}.",
        "ar": "يرجى إخلاء {room} قبل {time}.",
    },
    "reminder_outro": {
        "fr": "Merci de préparer vos affaires et de vérifier que vous n'avez rien oublié. "
              "Si vous avez besoin de prolonger votre séjour, contactez votre hôte.",
        "en": "Please prepare your belongings and make sure you haven't left anything behind. "
              "If you need to extend your stay, contact your host.",
        "es": "Por favor, prepare sus pertenencias y compruebe que no ha olvidado nada. "
              "Si necesita prolongar su estancia, contacte con su anfitrión.",
        "de": "Bitte packen Sie Ihre Sachen und vergewissern Sie sich, dass Sie nichts vergessen haben. "
              "Wenn Sie Ihren Aufenthalt verlängern möchten, wenden Sie sich an Ihren Gastgeber.",
        "ar": "يرجى تجهيز أغراضك والتأكد من أنك لم تنسَ شيئًا. "
              "إذا كنت بحاجة إلى تمديد إقامتك، فتواصل مع مضيفك.",
    },
    "parking": {
        "fr": "Parking",
        "en": "Parking",
        "es": "Aparcamiento",
        "de": "Parkplatz",
        "ar": "موقف السيارات",
    },

    # ── Email confirmation ──
    "subject_confirmation": {
        "fr": "Bienvenue dans votre appartement",
        "en": "Welcome to your apartment",
        "es": "Bienvenido a su apartamento",
        "de": "Willkommen in Ihrer Wohnung",
        "ar": "مرحبًا بك في شقتك",
    },
    "confirmation_intro": {
        "fr": "Votre check-in est terminé. Bienvenue dans l'appartement {room}. "
              "Vous trouverez ci-dessous toutes les informations nécessaires pour votre séjour.",
        "en": "Your check-in is complete. Welcome to apartment {room}. "
              "Below you'll find all the information you need for your stay.",
        "es": "Su check-in ha finalizado. Bienvenido al apartamento {room}. "
              "A continuación encontrará toda la información necesaria para su estancia.",
        "de": "Ihr Check-in ist abgeschlossen. Willkommen in der Wohnung {room}. "
              "Unten finden Sie alle Informationen, die Sie für Ihren Aufenthalt benötigen.",
        "ar": "اكتمل تسجيل وصولك. مرحبًا بك في الشقة {room}. "
              "ستجد أدناه جميع المعلومات اللازمة لإقامتك.",
    },
    "conf_maps": {
        "fr": "Voir sur Google Maps →",
        "en": "View on Google Maps →",
        "es": "Ver en Google Maps →",
        "de": "Auf Google Maps ansehen →",
        "ar": "عرض على خرائط جوجل ←",
    },
    "conf_arrival": {
        "fr": "Arrivée",
        "en": "Check-in",
        "es": "Llegada",
        "de": "Ankunft",
        "ar": "الوصول",
    },
    "conf_checkout": {
        "fr": "Départ",
        "en": "Check-out",
        "es": "Salida",
        "de": "Abreise",
        "ar": "المغادرة",
    },
    "conf_wifi_label": {
        "fr": "WiFi",
        "en": "WiFi",
        "es": "WiFi",
        "de": "WLAN",
        "ar": "واي فاي",
    },
    "conf_wifi_network": {
        "fr": "Réseau : {name}",
        "en": "Network: {name}",
        "es": "Red: {name}",
        "de": "Netzwerk: {name}",
        "ar": "الشبكة: {name}",
    },
    "conf_wifi_password": {
        "fr": "Mot de passe : {password}",
        "en": "Password: {password}",
        "es": "Contraseña: {password}",
        "de": "Passwort: {password}",
        "ar": "كلمة المرور: {password}",
    },
    "conf_arrival_instructions": {
        "fr": "Instructions d'arrivée",
        "en": "Arrival instructions",
        "es": "Instrucciones de llegada",
        "de": "Anreisehinweise",
        "ar": "تعليمات الوصول",
    },
    "conf_house_rules": {
        "fr": "Règlement intérieur",
        "en": "House rules",
        "es": "Reglamento interno",
        "de": "Hausordnung",
        "ar": "قواعد المنزل",
    },
    "conf_guide": {
        "fr": "Guide de la résidence",
        "en": "Residence guide",
        "es": "Guía de la residencia",
        "de": "Residenzführer",
        "ar": "دليل الإقامة",
    },
    "conf_contacts": {
        "fr": "Contacts utiles",
        "en": "Useful contacts",
        "es": "Contactos útiles",
        "de": "Nützliche Kontakte",
        "ar": "جهات اتصال مفيدة",
    },
    "conf_reception": {
        "fr": "Réception : {phone}",
        "en": "Reception: {phone}",
        "es": "Recepción: {phone}",
        "de": "Rezeption: {phone}",
        "ar": "الاستقبال: {phone}",
    },
    "conf_emergency": {
        "fr": "Urgence : {phone}",
        "en": "Emergency: {phone}",
        "es": "Urgencia: {phone}",
        "de": "Notfall: {phone}",
        "ar": "الطوارئ: {phone}",
    },
    "conf_footer_contact": {
        "fr": "Pour toute question, contactez votre hôte.",
        "en": "For any questions, contact your host.",
        "es": "Para cualquier pregunta, contacte con su anfitrión.",
        "de": "Bei Fragen wenden Sie sich an Ihren Gastgeber.",
        "ar": "لأي استفسار، تواصل مع مضيفك.",
    },
}

# Nom de marque — laissé en l'état (identité commerciale, pas une traduction).
BRAND_LINE = "Résidences Salamanca &middot; Marrakech, Maroc"


def send_booking_link_email(
    to_email: str,
    booking_url: str,
    guest_name: Optional[str] = None,
    residence_name: Optional[str] = None,
    access_code: Optional[str] = None,
    lang: Optional[str] = None,
) -> dict:
    """Envoie le lien de réservation par email via Resend.

    Args:
        to_email: Adresse email du destinataire.
        booking_url: URL complète du lien de réservation.
        guest_name: Prénom du client (optionnel, pour personnaliser).
        residence_name: Nom de la résidence (optionnel).
        access_code: Code d'accès TTLock (optionnel, affiché dans l'email).
        lang: Langue de l'email (fr/en/es/de/ar) — None → français.

    Returns:
        Dictionnaire avec "message_id" en cas de succès.

    Raises:
        EmailError: Si l'envoi échoue.
    """
    if not settings.RESEND_API_KEY:
        raise EmailError("RESEND_API_KEY n'est pas configuré")

    # Anti-spam : un lien vers localhost/dev/railway.app/vercel.app est soit
    # inutile au voyageur, soit une cause directe de classement spam (le lien
    # ne correspond pas au domaine d'expéditeur). À déclencher AVANT tout envoi.
    _assert_prod_url(booking_url)

    greeting = _tr(lang, "greeting", name=guest_name) if guest_name else _tr(lang, "greeting_generic")
    residence_part = f" pour {residence_name}" if residence_name else ""
    subject = _tr(lang, "subject_booking_link") + residence_part

    # Construction du HTML
    html = _build_html_email(
        greeting=greeting,
        residence_name=residence_name,
        booking_url=booking_url,
        access_code=access_code,
        lang=lang,
    )

    return _send_via_resend(to_email, subject, html)


def send_admin_invitation_email(
    to_email: str,
    invite_url: str,
    full_name: str,
    residence_name: str,
    role: str = "admin",
    lang: Optional[str] = None,
) -> dict:
    """Envoie l'email d'invitation à un admin / staff pour créer son compte.

    Ce service utilise Resend (notre prestataire email) — contrairement à
    l'ancien flux qui passait par ``invite_user_by_email`` de Supabase Auth
    (template générique, pas d'SMTP configuré, livrabilité limitée). On
    génère le lien via Supabase ``generate_link(type='invite')`` puis on
    envoie un email BRANDÉ via Resend.

    Args:
        to_email: Adresse email du destinataire.
        invite_url: Lien d'invitation Supabase (généré par generate_link).
        full_name: Nom complet de l'invité.
        residence_name: Nom de la résidence.
        role: "admin" ou "staff".
        lang: Langue de l'email — None → français.

    Returns:
        Dictionnaire avec "message_id" en cas de succès.

    Raises:
        EmailError: Si l'envoi échoue.
    """
    if not settings.RESEND_API_KEY:
        raise EmailError("RESEND_API_KEY n'est pas configuré")

    greeting = _tr(lang, "greeting", name=full_name) if full_name else _tr(lang, "greeting_generic")
    role_label = _tr(lang, "admin_invite_role_admin") if role == "admin" else _tr(lang, "admin_invite_role_staff")
    subject = _tr(lang, "subject_admin_invite")

    html = _build_admin_invite_html(
        greeting=greeting,
        residence_name=residence_name,
        invite_url=invite_url,
        role_label=role_label,
        lang=lang,
    )

    return _send_via_resend(to_email, subject, html)


def send_admin_reset_password_email(
    to_email: str,
    reset_url: str,
    full_name: str,
    residence_name: str,
    lang: Optional[str] = None,
) -> dict:
    """Envoie l'email BRANDÉ de réinitialisation de mot de passe via Resend.

    Le lien vient de Supabase ``generate_link(type='recovery')`` — qui, comme
    ``generate_link(type='invite')``, ne fait PAS partir d'email : on doit
    l'envoyer nous-mêmes. Sans cet envoi, le « Reset mot de passe » du panneau
    super admin ne fait rien (bug silencieux, corrigé ici).

    Returns:
        Dictionnaire avec "message_id" en cas de succès.

    Raises:
        EmailError: Si l'envoi échoue.
    """
    if not settings.RESEND_API_KEY:
        raise EmailError("RESEND_API_KEY n'est pas configuré")

    greeting = _tr(lang, "greeting", name=full_name) if full_name else _tr(lang, "greeting_generic")
    subject = _tr(lang, "subject_admin_reset")

    html = _build_admin_invite_html(
        greeting=greeting,
        residence_name=residence_name,
        invite_url=reset_url,
        role_label="",
        lang=lang,
        intro_key="admin_reset_intro",
        cta_key="admin_reset_cta",
        fallback_key="admin_reset_fallback",
        ignore_key="admin_reset_ignore",
        show_role_card=False,
    )

    return _send_via_resend(to_email, subject, html)


def send_checkout_reminder_email(
    to_email: str,
    guest_name: Optional[str] = None,
    checkout_time: str = "11:00",
    room_number: Optional[str] = None,
    parking_info: Optional[str] = None,
    residence_name: Optional[str] = None,
    lang: Optional[str] = None,
) -> dict:
    """Envoie un rappel de check-out par email via Resend.

    Args:
        to_email: Adresse email du destinataire.
        guest_name: Prénom du client.
        checkout_time: Heure limite de départ (ex. "11:00").
        room_number: Numéro d'appartement.
        parking_info: Infos parking.
        residence_name: Nom de la résidence.
        lang: Langue de l'email (fr/en/es/de/ar) — None → français.

    Returns:
        Dictionnaire avec "message_id" en cas de succès.
    """
    if not settings.RESEND_API_KEY:
        raise EmailError("RESEND_API_KEY n'est pas configuré")

    greeting = _tr(lang, "greeting", name=guest_name) if guest_name else _tr(lang, "greeting_generic")
    residence_part = f" — {residence_name}" if residence_name else ""
    subject = _tr(lang, "subject_reminder") + residence_part

    html = _build_reminder_html(
        greeting=greeting,
        residence_name=residence_name,
        checkout_time=checkout_time,
        room_number=room_number,
        parking_info=parking_info,
        lang=lang,
    )

    return _send_via_resend(to_email, subject, html)


def extract_action_link(result: Any) -> str | None:
    """Extrait le lien d'action (invitation/réinitialisation) de la réponse
    Supabase ``generate_link``.

    La structure varie selon les versions du SDK :
    - dict avec "properties" → {"properties": {"action_link": "..."}}
    - objet avec ``.properties.action_link``
    - objet avec ``.user`` et ``.properties``

    IMPORTANT : ``generate_link`` (Admin API) ne fait PAS partir d'email —
    le lien est renvoyé pour que NOUS l'envoyions (source GoTrue
    ``internal/api/mail.go`` : le handler ne fait que générer le lien).
    """
    if result is None:
        return None
    if isinstance(result, dict):
        return (result.get("properties") or {}).get("action_link")
    if hasattr(result, "properties"):
        props = result.properties
        if isinstance(props, dict):
            return props.get("action_link")
        return getattr(props, "action_link", None)
    return None


def _send_via_resend(to_email: str, subject: str, html: str) -> dict:
    """Envoie un email via l'API Resend."""
    # Anti-échec-obscur : les domaines placeholder (salamanca-habitat.com =
    # ancien défaut non vérifié, votre-domaine.com = exemple du docstring) font
    # échouer Resend silencieusement ou partent d'un mauvais domaine. Refuser
    # AVANT l'envoi, avec un message d'action clair.
    _from_domain = settings.RESEND_FROM_EMAIL.rsplit("@", 1)[-1].lower()
    if _from_domain in ("salamanca-habitat.com", "votre-domaine.com"):
        raise EmailError(
            f"RESEND_FROM_EMAIL pointe vers un domaine non vérifié "
            f"({settings.RESEND_FROM_EMAIL}). Définissez "
            "RESEND_FROM_EMAIL=no-reply@yourhouseishere.com sur Railway "
            "(domaine VÉRIFIÉ dans le dashboard Resend)."
        )
    try:
        import resend  # noqa: PLC0415

        resend.api_key = settings.RESEND_API_KEY

        params = {
            "from": f"{settings.RESEND_FROM_NAME} <{settings.RESEND_FROM_EMAIL}>",
            "to": [to_email],
            "subject": subject,
            "html": html,
        }

        response = resend.Emails.send(params)

        message_id = response.get("id") if isinstance(response, dict) else str(response)
        logger.info(
            "Email sent to %s — subject=%s message_id=%s",
            to_email, subject, message_id,
        )
        return {"message_id": message_id}

    except ImportError as e:
        raise EmailError(
            "resend package is required. Run: pip install resend"
        ) from e
    except Exception as e:
        logger.error("Failed to send email to %s: %s", to_email, e)
        raise EmailError(f"Échec de l'envoi email : {e}") from e


def _build_admin_invite_html(
    greeting: str,
    residence_name: str,
    invite_url: str,
    role_label: str,
    lang: Optional[str] = None,
    intro_key: str = "admin_invite_intro",
    cta_key: str = "admin_invite_cta",
    fallback_key: str = "admin_invite_fallback",
    ignore_key: str = "admin_invite_ignore",
    show_role_card: bool = True,
) -> str:
    """Construit le HTML d'un email d'action admin (invitation OU reset).

    Les clés i18n sont paramétrables : l'invitation utilise ``admin_invite_*``,
    la réinitialisation ``admin_reset_*``. La carte résidence/rôle n'est
    affichée que pour l'invitation (``show_role_card``).
    """
    safe_residence_name = _esc(residence_name) or "Résidences Salamanca"
    safe_invite_url = _esc(invite_url)
    safe_role_label = _esc(role_label)

    role_card = ""
    if show_role_card:
        role_card = f"""
                            <!-- Info card -->
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;margin:24px 0;">
                                <tr>
                                    <td style="padding:20px;">
                                        <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                                            <tr>
                                                <td width="32" valign="top" style="font-size:18px;color:#b8a478;">🏠</td>
                                                <td style="font-size:14px;line-height:1.5;color:#555;">
                                                    <strong style="color:#333;">{_tr(lang, 'admin_invite_residence', residence=safe_residence_name)}</strong><br>
                                                    {_tr(lang, 'admin_invite_role', role=safe_role_label)}
                                                </td>
                                            </tr>
                                        </table>
                                    </td>
                                </tr>
                            </table>"""

    return f"""<!DOCTYPE html>
<html {_html_lang_attrs(lang)}>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
</head>
<body style="margin:0;padding:0;background:#f0eeeb;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f0eeeb;">
        <tr>
            <td align="center" style="padding:40px 16px;">
                <table role="presentation" width="480" cellpadding="0" cellspacing="0" style="max-width:480px;background:#ffffff;border-radius:16px;box-shadow:0 2px 12px rgba(0,0,0,0.06);">
                    <tr>
                        <td style="padding:40px 32px 32px;">
                            <h1 style="margin:0 0 8px;font-size:20px;font-weight:600;color:#1a1a1a;">
                                {safe_residence_name}
                            </h1>

                            <p style="font-size:16px;line-height:1.5;color:#555;">
                                {greeting}
                            </p>
                            <p style="font-size:15px;line-height:1.5;color:#555;">
                                {_tr(lang, intro_key)}
                            </p>

                            {role_card}

                            <!-- CTA button -->
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:24px 0;">
                                <tr>
                                    <td align="center">
                                        <a href="{safe_invite_url}"
                                           style="display:inline-block;background:#b8a478;color:#ffffff;text-decoration:none;
                                                  font-size:16px;font-weight:500;padding:14px 36px;border-radius:10px;">
                                            {_tr(lang, cta_key)}
                                        </a>
                                    </td>
                                </tr>
                            </table>

                            <p style="font-size:14px;line-height:1.5;color:#999;text-align:center;">
                                {_tr(lang, fallback_key)}
                                <br>
                                <a href="{safe_invite_url}" style="color:#b8a478;word-break:break-all;font-size:13px;">{safe_invite_url}</a>
                            </p>

                            <hr style="border:none;border-top:1px solid #e8e6e1;margin:28px 0 20px;">

                            <p style="margin:0;font-size:12px;line-height:1.5;color:#bbb;text-align:center;">
                                {BRAND_LINE}
                                <br>
                                {_tr(lang, ignore_key)}
                            </p>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>"""


def _build_html_email(
    greeting: str,
    residence_name: Optional[str],
    booking_url: str,
    access_code: Optional[str],
    lang: Optional[str] = None,
) -> str:
    """Construit le HTML de l'email de réservation."""
    # Échappement anti-injection : ces valeurs (hôte/guest) sont interpolées
    # telles quelles dans le HTML — résidence_name et access_code compris.
    safe_residence_name = _esc(residence_name) or "Résidences Salamanca"
    safe_access_code = _esc(access_code) if access_code else None
    safe_booking_url = _esc(booking_url)

    greeting_line = f"<p style='font-size:16px;line-height:1.5;color:#555;'>{greeting}<br>{_tr(lang, 'booking_intro')}</p>"

    code_block = ""
    if access_code:
        code_block = f"""
        <div style="background:#f4f2ef;border-radius:12px;padding:20px;text-align:center;margin:24px 0;">
            <p style="margin:0 0 8px 0;font-size:13px;color:#888;text-transform:uppercase;letter-spacing:1px;">
                {_tr(lang, 'access_code_label')}
            </p>
            <p style="margin:0;font-family:'Courier New',monospace;font-size:28px;font-weight:700;color:#3b5e4a;letter-spacing:6px;">
                {safe_access_code}
            </p>
        </div>
        <p style="font-size:14px;line-height:1.5;color:#777;">
            {_tr(lang, 'access_code_hint')}
        </p>"""

    return f"""<!DOCTYPE html>
<html {_html_lang_attrs(lang)}>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
</head>
<body style="margin:0;padding:0;background:#f0eeeb;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f0eeeb;">
        <tr>
            <td align="center" style="padding:40px 16px;">
                <table role="presentation" width="480" cellpadding="0" cellspacing="0" style="max-width:480px;background:#ffffff;border-radius:16px;box-shadow:0 2px 12px rgba(0,0,0,0.06);">
                    <tr>
                        <td style="padding:40px 32px 32px;">
                            <h1 style="margin:0 0 8px;font-size:20px;font-weight:600;color:#1a1a1a;">
                                {safe_residence_name}
                            </h1>
                            {greeting_line}

                            <!-- CTA button -->
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:24px 0;">
                                <tr>
                                    <td align="center">
                                        <a href="{safe_booking_url}"
                                           style="display:inline-block;background:#b8a478;color:#ffffff;text-decoration:none;
                                                  font-size:16px;font-weight:500;padding:14px 36px;border-radius:10px;">
                                            {_tr(lang, 'booking_cta')}
                                        </a>
                                    </td>
                                </tr>
                            </table>

                            <p style="font-size:14px;line-height:1.5;color:#999;text-align:center;">
                                {_tr(lang, 'booking_fallback')}
                                <br>
                                <a href="{safe_booking_url}" style="color:#b8a478;word-break:break-all;font-size:13px;">{safe_booking_url}</a>
                            </p>

                            {code_block}

                            <hr style="border:none;border-top:1px solid #e8e6e1;margin:28px 0 20px;">

                            <p style="margin:0;font-size:12px;line-height:1.5;color:#bbb;text-align:center;">
                                {BRAND_LINE}
                                <br>
                                {_tr(lang, 'booking_ignore')}
                            </p>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>"""


def _build_reminder_html(
    greeting: str,
    residence_name: Optional[str],
    checkout_time: str,
    room_number: Optional[str],
    parking_info: Optional[str],
    lang: Optional[str] = None,
) -> str:
    """Construit le HTML de l'email de rappel de check-out."""
    safe_residence_name = _esc(residence_name) or "Résidences Salamanca"
    safe_parking_info = _esc(parking_info)
    # Fragment localisé construit SANS échappement (via _tr_raw) : il est
    # réinterpolé par _tr plus bas, qui l'échappera une seule fois. Un _tr()
    # ici produirait un double-échappement (``&amp;amp;`` affiché en clair).
    room_line = _tr_raw(lang, "reminder_room", number=room_number) if room_number else _tr_raw(lang, "reminder_room_generic")
    parking_line = ""
    if parking_info:
        parking_line = f"""
        <tr>
            <td style="padding:8px 0;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                    <tr>
                        <td width="32" valign="top" style="font-size:18px;color:#b8a478;">🅿</td>
                        <td style="font-size:14px;line-height:1.5;color:#555;">
                            <strong style="color:#333;">{_tr(lang, 'parking')}</strong><br>
                            {safe_parking_info}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html {_html_lang_attrs(lang)}>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
</head>
<body style="margin:0;padding:0;background:#f0eeeb;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f0eeeb;">
        <tr>
            <td align="center" style="padding:40px 16px;">
                <table role="presentation" width="480" cellpadding="0" cellspacing="0" style="max-width:480px;background:#ffffff;border-radius:16px;box-shadow:0 2px 12px rgba(0,0,0,0.06);">
                    <tr>
                        <td style="padding:40px 32px 32px;">
                            <h1 style="margin:0 0 8px;font-size:20px;font-weight:600;color:#1a1a1a;">
                                🏡 {safe_residence_name}
                            </h1>

                            <p style="font-size:16px;line-height:1.5;color:#555;">
                                {greeting}
                            </p>
                            <p style="font-size:15px;line-height:1.5;color:#555;">
                                {_tr(lang, 'reminder_intro', room=room_line)}
                            </p>

                            <!-- Info card -->
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;margin:24px 0;">
                                <tr>
                                    <td style="padding:20px;">
                                        <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                                            <tr>
                                                <td width="32" valign="top" style="font-size:18px;color:#b8a478;">⏰</td>
                                                <td style="font-size:14px;line-height:1.5;color:#555;">
                                                    <strong style="color:#333;">{_tr(lang, 'reminder_departure_label')}</strong><br>
                                                    {_tr(lang, 'reminder_departure_hint', room=room_line, time=checkout_time)}
                                                </td>
                                            </tr>
                                        </table>
                                        {parking_line}
                                    </td>
                                </tr>
                            </table>

                            <p style="font-size:14px;line-height:1.5;color:#777;">
                                {_tr(lang, 'reminder_outro')}
                            </p>

                            <hr style="border:none;border-top:1px solid #e8e6e1;margin:28px 0 20px;">

                            <p style="margin:0;font-size:12px;line-height:1.5;color:#bbb;text-align:center;">
                                {BRAND_LINE}
                            </p>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>"""


def send_confirmation_email(
    to_email: str,
    guest_name: str,
    room_number: str,
    access_code: str,
    checkin_time: str | None = None,
    checkout_time: str | None = None,
    address: str | None = None,
    google_maps_url: str | None = None,
    parking_info: str | None = None,
    wifi_name: str | None = None,
    wifi_password: str | None = None,
    house_rules: str | None = None,
    arrival_instructions: str | None = None,
    residence_guide: str | None = None,
    reception_phone: str | None = None,
    emergency_contact: str | None = None,
    residence_name: str | None = None,
    lang: str | None = None,
) -> dict:
    """Envoie un email de confirmation récapitulatif après complétion du
    check-in. Contient toutes les informations pratiques de l'appartement.

    Cet email est envoyé AUTOMATIQUEMENT quand le client termine son
    parcours (identity scan + signature), en plus de la page de confirmation.
    """
    if not settings.RESEND_API_KEY:
        raise EmailError("RESEND_API_KEY n'est pas configuré")

    greeting = _tr(lang, "greeting", name=guest_name) if guest_name else _tr(lang, "greeting_generic")
    residence_part = f" — {residence_name}" if residence_name else ""
    subject = _tr(lang, "subject_confirmation") + residence_part

    html = _build_confirmation_html(
        greeting=greeting,
        residence_name=residence_name,
        room_number=room_number,
        access_code=access_code,
        checkin_time=checkin_time,
        checkout_time=checkout_time,
        address=address,
        google_maps_url=google_maps_url,
        parking_info=parking_info,
        wifi_name=wifi_name,
        wifi_password=wifi_password,
        house_rules=house_rules,
        arrival_instructions=arrival_instructions,
        residence_guide=residence_guide,
        reception_phone=reception_phone,
        emergency_contact=emergency_contact,
        lang=lang,
    )

    return _send_via_resend(to_email, subject, html)


def _build_confirmation_html(
    greeting: str,
    residence_name: str | None,
    room_number: str,
    access_code: str,
    checkin_time: str | None,
    checkout_time: str | None,
    address: str | None,
    google_maps_url: str | None,
    parking_info: str | None,
    wifi_name: str | None,
    wifi_password: str | None,
    house_rules: str | None,
    arrival_instructions: str | None,
    residence_guide: str | None,
    reception_phone: str | None,
    emergency_contact: str | None,
    lang: str | None = None,
) -> str:
    """Construit le HTML de l'email de confirmation récapitulatif."""
    # Échappement anti-injection de toutes les valeurs interpolées dans le
    # HTML (config hôte / données guest) — les URLs Google Maps sont
    # construites depuis la valeur brute puis échappées à leur tour.
    safe_residence_name = _esc(residence_name) or "Résidences Salamanca"
    safe_access_code = _esc(access_code) if access_code else None
    safe_checkin_time = _esc(checkin_time)
    safe_checkout_time = _esc(checkout_time)
    safe_address = _esc(address)
    safe_parking_info = _esc(parking_info)
    safe_house_rules = _esc(house_rules)
    safe_arrival_instructions = _esc(arrival_instructions)
    safe_residence_guide = _esc(residence_guide)

    sections = ""

    # Code d'accès
    if access_code:
        sections += f"""
        <tr>
            <td style="padding:0 0 16px;">
                <div style="background:#f4f2ef;border-radius:12px;padding:20px;text-align:center;">
                    <p style="margin:0 0 8px;font-size:13px;color:#888;text-transform:uppercase;letter-spacing:1px;">
                        {_tr(lang, 'access_code_label')}
                    </p>
                    <p style="margin:0;font-family:'Courier New',monospace;font-size:28px;font-weight:700;color:#3b5e4a;letter-spacing:6px;">
                        {safe_access_code}
                    </p>
                </div>
            </td>
        </tr>"""

    # Adresse / Maps / Parking
    if address or google_maps_url or parking_info:
        sections += f"""
        <tr>
            <td style="padding:0 0 12px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;">
                    <tr>
                        <td style="padding:16px 20px;">
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                                <tr>
                                    <td style="font-size:14px;font-weight:600;color:#333;padding:0 0 8px;">
                                        {'📍' if address else ''} {safe_address}
                                    </td>
                                </tr>"""
        # URL construite depuis la valeur brute (l'adresse est échappée pour
        # l'attribut href — pas de sortie d'attribut possible).
        maps_href = _esc(google_maps_url or (
            f"https://maps.google.com/?q={address.replace(' ', '+')}" if address else None
        ))
        if maps_href:
            sections += f"""
                                <tr>
                                    <td style="padding:0 0 4px;">
                                        <a href="{maps_href}" style="color:#b8a478;font-size:13px;text-decoration:underline;">
                                            {_tr(lang, 'conf_maps')}
                                        </a>
                                    </td>
                                </tr>"""
        if parking_info:
            sections += f"""
                                <tr>
                                    <td style="padding:4px 0 0;font-size:13px;color:#555;">
                                        🅿 {safe_parking_info}
                                    </td>
                                </tr>"""
        sections += """
                            </table>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    # Horaires
    if checkin_time or checkout_time:
        time_cells = ""
        if checkin_time:
            time_cells += f"""
                        <td width="50%" style="padding:8px 8px 8px 0;font-size:13px;color:#555;">
                            <strong style="color:#333;">{_tr(lang, 'conf_arrival')}</strong><br>
                            {safe_checkin_time}
                        </td>"""
        if checkout_time:
            time_cells += f"""
                        <td width="50%" style="padding:8px 0 8px 8px;font-size:13px;color:#555;">
                            <strong style="color:#333;">{_tr(lang, 'conf_checkout')}</strong><br>
                            {safe_checkout_time}
                        </td>"""
        sections += f"""
        <tr>
            <td style="padding:0 0 12px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;">
                    <tr>
                        <td style="padding:16px 20px;">
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                                <tr>{time_cells}</tr>
                            </table>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    # WiFi
    if wifi_name:
        sections += f"""
        <tr>
            <td style="padding:0 0 12px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;">
                    <tr>
                        <td style="padding:16px 20px;">
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                                <tr>
                                    <td width="32" valign="top" style="font-size:16px;">📶</td>
                                    <td style="font-size:13px;color:#555;">
                                        <strong style="color:#333;">{_tr(lang, 'conf_wifi_label')}</strong><br>
                                        {_tr(lang, 'conf_wifi_network', name=wifi_name)}<br>
                                        {_tr(lang, 'conf_wifi_password', password=wifi_password) if wifi_password else ''}
                                    </td>
                                </tr>
                            </table>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    # Instructions d'arrivée
    if arrival_instructions:
        sections += f"""
        <tr>
            <td style="padding:0 0 12px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;">
                    <tr>
                        <td style="padding:16px 20px;font-size:13px;color:#555;">
                            <strong style="color:#333;">🏠 {_tr(lang, 'conf_arrival_instructions')}</strong><br>
                            {safe_arrival_instructions}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    # Règlement intérieur
    if house_rules:
        sections += f"""
        <tr>
            <td style="padding:0 0 12px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;">
                    <tr>
                        <td style="padding:16px 20px;font-size:13px;color:#555;">
                            <strong style="color:#333;">📋 {_tr(lang, 'conf_house_rules')}</strong><br>
                            {safe_house_rules}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    # Guide de la résidence
    if residence_guide:
        sections += f"""
        <tr>
            <td style="padding:0 0 12px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;">
                    <tr>
                        <td style="padding:16px 20px;font-size:13px;color:#555;">
                            <strong style="color:#333;">📖 {_tr(lang, 'conf_guide')}</strong><br>
                            {safe_residence_guide}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    # Contacts
    contacts = ""
    if reception_phone:
        contacts += f'<p style="font-size:13px;color:#555;margin:4px 0;">📞 {_tr(lang, "conf_reception", phone=reception_phone)}</p>'
    if emergency_contact:
        contacts += f'<p style="font-size:13px;color:#555;margin:4px 0;">🆘 {_tr(lang, "conf_emergency", phone=emergency_contact)}</p>'
    if contacts:
        sections += f"""
        <tr>
            <td style="padding:0 0 12px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;">
                    <tr>
                        <td style="padding:16px 20px;">
                            <strong style="color:#333;font-size:13px;">{_tr(lang, 'conf_contacts')}</strong>
                            {contacts}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html {_html_lang_attrs(lang)}>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
</head>
<body style="margin:0;padding:0;background:#f0eeeb;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f0eeeb;">
        <tr>
            <td align="center" style="padding:40px 16px;">
                <table role="presentation" width="480" cellpadding="0" cellspacing="0" style="max-width:480px;background:#ffffff;border-radius:16px;box-shadow:0 2px 12px rgba(0,0,0,0.06);">
                    <tr>
                        <td style="padding:40px 32px 32px;">
                            <h1 style="margin:0 0 8px;font-size:20px;font-weight:600;color:#1a1a1a;">
                                {safe_residence_name}
                            </h1>

                            <p style="font-size:16px;line-height:1.5;color:#555;">
                                {greeting}
                            </p>
                            <p style="font-size:15px;line-height:1.5;color:#555;">
                                {_tr(lang, 'confirmation_intro', room=room_number)}
                            </p>

                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:24px 0;">
                                {sections}
                            </table>

                            <hr style="border:none;border-top:1px solid #e8e6e1;margin:28px 0 20px;">

                            <p style="margin:0;font-size:12px;line-height:1.5;color:#bbb;text-align:center;">
                                {BRAND_LINE}
                                <br>
                                {_tr(lang, 'conf_footer_contact')}
                            </p>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>"""
