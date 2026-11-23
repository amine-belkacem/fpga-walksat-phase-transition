"""DIMACS CNF reader and writer.

The format is simple, but the files found in the wild are not always clean.
SATLIB's uniform random 3-SAT files (uf20-91 and friends) end with a `%` line
followed by a lone `0`, which a naive parser reads as an empty clause. I stop
at `%` for that reason. Everything else that looks wrong raises a DimacsError
with the line number, because a silently mis-parsed instance would poison every
measurement downstream.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

Clause = tuple[int, ...]


class DimacsError(ValueError):
    """Raised when a DIMACS file is malformed or inconsistent with its header."""


@dataclass(frozen=True)
class CNF:
    """A formula in conjunctive normal form.

    Variables are numbered 1..num_vars. A literal is +v (v is true) or -v
    (v is false), exactly as in DIMACS.
    """

    num_vars: int
    clauses: tuple[Clause, ...]

    def __post_init__(self) -> None:
        if self.num_vars < 0:
            raise ValueError(f"num_vars must be >= 0, got {self.num_vars}")
        for index, clause in enumerate(self.clauses):
            if not clause:
                raise ValueError(f"clause {index} is empty")
            for literal in clause:
                if literal == 0 or abs(literal) > self.num_vars:
                    raise ValueError(
                        f"clause {index}: literal {literal} out of range 1..{self.num_vars}"
                    )

    @property
    def num_clauses(self) -> int:
        return len(self.clauses)

    @property
    def ratio(self) -> float:
        """Clause-to-variable ratio alpha = m / n."""
        if self.num_vars == 0:
            raise ZeroDivisionError("ratio undefined for a formula with no variables")
        return self.num_clauses / self.num_vars


def parse_dimacs(text: str) -> CNF:
    """Parse DIMACS CNF text. Clauses may span several lines and must end with 0."""
    header: tuple[int, int] | None = None
    clauses: list[Clause] = []
    current: list[int] = []

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("c"):
            continue
        if line.startswith("%"):
            break  # SATLIB end marker, see module docstring
        if line.startswith("p"):
            if header is not None:
                raise DimacsError(f"line {line_number}: second 'p' header")
            fields = line.split()
            if len(fields) != 4 or fields[1] != "cnf":
                raise DimacsError(f"line {line_number}: expected 'p cnf <vars> <clauses>'")
            try:
                header = (int(fields[2]), int(fields[3]))
            except ValueError as exc:
                raise DimacsError(f"line {line_number}: non-integer header field") from exc
            if header[0] < 0 or header[1] < 0:
                raise DimacsError(f"line {line_number}: negative header field")
            continue
        if header is None:
            raise DimacsError(f"line {line_number}: clause before the 'p cnf' header")

        for token in line.split():
            try:
                literal = int(token)
            except ValueError as exc:
                raise DimacsError(f"line {line_number}: bad token {token!r}") from exc
            if literal == 0:
                if not current:
                    raise DimacsError(f"line {line_number}: empty clause")
                clauses.append(tuple(current))
                current = []
            elif abs(literal) > header[0]:
                raise DimacsError(
                    f"line {line_number}: literal {literal} exceeds {header[0]} variables"
                )
            else:
                current.append(literal)

    if header is None:
        raise DimacsError("missing 'p cnf' header")
    if current:
        raise DimacsError("last clause is not terminated by 0")
    if len(clauses) != header[1]:
        raise DimacsError(f"header announces {header[1]} clauses, found {len(clauses)}")
    return CNF(num_vars=header[0], clauses=tuple(clauses))


def read_dimacs(path: str | Path) -> CNF:
    return parse_dimacs(Path(path).read_text(encoding="ascii"))


def write_dimacs(cnf: CNF, comments: Iterable[str] = ()) -> str:
    """Serialize a CNF to DIMACS text (one clause per line)."""
    lines = [f"c {comment}" for comment in comments]
    lines.append(f"p cnf {cnf.num_vars} {cnf.num_clauses}")
    lines.extend(" ".join(str(literal) for literal in clause) + " 0" for clause in cnf.clauses)
    return "\n".join(lines) + "\n"
