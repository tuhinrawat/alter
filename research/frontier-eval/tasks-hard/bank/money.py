"""Money helpers. Amounts are stored as integer cents."""


def parse_amount(text):
    """'12.34' -> 1234 cents. Positive, at most 2 decimals."""
    value = float(text)
    if value < 0:
        raise ValueError("amount must be positive")
    return int(value * 100)


def format_amount(cents):
    return f"{cents // 100}.{cents % 100:02d}"
