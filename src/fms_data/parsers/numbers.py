"""Numeric and date normalization helpers for FirstMetroSec exports."""

from __future__ import annotations

import re
from datetime import datetime

_SUFFIX_MULTIPLIERS = {
    "K": 1e3,
    "M": 1e6,
    "B": 1e9,
    "T": 1e12,
}


def parse_number(value: object, *, expand_suffix: bool = True) -> float | None:
    """Parse FirstMetroSec numeric strings including commas, accounting negatives, and B/M/K suffixes."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()
    if not text or text in {"-", "--", "N/A", "n/a", "None"}:
        return None

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()

    text = text.replace(",", "").replace("PHP", "").replace("%", "").strip()

    multiplier = 1.0
    if expand_suffix and text and text[-1].upper() in _SUFFIX_MULTIPLIERS:
        multiplier = _SUFFIX_MULTIPLIERS[text[-1].upper()]
        text = text[:-1].strip()

    try:
        num = float(text) * multiplier
    except ValueError:
        return None

    return -num if negative else num


def parse_dividend_amount(value: object) -> tuple[float | None, bool]:
    """Parse dividend cell values like '2.11' or '0.68 (spcl)' -> (amount, is_special)."""
    if value is None:
        return None, False
    text = str(value).strip()
    if not text:
        return None, False

    is_special = bool(re.search(r"\bspcl\b|\bspecial\b", text, flags=re.IGNORECASE))
    match = re.search(r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?", text)
    if not match:
        return None, is_special
    return float(match.group(0).replace(",", "")), is_special


def parse_fms_date(value: object) -> str | None:
    """Normalize FirstMetroSec date formats ('23-Nov-2026', '20261201', '12/01/2026', ISO) -> YYYY-MM-DD."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if not text or text in {"-", "--", "N/A"}:
        return None

    for fmt in ("%Y-%m-%d", "%Y%m%d", "%d-%b-%Y", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return text
