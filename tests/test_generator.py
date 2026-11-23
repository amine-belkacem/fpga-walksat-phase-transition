import math

import pytest

from satkit.generator import SplitMix64, clause_count, random_ksat
from tests.helpers import expect_equal


def test_splitmix64_reference_vector():
    # First outputs for seed 1234567, as published with Vigna's reference
    # implementation (splitmix64.c) and reproduced in many test suites.
    rng = SplitMix64(1234567)
    obtained = [rng.next_u64() for _ in range(5)]
    expected = [
        6457827717110365317,
        3203168211198807973,
        9817491932198370423,
        4593380528125082431,
        16408922859458223821,
    ]
    expect_equal(obtained, expected, "SplitMix64(1234567) outputs")


def test_below_stays_in_range_and_hits_every_value():
    rng = SplitMix64(42)
    draws = [rng.below(7) for _ in range(7000)]
    expect_equal(set(draws), set(range(7)), "values drawn by below(7)")


def test_below_rejects_bad_bound():
    with pytest.raises(ValueError):
        SplitMix64(1).below(0)


@pytest.mark.parametrize(
    "n, alpha, expected",
    [
        (50, 4.26, 213),    # 4.26 * 50  = 213.0
        (100, 4.26, 426),   # 4.26 * 100 = 426.0
        (250, 4.26, 1065),  # 4.26 * 250 = 1065.0, same m as SATLIB uf250-1065
        (20, 4.55, 91),     # 4.55 * 20  = 91.0,   same m as SATLIB uf20-91
        (10, 4.25, 43),     # 42.5 rounds half up to 43
        (15, 4.1, 62),      # 61.5 -> 62, although 4.1 * 15 = 61.49999999999999 in floating point
    ],
)
def test_clause_count(n, alpha, expected):
    expect_equal(clause_count(n, alpha), expected, f"clause_count({n}, {alpha})")


def test_same_seed_same_formula_different_seed_different_formula():
    a = random_ksat(50, 213, seed=7)
    b = random_ksat(50, 213, seed=7)
    c = random_ksat(50, 213, seed=8)
    expect_equal(a, b, "formula regenerated from the same seed")
    assert a != c, "ECHEC: two different seeds gave the same formula"


def test_shape_of_generated_clauses():
    cnf = random_ksat(20, 300, k=3, seed=3)
    expect_equal(cnf.num_clauses, 300, "num_clauses")
    for index, clause in enumerate(cnf.clauses):
        variables = [abs(literal) for literal in clause]
        expect_equal(len(clause), 3, f"length of clause {index}")
        expect_equal(len(set(variables)), 3, f"distinct variables in clause {index}")
        assert all(1 <= v <= 20 for v in variables), f"ECHEC clause {index}: {clause}"


def test_signs_and_variables_are_balanced():
    # 4260 clauses * 3 literals = 12780 literals.
    # Signs: positive fraction ~ 0.5, sigma = sqrt(0.25 / 12780) = 0.0044.
    # I accept +/- 4 sigma = +/- 0.0177, so a correct generator fails this
    # with probability about 6e-5 (and the seed is fixed anyway).
    cnf = random_ksat(1000, 4260, seed=2026)
    literals = [literal for clause in cnf.clauses for literal in clause]
    positive_fraction = sum(literal > 0 for literal in literals) / len(literals)
    sigma = math.sqrt(0.25 / len(literals))
    assert abs(positive_fraction - 0.5) < 4 * sigma, (
        f"ECHEC fraction de litteraux positifs: obtenu={positive_fraction:.4f} attendu=0.5 +/- {4 * sigma:.4f}"
    )
    # Variables: each one is expected 12.78 times; none should be wildly off.
    counts = [0] * 1001
    for literal in literals:
        counts[abs(literal)] += 1
    expect_equal(sum(counts), 12780, "total occurrences")
    assert max(counts) < 40, f"ECHEC occurrences max: obtenu={max(counts)} attendu < 40"
