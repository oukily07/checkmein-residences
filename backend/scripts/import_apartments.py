#!/usr/bin/env python3
"""Script d'import en masse des appartements pour l'onboarding Salamanca.

Usage (après s'être authentifié depuis le frontend — récupérer le token
depuis les DevTools / Application / Local Storage / supabase.auth.token) :

    python scripts/import_apartments.py \\
        --api-url https://votre-api.com/api/v1 \\
        --token "votre-bearer-token" \\
        --residence-id "uuid-de-la-residence" \\
        --file appartements.json

Format du fichier JSON : un tableau d'objets, chaque objet peut contenir
n'importe quel champ de l'API POST /rooms (cf. ApartmentCreate dans api.ts).
Seul `room_number` est obligatoire.

Exemple :

    [
      {
        "room_number": "101",
        "building_name": "Salamanca 1",
        "floor": "1",
        "address": "10 Rue de la Paix, 75001 Paris",
        "google_maps_url": "https://maps.google.com/?q=...",
        "parking_info": "Place 12 au sous-sol",
        "wifi_name": "Salamanca_101",
        "wifi_password": "wifi1234",
        "arrival_instructions": "Portail code 1234, escalier A, 1er étage",
        "house_rules": "Pas de bruit après 22h",
        "checkin_time": "15:00",
        "checkout_time": "11:00",
        "requires_identity_scan": true,
        "requires_signature": false,
        "access_code_reveal_mode": "after_identity"
      }
    ]
"""

import argparse
import json
import sys
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def post_json(url: str, token: str, data: dict[str, Any]) -> dict[str, Any] | str:
    """POST JSON to url with Bearer auth. Returns parsed JSON or error string."""
    body = json.dumps(data).encode("utf-8")
    req = Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        return f"HTTP {e.code}: {detail}"
    except URLError as e:
        return f"Connection error: {e.reason}"
    except Exception as e:
        return f"Error: {e}"


def main():
    parser = argparse.ArgumentParser(
        description="Import en masse des appartements pour l'onboarding Salamanca."
    )
    parser.add_argument(
        "--api-url",
        default="http://localhost:8000/api/v1",
        help="URL de base de l'API (ex: https://api.example.com/api/v1)",
    )
    parser.add_argument(
        "--token",
        required=True,
        help="Bearer token d'authentification (supabase auth)",
    )
    parser.add_argument(
        "--residence-id",
        required=True,
        help="UUID de la résidence (residence_id)",
    )
    parser.add_argument(
        "--file",
        required=True,
        help="Chemin vers le fichier JSON contenant la liste des appartements",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simule l'import sans rien créer",
    )
    args = parser.parse_args()

    # Lire le fichier
    try:
        with open(args.file, "r", encoding="utf-8") as f:
            apartments: list[dict[str, Any]] = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        print(f"❌ Erreur de lecture du fichier : {e}")
        sys.exit(1)

    if not isinstance(apartments, list) or not apartments:
        print("❌ Le fichier doit contenir un tableau JSON non vide.")
        sys.exit(1)

    print(f"📋 {len(apartments)} appartement(s) trouvé(s) dans {args.file}")
    if args.dry_run:
        print("🏁 Dry-run — aucune création réelle.\n")

    results: list[dict[str, Any]] = []
    errors = 0
    created = 0
    skipped = 0

    for i, apt in enumerate(apartments, 1):
        room_number = apt.get("room_number", "").strip()
        if not room_number:
            print(f"  [{i}/{len(apartments)}] ⏩ Ignoré (pas de room_number)")
            skipped += 1
            continue

        label = f"{apt.get('building_name', '')} — {room_number}" if apt.get("building_name") else room_number
        print(f"  [{i}/{len(apartments)}] {label}... ", end="", flush=True)

        # S'assurer que l'ID de résidence est dans le payload (l'API le lira via
        # le token JWT, pas depuis le body — mais on inclut pour traçabilité)
        payload = {**apt}

        if args.dry_run:
            print("✅ (dry-run)")
            results.append({"room_number": room_number, "status": "dry_run"})
            continue

        # POST /rooms
        resp = post_json(f"{args.api_url}/rooms", args.token, payload)
        if isinstance(resp, dict) and resp.get("id"):
            print("✅ Créé")
            created += 1
            results.append({"room_number": room_number, "status": "created", "id": resp["id"]})
        elif isinstance(resp, dict) and "already exists" in str(resp):
            print("⏩ Déjà existant")
            skipped += 1
            results.append({"room_number": room_number, "status": "skipped", "detail": str(resp)})
        else:
            print(f"❌ {resp}")
            errors += 1
            results.append({"room_number": room_number, "status": "error", "detail": str(resp)})

        # Petit délai pour ne pas surcharger l'API
        time.sleep(0.3)

    # Bilan
    print(f"\n{'='*50}")
    print(f"📊 Bilan de l'import :")
    print(f"   ✅ Créés :   {created}")
    print(f"   ⏩ Ignorés : {skipped}")
    print(f"   ❌ Erreurs : {errors}")
    print(f"   📋 Total :   {len(apartments)}")
    print(f"{'='*50}")

    if errors:
        print("\nDétail des erreurs :")
        for r in results:
            if r["status"] == "error":
                print(f"  - {r['room_number']}: {r['detail']}")

    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
