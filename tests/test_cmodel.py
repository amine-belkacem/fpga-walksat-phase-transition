"""The C cycle model against the Python cycle model, step by step.

The C code counts cycles while it executes each flip; satkit/hwmodel.py prices
each flip from the state before it, with the formula of
docs/microarchitecture.md. They share no cycle-counting code, so agreement on
every step of every run is a real check of both.
"""

import itertools
from pathlib import Path

import pytest

from satkit import cwalksat, hwmodel
from satkit.campaign import walker_seed
from satkit.dimacs import CNF, read_dimacs
from satkit.generator import clause_count, random_ksat
from tests.helpers import expect_equal

CASES = list(
    itertools.product(
        (20, 50, 100, 250),   # n
        (3.5, 4.26, 4.6),     # alpha (4.6 at n=250 gives m=1150 <= 1280)
        (0.3, 0.567),         # noise
        (1, 2, 3),            # seed
    )
)  # 72 cases

DATA = Path(__file__).resolve().parents[1] / "data" / "satlib"


@pytest.mark.parametrize("n, alpha, noise, seed", CASES)
def test_same_cost_at_every_step(n, alpha, noise, seed):
    cnf = random_ksat(n, clause_count(n, alpha), seed=seed * 104729 + n)
    reference = hwmodel.run(cnf, seed=seed, max_flips=2000, noise=noise)
    candidate = cwalksat.model_solve(cnf, seed=seed, max_flips=2000, noise=noise, record_steps=True)

    expect_equal(candidate.trace, reference.trace, "trace")
    if candidate.step_cycles != reference.step_cycles:
        first = next(
            i for i, (a, b) in enumerate(zip(candidate.step_cycles, reference.step_cycles)) if a != b
        )
        pytest.fail(
            f"ECHEC cout du pas {first}: obtenu={candidate.step_cycles[first]} "
            f"attendu={reference.step_cycles[first]}"
        )
    expect_equal(candidate.search_cycles, reference.search_cycles, "cycles de recherche")


def test_model_mode_does_not_change_the_search():
    # Long runs, C only: the model and the timed solver must flip the same variables.
    files = sorted((DATA / "uf250-1065").rglob("*.cnf"))[:10]
    if len(files) != 10:
        pytest.fail("ECHEC uf250-1065 absent (lancer python scripts/fetch_satlib.py uf250-1065)")
    for index, path in enumerate(files):
        packed = cwalksat.PackedCNF.from_cnf(read_dimacs(path))
        seed = walker_seed(index + 1)
        solver = cwalksat.solve(packed, seed=seed, max_flips=200_000, record_trace=True)
        model = cwalksat.model_solve(packed, seed=seed, max_flips=200_000, record_steps=True)
        expect_equal(model.trace, solver.trace, f"trace {path.name}")
        expect_equal(model.search_cycles, sum(model.step_cycles), f"somme des couts {path.name}")


@pytest.mark.parametrize(
    "cnf, message",
    [
        (CNF(3, ((1, 2),)), "exactly 3 literals"),
        (CNF(300, ((1, 2, 3),)), "invalid argument"),
    ],
)
def test_unsupported_instances_are_rejected(cnf, message):
    with pytest.raises(RuntimeError, match=message):
        cwalksat.model_solve(cnf, seed=1, max_flips=10)
