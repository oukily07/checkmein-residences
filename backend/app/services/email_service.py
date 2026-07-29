"""Email service using Resend for transactional email delivery.

Used as PRIMARY channel for booking links and checkout reminders.
Environnement requis :
  RESEND_API_KEY=<re_xxxx>   # clé API Resend (https://resend.com)
  RESEND_FROM_EMAIL=noreply@votre-domaine.com  # expéditeur vérifié
"""

import logging
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmailError(Exception):
    """Erreur d'envoi d'email."""


def send_booking_link_email(
    to_email: str,
    booking_url: str,
    guest_name: Optional[str] = None,
    residence_name: Optional[str] = None,
    access_code: Optional[str] = None,
) -> dict:
    """Envoie le lien de réservation par email via Resend.

    Args:
        to_email: Adresse email du destinataire.
        booking_url: URL complète du lien de réservation.
        guest_name: Prénom du client (optionnel, pour personnaliser).
        residence_name: Nom de la résidence (optionnel).
        access_code: Code d'accès TTLock (optionnel, affiché dans l'email).

    Returns:
        Dictionnaire avec "message_id" en cas de succès.

    Raises:
        EmailError: Si l'envoi échoue.
    """
    if not settings.RESEND_API_KEY:
        raise EmailError("RESEND_API_KEY n'est pas configuré")

    greeting = f"Bonjour {guest_name}" if guest_name else "Bonjour"
    residence_part = f" pour {residence_name}" if residence_name else ""
    subject = f"Votre lien d'accès{residence_part}"

    # Construction du HTML
    html = _build_html_email(
        greeting=greeting,
        residence_name=residence_name,
        booking_url=booking_url,
        access_code=access_code,
    )

    return _send_via_resend(to_email, subject, html)


def send_checkout_reminder_email(
    to_email: str,
    guest_name: Optional[str] = None,
    checkout_time: str = "11:00",
    room_number: Optional[str] = None,
    parking_info: Optional[str] = None,
    residence_name: Optional[str] = None,
) -> dict:
    """Envoie un rappel de check-out par email via Resend.

    Args:
        to_email: Adresse email du destinataire.
        guest_name: Prénom du client.
        checkout_time: Heure limite de départ (ex. "11:00").
        room_number: Numéro d'appartement.
        parking_info: Infos parking.
        residence_name: Nom de la résidence.

    Returns:
        Dictionnaire avec "message_id" en cas de succès.
    """
    if not settings.RESEND_API_KEY:
        raise EmailError("RESEND_API_KEY n'est pas configuré")

    greeting = f"Bonjour {guest_name}" if guest_name else "Bonjour"
    residence_part = f" — {residence_name}" if residence_name else ""
    subject = f"Rappel : votre check-out est demain{residence_part}"

    html = _build_reminder_html(
        greeting=greeting,
        residence_name=residence_name,
        checkout_time=checkout_time,
        room_number=room_number,
        parking_info=parking_info,
    )

    return _send_via_resend(to_email, subject, html)


def _send_via_resend(to_email: str, subject: str, html: str) -> dict:
    """Envoie un email via l'API Resend."""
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


