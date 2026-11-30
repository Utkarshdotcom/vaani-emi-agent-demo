"""Format money, dates and IDs the way an Indian caller expects to hear them.

Returning these ready-made strings from the tool lets the agent read them out
directly, instead of hoping the TTS says "1250000" as "twelve lakh fifty thousand".
"""
from datetime import date

_ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
         "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
         "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _below_100(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else "")).strip()


def _below_1000(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        parts.append(_ONES[hundreds] + " hundred")
    if rest:
        parts.append(_below_100(rest))
    return " ".join(parts)


def amount_in_words(n: int) -> str:
    """12_50_000 -> 'twelve lakh fifty thousand' (Indian numbering)."""
    if n == 0:
        return "zero"
    parts = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1_000)
    if crore:
        parts.append(amount_in_words(crore) + " crore")
    if lakh:
        parts.append(_below_100(lakh) + " lakh")
    if thousand:
        parts.append(_below_100(thousand) + " thousand")
    if n:
        parts.append(_below_1000(n))
    return " ".join(parts)


def rupees(n: int) -> str:
    """12_50_000 -> '₹12,50,000' (Indian digit grouping)."""
    s = str(n)
    if len(s) <= 3:
        return "₹" + s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups) + "," + tail


def spoken_date(d: date) -> str:
    """date(2026,12,5) -> '5 December 2026'."""
    return f"{d.day} {d.strftime('%B')} {d.year}"


def spell_id(value: str) -> str:
    """'SF-LN-48213' -> 'S F, L N, 4 8 2 1 3' so the agent reads IDs character by character."""
    chunks = [c for c in value.replace("-", " ").split() if c]
    return ", ".join(" ".join(chunk) for chunk in chunks)
