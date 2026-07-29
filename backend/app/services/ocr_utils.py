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
