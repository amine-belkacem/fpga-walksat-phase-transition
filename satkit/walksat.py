"""Reference WalkSAT (SKC variant), written to be readable rather than fast.

This file is the specification of the algorithm. The C implementation, the
cycle-exact model and the VHDL must all reproduce it bit for bit: same random
draws, same tie-breaking, same order of updates. Any freedom left here would
make the RTL-versus-model comparison meaningless, so every choice is fixed:

Random numbers
    One xorshift32 stream (Marsaglia, shifts 13/17/5), the same as
    hw/rtl/xorshift32.vhd. A zero seed is replaced by SAFE_SEED, as in the RTL.

Initial assignment
    Variable v (1..n in order) takes the top bit of one draw.

One step (= one flip), exactly three draws, always, in this order:
    r_clause  picks the unsatisfied clause: unsat[(r_clause * n_unsat) >> 32]
    r_noise   noise decision: random walk if r_noise < p_threshold
    r_choice  breaks ties, or picks the random-walk variable
    Drawing a fixed number per step, used or not, keeps the hardware simple:
    the generator advances by three whatever path the step takes.

Choice among the k variables of the clause (positions 0..k-1):
    break(v) = number of clauses in which v's currently true literal is the
    only true literal. If some break is 0 (a "freebie"), choose among the
    zero-break positions; otherwise, if r_noise < p_threshold, choose a
    uniformly random position (r_choice * k) >> 32; otherwise choose among
    the positions with the smallest break. "Choose among t tied positions"
    means take the ((r_choice * t) >> 32)-th of them in position order.

Flip of variable v, whose new true literal is L:
    first walk occ(L) in clause-index order: num_true += 1, and a clause that
    reaches 1 leaves the unsat list; then walk occ(-L) in clause-index order:
    num_true -= 1, and a clause that reaches 0 joins the unsat list.
    Removal swaps the last entry into the freed slot; insertion appends.

The initial unsat list holds the false clauses in increasing index order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from satkit.dimacs import CNF

MASK32 = 0xFFFFFFFF
SAFE_SEED = 0x2545F491
DEFAULT_NOISE = 0.567  # starting point from the WalkSAT literature, swept in J1


class XorShift32:
    def __init__(self, seed: int) -> None:
        seed &= MASK32
        self.state = seed if seed != 0 else SAFE_SEED

    def next(self) -> int:
        x = self.state
        x ^= (x << 13) & MASK32
        x ^= x >> 17
        x ^= (x << 5) & MASK32
        self.state = x
        return x


def noise_threshold(p: float) -> int:
    """Noise probability as a 32-bit threshold: random walk iff r < threshold."""
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"noise must be in [0, 1], got {p}")
    return min(int(p * (1 << 32)), 1 << 32)


def scale(r: int, count: int) -> int:
    """Map a 32-bit draw to [0, count) with a multiply and a shift (no modulo)."""
    return (r * count) >> 32


@dataclass
class WalkSATResult:
    solved: bool
    flips: int
    values: list[bool]
    trace: list[int] = field(default_factory=list)  # flipped variables, if recorded


def _validate(cnf: CNF) -> None:
    for index, clause in enumerate(cnf.clauses):
        variables = [abs(literal) for literal in clause]
        if len(set(variables)) != len(variables):
            # A repeated variable would break the num_true bookkeeping
            # ("1 1 2" counts x1 twice, "1 -1 2" is always true).
            raise ValueError(f"clause {index} repeats a variable: {clause}")


class SearchState:
    """Assignment plus the incremental bookkeeping WalkSAT needs.

    Kept separate from the search loop so that break counts and flips can be
    tested by hand on small formulas.
    """

    def __init__(self, cnf: CNF, values: list[bool]) -> None:
        _validate(cnf)
        if len(values) != cnf.num_vars:
            raise ValueError(f"{len(values)} values for {cnf.num_vars} variables")
        self.cnf = cnf
        self.values = [False] + list(values)  # values[0] unused
        # occ[literal]: clauses containing that literal, in increasing index order.
        self.occ: dict[int, list[int]] = {
            lit: [] for v in range(1, cnf.num_vars + 1) for lit in (v, -v)
        }
        for index, clause in enumerate(cnf.clauses):
            for literal in clause:
                self.occ[literal].append(index)
        self.num_true = [sum(self.is_true(lit) for lit in clause) for clause in cnf.clauses]
        self.unsat = [c for c in range(cnf.num_clauses) if self.num_true[c] == 0]
        self.pos = [-1] * cnf.num_clauses
        for slot, c in enumerate(self.unsat):
            self.pos[c] = slot

    def is_true(self, literal: int) -> bool:
        value = self.values[abs(literal)]
        return value if literal > 0 else not value

    def break_count(self, literal: int) -> int:
        """break of the variable of `literal`, a literal of a false clause.

        That literal is false, so the variable's true literal is -literal; the
        flip would falsify every clause where -literal is the only true literal.
        """
        return sum(1 for c in self.occ[-literal] if self.num_true[c] == 1)

    def _remove_unsat(self, c: int) -> None:
        last = self.unsat.pop()
        if last != c:
            self.unsat[self.pos[c]] = last
            self.pos[last] = self.pos[c]
        self.pos[c] = -1

    def _add_unsat(self, c: int) -> None:
        self.pos[c] = len(self.unsat)
        self.unsat.append(c)

    def flip(self, variable: int) -> None:
        self.values[variable] = not self.values[variable]
        new_true = variable if self.values[variable] else -variable
        for c in self.occ[new_true]:
            self.num_true[c] += 1
            if self.num_true[c] == 1:
                self._remove_unsat(c)
        for c in self.occ[-new_true]:
            self.num_true[c] -= 1
            if self.num_true[c] == 0:
                self._add_unsat(c)


def choose_position(breaks: list[int], r_noise: int, r_choice: int, p_threshold: int) -> int:
    """SKC choice rule, see the module docstring."""
    if min(breaks) == 0:
        candidates = [j for j, b in enumerate(breaks) if b == 0]
    elif r_noise < p_threshold:
        return scale(r_choice, len(breaks))
    else:
        best = min(breaks)
        candidates = [j for j, b in enumerate(breaks) if b == best]
    return candidates[scale(r_choice, len(candidates))]


def walksat(
    cnf: CNF,
    seed: int,
    max_flips: int,
    noise: float = DEFAULT_NOISE,
    record_trace: bool = False,
    on_step: Callable[[SearchState, tuple[int, ...], int], None] | None = None,
) -> WalkSATResult:
    """Run WalkSAT. `on_step(state, clause, position)` is called before each
    flip, with the state not yet modified; the cycle model uses it to price
    the step without touching the search itself."""
    if max_flips < 0:
        raise ValueError("max_flips must be >= 0")
    rng = XorShift32(seed)
    p_threshold = noise_threshold(noise)
    initial = [bool(rng.next() >> 31) for _ in range(cnf.num_vars)]
    state = SearchState(cnf, initial)

    trace: list[int] = []
    flips = 0
    while state.unsat and flips < max_flips:
        r_clause, r_noise, r_choice = rng.next(), rng.next(), rng.next()
        clause = cnf.clauses[state.unsat[scale(r_clause, len(state.unsat))]]
        breaks = [state.break_count(literal) for literal in clause]
        position = choose_position(breaks, r_noise, r_choice, p_threshold)
        if on_step is not None:
            on_step(state, clause, position)
        variable = abs(clause[position])
        state.flip(variable)
        flips += 1
        if record_trace:
            trace.append(variable)

    return WalkSATResult(
        solved=not state.unsat, flips=flips, values=state.values[1:], trace=trace
    )
