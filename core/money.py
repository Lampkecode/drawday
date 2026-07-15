"""Money is integer cents everywhere; percentages are integer basis points
(0–10000). No floats touch money math (spec §3, quality bar)."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

BPS_DENOMINATOR = 10_000


def cents_to_display(cents, with_cents=True):
    """1234567 -> "$12,345.67" (or "$12,346" rounded when with_cents=False)."""
    if cents is None:
        return ""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    if with_cents:
        return f"{sign}${cents // 100:,}.{cents % 100:02d}"
    dollars = (cents + 50) // 100
    return f"{sign}${dollars:,}"


def parse_dollars(text):
    """User/CSV input like "$12,345.67" or "12345" -> integer cents.

    Raises ValueError on garbage. Half-up rounding on sub-cent input.
    """
    cleaned = str(text).strip().replace("$", "").replace(",", "")
    if cleaned in ("", "-"):
        raise ValueError(f"Not a dollar amount: {text!r}")
    try:
        value = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Not a dollar amount: {text!r}") from exc
    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def bps_to_display(bps):
    """5000 bps -> "50%"; 5075 -> "50.75%"."""
    if bps is None:
        return ""
    whole, frac = divmod(bps, 100)
    return f"{whole}%" if frac == 0 else f"{whole}.{frac:02d}".rstrip("0") + "%"


def parse_percent_bps(text):
    """"65" / "65.5" / "65.5%" -> integer basis points (6550). 0–100 only."""
    cleaned = str(text).strip().rstrip("%")
    bps = parse_dollars(cleaned)  # same 2-decimal fixed-point parse
    if not 0 <= bps <= 10_000:
        raise ValueError(f"Percent out of range: {text!r}")
    return bps


def apply_bps(cents, bps):
    """cents × (bps/10000), half-up rounded to whole cents.

    The workhorse for `request = budget × Δ% complete` and interest math.
    """
    return int(
        (Decimal(cents) * Decimal(bps) / BPS_DENOMINATOR).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
