# SPDX-FileCopyrightText: 2026 Marek Cingel
# SPDX-License-Identifier: MIT

"""The text of an exact number in the energy and performance comparisons."""

from __future__ import annotations

import math
from fractions import Fraction

SIGNIFICANT_DIGITS = 6
"""The digits of a rounded number. Digits before the decimal point are never rounded away."""


def decimal_text(value: Fraction, direction: int = 0) -> str:
    """Write a number with `SIGNIFICANT_DIGITS` digits, rounded half to even, down (-1), or up (1).

    A number other than zero is never written as zero.
    """
    if value == 0:
        return "0"
    size = abs(value)
    # The position of the first digit: 0 for the ones, and negative after the decimal point.
    first = len(str(math.floor(size))) - 1 if size >= 1 else -len(str(math.ceil(1 / size) - 1))
    places = max(0, SIGNIFICANT_DIGITS - 1 - first)
    scaled = value * 10**places
    units = round(scaled) if direction == 0 else math.floor(scaled) if direction < 0 else math.ceil(scaled)
    whole, rest = divmod(abs(units), 10**places)
    digits = str(rest).zfill(places).rstrip("0") if places else ""
    return ("-" if units < 0 else "") + str(whole) + (f".{digits}" if digits else "")
