"""Garment order for sizes: XS, S, M, L, XL, 2XL..., then numbers, then the rest.

`core.sizes` has no order column, so screens and ratios sort with this key.
"""
import re
from typing import Tuple

_LETTERS = {"S": -1, "M": 0, "L": 1}


def size_sort_key(value: str) -> Tuple[int, float, str]:
    text = value.strip().upper()
    if text in _LETTERS:
        return 0, _LETTERS[text], text
    m = re.fullmatch(r"(?:(\d+)|(X+))X?([SL])", text) if "X" in text else None
    if m:
        # "XL" = 1 X, "XXL" and "2XL" = 2
        count = int(m.group(1)) if m.group(1) else text.count("X")
        return 0, (1 + count) if m.group(3) == "L" else -(1 + count), text
    number = re.match(r"\d+(?:\.\d+)?", text)
    if number:
        return 1, float(number.group()), text
    return 2, 0, text
