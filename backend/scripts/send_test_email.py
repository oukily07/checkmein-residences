#!/usr/bin/env python3
"""Test d'envoi d'un email réel via Resend (smoke test).

Vérifie l'ensemble de la chaîne : clé API → domaine vérifié → Resend →
réception. Envoie le même template que le lien de réservation guest.

⚠️  L'email part avec un LIEN MORT de test (``/r/test-link-token``), exprès.
    Il ne débouche sur AUCUNE réservation réelle : il sert uniquement à
    valider que le canal Resend livre. Ne pas cliquer en attendant un vrai
    parcours guest — c'est le flux de production (generate_link contre le
    vrai projet Supabase) qui fabrique les liens réels.

Usage :

    python scripts/send_test_email.py --to votre@email.com

Sortie :
    - 0 et le message_id en cas de succès (email réellement envoyé)
    - 1 avec un message explicite si la config est incomplète
      (clé placeholder, domaine non vérifié, etc.)

À exécuter APRÈS avoir :
    1. collé la vraie clé API dans .env (RESEND_API_KEY=re_…)
    2. ajouté + vérifié le domaine dans le dashboard Resend
       (https://resend.com/domains)
    3. mis à jour RESEND_FROM_EMAIL dans .env (ex. noreply@votre-domaine.com)
"""

import argparse
import re
import sys

# Importe les settings depuis le .env du backend (chemin relatif au script).
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from app.core.config import settings  # noqa: E402
from app.services import email_service  # noqa: E402

# Les vraies clés Resend font ~35 chars (re_ + 32 alphanum). Le placeholder
# "re_..." (ou une valeur de ce genre) déclencherait un 401 à l'envoi.
_PLACEHOLDER_RE = re.compile(r"^re_\.{3,}$|^re_$|^re_xxx|^REPLACE|^votre|^your")


def _looks_like_placeholder(key: str | None) -> bool:
    if not key:
        return True
    return bool(_PLACEHOLDER_RE.match(key)) or len(key) < 12


def main() -> int:
    parser = argparse.ArgumentParser(description="Envoie un email de test via Resend")
    parser.add_argument("--to", required=True, help="Adresse email destinataire du test")
    args = parser.parse_args()

    # --- Garde-fous : config incomplète = message clair, pas de 401 cryptique ---
    if _looks_like_placeholder(settings.RESEND_API_KEY):
        print(
            "❌ RESEND_API_KEY dans backend/.env est un placeholder ou une clé "
            "incomplète (longueur < 12).\n"
            "   Colle ta vraie clé (https://resend.com/api-keys) dans backend/.env."
        )
        return 1

    print(f"Expéditeur configuré : {settings.RESEND_FROM_NAME} <{settings.RESEND_FROM_EMAIL}>")
    print(f"Envoi à : {args.to}")

    # Garde-fou anti-placeholder : un FRONTEND_URL de dev ou test donnerait un
    # lien mort/piégé au destinataire. Les emails réels (invitation admin, reset,
    # réservation) portent des liens generate_link du VRAI projet Supabase.
    bad_markers = ("localhost", "127.0.0.1", "0.0.0.0", "test.supabase.co", ".vercel.app")
    if any(m in settings.FRONTEND_URL.lower() for m in bad_markers):
        print(
            f"❌ FRONTEND_URL pointe vers un domaine de dev/test ({settings.FRONTEND_URL}).\n"
            "   L'email partirait avec un lien mort — refuse de l'envoyer.\n"
            "   Définis FRONTEND_URL=https://www.votre-domaine.com dans .env."
        )
        return 1

    try:
        result = email_service.send_booking_link_email(
            to_email=args.to,
            booking_url=f"{settings.FRONTEND_URL}/r/test-link-token",
            guest_name="Test",
            access_code=None,
            lang="fr",
        )
    except email_service.EmailError as e:
        # Un domaine non vérifié chez Resend remonte en 403 "domain not verified".
        if "403" in str(e) or "domain" in str(e).lower():
            print(
                "❌ L'envoi a été refusé par Resend (403). Le domaine n'est pas "
                "encore vérifié.\n"
                "   → https://resend.com/domains : ajoute ton domaine, colle les "
                "3 enregistrements DNS (SPF/DKIM/MX) chez ton registrar, puis "
                "clique Verify."
            )
        else:
            print(f"❌ Échec de l'envoi : {e}")
        return 1

    print(f"✅ Email envoyé — message_id : {result.get('message_id')}")
    print("   Vérifie la réception dans la boîte de réception du destinataire.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
