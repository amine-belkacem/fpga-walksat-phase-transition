import pytest

from satkit import hwmodel
from satkit.dimacs import CNF
from satkit.generator import clause_count, random_ksat
from satkit.walksat import SearchState, walksat
from tests.helpers import expect_equal

# Hand example, all variables false:
#   c0 = ( x1 or  x2 or  x3)   num_true 0 (false)
#   c1 = (-x1 or  x2 or  x4)   num_true 1 (-x1)
#   c2 = (-x1 or -x3 or  x4)   num_true 2 (-x1, -x3)
#   c3 = ( x1 or -x2 or -x4)   num_true 2 (-x2, -x4)
# Occurrence lists used below:
#   occ(-x1) = [c1, c2]   occ(-x2) = [c3]   occ(-x3) = [c2]
#   occ( x1) = [c0, c3]   occ( x2) = [c0, c1]   occ( x3) = [c0]
# For the false clause c0 the true literals are -x1, -x2, -x3, so
#   L0 = 2, L1 = 1, L2 = 1 and max(L) = 2.
HAND = CNF(num_vars=4, clauses=((1, 2, 3), (-1, 2, 4), (-1, -3, 4), (1, -2, -4)))


def hand_state() -> SearchState:
    state = SearchState(HAND, [False] * 4)
    expect_equal(state.num_true, [0, 1, 2, 2], "num_true initial")
    return state


@pytest.mark.parametrize(
    "position, expected, why",
    [
        # flip x1: new true x1, occ = [c0, c3]; new false -x1, occ = [c1, c2]
        #   4 occurrences, removals: c0 (0 -> 1) only -> R = 1
        #   7 + 2 + 3*4 + 1 = 22
        (0, 22, "flip x1"),
        # flip x2: new true x2, occ = [c0, c1]; new false -x2, occ = [c3]
        #   3 occurrences, R = 1 (c0)
        #   7 + 2 + 3*3 + 1 = 19
        (1, 19, "flip x2"),
        # flip x3: new true x3, occ = [c0]; new false -x3, occ = [c2]
        #   2 occurrences, R = 1 (c0)
        #   7 + 2 + 3*2 + 1 = 16
        (2, 16, "flip x3"),
    ],
)
def test_step_cycles_by_hand(position, expected, why):
    expect_equal(hwmodel.step_cycles(hand_state(), HAND.clauses[0], position), expected, why)


def test_fixed_part_is_seven_cycles():
    # PICK 1 + CLAUSE 1 + RANGES 1 + BREAK fill 2 + CHOOSE 1 + FLIP_RANGE 1
    expect_equal(hwmodel.FIXED_STEP_CYCLES, 7, "phases fixes")


def test_init_and_load_cycles():
    # init: n + m + 1 = 4 + 4 + 1 = 9 ; load: 4m + 2n = 16 + 8 = 24
    expect_equal(hwmodel.init_cycles(4, 4), 9, "cycles d'initialisation")
    expect_equal(hwmodel.load_cycles(4, 4), 24, "cycles de chargement")
    # SATLIB uf250-1065: 250 + 1065 + 1 = 1316 ; 4*1065 + 2*250 = 4760
    expect_equal(hwmodel.init_cycles(250, 1065), 1316, "init uf250")
    expect_equal(hwmodel.load_cycles(250, 1065), 4760, "chargement uf250")


def test_run_does_not_change_the_search():
    cnf = random_ksat(50, clause_count(50, 4.26), seed=12)
    reference = walksat(cnf, seed=3, max_flips=5000, record_trace=True)
    model = hwmodel.run(cnf, seed=3, max_flips=5000)
    expect_equal(model.trace, reference.trace, "trace")
    expect_equal(len(model.step_cycles), model.flips, "un cout par pas")
    expect_equal(model.search_cycles, sum(model.step_cycles), "somme des couts")
    expect_equal(model.solve_cycles, model.init_cycles + model.search_cycles, "cycles totaux")


def test_every_step_costs_at_least_the_fixed_part():
    # The picked clause contains the new true literal, so it is in that list
    # (one occurrence, 3 cycles) and always leaves the false list (R >= 1).
    # The L terms can be 0. Lower bound: 7 + 0 + 3*1 + 1 = 11.
    model = hwmodel.run(random_ksat(100, 426, seed=4), seed=8, max_flips=3000)
    assert min(model.step_cycles) >= 11, f"ECHEC cout minimal: obtenu={min(model.step_cycles)} attendu >= 11"


@pytest.mark.parametrize(
    "cnf, message",
    [
        (CNF(3, ((1, 2),)), "not 3 distinct variables"),
        (CNF(3, ((1, 1, 2),)), "repeats a variable|not 3 distinct"),
        (CNF(300, ((1, 2, 3),)), "exceeds"),
    ],
)
def test_unsupported_instances_are_rejected(cnf, message):
    with pytest.raises(ValueError, match=message):
        hwmodel.check_supported(cnf)
