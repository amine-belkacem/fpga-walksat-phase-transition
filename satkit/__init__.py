"""Small SAT toolkit used around the hardware solver.

It holds everything that is not the solver itself: reading and writing DIMACS
files, checking an assignment against a formula, generating random k-SAT
instances reproducibly and labelling instances SAT/UNSAT with a complete solver.
"""

from satkit.checker import assignment_from_model, is_solution, unsatisfied_clauses
from satkit.dimacs import CNF, DimacsError, parse_dimacs, read_dimacs, write_dimacs
from satkit.generator import SplitMix64, clause_count, random_ksat

__all__ = [
    "CNF",
    "DimacsError",
    "SplitMix64",
    "assignment_from_model",
    "clause_count",
    "is_solution",
    "parse_dimacs",
    "random_ksat",
    "read_dimacs",
    "unsatisfied_clauses",
    "write_dimacs",
]
