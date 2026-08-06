"""Unified messaging service abstracting WhatsApp via Infobip.

This service provides a single interface for sending and receiving messages
via WhatsApp, with the Infobip SDK implementation details encapsulated here.
Swapping providers (e.g., to Twilio or direct Meta API) only requires
changing this module.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.message import (
    Message,
    MessageDirection,
    MessageStatus,
    MessageType,
)
from app.models.message_thread import MessageThread, ThreadChannel, ThreadStatus

logger = logging.getLogger(__name__)


# ---- Exceptions -------------------------------------------------------------


class MessagingError(Exception):
    """Base exception for messaging errors."""

    pass


class ProviderError(MessagingError):
    """Error from the messaging provider (Infobip, etc.)."""

    pass


class ThreadNotFoundError(MessagingError):
    """Raised when a message thread is not found."""

    pass


class GuestNotFoundError(MessagingError):
    """Raised when a guest is not found."""

    pass


# ---- Provider abstraction ---------------------------------------------------


class MessagingProvider:
    """Base class for messaging providers."""

    def send_text_message(
        self,
        to_number: str,
        text: str,
        thread_id: uuid.UUID,
    ) -> Dict[str, Any]:
        """Send a free-form text message. Returns provider response dict."""
        raise NotImplementedError

    def send_template_message(
        self,
        to_number: str,
        template_name: str,
        template_language: str,
        parameters: Optional[Dict[str, Any]],
        thread_id: uuid.UUID,
    ) -> Dict[str, Any]:
        """Send a WhatsApp template message. Returns provider response dict."""
        raise NotImplementedError

    def parse_inbound_webhook(self, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse inbound webhook payload into normalized message dicts."""
        raise NotImplementedError

    def parse_delivery_report(self, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse delivery report webhook into normalized status updates."""
        raise NotImplementedError


class InfobipProvider(MessagingProvider):
    """Infobip WhatsApp Business API implementation."""

    def __init__(self):
        if not settings.INFOBIP_BASE_URL or not settings.INFOBIP_API_KEY:
            raise MessagingError(
                "Infobip n'est pas configuré : définissez INFOBIP_BASE_URL et "
                "INFOBIP_API_KEY sur Railway avant d'envoyer via WhatsApp."
            )
        try:
            from infobip_api_client import ApiClient, Configuration
            from infobip_api_client.api import MessagesApi
            # ⚠️ le SDK Infobip utilise `models` (pluriel) depuis la v5+ — l'ancien
            #   `model` (singulier) a disparu et faisait échouer l'import → WhatsApp
            #   retombait toujours en repli email. Le chemin `exceptions.ApiException`
            #   est également correct depuis cette version.
            from infobip_api_client.models import (
                MessagesApiMessage,
                MessagesApiMessageContent,
                MessagesApiMessageTextBody,
                MessagesApiToDestination,
                MessagesApiMessageDestination,
                MessagesApiMessageOptions,
                MessagesApiTrafficType,
                MessagesApiOutboundMessageChannel,
                MessagesApiMessageBodyType,
                MessagesApiRequest,
                MessagesApiRequestMessagesInner,
            )
            from infobip_api_client.exceptions import ApiException
        except ImportError as e:
            raise RuntimeError(
                "infobip-api-python-client is required. Run: pip install infobip-api-python-client"
            ) from e

        # Configure API client
        configuration = Configuration(
            host=settings.INFOBIP_BASE_URL,
            api_key={"APIKeyHeader": settings.INFOBIP_API_KEY},
            api_key_prefix={"APIKeyHeader": "App"},
        )
        self._api_client = ApiClient(configuration)
        self._messages_api = MessagesApi(self._api_client)

        # Store model classes
        self._Models = type(
            "Models",
            (),
            {
                "MessagesApiMessage": MessagesApiMessage,
                "MessagesApiMessageContent": MessagesApiMessageContent,
                "MessagesApiMessageTextBody": MessagesApiMessageTextBody,
                "MessagesApiToDestination": MessagesApiToDestination,
                "MessagesApiMessageDestination": MessagesApiMessageDestination,
                "MessagesApiMessageOptions": MessagesApiMessageOptions,
                "MessagesApiTrafficType": MessagesApiTrafficType,
                "MessagesApiOutboundMessageChannel": MessagesApiOutboundMessageChannel,
                "MessagesApiMessageBodyType": MessagesApiMessageBodyType,
                "MessagesApiRequest": MessagesApiRequest,
                "MessagesApiRequestMessagesInner": MessagesApiRequestMessagesInner,
                "ApiException": ApiException,
            },
        )

    def send_text_message(
        self,
        to_number: str,
        text: str,
        thread_id: uuid.UUID,
    ) -> Dict[str, Any]:
        """Send a free-form text message via WhatsApp."""
        models = self._Models

        # Build text body
        text_body = models.MessagesApiMessageTextBody(
            type=models.MessagesApiMessageBodyType.TEXT,
            text=text,
        )

        content = models.MessagesApiMessageContent(body=text_body)

        # ⚠️ SDK Infobip v6 : `destinations` attend un oneOf `MessagesApiMessageDestination`.
        #   Le passer directement en `to=` laisse actual_instance=None → sérialise en `null`
        #   → Infobip répond E500. Il faut TOUJOURS l'envelopper dans actual_instance.
        destination = models.MessagesApiMessageDestination(
            actual_instance=models.MessagesApiToDestination(to=to_number)
        )

        message = models.MessagesApiMessage(
            channel=models.MessagesApiOutboundMessageChannel.WHATSAPP,
            sender=settings.INFOBIP_SENDER_ID,
            destinations=[destination],
            content=content,
            options=models.MessagesApiMessageOptions(
                traffic_type=models.MessagesApiTrafficType.TRANSACTIONAL,
            ),
        )

        request = models.MessagesApiRequest(messages=[message])

        try:
            response = self._messages_api.send_messages_api_message(request)
            return self._extract_response(response)
        except models.ApiException as e:
            logger.error(f"Infobip API error sending text: {e.body}")
            raise ProviderError(f"Failed to send message: {e.body}") from e

    def send_template_message(
        self,
        to_number: str,
        template_name: str,
        template_language: str,
        parameters: Optional[Dict[str, Any]],
        thread_id: uuid.UUID,
        fallback_text: Optional[str] = None,
        url_button: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Send a WhatsApp template message via Infobip Messages API.

        Uses :class:`MessagesApiTemplateMessage` which is the SDK's dedicated
        template-message type (oneOf of MessagesApiRequestMessagesInner).
        The template must already be approved in the Infobip/Meta dashboard;
        if the API call fails, we fall back to :meth:`send_text_message` so
        the app keeps working (the message just goes as free-form text).

        Parameters are key-value pairs corresponding to placeholders in the
        approved template (e.g. ``{"1": "John", "2": "22:00"}`` for a template
        that has ``{{1}}`` and ``{{2}}`` in its body).

        ``fallback_text``: si fourni, ce texte clair est envoyé à la place du
        message générique quand l'envoi du template échoue — indispensable
        pour un lien de réservation (le repli doit contenir l'URL).

        ``url_button``: si fourni (``{"suffix": "/r/{token}"}``), ajoute un
        bouton URL au template — l'URL de base enregistrée dans le template
        Meta est complétée par ce suffixe dynamique. À utiliser pour les
        templates à bouton URL (approbation Meta plus facile).
        """
        from infobip_api_client.models import (  # noqa: PLC0415
            MessagesApiMessageDestination,
            MessagesApiToDestination,
            MessagesApiOutboundTemplateChannel,
            MessagesApiRequest,
            MessagesApiRequestMessagesInner,
            MessagesApiTemplate,
            MessagesApiTemplateMessage,
            MessagesApiTemplateMessageContent,
            MessagesApiTemplateOpenUrlButton,
            MessagesApiTemplateTextBody,
            MessagesApiTemplateBodyType,
            MessagesApiTemplateButtonType,
        )
        from infobip_api_client.exceptions import ApiException  # noqa: PLC0415

        template = MessagesApiTemplate(
            template_name=template_name,
            language=template_language,
        )

        # Build the text body with placeholder substitution parameters.
        # MessagesApiTemplateTextBody extends MessagesApiTemplateBody with
        # additional_properties for the placeholder key-value pairs.
        body = MessagesApiTemplateTextBody(type=MessagesApiTemplateBodyType.TEXT)
        if parameters:
            for k, v in parameters.items():
                if isinstance(v, str):
                    body.additional_properties[k] = v

        content = MessagesApiTemplateMessageContent(body=body)
        # Bouton URL optionnel : l'URL de base est enregistrée dans le template
        # Meta, on ne fournit que le suffixe dynamique (ex. ``/r/{token}``) qui
        # est ajouté à la fin de l'URL définie dans le template approuvé.
        if url_button and url_button.get("suffix"):
            content.buttons = [
                MessagesApiTemplateOpenUrlButton(
                    type=MessagesApiTemplateButtonType.OPEN_URL,
                    suffix=url_button["suffix"],
                )
            ]

        tmpl_msg = MessagesApiTemplateMessage(
            channel=MessagesApiOutboundTemplateChannel.WHATSAPP,
            sender=settings.INFOBIP_SENDER_ID,
            # ⚠️ oneOf : envelopper dans actual_instance, sinon destinations=[null] → E500
            destinations=[
                MessagesApiMessageDestination(
                    actual_instance=MessagesApiToDestination(to=to_number)
                )
            ],
            template=template,
            content=content,
        )

        request = MessagesApiRequest(
            messages=[MessagesApiRequestMessagesInner(actual_instance=tmpl_msg)],
        )

        try:
            response = self._messages_api.send_messages_api_message(request)
            return self._extract_response(response)
        except ApiException as e:
            logger.warning(
                "Template message '%s' failed via API (falling back to text): %s",
                template_name, e.body if hasattr(e, "body") else e,
            )
            # Fallback: send as plain text so the guest still gets the info
            body_text = fallback_text if fallback_text is not None else self._compose_fallback_text(template_name, parameters)
            text_msg = self.send_text_message(to_number, body_text, thread_id)
            return {"message_id": text_msg.get("message_id"), "status": "sent_fallback"}

    def parse_inbound_webhook(self, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse Infobip inbound webhook into normalized messages."""
        results = payload.get("results", [])
        normalized = []

        for result in results:
            message = result.get("message", {})
            if not message:
                continue

            content_text = None
            content_media_url = None
            content_media_type = None
            msg_type = MessageType.TEXT

            # Extract content based on message type
            if message.get("text"):
                content_text = message["text"].get("body")
                msg_type = MessageType.TEXT
            elif message.get("image"):
                content_media_url = message["image"].get("url")
                content_media_type = message["image"].get("mimeType")
                msg_type = MessageType.IMAGE
            elif message.get("video"):
                content_media_url = message["video"].get("url")
                content_media_type = message["video"].get("mimeType")
                msg_type = MessageType.VIDEO
            elif message.get("document"):
                content_media_url = message["document"].get("url")
                content_media_type = message["document"].get("mimeType")
                msg_type = MessageType.DOCUMENT
            elif message.get("audio"):
                content_media_url = message["audio"].get("url")
                content_media_type = message["audio"].get("mimeType")
                msg_type = MessageType.AUDIO
            elif message.get("location"):
                content_text = f"Location: {message['location'].get('latitude')}, {message['location'].get('longitude')}"
                msg_type = MessageType.LOCATION
            elif message.get("contacts"):
                content_text = "Contact card received"
                msg_type = MessageType.CONTACT
            elif message.get("interactive"):
                content_text = "Interactive message response"
                msg_type = MessageType.INTERACTIVE
            elif message.get("button"):
                content_text = message["button"].get("text", "Button response")
                msg_type = MessageType.INTERACTIVE

            normalized.append(
                {
                    "provider_message_id": message.get("messageId"),
                    "from_number": message.get("from", "").replace("whatsapp:", ""),
                    "to_number": message.get("to", "").replace("whatsapp:", ""),
                    "content_text": content_text,
                    "content_media_url": content_media_url,
                    "content_media_type": content_media_type,
                    "provider_received_at": self._parse_timestamp(message.get("receivedAt")),
                    "direction": MessageDirection.INBOUND,
                    "type": msg_type,
                    "raw_payload": result,
                }
            )

        return normalized

    def parse_delivery_report(self, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parse Infobip delivery report into status updates."""
        results = payload.get("results", [])
        normalized = []

        for result in results:
            message_id = result.get("messageId")
            if not message_id:
                continue

            status = result.get("status", {})
            normalized.append(
                {
                    "provider_message_id": message_id,
                    "status": self._map_delivery_status(status.get("name")),
                    "error_code": status.get("errorCode"),
                    "error_message": status.get("errorMessage"),
                    "delivered_at": self._parse_timestamp(result.get("doneAt")),
                    "raw_payload": result,
                }
            )

        return normalized

    @staticmethod
    def _compose_fallback_text(template_name: str, parameters: Optional[Dict[str, Any]]) -> str:
        """Human-readable fallback text when the template API call fails.

        Builds a message that makes sense even without the Meta-approved
        template — so the guest never misses important info just because
        the template submission hasn't been approved yet.
        """
        params = parameters or {}
        residence_name = params.get("residence_name", "")
        guest_name = params.get("guest_name", "")
        time_str = params.get("time", "")

        greeting = f"Bonjour {guest_name}" if guest_name else "Bonjour"
        residence_part = f" de {residence_name}" if residence_name else ""

        texts = {
            "dinner_reminder": (
                f"{greeting}{residence_part}, ceci est un rappel concernant "
                f"le dîner. Le restaurant ferme bientôt"
                + (f" à {time_str}" if time_str else "")
                + ". Nous vous invitons à vous y rendre maintenant pour profiter de votre repas. Bon appétit !"
            ),
            "breakfast_reminder": (
                f"{greeting}{residence_part}, le petit-déjeuner sera bientôt servi"
                + (f" à {time_str}" if time_str else "")
                + ". Bon appétit !"
            ),
            "lunch_reminder": (
                f"{greeting}{residence_part}, le déjeuner sera bientôt servi"
                + (f" à {time_str}" if time_str else "")
                + ". Bon appétit !"
            ),
            "checkout_reminder": (
                f"{greeting}{residence_part}, nous vous rappelons que l'heure limite "
                f"de check-out est"
                + (f" {time_str}" if time_str else " à 11h00")
                + ". Veuillez vous présenter à la réception pour régulariser votre situation. "
                "Merci de votre séjour !"
            ),
            "gym_motivation": (
                f"{greeting}{residence_part}, une petite séance de sport ? "
                "Notre salle de fitness est ouverte"
                + (f" jusqu'à {time_str}" if time_str else "")
                + ". Bouger un peu pendant votre séjour vous fera le plus grand bien ! 💪"
            ),
        }

        return texts.get(template_name, f"{greeting}{residence_part}, {template_name}.")

    def _extract_response(self, response: Any) -> Dict[str, Any]:
        """Extract relevant fields from Infobip send response."""
        # SDK v6 renvoie des modèles pydantic (MessageResponse / MessageResponseDetails),
        # pas des dicts → normaliser via to_dict() pour accéder aux champs avec .get().
        data = response.to_dict() if hasattr(response, "to_dict") else response
        messages = data.get("messages", []) if isinstance(data, dict) else []

        if messages and len(messages) > 0:
            msg = messages[0]
            if not isinstance(msg, dict):
                msg = msg.to_dict() if hasattr(msg, "to_dict") else {}
            status_obj = msg.get("status") or {}
            if not isinstance(status_obj, dict):
                status_obj = status_obj.to_dict() if hasattr(status_obj, "to_dict") else {}
            return {"message_id": msg.get("messageId"), "status": status_obj.get("name")}

        return {"message_id": None, "status": "unknown"}

    def _parse_timestamp(self, ts: Optional[str]) -> Optional[datetime]:
        """Parse ISO timestamp from Infobip."""
        if not ts:
            return None
        try:
            # Handle various formats
            if ts.endswith("Z"):
                ts = ts[:-1] + "+00:00"
            return datetime.fromisoformat(ts)
        except (ValueError, AttributeError):
            logger.warning(f"Failed to parse timestamp: {ts}")
            return None

    def _map_delivery_status(self, status: Optional[str]) -> MessageStatus:
        """Map Infobip delivery status to internal status."""
        if not status:
            return MessageStatus.PENDING

        status_lower = status.lower()
        if status_lower in ("sent", "accepted"):
            return MessageStatus.SENT
        elif status_lower in ("delivered", "received"):
            return MessageStatus.DELIVERED
        elif status_lower in ("read", "seen"):
            return MessageStatus.READ
        elif status_lower in ("failed", "rejected", "undelivered", "expired"):
            return MessageStatus.FAILED
        else:
            return MessageStatus.PENDING


# ---- Service functions ------------------------------------------------------


from functools import lru_cache


@lru_cache(maxsize=1)
def get_provider() -> MessagingProvider:
    """Get the configured messaging provider instance (cached singleton)."""
    provider_name = getattr(settings, "MESSAGING_PROVIDER", "infobip").lower()

    if provider_name == "infobip":
        return InfobipProvider()
    else:
        raise MessagingError(f"Unknown messaging provider: {provider_name}")


def _normalize_whatsapp_number(phone: str) -> str:
    """Normalize phone number to E.164 format for WhatsApp.

    Morocco-specific logic:
      - 06XXXXXXXX (local mobile)    → +2126XXXXXXXX
      - +336XXXXXXXX (French number)  → kept as is
      - 0XXXXXXXXX (any local)       → strip leading 0 → check prefix
      - If no country code detected, assume Moroccan mobile (+212).
    """
    digits = "".join(c for c in phone if c.isdigit())

    if not digits:
        return phone

    # Already has a '+' prefix and plausible length — trust it's E.164
    if phone.startswith("+") and len(digits) >= 10:
        return phone

    # International prefix "00" (Europe) → "+": "0033612345678" → "+33612345678"
    if digits.startswith("00"):
        return "+" + digits[2:]

    # Strip leading '0' (common in Morocco: 06XXXXXXXX, 05XXXXXXXX)
    if digits.startswith("0"):
        digits = digits[1:]

    # Detect country code: if digits starts with 212 → Moroccan number
    if digits.startswith("212"):
        return "+" + digits

    # 10 digits → probably a local number missing the country code
    if len(digits) == 9:
        # 9 digits after 0-strip → Moroccan mobile (6XXXXXXXX)
        return "+212" + digits

    # Fallback: assume Moroccan mobile and prepend +212
    return "+212" + digits


def is_whatsapp_configured() -> bool:
    """Vrai ssi l'infrastructure Infobip/WhatsApp est entièrement configurée.

    Le canal WhatsApp est le principal : sans ces quatre variables, l'envoi
    ne doit pas être tenté (repli email automatique).
    """
    return bool(
        settings.INFOBIP_BASE_URL
        and settings.INFOBIP_API_KEY
        and settings.INFOBIP_SENDER_ID
        and settings.INFOBIP_BOOKING_TEMPLATE_NAME
    )


def _booking_link_text(
    guest_name: str,
    booking_url: str,
    residence_name: Optional[str] = None,
) -> str:
    """Texte du lien de réservation envoyé en repli si le template WhatsApp
    n'est pas encore approuvé (Meta) ou tombe en erreur. Contient TOUJOURS
    l'URL — jamais un message sans le lien."""
    greeting = f"Bonjour {guest_name}" if guest_name else "Bonjour"
    residence_part = f" de {residence_name}" if residence_name else ""
    return (
        f"{greeting}{residence_part}, voici votre lien de réservation : {booking_url}.\n"
        "Cliquez pour accéder à votre appartement — le code d'accès vous sera "
        "communiqué après vérification de votre identité."
    )


def send_booking_link_whatsapp(
    to_phone: str,
    guest_name: str,
    booking_url: str,
    residence_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Envoie le lien de réservation par WhatsApp (canal principal).

    Passe par le template Meta ``INFOBIP_BOOKING_TEMPLATE_NAME`` : un message
    business-initiated vers un nouveau contact exige un template approuvé.
    Le template est envoyé dans la langue ``INFOBIP_BOOKING_TEMPLATE_LANG``
    (fr) — indépendante de la langue ``?lang=`` du guest, qui ne concerne que
    l'email repli et la page client (le template de réservation n'est approuvé
    qu'en français).
    Si le template échoue (non approuvé, langue inexistante, quota, …), le
    provider retombe sur un texte clair qui contient l'URL (via
    ``fallback_text``).

    Retourne la réponse du provider (``{"message_id", "status"}``). Lève
    ``MessagingError`` si Infobip n'est pas configuré ou si aucun numéro n'est
    fourni, ``ProviderError`` si l'envoi (template + texte) échoue.

    NB : pas de DB ici — les réponses WhatsApp du client créent le thread via
    ``process_inbound_webhook`` existant.
    """
    if not is_whatsapp_configured():
        raise MessagingError(
            "Infobip/WhatsApp n'est pas configuré (INFOBIP_BASE_URL, INFOBIP_API_KEY, "
            "INFOBIP_SENDER_ID, INFOBIP_BOOKING_TEMPLATE_NAME requis)."
        )

    if not to_phone:
        raise MessagingError("Guest has no phone number")

    to_number = _normalize_whatsapp_number(to_phone)

    # Deux formes de template Meta :
    #  - corps {{2}} = lien complet (INFOBIP_BOOKING_URL_BUTTON=False, défaut) ;
    #  - bouton URL, suffixe dynamique /r/{token} (INFOBIP_BOOKING_URL_BUTTON=True,
    #    forme recommandée par Meta pour les liens).
    if settings.INFOBIP_BOOKING_URL_BUTTON:
        parameters = {"1": guest_name or "Cher voyageur"}
        # booking_url = FRONTEND_URL + "/r/{token}". Le suffixe du bouton est
        # envoyé SANS slash initial : le template enregistre l'URL de base avec
        # son propre « / » devant le placeholder (ex. ``https://site.com{{2}}``
        # OU ``https://site.com/{{2}}`` — on garde la forme ``/{{2}}``). Le
        # slash final de l'URL et le slash initial du chemin ne doivent pas se
        # cumuler en ``//``.
        base = settings.FRONTEND_URL.rstrip("/")
        suffix = booking_url[len(base):] if booking_url.startswith(base) else booking_url
        suffix = suffix.lstrip("/")
        url_button = {"suffix": suffix}
    else:
        parameters = {"1": guest_name or "Cher voyageur", "2": booking_url}
        url_button = None

    provider = get_provider()
    response = provider.send_template_message(
        to_number,
        settings.INFOBIP_BOOKING_TEMPLATE_NAME,  # type: ignore[arg-type] — garanti par is_whatsapp_configured()
        settings.INFOBIP_BOOKING_TEMPLATE_LANG,
        parameters,
        None,  # pas de thread pour un premier contact de réservation
        fallback_text=_booking_link_text(guest_name, booking_url, residence_name),
        url_button=url_button,
    )

    if not response.get("message_id"):
        raise ProviderError(
            f"Infobip n'a retourné aucun message_id pour le lien de réservation "
            f"(statut: {response.get('status')})"
        )

    return response


def get_or_create_thread(
    db: Session,
    residence_id: uuid.UUID,
    guest_id: uuid.UUID,
    channel: ThreadChannel,
    external_contact_id: str,
) -> MessageThread:
    """Get existing thread or create a new one."""
    thread = (
        db.query(MessageThread)
        .filter(
            MessageThread.residence_id == residence_id,
            MessageThread.guest_id == guest_id,
            MessageThread.channel == channel,
            MessageThread.external_contact_id == external_contact_id,
        )
        .first()
    )

    if thread:
        return thread

    thread = MessageThread(
        residence_id=residence_id,
        guest_id=guest_id,
        channel=channel,
        external_contact_id=external_contact_id,
        status=ThreadStatus.OPEN,
    )
    db.add(thread)
    db.flush()
    return thread


def send_message_to_guest(
    db: Session,
    residence_id: uuid.UUID,
    thread_id: uuid.UUID,
    content_text: str,
    current_user_id: Optional[uuid.UUID] = None,
) -> Message:
    """Send a text message to a guest via WhatsApp."""
    thread = db.query(MessageThread).filter(MessageThread.id == thread_id).first()
    if not thread:
        raise ThreadNotFoundError(f"Thread {thread_id} not found")

    if thread.residence_id != residence_id:
        raise ThreadNotFoundError("Thread does not belong to this residence")

    if thread.status != ThreadStatus.OPEN:
        raise MessagingError(f"Cannot send to thread with status: {thread.status}")

    guest = db.query(Guest).filter(Guest.id == thread.guest_id).first()
    if not guest or not guest.phone:
        raise GuestNotFoundError("Guest has no phone number")

    # Normalize phone for WhatsApp
    to_number = _normalize_whatsapp_number(guest.phone)

    # Create outbound message record (pending)
    message = Message(
        thread_id=thread_id,
        direction=MessageDirection.OUTBOUND,
        type=MessageType.TEXT,
        status=MessageStatus.PENDING,
        content_text=content_text,
    )
    db.add(message)
    db.flush()

    try:
        # Send via provider
        provider = get_provider()
        response = provider.send_text_message(to_number, content_text, thread_id)

        # Update message with provider response
        message.provider_message_id = response.get("message_id")
        message.status = MessageStatus.SENT

    except ProviderError as e:
        message.status = MessageStatus.FAILED
        message.error_code = "PROVIDER_ERROR"
        message.error_message = str(e)
        logger.error(f"Failed to send message {message.id}: {e}")

    # Update thread
    thread.last_message_preview = content_text[:100]
    thread.last_message_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(message)
    return message


def send_template_to_guest(
    db: Session,
    residence_id: uuid.UUID,
    thread_id: uuid.UUID,
    template_name: str,
    template_language: str = "en_US",
    parameters: Optional[Dict[str, Any]] = None,
) -> Message:
    """Send a WhatsApp template message to a guest."""
    thread = db.query(MessageThread).filter(MessageThread.id == thread_id).first()
    if not thread:
        raise ThreadNotFoundError(f"Thread {thread_id} not found")

    if thread.residence_id != residence_id:
        raise ThreadNotFoundError("Thread does not belong to this residence")

    guest = db.query(Guest).filter(Guest.id == thread.guest_id).first()
    if not guest or not guest.phone:
        raise GuestNotFoundError("Guest has no phone number")

    to_number = _normalize_whatsapp_number(guest.phone)

    # Create message record
    message = Message(
        thread_id=thread_id,
        direction=MessageDirection.OUTBOUND,
        type=MessageType.TEMPLATE,
        status=MessageStatus.PENDING,
        content_text=f"[Template: {template_name}]",
        template_name=template_name,
        template_language=template_language,
        template_parameters=parameters,
    )
    db.add(message)
    db.flush()

    try:
        provider = get_provider()
        response = provider.send_template_message(
            to_number, template_name, template_language, parameters, thread_id
        )

        message.provider_message_id = response.get("message_id")
        message.status = MessageStatus.SENT

    except ProviderError as e:
        message.status = MessageStatus.FAILED
        message.error_code = "PROVIDER_ERROR"
        message.error_message = str(e)

    thread.last_message_preview = f"[Template: {template_name}]"
    thread.last_message_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(message)
    return message


def process_inbound_webhook(
    db: Session,
    payload: Dict[str, Any],
) -> List[Message]:
    """Process inbound webhook from provider (Infobip).

    Creates/updates threads and messages for incoming guest messages.
    """
    provider = get_provider()
    normalized_messages = provider.parse_inbound_webhook(payload)
    created_messages = []

    for norm_msg in normalized_messages:
        # Find or create thread
        from_number = norm_msg["from_number"]
        to_number = norm_msg["to_number"]

        # Find guest by phone (normalized)
        guest = (
            db.query(Guest)
            .filter(Guest.phone.ilike(f"%{from_number[-10:]}%"))
            .first()
        )

        if not guest:
            logger.warning(f"Inbound message from unknown guest: {from_number}")
            continue

        # Get residence from guest
        residence_id = guest.residence_id

        # Get or create thread
        thread = get_or_create_thread(
            db,
            residence_id=residence_id,
            guest_id=guest.id,
            channel=ThreadChannel.WHATSAPP,
            external_contact_id=from_number,
        )

        # Check for duplicate (idempotency via provider_message_id)
        if norm_msg.get("provider_message_id"):
            existing = (
                db.query(Message)
                .filter(Message.provider_message_id == norm_msg["provider_message_id"])
                .first()
            )
            if existing:
                logger.info(f"Duplicate inbound message ignored: {norm_msg['provider_message_id']}")
                continue

        # Create message
        message = Message(
            thread_id=thread.id,
            direction=norm_msg["direction"],
            type=norm_msg["type"],
            status=MessageStatus.DELIVERED,  # Inbound is already delivered
            content_text=norm_msg.get("content_text"),
            content_media_url=norm_msg.get("content_media_url"),
            content_media_type=norm_msg.get("content_media_type"),
            provider_message_id=norm_msg.get("provider_message_id"),
            provider_received_at=norm_msg.get("provider_received_at"),
        )
        db.add(message)

        # Update thread
        preview = norm_msg.get("content_text") or f"[{norm_msg['type'].value}]"
        thread.last_message_preview = preview[:100]
        thread.last_message_at = norm_msg.get("provider_received_at") or datetime.now(timezone.utc)
        thread.unread_count += 1

        created_messages.append(message)

    db.commit()
    return created_messages


def process_delivery_report(
    db: Session,
    payload: Dict[str, Any],
) -> int:
    """Process delivery report webhook from provider.

    Updates message statuses based on delivery receipts.
    Returns count of updated messages.
    """
    provider = get_provider()
    updates = provider.parse_delivery_report(payload)
    updated = 0

    for update in updates:
        msg = (
            db.query(Message)
            .filter(Message.provider_message_id == update["provider_message_id"])
            .first()
        )

        if not msg:
            logger.warning(f"Delivery report for unknown message: {update['provider_message_id']}")
            continue

        msg.status = update["status"]
        if update.get("error_code"):
            msg.error_code = update["error_code"]
        if update.get("error_message"):
            msg.error_message = update["error_message"]

        updated += 1

    if updated:
        db.commit()

    return updated


def get_threads_for_residence(
    db: Session,
    residence_id: uuid.UUID,
    status: Optional[ThreadStatus] = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[List[MessageThread], int]:
    """Get paginated threads for a residence."""
    query = db.query(MessageThread).filter(MessageThread.residence_id == residence_id)

    if status:
        query = query.filter(MessageThread.status == status)

    total = query.count()

    threads = (
        query.order_by(MessageThread.last_message_at.desc().nullslast())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Enrich with guest info
    for thread in threads:
        guest = db.query(Guest).filter(Guest.id == thread.guest_id).first()
        if guest:
            thread.guest_name = f"{guest.first_name or ''} {guest.last_name or ''}".strip() or None
            thread.guest_phone = guest.phone

    return threads, total


def get_thread_with_messages(
    db: Session,
    residence_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_limit: int = 100,
) -> Optional[MessageThread]:
    """Get a thread with its messages."""
    thread = (
        db.query(MessageThread)
        .filter(MessageThread.id == thread_id, MessageThread.residence_id == residence_id)
        .first()
    )

    if not thread:
        return None

    # Load messages
    thread.messages = (
        db.query(Message)
        .filter(Message.thread_id == thread_id)
        .order_by(Message.created_at.asc())
        .limit(message_limit)
        .all()
    )

    # Enrich with guest
    guest = db.query(Guest).filter(Guest.id == thread.guest_id).first()
    if guest:
        thread.guest_name = f"{guest.first_name or ''} {guest.last_name or ''}".strip() or None
        thread.guest_phone = guest.phone

    return thread


def mark_thread_read(
    db: Session,
    residence_id: uuid.UUID,
    thread_id: uuid.UUID,
) -> bool:
    """Mark all messages in a thread as read (clear unread count)."""
    thread = (
        db.query(MessageThread)
        .filter(MessageThread.id == thread_id, MessageThread.residence_id == residence_id)
        .first()
    )

    if not thread:
        return False

    thread.unread_count = 0
    db.commit()
    return True


# Import Guest model for use in service functions
from app.models.guest import Guest  # noqa: E402