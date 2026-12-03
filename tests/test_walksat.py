import pytest

from satkit.checker import is_solution
from satkit.dimacs import CNF
from satkit.generator import random_ksat
from satkit.walksat import (
    SAFE_SEED,
    SearchState,
    XorShift32,
    choose_position,
    noise_threshold,
    scale,
    walksat,
)
from tests.helpers import expect_equal

# Hand example used by several tests:
#   c0 = (x1 or x2 or x3)
#   c1 = (not x1 or x2)
#   c2 = (not x1 or not x3)
#   c3 = (x1 or not x2)
HAND = CNF(num_vars=3, clauses=((1, 2, 3), (-1, 2), (-1, -3), (1, -2)))


def all_false_state() -> SearchState:
    return SearchState(HAND, [False, False, False])


def test_xorshift32_first_value_and_zero_seed():
    # Same hand calculation as the VHDL testbench: 1 -> 8193 -> 8193 -> 270369.
    expect_equal(XorShift32(1).next(), 270369, "xorshift32 depuis 1")
    expect_equal(XorShift32(0).state, SAFE_SEED, "graine nulle remplacee")


@pytest.mark.parametrize(
    "r, count, expected",
    [
        (0x00000000, 5, 0),  # 0 * 5 >> 32 = 0
        (0x80000000, 3, 1),  # 2^31 * 3 / 2^32 = 1.5 -> 1
        (0xFFFFFFFF, 3, 2),  # (2^32 - 1) * 3 / 2^32 = 2.99... -> 2
        (0x55555556, 3, 1),  # 0x55555556 * 3 = 0x1_0000_0002 -> 1
        (0x55555555, 3, 0),  # 0x55555555 * 3 = 0x0_FFFF_FFFF -> 0
    ],
)
def test_scale(r, count, expected):
    expect_equal(scale(r, count), expected, f"scale(0x{r:08X}, {count})")


@pytest.mark.parametrize("p, expected", [(0.0, 0), (0.5, 1 << 31), (1.0, 1 << 32)])
def test_noise_threshold(p, expected):
    expect_equal(noise_threshold(p), expected, f"noise_threshold({p})")


def test_initial_bookkeeping_by_hand():
    # x1 = x2 = x3 = False:
    #   c0: x1, x2, x3 all false            -> num_true 0 (false clause)
    #   c1: not x1 true, x2 false           -> 1
    #   c2: not x1 true, not x3 true        -> 2
    #   c3: x1 false, not x2 true           -> 1
    state = all_false_state()
    expect_equal(state.num_true, [0, 1, 2, 1], "num_true")
    expect_equal(state.unsat, [0], "liste des clauses fausses")
    expect_equal(state.occ[-1], [1, 2], "occ(not x1)")


def test_break_counts_by_hand():
    # Literals of the false clause c0, with x1 = x2 = x3 = False:
    #   x1: true literal is not x1, in c1 (num_true 1) and c2 (2) -> break 1
    #   x2: true literal is not x2, in c3 (1)                     -> break 1
    #   x3: true literal is not x3, in c2 (2)                     -> break 0
    state = all_false_state()
    expect_equal([state.break_count(lit) for lit in (1, 2, 3)], [1, 1, 0], "breaks de c0")


def test_flip_of_freebie_solves_the_formula():
    # Flip x3: occ(x3) = [c0]: 0 -> 1, c0 leaves the list.
    #          occ(not x3) = [c2]: 2 -> 1.
    # Values (F, F, T) satisfy c0 (x3), c1 (not x1), c2 (not x1), c3 (not x2).
    state = all_false_state()
    state.flip(3)
    expect_equal(state.num_true, [1, 1, 1, 1], "num_true apres flip x3")
    expect_equal(state.unsat, [], "liste des clauses fausses")
    expect_equal(is_solution(HAND, state.values[1:]), True, "solution")