def _build_html_email(
    greeting: str,
    residence_name: Optional[str],
    booking_url: str,
    access_code: Optional[str],
) -> str:
    """Construit le HTML de l'email de réservation."""
    hotel_line = f"<p style='font-size:16px;line-height:1.5;color:#555;'>{greeting} !<br>Voici votre lien pour accéder à votre hébergement{residence_name or ''}.</p>"

    code_block = ""
    if access_code:
        code_block = f"""
        <div style="background:#f4f2ef;border-radius:12px;padding:20px;text-align:center;margin:24px 0;">
            <p style="margin:0 0 8px 0;font-size:13px;color:#888;text-transform:uppercase;letter-spacing:1px;">
                Votre code d'accès
            </p>
            <p style="margin:0;font-family:'Courier New',monospace;font-size:28px;font-weight:700;color:#3b5e4a;letter-spacing:6px;">
                {access_code}
            </p>
        </div>
        <p style="font-size:14px;line-height:1.5;color:#777;">
            Ce code vous servira à déverrouiller la porte connectée de votre logement.
        </p>"""

    return f"""<!DOCTYPE html>
<html lang="fr">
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
                                {residence_name or "Résidences Salamanca"}
                            </h1>
                            {hotel_line}

                            <!-- CTA button -->
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:24px 0;">
                                <tr>
                                    <td align="center">
                                        <a href="{booking_url}"
                                           style="display:inline-block;background:#b8a478;color:#ffffff;text-decoration:none;
                                                  font-size:16px;font-weight:500;padding:14px 36px;border-radius:10px;">
                                            Accéder à mon logement
                                        </a>
                                    </td>
                                </tr>
                            </table>

                            <p style="font-size:14px;line-height:1.5;color:#999;text-align:center;">
                                Si le bouton ne fonctionne pas, copiez ce lien dans votre navigateur :
                                <br>
                                <a href="{booking_url}" style="color:#b8a478;word-break:break-all;font-size:13px;">{booking_url}</a>
                            </p>

                            {code_block}

                            <hr style="border:none;border-top:1px solid #e8e6e1;margin:28px 0 20px;">

                            <p style="margin:0;font-size:12px;line-height:1.5;color:#bbb;text-align:center;">
                                Résidences Salamanca &middot; Marrakech, Maroc
                                <br>
                                Si vous n'avez pas réservé, ignorez cet email.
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
) -> str:
    """Construit le HTML de l'email de rappel de check-out."""
    room_line = f"Appartement {room_number}" if room_number else "votre logement"
    parking_line = ""
    if parking_info:
        parking_line = f"""
        <tr>
            <td style="padding:8px 0;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                    <tr>
                        <td width="32" valign="top" style="font-size:18px;color:#b8a478;">🅿</td>
                        <td style="font-size:14px;line-height:1.5;color:#555;">
                            <strong style="color:#333;">Parking</strong><br>
                            {parking_info}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="fr">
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
                                🏡 {residence_name or "Résidences Salamanca"}
                            </h1>

                            <p style="font-size:16px;line-height:1.5;color:#555;">
                                {greeting},
                            </p>
                            <p style="font-size:15px;line-height:1.5;color:#555;">
                                Ceci est un rappel amical : votre check-out pour <strong>{room_line}</strong> est prévu <strong>demain</strong>.
                            </p>

                            <!-- Info card -->
                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;margin:24px 0;">
                                <tr>
                                    <td style="padding:20px;">
                                        <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                                            <tr>
                                                <td width="32" valign="top" style="font-size:18px;color:#b8a478;">⏰</td>
                                                <td style="font-size:14px;line-height:1.5;color:#555;">
                                                    <strong style="color:#333;">Heure limite de départ</strong><br>
                                                    Veuillez libérer {room_line} avant <strong>{checkout_time}</strong>.
                                                </td>
                                            </tr>
                                        </table>
                                        {parking_line}
                                    </td>
                                </tr>
                            </table>

                            <p style="font-size:14px;line-height:1.5;color:#777;">
                                Merci de préparer vos affaires et de vérifier que vous n'avez rien oublié.
                                Si vous avez besoin de prolonger votre séjour, contactez votre hôte.
                            </p>

                            <hr style="border:none;border-top:1px solid #e8e6e1;margin:28px 0 20px;">

                            <p style="margin:0;font-size:12px;line-height:1.5;color:#bbb;text-align:center;">
                                Résidences Salamanca &middot; Marrakech, Maroc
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
) -> dict:
    """Envoie un email de confirmation récapitulatif après complétion du
    check-in. Contient toutes les informations pratiques de l'appartement.

    Cet email est envoyé AUTOMATIQUEMENT quand le client termine son
    parcours (identity scan + signature), en plus de la page de confirmation.
    """
    if not settings.RESEND_API_KEY:
        raise EmailError("RESEND_API_KEY n'est pas configuré")

    greeting = f"Bonjour {guest_name}" if guest_name else "Bonjour"
    residence_part = f" — {residence_name}" if residence_name else ""
    subject = f"Bienvenue dans votre appartement{residence_part}"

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
) -> str:
    """Construit le HTML de l'email de confirmation récapitulatif."""
    sections = ""

    # Code d'accès
    if access_code:
        sections += f"""
        <tr>
            <td style="padding:0 0 16px;">
                <div style="background:#f4f2ef;border-radius:12px;padding:20px;text-align:center;">
                    <p style="margin:0 0 8px;font-size:13px;color:#888;text-transform:uppercase;letter-spacing:1px;">
                        Votre code d'accès
                    </p>
                    <p style="margin:0;font-family:'Courier New',monospace;font-size:28px;font-weight:700;color:#3b5e4a;letter-spacing:6px;">
                        {access_code}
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
                                        {'📍' if address else ''} {address or ''}
                                    </td>
                                </tr>"""
        if google_maps_url:
            sections += f"""
                                <tr>
                                    <td style="padding:0 0 4px;">
                                        <a href="{google_maps_url}" style="color:#b8a478;font-size:13px;text-decoration:underline;">
                                            Voir sur Google Maps →
                                        </a>
                                    </td>
                                </tr>"""
        if parking_info:
            sections += f"""
                                <tr>
                                    <td style="padding:4px 0 0;font-size:13px;color:#555;">
                                        🅿 {parking_info}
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
                            <strong style="color:#333;">Arrivée</strong><br>
                            {checkin_time}
                        </td>"""
        if checkout_time:
            time_cells += f"""
                        <td width="50%" style="padding:8px 0 8px 8px;font-size:13px;color:#555;">
                            <strong style="color:#333;">Départ</strong><br>
                            {checkout_time}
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
                                        <strong style="color:#333;">WiFi</strong><br>
                                        Réseau : {wifi_name}<br>
                                        {f'Mot de passe : {wifi_password}' if wifi_password else ''}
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
                            <strong style="color:#333;">🏠 Instructions d'arrivée</strong><br>
                            {arrival_instructions}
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
                            <strong style="color:#333;">📋 Règlement intérieur</strong><br>
                            {house_rules}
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
                            <strong style="color:#333;">📖 Guide de la résidence</strong><br>
                            {residence_guide}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    # Contacts
    contacts = ""
    if reception_phone:
        contacts += f'<p style="font-size:13px;color:#555;margin:4px 0;">📞 Réception : {reception_phone}</p>'
    if emergency_contact:
        contacts += f'<p style="font-size:13px;color:#555;margin:4px 0;">🆘 Urgence : {emergency_contact}</p>'
    if contacts:
        sections += f"""
        <tr>
            <td style="padding:0 0 12px;">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f8f6f3;border-radius:12px;">
                    <tr>
                        <td style="padding:16px 20px;">
                            <strong style="color:#333;font-size:13px;">Contacts utiles</strong>
                            {contacts}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="fr">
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
                                {residence_name or "Résidences Salamanca"}
                            </h1>

                            <p style="font-size:16px;line-height:1.5;color:#555;">
                                {greeting} !
                            </p>
                            <p style="font-size:15px;line-height:1.5;color:#555;">
                                Votre check-in est terminé. Bienvenue dans l'appartement <strong>{room_number}</strong>.
                                Vous trouverez ci-dessous toutes les informations nécessaires pour votre séjour.
                            </p>

                            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:24px 0;">
                                {sections}
                            </table>

                            <hr style="border:none;border-top:1px solid #e8e6e1;margin:28px 0 20px;">

                            <p style="margin:0;font-size:12px;line-height:1.5;color:#bbb;text-align:center;">
                                Résidences Salamanca &middot; Marrakech, Maroc
                                <br>
                                Pour toute question, contactez votre hôte.
                            </p>
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
    </table>
</body>
</html>"""
