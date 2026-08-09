"""Identity document OCR: image -> raw text -> structured fields.

Two extraction paths — MRZ-first, then heuristic fallback:

**MRZ (Machine Readable Zone)** — ICAO 9303 standard: character-for-character,
checksummed data that is far more reliable than free-text OCR.  Supported
formats:

  - **TD3** (2 lines × 44 chars) — passports (MRZ on the photo page).
  - **TD1** (3 lines × 30 chars) — national ID cards including the Moroccan
    CNIE électronique (MRZ on the back of the card).

When MRZ lines are found in the OCR output, extraction from MRZ is
authoritative.  If no valid MRZ is detected, the service falls back to
layout/regex heuristics over the printed text fields.

**Glare detection** is non-blocking — it flags the image for a frontend
soft-warning without rejecting the upload.

Model loading is expensive (downloads weights on first use), so the
predictor is created once, lazily, on first call — not at import time.
This also means the app doesn't crash on startup if ``python-doctr[torch]``
isn't installed yet; extraction just falls back to empty fields with a
logged warning until it is.
"""

from __future__ import annotations  # annotations paresseuses → aucun crash à l'import si numpy/cv2 absents

import logging
import re
import threading
from collections.abc import Callable
from datetime import date
from io import BytesIO

from app.core.config import settings

logger = logging.getLogger(__name__)

_model = None  # lazy-loaded DocTR predictor, see _get_model()
_model_lock = threading.Lock()  # serialize model loading — see _load_model()


def _configure_torch_threads() -> None:
    """Cap the intra-op CPU threads for one OCR inference.

    torch defaults to one thread per core, but a single small model call
    (detection + recognition of one ID photo) doesn't benefit from all of
    them — the threads contend for the cores and inference gets *slower*.
    Setting ``OCR_TORCH_THREADS`` (4 by default) right before the predictor
    loads keeps the event-loop's other work (via ``asyncio.to_thread`` in
    the upload endpoint) from fighting the OCR for CPU.
    """
    try:
        import torch  # noqa: PLC0415

        torch.set_num_threads(settings.OCR_TORCH_THREADS)
    except ImportError:  # pragma: no cover — torch absent, rien à régler
        pass

# ---------------------------------------------------------------------------
# OpenCV / numpy — optional dependency.
# Imported at module level so the type annotations in _order_points /
# _four_point_transform don't crash at import time.  If either isn't
# installed, _HAS_CV2 is False and preprocess_image / _has_glare short-circuit
# without failing (they return the image / False, same as before).
# ---------------------------------------------------------------------------
try:
    import cv2
    import numpy as np
    _HAS_CV2 = True
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    _HAS_CV2 = False

# ---------------------------------------------------------------------------
# ICAO 9303 MRZ helpers
# ---------------------------------------------------------------------------

# Check-digit weights cycle: 7, 3, 1 (Doc 9303 Part 3 §4.7)
_MRZ_WEIGHTS = (7, 3, 1)


def _mrz_char_value(c: str) -> int:
    """ICAO 9303 numeric equivalent for a character (0-35).
    0-9 → face value,  A-Z → 10-35,  '<' → 0."""
    if c.isdigit():
        return ord(c) - 48
    if c.isascii() and c.isupper():
        return ord(c) - 55
    return 0  # '<' or anything else


def _mrz_check_digit(data: str) -> int:
    """Compute the ICAO 9303 check digit for *data*.

    Each character is mapped to a value (0-35) via :func:`_mrz_char_value`,
    weighted by the repeating sequence **7, 3, 1**, summed, then taken
    modulo 10.  Raises :exc:`ValueError` if *data* is empty.
    """
    if not data:
        raise ValueError("Cannot compute MRZ check digit on empty data")
    total = 0
    for i, ch in enumerate(data):
        total += _mrz_char_value(ch) * _MRZ_WEIGHTS[i % 3]
    return total % 10


def _validate_mrz_checksums(lines: list[str], fmt: str) -> dict[str, bool | int | None]:
    """Validate MRZ check digits and return a summary dict.

    Returns
    -------
    dict
        ``{"valid": bool, "errors": list[str], "composite": int | None}``
        where ``errors`` lists human-readable descriptions of each mismatch.
    """
    errors: list[str] = []
    result: dict[str, bool | int | None] = {"valid": True, "errors": errors, "composite": None}

    try:
        if fmt == "td3" and len(lines) >= 2:
            line2 = lines[1].ljust(44)[:44]
            # Passport number (pos 0-8) + check digit (pos 9)
            doc_num = line2[0:9]
            doc_check = line2[9]
            if doc_check != "<" and doc_num.replace("<", ""):
                actual = _mrz_check_digit(doc_num)
                if str(actual) != doc_check:
                    errors.append(f"TD3 passport-number check digit: computed {actual}, printed {doc_check}")
            # DOB (pos 13-18) + check (pos 19)
            dob = line2[13:19]
            dob_check = line2[19]
            if dob_check != "<":
                actual = _mrz_check_digit(dob)
                if str(actual) != dob_check:
                    errors.append(f"TD3 DOB check digit: computed {actual}, printed {dob_check}")
            # Expiry (pos 21-26) + check (pos 27)
            expiry = line2[21:27]
            exp_check = line2[27]
            if exp_check != "<":
                actual = _mrz_check_digit(expiry)
                if str(actual) != exp_check:
                    errors.append(f"TD3 expiry check digit: computed {actual}, printed {exp_check}")
            # Personal number (pos 28-36) + check (pos 37)
            personal = line2[28:37]
            pers_check = line2[37]
            if pers_check != "<" and personal.replace("<", ""):
                actual = _mrz_check_digit(personal)
                if str(actual) != pers_check:
                    errors.append(f"TD3 personal-number check digit: computed {actual}, printed {pers_check}")
            # Composite (pos 38-43 → computed over specific fields)
            composite_str = line2[38:43]
            if composite_str.replace("<", ""):
                result["composite"] = _mrz_check_digit(composite_str)

        elif fmt == "td1" and len(lines) >= 3:
            line1 = lines[0].ljust(30)[:30]
            line2 = lines[1].ljust(30)[:30]
            # Document number (line1 pos 5-13) + check (line1 pos 14)
            doc_num = line1[5:14]
            doc_check = line1[14]
            if doc_check != "<" and doc_num.replace("<", ""):
                actual = _mrz_check_digit(doc_num)
                if str(actual) != doc_check:
                    errors.append(f"TD1 document-number check digit: computed {actual}, printed {doc_check}")
            # DOB (line2 pos 0-5) + check (line2 pos 6)
            dob = line2[0:6]
            dob_check = line2[6]
            if dob_check != "<":
                actual = _mrz_check_digit(dob)
                if str(actual) != dob_check:
                    errors.append(f"TD1 DOB check digit: computed {actual}, printed {dob_check}")
            # Expiry (line2 pos 8-13) + check (line2 pos 14)
            expiry = line2[8:14]
            exp_check = line2[14]
            if exp_check != "<":
                actual = _mrz_check_digit(expiry)
                if str(actual) != exp_check:
                    errors.append(f"TD1 expiry check digit: computed {actual}, printed {exp_check}")
            # Composite (line2 pos 29)
            # TD1 composite validates a concatenation of specific fields
            comp = line2[29]
            if comp != "<":
                result["composite"] = int(comp)

        else:
            errors.append(f"Unknown MRZ format '{fmt}' or insufficient lines")

    except (ValueError, IndexError) as exc:
        errors.append(f"Check-digit validation error: {exc}")

    result["valid"] = len(errors) == 0
    return result


