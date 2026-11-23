import pytest

from satkit.checker import assignment_from_model, is_solution, unsatisfied_clauses
from satkit.dimacs import CNF
from tests.helpers import expect_equal

# F = (x1 or not x2) and (x2 or x3) and (not x1 or not x3)
FORMULA = CNF(num_vars=3, clauses=((1, -2), (2, 3), (-1, -3)))


def test_assignment_with_one_false_clause():
    # x1=T, x2=F, x3=F
    #   clause 0: x1=T                      -> true
    #   clause 1: x2=F, x3=F                -> FALSE
    #   clause 2: not x1=F, not x3=T        -> true
    values = [True, False, False]
    expect_equal(unsatisfied_clauses(FORMULA, values), [1], "unsatisfied clauses")
    expect_equal(is_solution(FORMULA, values), False, "is_solution")


def test_solution_is_accepted():
    # x1=T, x2=T, x3=F
    #   clause 0: x1=T -> true ; clause 1: x2=T -> true ; clause 2: not x3=T -> true
    values = [True, True, False]
    expect_equal(unsatisfied_clauses(FORMULA, values), [], "unsatisfied clauses")
    expect_equal(is_solution(FORMULA, values), True, "is_solution")


def test_all_false_clauses_are_reported():
    # x1=F, x2=T, x3=F
    #   clause 0: x1=F, not x2=F  -> FALSE
    #   clause 1: x2=T            -> true
    #   clause 2: not x1=T        -> true
    expect_equal(unsatisfied_clauses(FORMULA, [False, True, False]), [0], "unsatisfied clauses")
    # x1=T, x2=F, x3=T
    #   clause 0: x1=T -> true ; clause 1: x3=T -> true
    #   clause 2: not x1=F, not x3=F -> FALSE
    expect_equal(unsatisfied_clauses(FORMULA, [True, False, True]), [2], "unsatisfied clauses")


def test_wrong_assignment_length_is_rejected():
    with pytest.raises(ValueError, match="assignment has 2 values"):
        unsatisfied_clauses(FORMULA, [True, False])


def test_model_conversion():
    expect_equal(assignment_from_model([1, -2, 3], 3), [True, False, True], "values")
    expect_equal(assignment_from_model([-3, 1, 2], 3), [True, True, False], "unordered model")


@pytest.mark.parametrize(
    "model, message",
    [
        ([1, -2], "1 variables unassigned, first: 3"),
        ([1, -1, 2, 3], "variable 1 assigned twice"),
        ([1, 2, 4], "out of range"),
    ],
)
def test_bad_models_are_rejected(model, message):
    with pytest.raises(ValueError, match=message):
        assignment_from_model(model, 3)
