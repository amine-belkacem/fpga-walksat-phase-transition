import pytest

from satkit.dimacs import CNF, DimacsError, parse_dimacs, write_dimacs
from tests.helpers import expect_equal


def test_parse_simple_formula():
    text = "c tiny example\np cnf 3 2\n1 -2 0\n2 3 0\n"
    cnf = parse_dimacs(text)
    expect_equal(cnf.num_vars, 3, "num_vars")
    expect_equal(cnf.clauses, ((1, -2), (2, 3)), "clauses")


def test_clause_spanning_two_lines():
    cnf = parse_dimacs("p cnf 3 1\n1 -2\n3 0\n")
    expect_equal(cnf.clauses, ((1, -2, 3),), "multi-line clause")


def test_satlib_end_marker_is_not_an_empty_clause():
    # SATLIB uf*.cnf files end like this. Without the '%' handling the trailing
    # "0" would be read as an empty clause, and the formula would be UNSAT.
    text = "p cnf 2 1\n1 2 0\n%\n0\n\n"
    expect_equal(parse_dimacs(text).clauses, ((1, 2),), "clauses with % marker")


def test_ratio():
    # alpha = m / n = 2 / 4 = 0.5
    cnf = parse_dimacs("p cnf 4 2\n1 2 0\n3 4 0\n")
    expect_equal(cnf.ratio, 0.5, "ratio")


@pytest.mark.parametrize(
    "text, message",
    [
        ("1 2 0\n", "before the 'p cnf' header"),
        ("p cnf 2 1\n1 3 0\n", "exceeds 2 variables"),
        ("p cnf 2 2\n1 2 0\n", "announces 2 clauses, found 1"),
        ("p cnf 2 1\n1 2\n", "not terminated"),
        ("p cnf 2 1\n0\n", "empty clause"),
        ("p cnf 2 1\n1 x 0\n", "bad token"),
        ("p dnf 2 1\n1 2 0\n", "expected 'p cnf"),
        ("c nothing here\n", "missing 'p cnf' header"),
    ],
)
def test_malformed_files_are_rejected(text, message):
    with pytest.raises(DimacsError, match=message):
        parse_dimacs(text)


def test_round_trip():
    original = CNF(num_vars=5, clauses=((1, -2, 3), (-5, 4, 2), (-1, -3, -4)))
    text = write_dimacs(original, comments=["round trip"])
    expect_equal(text.splitlines()[1], "p cnf 5 3", "header line")
    expect_equal(parse_dimacs(text), original, "parsed formula")


def test_cnf_rejects_out_of_range_literal():
    with pytest.raises(ValueError, match="out of range"):
        CNF(num_vars=2, clauses=((1, 3),))
