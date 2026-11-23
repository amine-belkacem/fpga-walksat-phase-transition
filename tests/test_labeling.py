from satkit.checker import is_solution
from satkit.dimacs import CNF
from satkit.generator import random_ksat
from satkit.labeling import label
from tests.helpers import expect_equal


def test_contradiction_is_unsat():
    # (x1) and (not x1): no assignment can satisfy both.
    expect_equal(label(CNF(1, ((1,), (-1,)))).satisfiable, False, "satisfiable")


def test_all_eight_sign_patterns_is_unsat():
    # All 8 clauses over x1, x2, x3. Any assignment falsifies exactly one of
    # them: the clause whose literals are all the negation of that assignment.
    # Example: x=(T,F,T) falsifies (-1 or 2 or -3).
    clauses = tuple(
        (s1 * 1, s2 * 2, s3 * 3) for s1 in (1, -1) for s2 in (1, -1) for s3 in (1, -1)
    )
    expect_equal(label(CNF(3, clauses)).satisfiable, False, "satisfiable")


def test_sat_instance_gives_checked_model():
    # Removing one of the 8 clauses leaves exactly one solution: the
    # assignment that falsified it. Removing (-1 or -2 or -3) leaves x=(T,T,T).
    clauses = tuple(
        (s1 * 1, s2 * 2, s3 * 3)
        for s1 in (1, -1)
        for s2 in (1, -1)
        for s3 in (1, -1)
        if (s1, s2, s3) != (-1, -1, -1)
    )
    result = label(CNF(3, clauses))
    expect_equal(result.satisfiable, True, "satisfiable")
    expect_equal(result.values, [True, True, True], "unique solution")


def test_free_variable_gets_a_value():
    # x2 appears in no clause; the model must still cover it.
    result = label(CNF(2, ((1,),)))
    expect_equal(result.values, [True, False], "values")


def test_easy_random_instance_is_sat_and_checked():
    # alpha = 2.0 is far below the threshold: almost surely SAT.
    cnf = random_ksat(100, 200, seed=11)
    result = label(cnf)
    expect_equal(result.satisfiable, True, "satisfiable")
    expect_equal(is_solution(cnf, result.values), True, "model passes the checker")
