"""SAT/UNSAT labelling with a complete solver.

WalkSAT can find a solution but can never prove that none exists. To build the
satisfiability curve P(SAT) versus alpha, and to keep only satisfiable
instances when timing the local search solvers, every instance first goes
through CaDiCaL (via PySAT, MIT licence). A SAT answer is not taken on trust:
the model is re-checked with the independent checker.
"""

from __future__ import annotations

from dataclasses import dataclass

from pysat.solvers import Cadical195

from satkit.checker import assignment_from_model, is_solution
from satkit.dimacs import CNF


@dataclass(frozen=True)
class Label:
    satisfiable: bool
    values: list[bool] | None  # a verified solution when satisfiable


def label(cnf: CNF) -> Label:
    with Cadical195(bootstrap_with=[list(clause) for clause in cnf.clauses]) as solver:
        if not solver.solve():
            return Label(satisfiable=False, values=None)
        model = solver.get_model()

    # CaDiCaL only reports variables it has seen. A variable that appears in no
    # clause is free, so I give it False explicitly instead of failing.
    seen = {abs(literal) for literal in model}
    full_model = list(model) + [-v for v in range(1, cnf.num_vars + 1) if v not in seen]
    values = assignment_from_model(full_model, cnf.num_vars)
    if not is_solution(cnf, values):
        raise RuntimeError("complete solver returned a model that fails the checker")
    return Label(satisfiable=True, values=values)
