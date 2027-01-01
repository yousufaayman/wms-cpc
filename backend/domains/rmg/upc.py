"""UPC rules (RMG item 5). Pure functions, no database.

A UPC is kept twice: `upc` as the buyer wrote it, and `gtin`, the same number
padded with zeros to 14 digits. 12-, 13- and 14-digit scans of one code give
the same `gtin`, so that is what we compare.
"""
import re
from typing import NamedTuple, Optional

_STANDARD_LENGTHS = (8, 12, 13, 14)  # EAN-8, UPC-A, EAN-13, GTIN-14


class Upc(NamedTuple):
    upc: str
    gtin: str
    check_digit_ok: bool
    zero_restored: bool


def check_digit_ok(digits: str) -> bool:
    """The last digit is calculated from the others (weights 3, 1, 3, 1...)."""
    padded = digits.zfill(14)
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(padded[:13]))
    return (10 - total % 10) % 10 == int(padded[13])


def parse(text: Optional[str]) -> Optional[Upc]:
    """Clean a typed or imported UPC; None when it isn't 8 to 14 digits.

    Spaces and hyphens are dropped. `1.23E+11` (a number Excel shortened) is
    refused: the real digits are gone. A number Excel stripped of its leading
    zero gets it back, when the check digit proves the shorter number right.
    """
    digits = re.sub(r"[\s-]", "", text or "")
    if not re.fullmatch(r"[0-9]{7,14}", digits) or not int(digits):
        return None
    ok = check_digit_ok(digits)
    restored = ok and len(digits) not in _STANDARD_LENGTHS
    if restored:
        digits = digits.zfill(next(n for n in _STANDARD_LENGTHS if n > len(digits)))
    if len(digits) < 8:
        return None
    return Upc(digits, digits.zfill(14), ok, restored)
