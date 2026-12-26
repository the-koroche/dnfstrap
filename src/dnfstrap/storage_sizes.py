"""Storage size expression parsing and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass

_UNIT_FACTORS = {
    "B": 1,
    "KB": 1000,
    "MB": 1000**2,
    "GB": 1000**3,
    "TB": 1000**4,
    "KIB": 1024,
    "MIB": 1024**2,
    "GIB": 1024**3,
    "TIB": 1024**4,
    "PIB": 1024**5,
}
_AMOUNT_RE = re.compile(r"^(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>B|KB|MB|GB|TB|KiB|MiB|GiB|TiB|PiB)?$", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedSize:
    """A normalized user expression and its resolved byte count."""

    expression: str
    size_bytes: int


class SizeExpressionError(ValueError):
    """Raised when a size expression is invalid or exceeds its available limit."""


def _parse_amount(value: str) -> tuple[int, str]:
    match = _AMOUNT_RE.fullmatch(value.strip())
    if not match:
        raise SizeExpressionError(
            "Use a size such as 512MiB, 40GiB, or remaining-60GiB."
        )

    number = float(match.group("number"))
    unit = (match.group("unit") or "B").upper()
    if number <= 0:
        raise SizeExpressionError("Size values must be greater than zero.")

    amount = int(number * _UNIT_FACTORS[unit])
    if amount <= 0:
        raise SizeExpressionError("Size is too small.")
    normalized_number = match.group("number").rstrip("0").rstrip(".") if "." in match.group("number") else match.group("number")
    canonical_unit = {"KIB": "KiB", "MIB": "MiB", "GIB": "GiB", "TIB": "TiB", "PIB": "PiB"}.get(unit, unit)
    return amount, f"{normalized_number}{canonical_unit}"


def parse_size_expression(
    expression: str,
    available_bytes: int,
    *,
    sector_size: int = 512,
) -> ParsedSize:
    """Resolve an absolute or remaining-minus-reserve expression."""
    raw = expression.strip()
    if not raw:
        raise SizeExpressionError("Enter a size.")

    if sector_size <= 0:
        raise ValueError("Sector size must be positive.")

    if raw.lower().startswith("remaining"):
        remainder = raw[len("remaining"):].strip()
        reserve = 0
        normalized_parts: list[str] = []
        while remainder:
            if not remainder.startswith("-"):
                raise SizeExpressionError(
                    "Use remaining or remaining-60GiB to reserve free space."
                )
            remainder = remainder[1:].strip()
            match = re.match(r"^(\d+(?:\.\d+)?\s*(?:B|KB|MB|GB|TB|KiB|MiB|GiB|TiB|PiB))(.*)$", remainder, re.IGNORECASE)
            if not match:
                raise SizeExpressionError(
                    "Use a reserve amount after each minus sign, e.g. remaining-60GiB."
                )
            amount, normalized = _parse_amount(match.group(1))
            reserve += amount
            normalized_parts.append(normalized)
            remainder = match.group(2).strip()

        requested = available_bytes - reserve
        normalized_expression = "remaining" + "".join(f"-{part}" for part in normalized_parts)
        if requested <= 0:
            raise SizeExpressionError("Reserved space leaves no space for this volume.")
    else:
        requested, normalized_expression = _parse_amount(raw)

    if requested > available_bytes:
        raise SizeExpressionError(
            f"Size exceeds limit (maximum {_human_size(available_bytes)})."
        )

    resolved = requested - (requested % sector_size)
    if resolved <= 0:
        raise SizeExpressionError("Size is smaller than one logical sector.")

    return ParsedSize(normalized_expression, resolved)


def _human_size(value: int) -> str:
    units = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")
    size = float(value)
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    return f"{size:.1f} {units[index]}"
