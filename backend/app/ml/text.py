"""Writes numbers the way people like to read them."""


def short_number(value: float, sign: bool = False) -> str:
    """Keep more decimals for smaller numbers: 351,737 and 37.6 and 0.052."""
    size = abs(value)
    decimals = 0 if size >= 100 else 1 if size >= 1 else 3
    text = f"{value:{'+' if sign else ''},.{decimals}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text