def _repair_mrz_field(
    data: str,
    check_char: str,
    *,
    valid: Callable[[str], bool] | None = None,
) -> tuple[str, bool]:
    """Single-character repair of an MRZ field whose check digit failed.

    OCR noise usually corrupts ONE character of an MRZ field; the printed
    check digit then no longer validates.  Try every one-character digit
    substitution: if EXACTLY ONE restores a valid check digit (and passes the
    optional ``valid`` predicate — syntactic date plausibility for DOB/expiry),
    apply it.  Otherwise return ``(data, False)`` unchanged.

    Because the mod-10 arithmetic has one candidate per position, most cases
    are ambiguous (e.g. 5 valid candidates); guessing there would *invent* a
    wrong value, so an ambiguous field is left as-is — it stays flagged
    ``medium`` and the guest/host verifies it manually.  A unique repair is a
    narrow but real win (typically a misread month that can only be one digit).

    Deliberately does NOT use future/past date semantics as a predicate: a
    recently-expired or recently-born date fails "in the future", so that
    check can fabricate a wrong value when the true one is merely recent.
    """
    if not data or check_char == "<" or not data.replace("<", ""):
        return data, False
    try:
        printed = int(check_char)
    except ValueError:
        return data, False
    if _mrz_check_digit(data) == printed:
        return data, True  # already valid — nothing to repair

    candidates: set[str] = set()
    for pos in range(len(data)):
        if data[pos] == "<":
            continue  # never invent a digit inside the filler character
        for digit in "0123456789":
            if digit == data[pos]:
                continue
            trial = data[:pos] + digit + data[pos + 1 :]
            if _mrz_check_digit(trial) != printed:
                continue
            if valid is not None and not valid(trial):
                continue
            candidates.add(trial)
            if len(candidates) > 1:
                return data, False  # ambiguous → do not guess

    if len(candidates) == 1:
        return candidates.pop(), True
    return data, False


def _repair_mrz_lines(lines: list[str], fmt: str) -> tuple[list[str], list[str]]:
    """Attempt a single-character repair on the MRZ data fields.

    Returns ``(repaired_lines, [repaired_field, ...])``.  No field is modified
    unless the repair is UNIQUE (see :func:`_repair_mrz_field`); an untouched
    field keeps its ``medium`` flag so nothing is silently misread.
    """
    def _date_plausible(yymmdd: str) -> bool:
        return _mrz_date_to_iso(yymmdd) is not None

    if fmt == "td1" and len(lines) >= 3:
        line1 = lines[0].ljust(30)[:30]
        line2 = lines[1].ljust(30)[:30]
        new1, new2 = list(line1), list(line2)
        repaired: list[str] = []

        fixed, ok = _repair_mrz_field(line1[5:14], line1[14])
        if ok and fixed != line1[5:14]:
            new1[5:14] = fixed
            repaired.append("document_number")

        fixed, ok = _repair_mrz_field(line2[0:6], line2[6], valid=_date_plausible)
        if ok and fixed != line2[0:6]:
            new2[0:6] = fixed
            repaired.append("date_of_birth")

        fixed, ok = _repair_mrz_field(line2[8:14], line2[14], valid=_date_plausible)
        if ok and fixed != line2[8:14]:
            new2[8:14] = fixed
            repaired.append("expiration_date")

        if repaired:
            return ["".join(new1), "".join(new2), lines[2]], repaired

    elif fmt == "td3" and len(lines) >= 2:
        line2 = lines[1].ljust(44)[:44]
        new2 = list(line2)
        repaired: list[str] = []

        fixed, ok = _repair_mrz_field(line2[0:9], line2[9])
        if ok and fixed != line2[0:9]:
            new2[0:9] = fixed
            repaired.append("document_number")

        fixed, ok = _repair_mrz_field(line2[13:19], line2[19], valid=_date_plausible)
        if ok and fixed != line2[13:19]:
            new2[13:19] = fixed
            repaired.append("date_of_birth")

        fixed, ok = _repair_mrz_field(line2[21:27], line2[27], valid=_date_plausible)
        if ok and fixed != line2[21:27]:
            new2[21:27] = fixed
            repaired.append("expiration_date")

        fixed, ok = _repair_mrz_field(line2[28:37], line2[37])
        if ok and fixed != line2[28:37]:
            new2[28:37] = fixed
            repaired.append("personal_number")

        if repaired:
            return [lines[0], "".join(new2)], repaired

    return lines, []


# ---------------------------------------------------------------------------
# MRZ detection — locate and classify MRZ blocks in raw OCR output
# ---------------------------------------------------------------------------

_MRZ_LINE1_TD3 = re.compile(r"P[A-Z<][A-Z]{3}([A-Z<]+)")
_MRZ_LINE2_TD3 = re.compile(
    r"([A-Z0-9<]{9})(\d)([A-Z]{3})(\d{6})(\d)([MF<])(\d{6})(\d)([A-Z0-9<]{14})(\d)(\d)"
)


def _clean_mrz_line(raw: str) -> str:
    """Uppercase, strip, and keep only ICAO 9303 valid chars (A–Z, 0–9, <).

    OCR often introduces stray dots, dashes, spaces, or line-noise
    characters into MRZ lines — this filter removes them while preserving
    the positional structure of the original MRZ.  Lines that are mostly
    MRZ will retain their correct first-N characters after cleaning.
    """
    return "".join(
        c for c in raw.strip().upper()
        if c.isascii() and (c.isupper() or c.isdigit() or c == "<")
    )


