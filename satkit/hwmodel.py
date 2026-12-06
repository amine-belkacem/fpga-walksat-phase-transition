"""Cycle cost of the version-1 walker, computed from docs/microarchitecture.md.

This is the second, independent implementation of the cycle model. The C
model counts cycles while it executes the flip; this one prices each step from
the state *before* the flip, straight from the formula in the document:

    cycles = 7 + max(L0, L1, L2) + 3 * (L_new_true + L_new_false) + R

If both agree on every step of hundreds of runs, the formula is implemented
the same way twice, and the RTL of milestone 3 has a trustworthy target.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from satkit.dimacs import CNF
from satkit.walksat import DEFAULT_NOISE, SearchState, walksat

MAX_VARS = 256
MAX_CLAUSES = 1280

# Fixed phases of one flip (docs/microarchitecture.md, "Phases of one flip").
PICK, CLAUSE, RANGES, BREAK_FILL, CHOOSE, FLIP_RANGE = 1, 1, 1, 2, 1, 1
FIXED_STEP_CYCLES = PICK + CLAUSE + RANGES + BREAK_FILL + CHOOSE + FLIP_RANGE  # = 7
CYCLES_PER_OCCURRENCE = 3  # read occ_list, read num_true, write num_true
CYCLES_PER_REMOVAL = 1     # swap write in unsat_list / pos_mem


def check_supported(cnf: CNF) -> None:
    if cnf.num_vars > MAX_VARS or cnf.num_clauses > MAX_CLAUSES:
        raise ValueError(
            f"instance {cnf.num_vars} vars / {cnf.num_clauses} clauses exceeds "
            f"{MAX_VARS} / {MAX_CLAUSES}"
        )
    for index, clause in enumerate(cnf.clauses):
        if len(clause) != 3 or len({abs(lit) for lit in clause}) != 3:
            raise ValueError(f"clause {index} is not 3 distinct variables: {clause}")


def init_cycles(num_vars: int, num_clauses: int) -> int:
    """ASSIGN (n) + COUNT (m + 1)."""
    return num_vars + num_clauses + 1


def load_cycles(num_vars: int, num_clauses: int) -> int:
    """Writing clause_mem (m), occ_range (2n) and occ_list (3m) at one word per cycle."""
    return 4 * num_clauses + 2 * num_vars


def step_cycles(state: SearchState, clause: tuple[int, ...], position: int) -> int:
    """Cost of flipping clause[position], given the state before the flip."""
    # Each literal of the false clause is false; its variable's true literal is -lit.
    true_list_lengths = [len(state.occ[-lit]) for lit in clause]
    new_true = clause[position]       # false now, true after the flip
    new_false = -clause[position]     # true now, false after the flip
    removals = sum(1 for c in state.occ[new_true] if state.num_true[c] == 0)
    occurrences = len(state.occ[new_true]) + len(state.occ[new_false])
    return (
        FIXED_STEP_CYCLES
        + max(true_list_lengths)
        + CYCLES_PER_OCCURRENCE * occurrences
        + CYCLES_PER_REMOVAL * removals
    )


@dataclass
class HwModelResult:
    solved: bool
    flips: int
    values: list[bool]
    init_cycles: int
    search_cycles: int
    load_cycles: int
    step_cycles: list[int] = field(default_factory=list)
    trace: list[int] = field(default_factory=list)

    @property
    def solve_cycles(self) -> int:
        """Cycles from start to solution, instance loading excluded."""
        return self.init_cycles + self.search_cycles


def run(cnf: CNF, seed: int, max_flips: int, noise: float = DEFAULT_NOISE) -> HwModelResult:
    check_supported(cnf)
    costs: list[int] = []
    result = walksat(
        cnf,
        seed=seed,
        max_flips=max_flips,
        noise=noise,
        record_trace=True,
        on_step=lambda state, clause, position: costs.append(step_cycles(state, clause, position)),
    )
    return HwModelResult(
        solved=result.solved,
        flips=result.flips,
        values=result.values,
        init_cycles=init_cycles(cnf.num_vars, cnf.num_clauses),
        search_cycles=sum(costs),
        load_cycles=load_cycles(cnf.num_vars, cnf.num_clauses),
        step_cycles=costs,
        trace=result.trace,
    )
