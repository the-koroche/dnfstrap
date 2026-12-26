"""Human-readable formatting helpers for storage values."""

from __future__ import annotations


def format_bytes(value: int | float) -> str:
    size = float(value or 0)
    units = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    return f"{size:.1f} {units[index]}"
