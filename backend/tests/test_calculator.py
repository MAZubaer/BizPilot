"""Tests for the safe calculator (no eval)."""

import pytest

from app.tools.calculator import calculate
from app.tools.common import ToolError


@pytest.mark.parametrize("expression, expected", [
    ("2 + 3 * 4", 14),
    ("(2 + 3) * 4", 20),
    ("5,00,000 * 2", 1_000_000),           # Indian grouping
    ("12,34,567.50 + 0.5", 1_234_568),
    ("1,000,000 / 4", 250_000),            # international grouping
    ("0.15 * 5,00,000", 75_000),           # percentages are written as decimals
    ("(7,00,000 - 5,00,000) / 5,00,000 * 100", 40),
    ("-3 + 5", 2),
    ("-(2 + 3)", -5),
    ("10 / 4", 2.5),
    ("0.1 + 0.2", 0.3),                    # decimal arithmetic, no float noise
    (".5 * 4", 2),
    ("  42  ", 42),
])
def test_correct_results(expression, expected):
    assert calculate(expression) == expected


# (attack or bad input, part of the expected error message)
ATTACKS = [
    ("__import__('os')", "Names, functions and attributes are not allowed"),
    ("2**999999", "Powers"),
    ("a+b", "Names, functions and attributes are not allowed"),
    ("open('x')", "Names, functions and attributes are not allowed"),
    ("().__class__", "not allowed"),
    ("1 if 1 else 2", "Names"),
    ("1e999", "Names"),
    ("5 // 2", "Unexpected '/'"),
    ("2 3", "Unexpected"),
    ("(1 + 2", "Missing closing bracket"),
    ("1 +", "ends too early"),
    ("1/0", "Division by zero"),
    ("1,2", "not a valid number"),
    ("5,0000", "not a valid number"),
    ("", "empty"),
    ("9" * 250, "too long"),
    ("(" * 30 + "1" + ")" * 30, "Too many nested"),
    ("999999999999 * 999999999999", "too large"),
    ("1; 2", "Character ';' is not allowed"),
    ("15%", "Write percentages as decimals, e.g. 0.15 \\* 500000"),
    ("5,00,000 * 15%", "Write percentages as decimals"),
    ("10 % 3", "Write percentages as decimals"),
]


@pytest.mark.parametrize("expression, message", ATTACKS)
def test_attacks_and_bad_input_are_rejected(expression, message):
    with pytest.raises(ToolError, match=message):
        calculate(expression)
