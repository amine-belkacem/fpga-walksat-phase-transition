"""Requirement R6 on the software side: every SATLIB uf20-91 and uf50-218
instance (all satisfiable by construction of the set) is solved, and every
returned assignment passes the independent checker.

The instances are not in the repository (no redistribution licence); run
`python scripts/fetch_satlib.py uf20-91 uf50-218` first. Missing data is a
failure, not a skip.
"""

from pathlib import Path

import pytest

from satkit import cwalksat
from satkit.campaign import walker_seed
from satkit.checker import is_solution
from satkit.dimacs import read_dimacs
from satkit.walksat import walksat

DATA = Path(__file__).resolve().parents[1] / "data" / "satlib"
MAX_FLIPS = 1_000_000


def instances(name: str, expected: int) -> list[Path]:
    files = sorted((DATA / name).rglob("*.cnf"))
    if len(files) != expected:
        pytest.fail(
            f"ECHEC {name}: {len(files)} fichiers trouves, {expected} attendus "
            f"(lancer python scripts/fetch_satlib.py {name})"
        )
    return files


@pytest.mark.parametrize("name", ["uf20-91", "uf50-218"])
def test_c_walksat_solves_every_instance(name):
    failures = []
    for index, path in enumerate(instances(name, 1000)):
        cnf = read_dimacs(path)
        result = cwalksat.solve(cnf, seed=walker_seed(index + 1), max_flips=MAX_FLIPS)
        if not result.solved or not is_solution(cnf, result.values):
            failures.append(path.name)
    assert not failures, f"ECHEC {name}: {len(failures)} instances non resolues, ex. {failures[:5]}"


def test_python_reference_on_a_sample_of_uf20():
    for index, path in enumerate(instances("uf20-91", 1000)[:50]):
        cnf = read_dimacs(path)
        result = walksat(cnf, seed=walker_seed(index + 1), max_flips=MAX_FLIPS)
        assert result.solved and is_solution(cnf, result.values), f"ECHEC {path.name}"
