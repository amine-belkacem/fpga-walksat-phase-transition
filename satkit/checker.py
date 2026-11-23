"""Independent solution checker.

This is the piece I trust most in the project, on purpose: it is a few lines,
shares no code with any solver, and runs in linear time. Checking a proposed
assignment in polynomial time is exactly what puts SAT in NP, so every
assignment returned by the hardware, the C model or the software baseline goes
through here before it counts as a solution.

Assignments are a sequence of booleans where values[v - 1] is the value of
variable v.
"""

from __future__ import annotations

from typing import Iterable, Sequence

from satkit.dimacs import CNF


def _check_length(cnf: CNF, values: Sequence[bool]) -> None:
    if len(values) != cnf.num_vars:
        raise ValueError(f"assignment has {len(values)} values, formula has {cnf.num_vars} variables")


def literal_is_true(literal: int, values: Sequence[bool]) -> bool:
    value = values[abs(literal) - 1]
    return value if literal > 0 else not value


def unsatisfied_clauses(cnf: CNF, values: Sequence[bool]) -> list[int]:
    """Return the 0-based indices of the clauses that the assignment falsifies."""
    _check_length(cnf, values)
    return [
        index
        for index, clause in enumerate(cnf.clauses)
        if not any(literal_is_true(literal, values) for literal in clause)
    ]


def is_solution(cnf: CNF, values: Sequence[bool]) -> bool:
    return not unsatisfied_clauses(cnf, values)


def assignment_from_model(model: Iterable[int], num_vars: int) -> list[bool]:
    """Convert a solver model such as [1, -2, 3] into a list of booleans.

    Every variable must appear exactly once. A partial model is rejected rather
    than completed with a default value, because a default could hide a bug.
    """
    values: list[bool | None] = [None] * num_vars
    for literal in model:
        variable = abs(literal)
        if literal == 0 or variable > num_vars:
            raise ValueError(f"literal {literal} out of range 1..{num_vars}")
        if values[variable - 1] is not None:
            raise ValueError(f"variable {variable} assigned twice")
        values[variable - 1] = literal > 0
    missing = [index + 1 for index, value in enumerate(values) if value is None]
    if missing:
        raise ValueError(f"model leaves {len(missing)} variables unassigned, first: {missing[0]}")
    return [bool(value) for value in values]
