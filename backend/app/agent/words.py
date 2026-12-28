"""Turns names from a database into normal words."""

import re


def to_words(name: str) -> str:
    """Turn "BillingAddress" and "billing_address" into "billing address"."""
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", name).replace("_", " ").lower()
