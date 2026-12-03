import math

import pytest

from satkit.generator import instance_seed
from satkit.stats import bootstrap_quantile_ci, wilson_interval
from tests.helpers import expect_equal


def test_wilson_five_out_of_ten():
    # z = 1.96, z^2 = 3.8416
    # center = (5 + 1.9208) / 13.8416 = 0.5
    # half   = 1.96 / 13.8416 * sqrt(5*5/10 + 0.9604) = 0.14160 * 1.86021 = 0.26341
    low, high = wilson_interval(5, 10)
    assert math.isclose(low, 0.23659, abs_tol=1e-4), f"ECHEC borne basse: obtenu={low:.5f} attendu=0.23659"
    assert math.isclose(high, 0.76341, abs_tol=1e-4), f"ECHEC borne haute: obtenu={high:.5f} attendu=0.76341"


def test_wilson_zero_successes_is_not_degenerate():
    # Unlike the normal approximation, Wilson gives a non-empty interval at 0/n:
    # high = 2 * z^2/2 / (n + z^2) = 3.8416 / 23.8416 = 0.16113 for n = 20.
    low, high = wilson_interval(0, 20)
    # center and half are equal in exact arithmetic; floating point leaves ~1e-17.
    assert math.isclose(low, 0.0, abs_tol=1e-12), f"ECHEC borne basse: obtenu={low} attendu=0"
    assert math.isclose(high, 0.16113, abs_tol=1e-4), f"ECHEC borne haute: obtenu={high:.5f} attendu=0.16113"


def test_wilson_rejects_bad_input():
    with pytest.raises(ValueError):
        wilson_interval(3, 2)


def test_bootstrap_of_constant_sample():
    expect_equal(bootstrap_quantile_ci([7.0] * 30), (7.0, 7.0, 7.0), "IC d'un echantillon constant")


def test_bootstrap_median_is_an_observed_value_and_ci_contains_it():
    values = [1, 2, 3, 4, 100]  # median 3
    estimate, low, high = bootstrap_quantile_ci(values)
    expect_equal(estimate, 3.0, "mediane")
    assert low <= estimate <= high, f"ECHEC IC [{low}, {high}] ne contient pas {estimate}"


def test_censored_majority_gives_infinite_median():
    # 3 of 5 runs hit the cutoff: the median is "above the cutoff".
    estimate, _, _ = bootstrap_quantile_ci([10, 20, math.inf, math.inf, math.inf])
    expect_equal(estimate, math.inf, "mediane censuree")


def test_bootstrap_is_reproducible():
    values = [3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5]
    expect_equal(bootstrap_quantile_ci(values, seed=1), bootstrap_quantile_ci(values, seed=1), "meme graine")


def test_instance_seed_layout():
    # 1_000_000 * 200 + 1000 * 426 + 37
    expect_equal(instance_seed(200, 4.26, 37), 200_426_037, "graine d'instance")
    with pytest.raises(ValueError):
        instance_seed(200, 4.26, 1000)
