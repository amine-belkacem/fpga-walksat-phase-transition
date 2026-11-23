"""Shared assertion helper: every failure says what was obtained and what was expected."""

from __future__ import annotations

from typing import Any


def expect_equal(obtained: Any, expected: Any, what: str) -> None:
    assert obtained == expected, f"ECHEC {what}: obtenu={obtained!r} attendu={expected!r}"
