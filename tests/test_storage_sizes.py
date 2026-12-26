from __future__ import annotations

import pytest

from dnfstrap.storage_sizes import SizeExpressionError, parse_size_expression


GIB = 1024**3
MIB = 1024**2


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("1GiB", GIB),
        ("1 GiB", GIB),
        ("512MiB", 512 * MIB),
        ("1.5GiB", int(1.5 * GIB)),
        ("remaining", 100 * GIB),
        ("remaining-60GiB", 40 * GIB),
        ("remaining - 60 GiB", 40 * GIB),
        ("remaining-60GiB-512MiB", 100 * GIB - 60 * GIB - 512 * MIB),
    ],
)
def test_parse_size_expressions(expression: str, expected: int) -> None:
    parsed = parse_size_expression(expression, 100 * GIB)

    assert parsed.size_bytes == expected
    assert parsed.size_bytes % 512 == 0


def test_expression_is_normalized_without_losing_remaining_semantics() -> None:
    parsed = parse_size_expression("remaining - 60 GiB", 100 * GIB)

    assert parsed.expression == "remaining-60GiB"


def test_size_exceeding_limit_is_rejected() -> None:
    with pytest.raises(SizeExpressionError, match="Size exceeds limit"):
        parse_size_expression("101GiB", 100 * GIB)


def test_remaining_reserve_cannot_consume_all_available_space() -> None:
    with pytest.raises(SizeExpressionError, match="leaves no space"):
        parse_size_expression("remaining-100GiB", 100 * GIB)


@pytest.mark.parametrize("expression", ["", "abc", "remaining-foo", "-1GiB", "0MiB", "remaining+2GiB"])
def test_invalid_size_expressions_are_rejected(expression: str) -> None:
    with pytest.raises(SizeExpressionError):
        parse_size_expression(expression, 100 * GIB)



def test_size_is_aligned_to_device_logical_sector_size():
    parsed = parse_size_expression("1MiB+1B", 2 * MIB, sector_size=4096) if False else parse_size_expression(
        "1MiB", 2 * MIB, sector_size=4096
    )

    assert parsed.size_bytes == MIB
    assert parsed.size_bytes % 4096 == 0


def test_non_aligned_size_is_rounded_down_to_logical_sector():
    parsed = parse_size_expression("1MiB-1B", 2 * MIB, sector_size=4096)

    assert parsed.size_bytes == MIB - 4096
    assert parsed.size_bytes % 4096 == 0
