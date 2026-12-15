"""Model of the K-walker portfolio of hw/rtl/solver_top.vhd.

Each walker runs the cycle-exact model with seed_k = seed + k * 0x9E3779B9
(mod 2^32). All start in the same cycle, so the winner is the solved walker
with the fewest cycles from start (initialization + search), the lower index
on a tie. If none solves, walker 0 is reported, as in the RTL.
"""

from __future__ import annotations

from dataclasses import dataclass

from satkit import cwalksat, hwmodel
from satkit.dimacs import CNF
from satkit.walksat import DEFAULT_NOISE

SEED_STEP = 0x9E3779B9


def walker_seed_k(seed: int, k: int) -> int:
    return (seed + k * SEED_STEP) & 0xFFFFFFFF


@dataclass(frozen=True)
class PortfolioResult:
    solved: bool
    winner: int
    cycles: int            # winner's cycles from start, loading excluded
    flips: int             # winner's flips
    values: list[bool]
    walker_cycles: list[int]
    walker_solved: list[bool]


def run(formula: CNF | cwalksat.PackedCNF, seed: int, k: int, max_flips: int,
        noise: float = DEFAULT_NOISE) -> PortfolioResult:
    if k < 1:
        raise ValueError("k must be >= 1")
    packed = formula if isinstance(formula, cwalksat.PackedCNF) else cwalksat.PackedCNF.from_cnf(formula)
    init = hwmodel.init_cycles(packed.num_vars, packed.num_clauses)
    results = [cwalksat.model_solve(packed, seed=walker_seed_k(seed, i), max_flips=max_flips, noise=noise)
               for i in range(k)]
    cycles = [init + r.search_cycles for r in results]
    solved = [r.solved for r in results]
    candidates = [i for i in range(k) if solved[i]]
    winner = min(candidates, key=lambda i: (cycles[i], i)) if candidates else 0
    return PortfolioResult(
        solved=bool(candidates),
        winner=winner,
        cycles=cycles[winner],
        flips=results[winner].flips,
        values=results[winner].values,
        walker_cycles=cycles,
        walker_solved=solved,
    )
