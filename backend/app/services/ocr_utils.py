"""OCR utility helpers — Levenshtein distance, field verification, suggestions.

These are used *after* OCR extraction to help the guest verify and correct
their identity fields before confirming.  The two use cases:

1. **Auto-filled fields (high/medium confidence)** — the guest reviews
   what OCR filled in and fixes typos.  The field-level verify endpoint
   highlights which characters differ from the extraction.

2. **Supervised manual entry (low confidence)** — the guest types their
   fields by hand.  The verify endpoint checks each field against what
   OCR saw (even if it was too garbled to auto-fill) and suggests the
   correct spelling whenever Levenshtein distance is small enough.
"""

import logging
import re
import unicodedata

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Levenshtein distance (iterative, O(n*m))
# ---------------------------------------------------------------------------


def levenshtein(a: str, b: str) -> int:
    """Return the edit distance between two strings.

    The implementation uses a single-row optimisation (O(min(n,m)) space)
    and runs in O(n*m) time, which is fine for short identity fields.
    """
    if len(a) > len(b):
        a, b = b, a  # ensure a is the shorter string
    if not a:
        return len(b)

    prev_row = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr_row = [i + 1]
        for j, cb in enumerate(b):
            cost = 0 if ca == cb else 1
            curr_row.append(
                min(
                    curr_row[j] + 1,       # deletion
                    prev_row[j + 1] + 1,    # insertion
                    prev_row[j] + cost,      # substitution
                )
            )
        prev_row = curr_row
    return prev_row[-1]


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

_NORMALISE_RE = re.compile(r"[^a-z0-9]")


def _normalise(value: str) -> str:
    """Strip accents, punctuation, and case for consistent comparison.

    ``"ZAINEB"``, ``"Zaïneb"``, ``"Za i n e b"`` all normalise to
    ``"zaineb"``.
    """
    value = unicodedata.normalize("NFKD", value)
    value = value.encode("ascii", "ignore").decode("ascii")
    return _NORMALISE_RE.sub("", value.lower())


# ---------------------------------------------------------------------------
# Image validation — magic bytes + dimensions, sans dépendance (anti-SVG,
# anti-decompression-bomb). Vérifié AVANT tout décodage pixel par cv2/doctr.
# ---------------------------------------------------------------------------

# Plafonds anti « decompression bomb » : on lit les dimensions DANS l'en-tête
# (pas de décodage) avant de laisser OpenCV décompresser l'image. Une image
# « bombe » déclare des dimensions énormes sous quelques Ko et ferait allouer
# des Go en RAM à cv2.imdecode — DoS mémoire sur le worker.
_MAX_IMAGE_DIMENSION = 12000      # px par côté
_MAX_IMAGE_PIXELS = 60_000_000    # 60 MP — largement au-dessus d'une photo téléphone


def _detect_image_format(data: bytes) -> str | None:
    """Magic bytes → format. Renvoie None si ce n'est pas une image raster
    supportée. Rejette notamment les SVG (XML) — qui peuvent contenir du
    JavaScript — et les fichiers non-image déclarés ``image/*`` par le client
    (le content-type est fourni par le client, il ne fait PAS foi)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "gif"
    if data.startswith(b"BM"):
        return "bmp"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    """Dimensions JPEG lues sur les marqueurs SOF — sans décoder l'image.

    Structure : ``FF C0..CF`` puis longueur (2 octets), précision (1),
    hauteur (2), largeur (2), big-endian. On saute les segments connus jusqu'à
    un SOF. Renvoie ``None`` si introuvable (JPEG rare/tronqué) — on retombe
    alors sur le plafond par défaut (le fichier passe, l'OCR décidera)."""
    i = 2  # après FF D8
    n = len(data)
    while i + 9 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (
            0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
        ):
            height = (data[i + 5] << 8) | data[i + 6]
            width = (data[i + 7] << 8) | data[i + 8]
            return width, height
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2  # marqueur sans longueur
            continue
        seg_len = (data[i + 2] << 8) | data[i + 3]
        if seg_len < 2:
            return None
        i += 2 + seg_len
    return None


def _png_dimensions(data: bytes) -> tuple[int, int] | None:
    """Dimensions PNG depuis le chunk IHDR (signature 8 + longueur 4 +
    type 4 = largeur à l'offset 16, hauteur à 20, big-endian)."""
    if len(data) < 24:
        return None
    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    return width, height


def _gif_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 10:
        return None
    width = data[6] | (data[7] << 8)
    height = data[8] | (data[9] << 8)
    return width, height


def _bmp_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) < 26:
        return None
    width = int.from_bytes(data[18:22], "little", signed=True)
    height = abs(int.from_bytes(data[22:26], "little", signed=True))  # BMP top-down → négatif
    return width, height


