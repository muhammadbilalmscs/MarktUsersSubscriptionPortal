"""WhatsApp number validation and normalisation to E.164 (e.g. +4915123456789)."""

import re

import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberFormat

# Optional leading "+", then digits and common separators only.
_ALLOWED = re.compile(r"^\+?[0-9\s\-()/.]+$")

INVALID_MESSAGE = (
    "Please enter a valid WhatsApp number including the country code, "
    "e.g. +49 151 23456789 or +92 300 1234567."
)


def _parse_valid(candidate: str, region: str | None) -> phonenumbers.PhoneNumber | None:
    try:
        number = phonenumbers.parse(candidate, region)
    except NumberParseException:
        return None
    return number if phonenumbers.is_valid_number(number) else None


def normalize_phone(raw: str, default_region: str = "DE") -> str:
    """Return the E.164 form of ``raw`` or raise ``ValueError``.

    Accepted examples: "+49 151 23456789", "0049 151 23456789", "0151 23456789" (German
    default region), "+92 300 1234567", "0092 300 1234567", "92 300 1234567".
    """
    value = (raw or "").strip()
    if not value or len(value) > 30 or not _ALLOWED.match(value):
        raise ValueError(INVALID_MESSAGE)

    digits = re.sub(r"\D", "", value)
    if not 6 <= len(digits) <= 17:
        raise ValueError(INVALID_MESSAGE)

    if value.startswith("+"):
        candidates = [("+" + digits, None)]
    elif digits.startswith("00"):
        candidates = [("+" + digits[2:], None)]
    elif digits.startswith("0"):
        candidates = [(digits, default_region)]
    else:
        # Country code typed without "+" (e.g. "92 300 1234567"), or a national
        # number without the leading 0.
        candidates = [("+" + digits, None), (digits, default_region)]

    for candidate, region in candidates:
        number = _parse_valid(candidate, region)
        if number is not None:
            return phonenumbers.format_number(number, PhoneNumberFormat.E164)
    raise ValueError(INVALID_MESSAGE)


def format_international(e164: str) -> str:
    """Pretty print an E.164 number, e.g. +49 1512 3456789."""
    try:
        number = phonenumbers.parse(e164, None)
    except NumberParseException:
        return e164
    return phonenumbers.format_number(number, PhoneNumberFormat.INTERNATIONAL)