def _is_mrz_like(line: str) -> bool:
    """Accept a line as MRZ-like if >= 85% of its characters are valid
    MRZ charset (A–Z, 0–9, <) **and** the line contains at least one ``<``
    (the ICD 9303 fill character).  The double condition eliminates false
    positives from all-caps printed text (e.g. ``CARTE NATIONALE D'IDENTITE``)
    which has no ``<`` and would otherwise match on character ratio alone.

    The 85% threshold is deliberately lenient — it catches lines with minor
    OCR noise (a stray dash, dot, or space on an otherwise clean MRZ) while
    still filtering out free-text.  The final MRZ block is *cleaned* by
    :func:`_clean_mrz_line` before parsing.
    """
    if len(line) < 20:
        return False
    if "<" not in line:
        return False
    valid = sum(1 for c in line if c.isascii() and (c.isupper() or c.isdigit() or c == "<"))
    return valid / len(line) >= 0.85


def _find_mrz_block(raw_text: str) -> dict | None:
    """Find and classify the MRZ block in OCR output.

    Two-stage pipeline:
    1. Clean each line with :func:`_clean_mrz_line` (removes OCR noise).
    2. Classify the best candidate block as TD3 (passport, 2×44) or
       TD1 (ID card, 3×30) based on line count and length.

    Scans from the bottom of the document because the MRZ always sits at
    the bottom of the physical page on both passports and ID cards.

    Returns
    -------
    dict | None
        ``{"format": "td1"|"td3", "lines": [str, ...]}`` or ``None``.
        Lines are cleaned — uppercase, no spaces/non-MRZ chars, but
        still padded/truncated to format length before positional parsing.
    """
    candidates = [
        _clean_mrz_line(line)
        for line in raw_text.splitlines()
        if line.strip()
    ]
    mrz_like = [l for l in candidates if _is_mrz_like(l)]
    if len(mrz_like) < 2:
        return None

    # --- MRZ is always at the bottom → scan from the end ---

    # TD3 (passport): 2 lines of ~44 chars each
    if len(mrz_like) >= 2:
        pair = mrz_like[-2:]
        if all(38 <= len(l) <= 48 for l in pair):
            return {"format": "td3", "lines": pair}

    # TD1 (ID card): 3 lines of ~30 chars each
    if len(mrz_like) >= 3:
        triple = mrz_like[-3:]
        if all(26 <= len(l) <= 34 for l in triple):
            return {"format": "td1", "lines": triple}

    # --- Last resort: find the longest consecutive run of MRZ-like lines ---
    groups = [[mrz_like[0]]]
    for i in range(1, len(mrz_like)):
        prev, curr = len(mrz_like[i - 1]), len(mrz_like[i])
        if abs(prev - curr) <= 5 and 20 <= curr <= 48:
            groups[-1].append(mrz_like[i])
        else:
            groups.append([mrz_like[i]])

    best = max(groups, key=len)
    if len(best) >= 2:
        avg_len = sum(len(l) for l in best) / len(best)
        guess = "td1" if avg_len <= 35 else "td3"
        return {"format": guess, "lines": best}

    return None


# ---------------------------------------------------------------------------
# MRZ-to-fields parsers
# ---------------------------------------------------------------------------


