"""The C WalkSAT must make exactly the same flips as the Python reference.

Comparing final assignments only would let a wrong tie-break or a swapped
update order slip through on lucky instances. Comparing the whole sequence of
flipped variables does not.
"""

import itertools

import pytest

from satkit import cwalksat
from satkit.checker import is_solution
from satkit.dimacs import CNF
from satkit.generator import clause_count, random_ksat
from satkit.walksat import walksat
from tests.helpers import expect_equal

CASES = list(
    itertools.product(
        (20, 50, 100),           # n
        (3.0, 4.0, 4.26, 4.6),   # alpha
        (0.0, 0.3, 0.567, 1.0),  # noise
        (1, 2, 3, 4),            # seed
    )
)  # 192 cases


@pytest.mark.parametrize("n, alpha, noise, seed", CASES)
def test_same_trace_as_python(n, alpha, noise, seed):
    cnf = random_ksat(n, clause_count(n, alpha), seed=seed * 7919 + n)
    reference = walksat(cnf, seed=seed, max_flips=3000, noise=noise, record_trace=True)
    candidate = cwalksat.solve(cnf, seed=seed, max_flips=3000, noise=noise, record_trace=True)

    expect_equal(candidate.flips, reference.flips, "nombre de pas")
    if candidate.trace != reference.trace:
        first = next(
            i for i, (a, b) in enumerate(zip(candidate.trace, reference.trace)) if a != b
        )
        pytest.fail(
            f"ECHEC trace differente au pas {first}: "
            f"obtenu={candidate.trace[first]} attendu={reference.trace[first]}"
        )
    expect_equal(candidate.solved, reference.solved, "resolu")
    expect_equal(candidate.values, reference.values, "affectation finale")
    if candidate.solved:
        expect_equal(is_solution(cnf, candidate.values), True, "verificateur")


def test_long_run_without_trace_matches_flip_count():
    # Without a trace buffer the code path differs slightly (no store per flip).
    cnf = random_ksat(100, 426, seed=77)
    reference = walksat(cnf, seed=9, max_flips=20_000)
    candidate = cwalksat.solve(cnf, seed=9, max_flips=20_000)
    expect_equal((candidate.solved, candidate.flips), (reference.solved, reference.flips), "resultat")
    expect_equal(candidate.values, reference.values, "affectation finale")


def test_repeated_variable_is_rejected():
    with pytest.raises(RuntimeError, match="repeats a variable"):
        cwalksat.solve(CNF(2, ((1, -1, 2),)), seed=1, max_flips=10)


def test_unit_clauses_and_mixed_lengths():
    # (x1) and (not x1 or x2) and (not x2 or x3 or not x4): solvable, mixed lengths.
    cnf = CNF(4, ((1,), (-1, 2), (-2, 3, -4)))
    reference = walksat(cnf, seed=5, max_flips=1000, record_trace=True)
    candidate = cwalksat.solve(cnf, seed=5, max_flips=1000, record_trace=True)
    expect_equal(candidate.trace, reference.trace, "trace")
    expect_equal(candidate.solved, True, "resolu")


def test_timer_is_reported():
    result = cwalksat.solve(random_ksat(100, 426, seed=1), seed=1, max_flips=100_000)
    assert result.seconds > 0.0, f"ECHEC duree: obtenu={result.seconds} attendu > 0"
