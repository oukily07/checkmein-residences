"""Supabase Storage, via the service-role client. Identity documents and
signatures are guest PII — those buckets must be private, accessed only
through short-lived signed URLs, never public bucket paths. Residence logos are
fine as a public bucket since they're just branding assets.

Buckets + RLS policies are created in backend/supabase/schema.sql — run
that once against your project before uploads will work.
"""

import base64
import uuid

from app.core.config import settings
from app.core.supabase_client import get_supabase_admin

SIGNED_URL_EXPIRY_SECONDS = 60 * 60  # 1 hour — plenty for reception to view a doc


def _upload(bucket: str, path: str, data: bytes, content_type: str) -> str:
    client = get_supabase_admin()
    client.storage.from_(bucket).upload(path, data, {"content-type": content_type, "upsert": "true"})
    return path  # store the path, not a URL — private buckets need signing at read time


def get_signed_url(bucket: str, path: str, expires_in: int = SIGNED_URL_EXPIRY_SECONDS) -> str:
    client = get_supabase_admin()
    result = client.storage.from_(bucket).create_signed_url(path, expires_in)
    return result["signedURL"]


def upload_identity_image(residence_id: uuid.UUID, checkin_id: uuid.UUID, image_bytes: bytes, side: str = "front") -> str:
    path = f"{residence_id}/{checkin_id}/{side}_{uuid.uuid4()}.jpg"
    return _upload(settings.SUPABASE_BUCKET_IDENTITY, path, image_bytes, "image/jpeg")


def delete_identity_image(bucket: str, path: str) -> None:
    """Supprime une image du bucket identity. Best-effort — ne raise pas."""
    try:
        client = get_supabase_admin()
        client.storage.from_(bucket).remove([path])
    except Exception:
        pass


def upload_signature_image(residence_id: uuid.UUID, checkin_id: uuid.UUID, image_base64: str) -> str:
    # signature pad exports a data URL like "data:image/png;base64,...."
    _, _, b64data = image_base64.partition(",")
    b64 = b64data or image_base64
    # base64.b64decode lève binascii.Error/ValueError sur une entrée invalide
    # → un 500 sans garde. On convertit en ValueError explicite : l'endpoint
    # la traduit en 400 (payload client malformé, pas une erreur serveur).
    try:
        data = base64.b64decode(b64, validate=False)
    except (base64.binascii.Error, ValueError) as e:
        raise ValueError("Signature image is not valid base64") from e
    if not data:
        raise ValueError("Signature image is empty")
    path = f"{residence_id}/{checkin_id}/{uuid.uuid4()}.png"
    return _upload(settings.SUPABASE_BUCKET_SIGNATURES, path, data, "image/png")


def upload_residence_logo(residence_id: uuid.UUID, image_bytes: bytes, content_type: str = "image/png") -> str:
    """Logos live in a public bucket, so this returns a permanent public URL
    directly instead of a path-to-be-signed."""
    path = f"{residence_id}/{uuid.uuid4()}.png"
    client = get_supabase_admin()
    client.storage.from_(settings.SUPABASE_BUCKET_LOGOS).upload(path, image_bytes, {"content-type": content_type, "upsert": "true"})
    return client.storage.from_(settings.SUPABASE_BUCKET_LOGOS).get_public_url(path)