def _mrz_date_to_iso(yymmdd: str, kind: str = "birth") -> str | None:
    """MRZ dates are YYMMDD with no century (e.g. ``321216``).

    A 2-digit year alone is ~100-year ambiguous, so the century comes from
    ``kind``.  The old cutoff rule ``(now+5) % 100`` misread one side or the
    other — a card expiring 16.12.**2032** (``32`` > cutoff ``31``) came out
    ``1932-12-16`` in prod.  Callers know what the field is:

    - ``birth``  → 20xx when that year is *not in the future*, else 19xx.
    - ``expiry`` → 20xx when that year is within the last 10 years or the next
      ~15 (a card can be a few years expired or valid up to ~10 years from
      issue) — a year outside that window (ex. ``60`` → 2060) is a 19xx date.

    ``kind`` only picks the century; an invalid month/day still → ``None``,
    so the repair ``_date_plausible`` check is unaffected by the choice.
    """
    if not yymmdd or len(yymmdd) != 6 or not yymmdd.isdigit():
        return None
    yy, mm, dd = int(yymmdd[0:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    now_year = date.today().year
    year_20 = 2000 + yy
    if kind == "expiry":
        # Fenêtre réaliste : carte expirée depuis < 10 ans OU valable jusqu'à
        # ~15 ans à venir (validité CNIE/passeport max ~10 ans + marge). Un
        # « 2060 » ne peut pas être une expiration → 19xx.
        century = 2000 if now_year - 10 <= year_20 <= now_year + 15 else 1900
    else:
        century = 2000 if year_20 <= now_year else 1900
    try:
        return date(century + yy, mm, dd).isoformat()
    except ValueError:
        return None


def _parse_td3_fields(lines: list[str]) -> dict:
    """Parse TD3 MRZ (2 × 44 chars) — passports.

    Line 1: ``P<COUNTRY<<SURNAME<<GIVEN<<...<<<<``
    Line 2: ``DOC_NUM<CHECK NATION DOB CHECK SEX EXPIRY CHECK PERSONAL CHECK COMP``
    """
    fields = {
        "first_name": None,
        "last_name": None,
        "date_of_birth": None,
        "nationality": None,
        "gender": None,
        "document_number": None,
        "expiration_date": None,
    }

    line1 = lines[0].ljust(44)[:44]
    line2 = lines[1].ljust(44)[:44]

    # --- Line 1: name ---
    m1 = _MRZ_LINE1_TD3.match(line1)
    if m1:
        try:
            after_country = line1[5:]
            surname_raw, given_raw = after_country.split("<<", 1)
            fields["last_name"] = surname_raw.replace("<", " ").strip()
            fields["first_name"] = given_raw.replace("<", " ").strip()
        except ValueError:
            pass

    # --- Line 2: numbers and dates ---
    m2 = _MRZ_LINE2_TD3.match(line2)
    if m2:
        doc_number, _doc_check, nationality, dob, _dob_check, sex, expiry, _exp_check, _personal, _pers_check, _final_check = m2.groups()
        fields["document_number"] = doc_number.replace("<", "").strip() or None
        fields["nationality"] = nationality
        fields["date_of_birth"] = _mrz_date_to_iso(dob, kind="birth")
        fields["gender"] = {"M": "male", "F": "female"}.get(sex)
        fields["expiration_date"] = _mrz_date_to_iso(expiry, kind="expiry")

    return fields


def _td1_document_number(issuing_state: str, doc_number: str, personal_number: str) -> str | None:
    """Document number for a TD1 MRZ.

    On the Moroccan CNIE the number printed on the FRONT of the card — the one
    the guest knows, e.g. ``X453617`` — lives in the MRZ *personal number*
    field (line 1, positions 15-22), NOT in the *document number* field
    (positions 5-13) which holds a different internal reference (e.g.
    ``OPI814H5``).  Prefer the printed number for Morocco when it looks like a
    CIN (1-2 letters + 5-7 digits); every other issuing state keeps the
    standard document-number field.
    """
    if issuing_state == "MAR" and personal_number:
        if _CIN_NUMBER_PATTERN.fullmatch(personal_number):
            return personal_number
    return doc_number or None


def _parse_td1_fields(lines: list[str]) -> dict:
    """Parse TD1 MRZ (3 × 30 chars) — national ID cards (Moroccan CNIE, etc.).

    Line 1 (30): ``I<COUNTRY(3) DOC_NUM(9) CHECK(1) PERSONAL_NUM(8) FILL(7)``
    Line 2 (30): ``DOB(6) CHECK(1) SEX(1) EXPIRY(6) CHECK(1) NAT(3) FILL(11) COMPOSITE(1)``
    Line 3 (30): ``SURNAME<<GIVEN<<...<<<<``

    Note
    ----
    The printed document number on the *front* of a Moroccan CNIE (e.g.
    ``U1234567``) often differs from the MRZ document number on the *back*
    (e.g. ``VS199998``). Both are returned — the MRZ value is authoritative
    for the back side, but the front-printed number is the one guests are
    familiar with. Cross-field validation lives in the calling code.
    """
    fields = {
        "first_name": None,
        "last_name": None,
        "date_of_birth": None,
        "nationality": None,
        "gender": None,
        "document_number": None,
        "expiration_date": None,
    }

    if len(lines) < 3:
        return fields

    line1 = lines[0].ljust(30)[:30]
    line2 = lines[1].ljust(30)[:30]
    line3 = lines[2].ljust(30)[:30]

    # --- Line 1 ---
    doc_type = line1[0:2]           # "I<" or "ID"
    issuing_state = line1[2:5]      # "MAR", "FRA", …
    doc_number = line1[5:14].replace("<", "").strip()
    # Sur la CNIE marocaine, le N° imprimé au recto (celui que le guest connaît)
    # est porté par ce champ « personal number » — cf. _td1_document_number().
    personal_number = line1[15:23].replace("<", "").strip()

    # --- Line 2 ---
    dob_str = line2[0:6]
    sex = line2[7]
    expiry_str = line2[8:14]
    nationality = line2[15:18]

    # --- Line 3: name ---
    # MRZ standard separates surname and given name with <<.
    # OCR often drops one <, producing a single < between them.
    # Use a regex split on any run of 1+ < to handle both cases,
    # then keep only the first two parts (surname, given name).
    name_parts = re.split(r"<+", line3, maxsplit=1)
    if len(name_parts) >= 2:
        surname_raw = name_parts[0]
        given_raw = name_parts[1]
    else:
        surname_raw = line3
        given_raw = ""

    fields["first_name"] = given_raw.replace("<", " ").strip() or None
    fields["last_name"] = surname_raw.replace("<", " ").strip() or None
    fields["date_of_birth"] = _mrz_date_to_iso(dob_str, kind="birth")
    fields["gender"] = {"M": "male", "F": "female"}.get(sex, None)
    fields["nationality"] = nationality if nationality and nationality.isalpha() else None
    fields["document_number"] = _td1_document_number(issuing_state, doc_number, personal_number)
    fields["expiration_date"] = _mrz_date_to_iso(expiry_str, kind="expiry")

    return fields


# ---------------------------------------------------------------------------
# Document type helpers
# ---------------------------------------------------------------------------

# Mapping of MRZ issuing-state codes to readable nationality names.
# ISO 3166-1 alpha-3 codes — only the most common for residence guests.
_NATIONALITY_NAMES: dict[str, str] = {
    "MAR": "Moroccan",
    "FRA": "French",
    "DZA": "Algerian",
    "TUN": "Tunisian",
    "EGY": "Egyptian",
    "LBY": "Libyan",
    "MRT": "Mauritanian",
    "SEN": "Senegalese",
    "MLI": "Malian",
    "CIV": "Ivorian",
    "GIN": "Guinean",
    "NGA": "Nigerian",
    "ZAF": "South African",
    "GBR": "British",
    "USA": "American",
    "CAN": "Canadian",
    "AUS": "Australian",
    "DEU": "German",
    "ESP": "Spanish",
    "ITA": "Italian",
    "NLD": "Dutch",
    "BEL": "Belgian",
    "CHE": "Swiss",
    "PRT": "Portuguese",
    "SWE": "Swedish",
    "NOR": "Norwegian",
    "DNK": "Danish",
    "POL": "Polish",
    "RUS": "Russian",
    "TUR": "Turkish",
    "SAU": "Saudi",
    "ARE": "Emirati",
    "QAT": "Qatari",
    "KWT": "Kuwaiti",
    "CHN": "Chinese",
    "JPN": "Japanese",
    "KOR": "South Korean",
    "IND": "Indian",
    "BRA": "Brazilian",
    "MEX": "Mexican",
    "ARG": "Argentinian",
    "OTH": "Other",
}


def _mrz_document_type_label(code: str) -> str:
    """Human-readable document type from MRZ first-2-chars."""
    code = code.upper().replace(" ", "<")
    if code.startswith("P"):
        return "passport"
    if code in ("I<", "ID"):
        return "national_id"
    if code.startswith("V"):
        return "visa"
    return "unknown"


# ---------------------------------------------------------------------------
# OpenCV helpers (preprocessing, glare)
# ---------------------------------------------------------------------------


def _load_model():
    """Charger le prédicteur DocTR UNE seule fois (thread-safe).

    Appelé uniquement sous ``_model_lock``. Le téléchargement + chargement des
    poids (~65+60 Mo) prend 10-30 s et fait monter la RAM : si le warmup de
    démarrage et le premier upload se chevauchent, DEUX chargements tournent en
    même temps → RAM doublée pendant le chargement → OOM/crash du conteneur
    Railway 2 Go (vu en réel). ``_model_lock`` sérialise : le 2e appelant
    attend et récupère le modèle déjà chargé au lieu d'en recharger un.
    """
    global _model
    if _model is not None:
        return _model
    from doctr.models import ocr_predictor

    _configure_torch_threads()
    _model = ocr_predictor(pretrained=True)
    return _model


def warm_model() -> bool:
    """Pre-load the DocTR model at app startup so the first guest request
    doesn't pay the 10-30 s cold-start penalty.  Swallows errors gracefully:
    if the model isn't installed or the download fails the app keeps working
    — OCR just falls back to empty fields on first use."""
    global _model
    if _model is not None:
        return True
    try:
        with _model_lock:
            if _model is None:
                _load_model()
        logger.info("OCR model loaded successfully (cold start absorbed at startup)")
        return True
    except ImportError:
        logger.warning("python-doctr not installed — OCR will fall back to empty fields")
        return False
    except Exception as exc:
        logger.warning("Failed to pre-warm OCR model at startup — will lazy-load on first use: %s", exc)
        _model = None
        return False


def _get_model():
    global _model
    if _model is not None:
        return _model
    try:
        with _model_lock:
            if _model is None:
                _load_model()
        return _model
    except ImportError as e:
        raise RuntimeError(
            "python-doctr is not installed. Run: pip install python-doctr[torch] "
            "(already listed in backend/requirements.txt)"
        ) from e


def _order_points(pts: np.ndarray) -> np.ndarray:
    """Returns points ordered [top-left, top-right, bottom-right, bottom-left]."""
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _four_point_transform(image: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Apply a perspective warp to extract the document quadrilateral."""
    rect = _order_points(pts)
    tl, tr, br, bl = rect

    width_a = np.linalg.norm(br - bl)
    width_b = np.linalg.norm(tr - tl)
    max_width = max(int(width_a), int(width_b))

    height_a = np.linalg.norm(tr - br)
    height_b = np.linalg.norm(tl - bl)
    max_height = max(int(height_a), int(height_b))

    dst = np.array(
        [[0, 0], [max_width - 1, 0], [max_width - 1, max_height - 1], [0, max_height - 1]],
        dtype="float32",
    )
    matrix = cv2.getPerspectiveTransform(rect, dst)
    return cv2.warpPerspective(image, matrix, (max_width, max_height))


# ---------------------------------------------------------------------------
# EXIF orientation — cv2.imdecode ignores it, a portrait phone photo would be
# processed (and OCR'd) rotated.  Parsed by hand: no Pillow dependency, since
# python-doctr is optional and this path must not require it.
# ---------------------------------------------------------------------------


def _read_exif_orientation(image_bytes: bytes) -> int:
    """EXIF orientation tag (0x0112) from a JPEG, or 1 (normal) if absent.

    Walks the JPEG APPn segments to find the APP1 (0xE1) Exif payload, then
    reads the TIFF IFD0 entry for tag 0x0112.  Phone cameras writing a
    portrait tag (6) are the common case; mirrors (2/4/5/7) are vanishingly
    rare but handled for completeness.  Any malformed input → 1 (no-op).
    """
    if not image_bytes.startswith(b"\xff\xd8"):
        return 1
    i = 2
    n = len(image_bytes)
    while i + 4 < n:
        if image_bytes[i] != 0xFF:
            i += 1
            continue
        marker = image_bytes[i + 1]
        if marker in (0xD8, 0x01):  # SOI / TEM — no segment
            i += 2
            continue
        if marker == 0xD9 or 0xD0 <= marker <= 0xD7:
            break  # EOI / restart markers — no more segments follow
        seg_len = (image_bytes[i + 2] << 8) | image_bytes[i + 3]
        if seg_len < 2:
            break
        if marker == 0xE1:  # APP1 — Exif payload
            return _parse_exif_tiff(image_bytes[i + 4 : i + 2 + seg_len])
        i += 2 + seg_len
    return 1


def _parse_exif_tiff(app1: bytes) -> int:
    """Read tag 0x0112 (orientation) from the TIFF block of an Exif APP1.

    Layout: ``Exif\\0\\0`` magic, then a TIFF header (byte order, magic 42,
    IFD offset), then IFD0 entries of 12 bytes each
    (tag:2, type:2, count:4, value-or-offset:4).  Orientation is a SHORT
    (type 3) with count 1, so its value lives inline in the 4-byte field.
    """
    if not app1.startswith(b"Exif\x00\x00"):
        return 1
    tiff = app1[6:]
    if len(tiff) < 8:
        return 1
    endian = tiff[:2]
    # int.from_bytes wants 'little'/'big' (NOT struct's '<'/'>').
    byteorder = "little" if endian == b"II" else "big" if endian == b"MM" else None
    if byteorder is None or tiff[2:4] != b"\x2a\x00" and tiff[2:4] != b"\x00\x2a":
        return 1
    ifd_offset = int.from_bytes(tiff[4:8], byteorder, signed=False)
    if ifd_offset + 2 > len(tiff):
        return 1
    num_entries = int.from_bytes(tiff[ifd_offset : ifd_offset + 2], byteorder, signed=False)
    pos = ifd_offset + 2
    for _ in range(min(num_entries, 128)):  # hard cap — malformed EXIF can't loop forever
        if pos + 12 > len(tiff):
            return 1
        tag = int.from_bytes(tiff[pos : pos + 2], byteorder, signed=False)
        typ = int.from_bytes(tiff[pos + 2 : pos + 4], byteorder, signed=False)
        count = int.from_bytes(tiff[pos + 4 : pos + 8], byteorder, signed=False)
        if tag == 0x0112:
            if typ == 3 and count == 1:  # SHORT, single value → inline
                return int.from_bytes(tiff[pos + 8 : pos + 10], byteorder, signed=False)
            return 1
        pos += 12
    return 1


def _apply_exif_orientation(img: object, orientation: int):
    """Rotate/flip a decoded image so it matches its EXIF orientation.

    Document photos are almost always normal (1) or portrait (6/8 → ±90°).
    Mirrored tags (2/4/5/7) are handled for completeness; unknown values are a
    no-op.  Type is loose (``object``) because cv2/numpy are optional — this
    is only ever called with an actual ``cv2`` image.
    """
    if orientation == 1:
        return img
    if orientation == 3:
        return cv2.rotate(img, cv2.ROTATE_180)
    if orientation == 6:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if orientation == 8:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    if orientation == 2:
        return cv2.flip(img, 1)  # horizontal mirror
    if orientation == 4:
        return cv2.flip(img, 0)  # vertical mirror
    if orientation == 5:
        return cv2.flip(cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE), 1)
    if orientation == 7:
        return cv2.flip(cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE), 1)
    return img


def preprocess_image(image_bytes: bytes) -> bytes:
    """Detect document corners and apply a perspective warp for OCR.

    Three stages: resize → corner detection + perspective warp → encode.
    Falls back to original bytes on any failure — must never raise or silently
    pass a garbled image to OCR (see ~93% real-world detection rate note below).

    1. **Resize** — phone cameras shoot 12+ MP; DocTR doesn't need that much
       resolution.  Cap the longest edge at 1920 px, preserving aspect ratio.
       ~2x fewer pixels → ~2x faster inference *and* faster corner detection.
    2. **Corner detection** — Canny → findContours → approxPolyDP to find the
       largest 4-point contour.  If found and plausibly large enough to be the
       document (area ratio > 15% of the frame), apply a perspective warp for
       a flat, deskewed, top-down crop.
    3. **Re-encode** as JPEG (quality=92, balancing size vs OCR accuracy).

    References
    ----------
    - Standard OpenCV document-scanner pipeline (Canny → contour → warp).
    - ~93% correct corner detection on structured test sets; always needs a
      fallback path (return image_bytes) for the other ~7%.
    """
    if not _HAS_CV2:
        return image_bytes

    try:
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            return image_bytes
    except Exception:
        return image_bytes

    # cv2.imdecode ignores EXIF orientation — a portrait phone photo (picker
    # path) would be corner-detected and OCR'd rotated, silently killing
    # accuracy.  Normalize before the geometry/OCR stages.  (LiveCapture
    # frames carry no EXIF — canvas output — so this is a no-op for them.)
    img = _apply_exif_orientation(img, _read_exif_orientation(image_bytes))

    original = img.copy()

    # --- 1. Resize if too large ---
    MAX_DIM = 1920
    scale_factor = 1.0
    if max(img.shape[0], img.shape[1]) > MAX_DIM:
        scale_factor = MAX_DIM / max(img.shape[0], img.shape[1])
        new_w = int(img.shape[1] * scale_factor)
        new_h = int(img.shape[0] * scale_factor)
        img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

    # --- 2. Corner detection + perspective warp ---
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    edges = cv2.dilate(edges, None, iterations=1)

    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

    doc_contour = None
    for c in contours:
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4:
            doc_contour = approx
            break

    if doc_contour is not None:
        # Compute ratio against the (possibly resized) frame so both terms are
        # in the same coordinate space — avoids a ~scale² mismatch that would
        # silently reject every large phone photo.
        area_ratio = cv2.contourArea(doc_contour) / (img.shape[0] * img.shape[1])
        if area_ratio >= 0.15:
            # Scale contour coordinates from resized image space back to the
            # original full-resolution image so the warp uses correct positions.
            pts = doc_contour.reshape(4, 2)
            if scale_factor != 1.0:
                pts = pts / scale_factor
            warped = _four_point_transform(original, pts)
            success, buffer = cv2.imencode(".jpg", warped, [cv2.IMWRITE_JPEG_QUALITY, 92])
            if success:
                return buffer.tobytes()

    # --- 3. Fallback: resize + encode original (no corner found or implausible) ---
    success, buffer = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return buffer.tobytes() if success else image_bytes


def _has_glare(image_bytes: bytes) -> bool:
    """Check if >15% of the image is blown-out white (likely flash glare).

    Not a blocker — just flags it so the frontend confirm screen can show
    a soft warning.  Runs on the *preprocessed* image (which is already
    deskewed/cropped if corner detection succeeded), so false positives
    from non-document background areas are minimised.
    """
    if not _HAS_CV2:
        return False
    try:
        np_arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if img is None:
            return False
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        v_channel = hsv[:, :, 2]
        overexposed_ratio = float(np.mean(v_channel > 240))
        return overexposed_ratio > 0.15
    except Exception:
        return False


# ---------------------------------------------------------------------------
# OCR engine
# ---------------------------------------------------------------------------


def _run_doctr(image_bytes: bytes) -> str:
    from doctr.io import DocumentFile

    model = _get_model()
    doc = DocumentFile.from_images(BytesIO(image_bytes).read())
    result = model(doc)
    return result.render()


# ---------------------------------------------------------------------------
# Heuristic fallback parsers (used when no valid MRZ is found)
# ---------------------------------------------------------------------------

_DATE_PATTERN = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b")
_CIN_NUMBER_PATTERN = re.compile(r"\b([A-Z]{1,2}\d{5,7})\b")


def _parse_passport_fields(raw_text: str) -> dict:
    """Fallback passport parser — always returns empty fields.

    This is only ever called by :func:`extract_identity_fields` AFTER the
    MRZ-first check has already been tried and returned no meaningful data.
    Since a passport's ONLY machine-readable data source is the MRZ (printed
    text is unreliable), we give up rather than guessing — wrong pre-fills
    frustrate guests more than empty fields they can type themselves.
    """
    return {
        "first_name": None,
        "last_name": None,
        "date_of_birth": None,
        "nationality": None,
        "gender": None,
        "document_number": None,
        "expiration_date": None,
    }


def _parse_national_id_fields(raw_text: str) -> dict:
    """Fallback national-ID parser — regex heuristics for front-of-card
    photos where no MRZ is visible.

    This is only ever called by :func:`extract_identity_fields` AFTER the
    MRZ-first check has already been tried and returned no meaningful data,
    so it does NOT re-attempt MRZ parsing.

    Tuned loosely for Moroccan CIN layout (Arabic + Latin bilingual card,
    "CIN" or "N°" label near the ID number, DOB usually written as
    ``DD.MM.YYYY`` or ``DD/MM/YYYY``).

    .. warning::
       Not validated against a large set of real card scans — test it
       against real CIN photos before trusting it for guest-facing use.
       If it misparses, the guest still gets a chance to correct fields
       on the confirmation screen.
    """
    # --- Heuristic path (front-of-card, no MRZ visible) ---
    fields = {
        "first_name": None,
        "last_name": None,
        "date_of_birth": None,
        "nationality": None,
        "gender": None,
        "document_number": None,
        "expiration_date": None,
    }

    lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
    if not lines:
        return fields

    # ---- ID number ----
    for line in lines:
        m = _CIN_NUMBER_PATTERN.search(line.upper())
        if m:
            fields["document_number"] = m.group(1)
            break

    # ---- Dates: anchor by finding DOB line first (the date nearest
    # the top of the card, usually "05/12/1983").
    dates_found = []
    dob_line_idx = -1
    for i, line in enumerate(lines):
        for m in _DATE_PATTERN.finditer(line):
            day, month, year = m.groups()
            try:
                iso = date(int(year), int(month), int(day)).isoformat()
                dates_found.append(iso)
                if dob_line_idx < 0:
                    dob_line_idx = i
            except ValueError:
                continue
    if dates_found:
        fields["date_of_birth"] = dates_found[0]
        if len(dates_found) > 1:
            fields["expiration_date"] = dates_found[-1]

    # ---- Name: scan upward from the DOB line (reliable anchor).
    # The Latin name on a CNIE sits on 1-2 lines just ABOVE the DOB:
    #   EL ALAMI        ← surname
    #   ZAINEB          ← given name
    #   Nee le 05/12/1983  ← DOB line
    #
    # Arabic text on the CNIE creates OCR noise that looks like Latin text
    # ("Lbyi laui", "galal").  We filter those out by requiring that the
    # *original* OCR line (before uppercasing) be fully uppercase — real
    # printed Latin names on the CNIE are always all-caps, while Arabic
    # transliteration noise comes through as mixed or lowercase.
    _SKIP_WORDS = {
        "ROYAUME", "CARTE", "NATIONALE", "IDENTITE", "SPECIMEN",
        "NE(E)", "NEE", "NEELE", "LE", "CIN", "N°", "SEXE", "ADRESSE",
        "VALABLE", "JUSQUAU",
    }
    if dob_line_idx > 0:
        name_preceding: list[list[str]] = []
        for j in range(dob_line_idx - 1, -1, -1):
            raw_line = lines[j].strip()
            cleaned = raw_line.upper()
            words = cleaned.split()
            if not words:
                break
            if any(c.isdigit() for c in cleaned):
                break
            if len(words) > 3:
                break  # too many words for a name
            # Skip label/header lines but keep scanning upward
            if words[0] in _SKIP_WORDS or "ROYAUME" in cleaned or "CARTE" in cleaned:
                continue
            # Reject Arabic OCR noise — it's never fully uppercase in output
            if not raw_line.isupper():
                break
            # Discard single-char "words" that are typical Arabic OCR noise
            if all(len(w) <= 2 for w in words):
                continue
            name_preceding.insert(0, words)

        if len(name_preceding) >= 2:
            # Multi-line: first line = surname, second = given name
            fields["last_name"] = " ".join(name_preceding[0]).title()
            fields["first_name"] = " ".join(name_preceding[1]).title()
        elif len(name_preceding) == 1:
            words = name_preceding[0]
            if len(words) >= 2:
                # SURNAME FIRSTNAME on one line
                fields["last_name"] = words[0].title()
                fields["first_name"] = " ".join(words[1:]).title()
            elif len(words) == 1:
                fields["last_name"] = words[0].title()

    return fields


# ---------------------------------------------------------------------------
# Confidence level
# ---------------------------------------------------------------------------

def _compute_confidence(mrz_found: bool, mrz_valid: bool | None, mrz_source: bool) -> str:
    """Return ``"high"`` / ``"medium"`` / ``"low"`` based on MRZ reliability.

    ``high``   — MRZ found AND all checksums pass (authoritative).
    ``medium`` — MRZ found BUT at least one checksum failed (OCR noise or
                 damaged document — show a warning on affected fields).
    ``low``    — no MRZ available (heuristic fallback — best-effort only).
    """
    if mrz_source and mrz_found and mrz_valid:
        return "high"
    if mrz_source and mrz_found and mrz_valid is False:
        return "medium"
    return "low"


# ---------------------------------------------------------------------------
# Classification des erreurs OCR (pour un message client explicite)
# ---------------------------------------------------------------------------

def _classify_ocr_error(exc: Exception) -> tuple[str, str]:
    """Catégorise une exception d'OCR en ``(code, message_fr)``.

    Le ``code`` est stable — le frontend le traduit dans la langue du client.
    Le ``message`` est le repli lisible si le frontend ne connaît pas le code.
    Jusqu'ici ``extract_identity_fields`` avalait toute erreur et renvoyait
    des champs vides SANS explication : le guest voyait « l'analyse démarre »
    puis rien. On distingue les causes pour pouvoir dire POURQUOI :

    - moteur absent (``ImportError``) — doctr/torch non installés
    - téléchargement des poids échoué (``OSError``/``TimeoutError``, réseau)
    - chargement du modèle échoué (``RuntimeError`` — OOM, architecture…)
    - backend distant injoignable/en échec (``OcrBackendUnavailable`` — Azure
      Document Intelligence down) → code ``ocr_backend_unavailable``, pas
      « erreur d'analyse »
    - erreur d'inférence (toute autre exception pendant le run)
    """
    if isinstance(exc, ImportError):
        return "model_unavailable", "le moteur d'analyse (OCR) n'est pas installé sur le serveur"
    if isinstance(exc, RuntimeError):
        if "python-doctr is not installed" in str(exc):
            return "model_unavailable", "le moteur d'analyse (OCR) n'est pas installé sur le serveur"
        return "model_load_failed", "le chargement du modèle d'analyse a échoué"
    if isinstance(exc, (OSError, TimeoutError)):
        return "model_download_failed", "le téléchargement du modèle d'analyse a échoué"
    if isinstance(exc, OcrBackendUnavailable):
        # Backend distant (Azure Document Intelligence) injoignable/en échec : message
        # « service indisponible », pas « erreur d'analyse » — le guest peut
        # réessayer, l'upload est déjà stocké.
        return "ocr_backend_unavailable", "le service d'analyse (OCR) est temporairement indisponible"
    return "inference_failed", "une erreur est survenue pendant l'analyse de la photo"


def _empty_ocr_result() -> dict:
    """Dict OCR vide (tous champs None) + contrat d'état explicite.

    Facteur commun entre le chemin in-process (DocTR) et le chemin distant
    (Azure Document Intelligence) : chaque fonction part de cette base, puis renvoie soit
    les champs extraits (``ocr_ok=True``), soit un échec EXPLICITE
    (``ocr_ok=False`` + code lisible par le frontend) — jamais un retour vide
    silencieux.
    """
    return {
        "first_name": None,
        "last_name": None,
        "date_of_birth": None,
        "nationality": None,
        "gender": None,
        "document_number": None,
        "expiration_date": None,
        "raw_text": "",
        "glare_detected": False,
        "mrz_source": False,
        "mrz_found": False,
        "mrz_valid": None,
        "mrz_checksum_errors": [],
        "mrz_repaired": [],
        "confidence": "low",
        # État de l'OCR lui-même (distinct de « champ vide ») : un échec du
        # moteur (modèle absent / téléchargement / inférence) doit être
        # EXPLICITE pour le client, pas un simple retour vide silencieux.
        "ocr_ok": True,
        "ocr_error_code": None,
        "ocr_error": None,
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def extract_identity_fields(image_bytes: bytes, document_type: str = "passport") -> dict:
    """Extract structured identity fields from a document image.

    Strategy (in order of reliability):
    1. Preprocess image (deskew / perspective-warp via OpenCV).
    2. Run DocTR OCR.
    3. Detect MRZ block (TD3 for passports, TD1 for ID cards).
    4. Parse MRZ fields (authoritative when available).
    5. If no valid MRZ, fall back to heuristic text parsing.
    6. Attach ``raw_text`` and ``glare_detected`` metadata.

    Parameters
    ----------
    image_bytes : bytes
        Raw image file bytes (JPEG/PNG from phone camera).
    document_type : str
        ``"passport"`` or ``"national_id"`` — determines which heuristic
        parser is used when no MRZ is found.

    Returns
    -------
    dict
        Fields with keys: ``first_name``, ``last_name``, ``date_of_birth``,
        ``nationality``, ``gender``, ``document_number``, ``expiration_date``,
        ``raw_text``, ``glare_detected``, ``mrz_checksum_errors``,
        ``mrz_repaired`` (fields auto-corrected by single-char MRZ repair).
        Missing/unparseable fields are ``None`` — never raises.
    """
    empty = _empty_ocr_result()

    preprocessed = preprocess_image(image_bytes)

    # Glare check runs on the preprocessed image — if corner detection
    # succeeded, glare is checked on the deskewed document itself, not on
    # background areas.  Non-blocking, informational only.
    glare_detected = _has_glare(preprocessed)

    try:
        raw_text = _run_ocr(preprocessed)
    except Exception as e:  # noqa: BLE001 - OCR failures must never break check-in
        code, message = _classify_ocr_error(e)
        logger.warning("OCR extraction failed (code=%s), returning explicit error: %s", code, e)
        empty["glare_detected"] = glare_detected
        empty["ocr_ok"] = False
        empty["ocr_error_code"] = code
        empty["ocr_error"] = message
        return empty

    # --- MRZ-first strategy ---
    block = _find_mrz_block(raw_text)

    if block:
        if block["format"] == "td3":
            fields = _parse_td3_fields(block["lines"])
        elif block["format"] == "td1":
            fields = _parse_td1_fields(block["lines"])
        else:
            fields = None  # unknown format → fallback

        if fields and (fields["last_name"] or fields["document_number"]):
            # MRZ produced meaningful data — use it (authoritative)
            checksum_result = _validate_mrz_checksums(block["lines"], block["format"])
            repaired_fields: list[str] = []
            # A failed check digit is usually ONE misread character.  When a
            # unique single-char fix restores coherence (and, for dates, a
            # plausible value), apply it — the scan upgrades from "medium"
            # (highlighted fields) to "high" with the corrected value.  When
            # ambiguous, the card stays "medium" (see _repair_mrz_field).
            if not checksum_result["valid"]:
                repaired_lines, repaired_fields = _repair_mrz_lines(
                    block["lines"], block["format"]
                )
                if repaired_fields:
                    block["lines"] = repaired_lines
                    fields = (
                        _parse_td3_fields(repaired_lines)
                        if block["format"] == "td3"
                        else _parse_td1_fields(repaired_lines)
                    )
                    checksum_result = _validate_mrz_checksums(repaired_lines, block["format"])
            fields["raw_text"] = raw_text
            fields["glare_detected"] = glare_detected
            fields["mrz_source"] = True
            fields["mrz_found"] = True
            fields["mrz_valid"] = checksum_result["valid"]
            fields["mrz_checksum_errors"] = checksum_result["errors"]
            fields["mrz_repaired"] = repaired_fields
            fields["confidence"] = _compute_confidence(
                mrz_found=True, mrz_valid=checksum_result["valid"], mrz_source=True
            )
            fields["ocr_ok"] = True
            fields["ocr_error_code"] = None
            fields["ocr_error"] = None
            return fields

    # --- Fallback to heuristic parser ---
    parser = _parse_passport_fields if document_type == "passport" else _parse_national_id_fields
    fields = parser(raw_text)
    fields["raw_text"] = raw_text
    fields["glare_detected"] = glare_detected
    fields["mrz_source"] = False
    fields["mrz_found"] = block is not None
    fields["mrz_valid"] = None
    fields["mrz_checksum_errors"] = []
    fields["mrz_repaired"] = []
    fields["confidence"] = _compute_confidence(
        mrz_found=False, mrz_valid=None, mrz_source=False
    )
    fields["ocr_ok"] = True
    fields["ocr_error_code"] = None
    fields["ocr_error"] = None
    return fields


# ---------------------------------------------------------------------------
# Backend OCR : Azure AI Document Intelligence (délégation cloud) vs DocTR
# ---------------------------------------------------------------------------


class OcrBackendUnavailable(Exception):
    """Le backend OCR distant (Azure Document Intelligence) est injoignable ou en échec."""


def _resolve_ocr_backend() -> str:
    """Décide du moteur : ``"azure"`` ou ``"doctr"``.

    ``OCR_BACKEND="azure"`` → forcé. ``"doctr"`` → forcé. ``"auto"`` →
    Azure si la ressource est configurée (endpoint + clé), sinon DocTR
    in-process (le dev/tests tournent sans Azure et gardent le chemin
    historique).
    """
    cfg = (settings.OCR_BACKEND or "auto").lower()
    if cfg == "azure":
        return "azure"
    if cfg == "doctr":
        return "doctr"
    # auto : Azure si la ressource est configurée, sinon DocTR (dev/tests)
    if cfg == "auto" and settings.AZURE_OCR_ENDPOINT and settings.AZURE_OCR_KEY:
        return "azure"
    return "doctr"


def _run_azure(image_bytes: bytes) -> str:
    """Extraction de texte via Azure AI Document Intelligence (``prebuilt-read``).

    Renvoie le texte brut concaténé ligne à ligne (``\\n``) — le même format
    que ``_run_doctr``, donc toute la chaîne de parsing (MRZ TD1/TD3 +
    heuristiques nom/prénom) est réutilisée telle quelle : seul le moteur
    « image → texte » change, pas le contrat. Les lignes de la page Azure
    correspondent aux lignes de l'image (dont les lignes MRZ de 30 chars).
    """
    endpoint = settings.AZURE_OCR_ENDPOINT
    key = settings.AZURE_OCR_KEY
    if not endpoint or not key:
        raise OcrBackendUnavailable(
            "Azure OCR non configuré (AZURE_OCR_ENDPOINT / AZURE_OCR_KEY)"
        )

    from azure.ai.documentintelligence import DocumentIntelligenceClient  # noqa: PLC0415
    from azure.ai.documentintelligence.models import AnalyzeDocumentRequest  # noqa: PLC0415
    from azure.core.credentials import AzureKeyCredential  # noqa: PLC0415

    try:
        # La création du client ET l'appel : une AzureError peut surgir dès la
        # création (endpoint invalide) comme pendant le polling.
        client = DocumentIntelligenceClient(endpoint, AzureKeyCredential(key))
        poller = client.begin_analyze_document(
            "prebuilt-read", AnalyzeDocumentRequest(bytes_source=image_bytes)
        )
        result = poller.result()
    except Exception as e:  # noqa: BLE001 — AzureError, ServiceResponseError, polling…
        raise OcrBackendUnavailable(str(e)) from e

    lines = []
    for page in result.pages or []:
        for line in page.lines or []:
            text = (line.content or "").strip()
            if text:
                lines.append(text)
    return "\n".join(lines)


def _run_ocr(image_bytes: bytes) -> str:
    """Lance l'OCR selon le backend configuré (Azure vs DocTR in-process).

    ``_run_doctr`` reste le repli quand ``OCR_BACKEND`` vaut ``"doctr"`` ou
    ``"auto"`` sans Azure configuré (dev/tests) — le pipeline de parsing est
    commun.
    """
    if _resolve_ocr_backend() == "azure":
        return _run_azure(image_bytes)
    return _run_doctr(image_bytes)
