"""One unit of work for the measurement campaigns: generate, label, solve.

Kept in the package (not in a script) so that worker processes can import it.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass

from satkit import cwalksat
from satkit.checker import is_solution
from satkit.generator import clause_count, instance_seed, random_ksat
from satkit.labeling import label


def walker_seed(seed: int) -> int:
    """WalkSAT seed derived from the instance seed (Knuth's multiplicative hash).

    Distinct from the instance seed so that the solver's random stream is not
    the generator's; never zero.
    """
    return ((seed * 2654435761) & 0xFFFFFFFF) or 1


@dataclass(frozen=True)
class Row:
    n: int
    alpha: float
    m: int
    index: int
    seed: int
    sat: bool
    cadical_s: float
    noise: float
    max_flips: int
    ws_solved: bool
    ws_flips: int
    ws_s: float


def run_one(n: int, alpha: float, index: int, noise: float, max_flips: int) -> dict:
    seed = instance_seed(n, alpha, index)
    m = clause_count(n, alpha)
    cnf = random_ksat(n, m, seed=seed)

    start = time.perf_counter()
    satisfiable = label(cnf).satisfiable
    cadical_s = time.perf_counter() - start

    ws_solved, ws_flips, ws_s = False, 0, 0.0
    if satisfiable:  # WalkSAT cannot conclude anything on UNSAT instances
        result = cwalksat.solve(cnf, seed=walker_seed(seed), max_flips=max_flips, noise=noise)
        if result.solved and not is_solution(cnf, result.values):
            raise RuntimeError(f"WalkSAT returned a wrong solution for seed {seed}")
        ws_solved, ws_flips, ws_s = result.solved, result.flips, result.seconds

    return asdict(
        Row(n, alpha, m, index, seed, satisfiable, cadical_s, noise, max_flips, ws_solved, ws_flips, ws_s)
    )
