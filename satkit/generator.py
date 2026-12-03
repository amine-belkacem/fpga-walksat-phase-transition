"""Reproducible random k-SAT generator (fixed clause length model).

Model: each of the m clauses picks k distinct variables uniformly among n and
negates each one with probability 1/2, independently of the other clauses.
Duplicate clauses are allowed. This is the model under which the 3-SAT
satisfiability threshold sits near alpha = m/n = 4.26.

I deliberately do not use numpy or the `random` module here. Neither promises
that a given seed produces the same stream across library versions, and the
whole study depends on being able to regenerate instance #137 at alpha = 4.20
two years from now. SplitMix64 is ten lines, fully specified, and I will reuse
the exact same generator in the C code.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from satkit.dimacs import CNF, write_dimacs

_MASK64 = (1 << 64) - 1


class SplitMix64:
    """SplitMix64 (Steele, Lea, Flood 2014; constants from Vigna's reference code)."""

    def __init__(self, seed: int) -> None:
        self.state = seed & _MASK64

    def next_u64(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & _MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK64
        return z ^ (z >> 31)

    def below(self, bound: int) -> int:
        """Uniform integer in [0, bound), without modulo bias (rejection sampling)."""
        if not 0 < bound <= _MASK64:
            raise ValueError(f"bound must be in 1..2^64-1, got {bound}")
        # Largest multiple of `bound` that fits in 64 bits; draws at or above it
        # are rejected so that every residue is equally likely.
        limit = (1 << 64) - ((1 << 64) % bound)
        while True:
            draw = self.next_u64()
            if draw < limit:
                return draw % bound


def clause_count(num_vars: int, alpha: float) -> int:
    """Number of clauses for a target ratio, rounded half up: m = floor(alpha*n + 0.5).

    The small epsilon absorbs binary floating point error so that the result
    matches the decimal intent: 4.1 * 15 evaluates to 61.49999999999999 in
    IEEE 754, which would round down to 61 instead of 62.
    """
    if num_vars <= 0 or alpha <= 0:
        raise ValueError("num_vars and alpha must be positive")
    return math.floor(alpha * num_vars + 0.5 + 1e-9)


def instance_seed(num_vars: int, alpha: float, index: int) -> int:
    """Seed of instance `index` at (n, alpha), readable in decimal.

    seed = 1_000_000 n + 1000 round(100 alpha) + index, e.g. n=200, alpha=4.26,
    index 37 -> 200_426_037. Unique as long as index < 1000 and alpha < 10.
    """
    if not 0 <= index < 1000 or not 0 < alpha < 10 or num_vars <= 0:
        raise ValueError("need 0 <= index < 1000, 0 < alpha < 10, num_vars > 0")
    return 1_000_000 * num_vars + 1000 * round(100 * alpha) + index


def random_ksat(num_vars: int, num_clauses: int, k: int = 3, seed: int = 0) -> CNF:
    if k < 1 or k > num_vars:
        raise ValueError(f"need 1 <= k <= num_vars, got k={k}, num_vars={num_vars}")
    if num_clauses < 0:
        raise ValueError("num_clauses must be >= 0")

    rng = SplitMix64(seed)
    clauses = []
    for _ in range(num_clauses):
        variables: list[int] = []
        while len(variables) < k:
            candidate = rng.below(num_vars) + 1
            if candidate not in variables:
                variables.append(candidate)
        # One fresh draw per sign; the top bit is as good as any other bit
        # in SplitMix64's output.
        clause = tuple(v if rng.next_u64() >> 63 else -v for v in variables)
        clauses.append(clause)
    return CNF(num_vars=num_vars, clauses=tuple(clauses))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate one random k-SAT instance in DIMACS format.")
    parser.add_argument("--vars", type=int, required=True, help="number of variables n")
    parser.add_argument("--alpha", type=float, required=True, help="clause/variable ratio")
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("-o", "--output", type=Path, help="output file (default: stdout)")
    args = parser.parse_args(argv)

    num_clauses = clause_count(args.vars, args.alpha)
    cnf = random_ksat(args.vars, num_clauses, k=args.k, seed=args.seed)
    text = write_dimacs(
        cnf,
        comments=[
            f"random {args.k}-SAT, fixed clause length model, SplitMix64 seed {args.seed}",
            f"n={args.vars} m={num_clauses} alpha={args.alpha}",
        ],
    )
    if args.output:
        args.output.write_text(text, encoding="ascii")
    else:
        sys.stdout.write(text)
    return 0