def _webp_dimensions(data: bytes) -> tuple[int, int] | None:
    """Dimensions WebP depuis les chunks VP8X / VP8L / VP8 (le plus simple à
    parser suffit — les formats VP8 non standard sont rares pour une CNI).

    Layout RIFF/WEBP : ``RIFF`` (4) + taille (4) + ``WEBP`` (4) + chunk.
    VP8X  : ``VP8X`` (offset 12) + 1 octet flags + 3 réservés, puis
            canvas width-1 / height-1 en 24 bits big-endian (offset 20/23).
    VP8L  : ``VP8L`` (offset 12) + 1 octet 0x2F + 4 octets packed
            (width-1 sur 14 bits, height-1 sur 14 bits, little-endian).
    VP8   : ``VP8 `` (offset 12) + frame header, largeur/hauteur little-endian
            à l'offset 26/28 (16 bits chacun, format simple).
    """
    if len(data) < 30:
        return None
    fourcc = data[12:16]
    if fourcc == b"VP8X":
        w = int.from_bytes(data[20:23], "big") + 1
        h = int.from_bytes(data[23:26], "big") + 1
        return w, h
    if fourcc == b"VP8L":
        if len(data) < 21 or data[17] != 0x2F:
            return None
        bits = int.from_bytes(data[18:21], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if fourcc == b"VP8 ":
        if len(data) < 30:
            return None
        return int.from_bytes(data[26:28], "little"), int.from_bytes(data[28:30], "little")
    return None


def _image_dimensions(data: bytes, fmt: str) -> tuple[int, int] | None:
    if fmt == "jpeg":
        return _jpeg_dimensions(data)
    if fmt == "png":
        return _png_dimensions(data)
    if fmt == "gif":
        return _gif_dimensions(data)
    if fmt == "bmp":
        return _bmp_dimensions(data)
    if fmt == "webp":
        return _webp_dimensions(data)
    return None


def validate_image_bytes(data: bytes) -> str:
    """Valide qu'``data`` est une image raster supportée, ni SVG, ni bomb.

    Renvoie le nom du format (``"jpeg"``, ``"png"``, …). Lève ``ValueError``
    (message explicite) sinon. Aucun décodage pixel n'est fait — uniquement
    la lecture de l'en-tête, donc un fichier malveillant ne peut pas déclencher
    une allocation mémoire ici.
    """
    fmt = _detect_image_format(data)
    if not fmt:
        raise ValueError("File is not a supported image (JPEG/PNG/GIF/BMP/WebP)")
    dims = _image_dimensions(data, fmt)
    if dims:
        width, height = dims
        if width <= 0 or height <= 0:
            raise ValueError("Image has invalid dimensions")
        if width > _MAX_IMAGE_DIMENSION or height > _MAX_IMAGE_DIMENSION:
            raise ValueError("Image dimensions exceed the allowed maximum")
        if width * height > _MAX_IMAGE_PIXELS:
            raise ValueError("Image resolution exceeds the allowed maximum")
    return fmt


# ---------------------------------------------------------------------------
# Field verification
# ---------------------------------------------------------------------------

# Thresholds tuned for identity fields (short strings, 2-30 chars).
# If two inputs differ by more than this ratio of the field length, the
# suggestion is likely noise rather than a genuine close match.
_MAX_NORMALISED_DISTANCE_RATIO = 0.35


def verify_field(
    user_input: str,
    ocr_value: str | None,
    *,
    threshold: float = _MAX_NORMALISED_DISTANCE_RATIO,
) -> dict:
    """Compare a guest-typed field against the OCR-extracted value.

    Parameters
    ----------
    user_input
        What the guest typed.
    ocr_value
        What OCR extracted (may be ``None`` if the field was unreadable).
    threshold
        Maximum ``distance / max_len`` ratio for a suggestion to be
        returned.  Default 0.35 (e.g. 2 diffs are tolerated on a 6-char
        name; 3 diffs on a 10-char surname).

    Returns
    -------
    dict with keys:
        ``match`` — ``True`` if normalised values are identical.
        ``distance`` — raw Levenshtein distance (on normalised form).
        ``suggestion`` — the OCR value if distance ≤ threshold and the
            values differ, otherwise ``None``.
    """
    if not ocr_value:
        return {"match": None, "distance": None, "suggestion": None}

    norm_user = _normalise(user_input)
    norm_ocr = _normalise(ocr_value)

    if norm_user == norm_ocr:
        return {"match": True, "distance": 0, "suggestion": None}

    dist = levenshtein(norm_user, norm_ocr)
    max_len = max(len(norm_user), len(norm_ocr), 1)
    ratio = dist / max_len

    return {
        "match": False,
        "distance": dist,
        "suggestion": ocr_value if ratio <= threshold else None,
    }


# ---------------------------------------------------------------------------
# Batch verify all identity fields at once
# ---------------------------------------------------------------------------

_IDENTITY_FIELDS = [
    "first_name",
    "last_name",
    "date_of_birth",
    "nationality",
    "gender",
    "document_number",
    "expiration_date",
]


def verify_all_fields(
    user_inputs: dict[str, str | None],
    ocr_fields: dict[str, object],
) -> dict[str, dict]:
    """Run :func:`verify_field` on every known identity field.

    Parameters
    ----------
    user_inputs
        Dict keyed by field name of what the guest typed.  Missing or
        ``None`` entries are skipped.
    ocr_fields
        The full dict returned by :func:`ocr_service.extract_identity_fields`.

    Returns
    -------
    Dict keyed by field name, each value being the result of
    :func:`verify_field`.
    """
    results = {}
    for field in _IDENTITY_FIELDS:
        user_val = user_inputs.get(field)
        ocr_val = ocr_fields.get(field)
        if user_val is None:
            continue
        results[field] = verify_field(user_val, ocr_val)
    return results