def test_flip_that_breaks_a_clause():
    # Flip x1: occ(x1) = [c0, c3]: c0 0 -> 1 (leaves), c3 1 -> 2.
    #          occ(not x1) = [c1, c2]: c1 1 -> 0 (joins), c2 2 -> 1.
    state = all_false_state()
    state.flip(1)
    expect_equal(state.num_true, [1, 0, 1, 2], "num_true apres flip x1")
    expect_equal(state.unsat, [1], "liste des clauses fausses")
    expect_equal(state.pos[1], 0, "position de c1")
    expect_equal(state.pos[0], -1, "position de c0 (retiree)")


def test_removal_swaps_last_entry_into_the_hole():
    # Three disjoint unit clauses, all false: unsat = [0, 1, 2].
    # Making c0 true removes slot 0; the last entry (c2) moves there: [2, 1].
    cnf = CNF(num_vars=3, clauses=((1,), (2,), (3,)))
    state = SearchState(cnf, [False, False, False])
    expect_equal(state.unsat, [0, 1, 2], "liste initiale")
    state.flip(1)
    expect_equal(state.unsat, [2, 1], "liste apres retrait de c0")
    expect_equal((state.pos[2], state.pos[1]), (0, 1), "positions")


@pytest.mark.parametrize(
    "breaks, r_noise, r_choice, threshold, expected, why",
    [
        # freebies at positions 1 and 2; r_choice = 2^31 -> index 1 of [1, 2] -> 2
        ([3, 0, 0], 0, 0x80000000, 1 << 31, 2, "freebie, egalite"),
        # a freebie wins even when the noise says random walk
        ([1, 0, 4], 0, 0xFFFFFFFF, 1 << 32, 1, "freebie prioritaire"),
        # no freebie, r_noise < threshold: random position (2^31 * 3) >> 32 = 1
        ([2, 1, 3], 5, 0x80000000, 10, 1, "marche aleatoire"),
        # no freebie, r_noise >= threshold: smallest break is at position 1
        ([2, 1, 3], 10, 0xFFFFFFFF, 10, 1, "glouton"),
        # greedy tie between positions 0 and 2; r_choice = 0 -> first -> 0
        ([1, 4, 1], 99, 0, 10, 0, "glouton, egalite"),
    ],
)
def test_choose_position(breaks, r_noise, r_choice, threshold, expected, why):
    expect_equal(choose_position(breaks, r_noise, r_choice, threshold), expected, why)


def test_rejects_repeated_variable():
    with pytest.raises(ValueError, match="repeats a variable"):
        walksat(CNF(2, ((1, -1, 2),)), seed=1, max_flips=10)


def test_zero_flip_budget():
    result = walksat(random_ksat(50, 213, seed=1), seed=1, max_flips=0)
    expect_equal(result.flips, 0, "flips")


def test_solves_easy_instances_and_checker_agrees():
    # alpha = 3.0 is well below the threshold: WalkSAT solves these quickly.
    for instance in range(20):
        cnf = random_ksat(50, 150, seed=instance)
        result = walksat(cnf, seed=1000 + instance, max_flips=100_000)
        assert result.solved, f"ECHEC instance {instance}: non resolue en {result.flips} pas"
        expect_equal(is_solution(cnf, result.values), True, f"verificateur, instance {instance}")


def test_same_seed_same_trace():
    cnf = random_ksat(50, 213, seed=5)
    a = walksat(cnf, seed=42, max_flips=2000, record_trace=True)
    b = walksat(cnf, seed=42, max_flips=2000, record_trace=True)
    expect_equal(a.trace, b.trace, "trace avec la meme graine")
    c = walksat(cnf, seed=43, max_flips=2000, record_trace=True)
    assert a.trace != c.trace, "ECHEC: deux graines differentes donnent la meme trace"


def test_pure_random_walk_still_returns_checked_solutions():
    cnf = random_ksat(20, 60, seed=9)
    result = walksat(cnf, seed=3, max_flips=1_000_000, noise=1.0)
    assert result.solved, "ECHEC marche aleatoire pure: non resolue"
    expect_equal(is_solution(cnf, result.values), True, "verificateur")
