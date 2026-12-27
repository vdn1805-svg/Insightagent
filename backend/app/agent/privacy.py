"""Hides personal data before it is sent to the LLM.

An email becomes "[email 1]". The masker remembers the real value, so our own code
can put it back into the summary. The LLM provider never sees it.
"""

import re
from collections.abc import Iterable
from typing import Any

# Personal data that can be recognized by its form, also inside longer text.
PATTERNS = {
    "email": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "card": re.compile(r"\b\d{4}([ -]?)\d{4}\1\d{4}\1\d{1,7}\b"),
    "phone": re.compile(r"\+\d[\d ().-]{6,18}\d|(?<![\w.-])[6-9]\d{9}(?![\w.-])"),
    "id number": re.compile(r"\b(?:\d{4} \d{4} \d{4}|[A-Z]{5}\d{4}[A-Z])\b"),
}

# Personal data that can only be recognized by the name of its column.
COLUMN_NAMES = {
    "email": r"e ?mail",
    "phone": r"phone|mobile|fax|telephone|whatsapp",
    "address": r"address|street|postal|postcode|zip|pincode",
    "birth date": r"birth|birthday|birthdate|dob",
    "id number": r"aadhaar|aadhar|pan|passport|ssn|iban|account n(o|umber)",
    "card": r"card n(o|umber)|cvv",
    "secret": r"password|passwd|pwd|secret|token",
}
COLUMNS = {kind: re.compile(rf"\b({names})\b") for kind, names in COLUMN_NAMES.items()}

PLACEHOLDER = re.compile(r"\[[a-z ]+ \d+\]")
# Smaller numbers are counts, as in "email_count", not phone numbers or pincodes.
SMALLEST_PERSONAL_NUMBER = 100_000


class Masker:
    """Replaces personal values with placeholders, and can put them back."""

    def __init__(self) -> None:
        self._placeholders: dict[tuple[str, str], str] = {}

    def hide(self, value: Any, column_names: Iterable[str] = ()) -> Any:
        """Hide a value from a table. The column names say what it contains."""
        if value is None:
            return None
        kind = _kind_of(column_names)
        if isinstance(value, (int, float)):
            is_personal = kind and abs(value) >= SMALLEST_PERSONAL_NUMBER
            return self._placeholder(kind, str(value)) if is_personal else value
        text = str(value)
        if kind and text.strip():
            return self._placeholder(kind, text)
        return self.hide_in_text(text)

    def hide_in_text(self, text: str) -> str:
        """Hide the emails, phone numbers and similar values inside a text."""
        for kind, pattern in PATTERNS.items():
            text = pattern.sub(
                lambda match, kind=kind: self._placeholder(kind, match[0]), text
            )
        return text

    def restore(self, text: str) -> str:
        """Put the real values back in place of the placeholders."""
        real = {placeholder: v for (_, v), placeholder in self._placeholders.items()}
        return PLACEHOLDER.sub(lambda match: real.get(match[0], match[0]), text)

    def _placeholder(self, kind: str, value: str) -> str:
        """Use the same placeholder each time the same value appears."""
        number = sum(known == kind for known, _ in self._placeholders) + 1
        return self._placeholders.setdefault((kind, value), f"[{kind} {number}]")


def _kind_of(column_names: Iterable[str]) -> str | None:
    """Return which kind of personal data the columns hold, if any."""
    for name in column_names:
        # "BillingAddress" and "billing_address" both become "billing address".
        words = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).replace("_", " ").lower()
        for kind, pattern in COLUMNS.items():
            if pattern.search(words):
                return kind
    return None
