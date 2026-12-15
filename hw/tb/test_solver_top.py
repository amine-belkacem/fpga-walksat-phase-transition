"""cocotb testbench for hw/rtl/solver_top.vhd (generic K set by the runner).

For each instance the portfolio model (satkit/portfolio.py) predicts the
winner, its cycle count, its flips and its assignment; the RTL must match all
four exactly. A case where no walker solves checks the fallback to walker 0.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, ReadOnly, RisingEdge

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from satkit import portfolio  # noqa: E402
from satkit.checker import is_solution  # noqa: E402
from satkit.dimacs import read_dimacs  # noqa: E402
from satkit.generator import clause_count, random_ksat  # noqa: E402
from satkit.walksat import noise_threshold  # noqa: E402
from test_walker import SEL_CLAUSE, SEL_OCC, SEL_RANGE, check, memory_images  # noqa: E402


async def reset(dut) -> None:
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    for name in ("load_we", "load_sel", "load_addr", "load_data", "start", "num_vars",
                 "num_clauses", "seed", "p_threshold", "max_flips"):
        getattr(dut, name).value = 0
    dut.rst.value = 1
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0
    await RisingEdge(dut.clk)


async def load(dut, cnf) -> None:
    clause_words, range_words, occ_words = memory_images(cnf)
    dut.load_we.value = 1
    for sel, words in ((SEL_CLAUSE, clause_words), (SEL_RANGE, range_words), (SEL_OCC, occ_words)):
        dut.load_sel.value = sel
        for address, word in enumerate(words):
            dut.load_addr.value = address
            dut.load_data.value = word
            await RisingEdge(dut.clk)
    dut.load_we.value = 0


async def run_case(dut, k: int, cnf, seed: int, max_flips: int, label: str) -> None:
    expected = portfolio.run(cnf, seed=seed, k=k, max_flips=max_flips)
    await load(dut, cnf)
    dut.num_vars.value = cnf.num_vars
    dut.num_clauses.value = cnf.num_clauses
    dut.seed.value = seed
    dut.p_threshold.value = noise_threshold(0.567)
    dut.max_flips.value = max_flips
    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0
    while True:
        await ReadOnly()
        if dut.done.value == 1:
            break
        await RisingEdge(dut.clk)
    got = {
        "solved": dut.solved.value == 1,
        "winner": int(dut.winner.value),
        "cycles": int(dut.cycles.value),
        "flips": int(dut.flips.value),
        "values": [bool((int(dut.assignment.value) >> v) & 1) for v in range(cnf.num_vars)],
    }
    await RisingEdge(dut.clk)
    check(got["solved"], expected.solved, f"{label} resolu")
    check(got["winner"], expected.winner, f"{label} gagnant (cycles par marcheur {expected.walker_cycles})")
    check(got["cycles"], expected.cycles, f"{label} cycles du gagnant")
    check(got["flips"], expected.flips, f"{label} pas du gagnant")
    check(got["values"], expected.values, f"{label} affectation")
    if got["solved"]:
        check(is_solution(cnf, got["values"]), True, f"{label} verificateur")
    dut._log.info(f"{label}: winner {got['winner']} after {got['cycles']} cycles "
                  f"(walkers: {expected.walker_cycles})")


@cocotb.test()
async def portfolio_matches_model(dut):
    k = int(os.environ["SOLVER_K"])
    await reset(dut)
    files = sorted((ROOT / "data" / "satlib" / "uf20-91").rglob("*.cnf"))[:6]
    for index, path in enumerate(files):
        await run_case(dut, k, read_dimacs(path), seed=1000 + index, max_flips=100_000, label=path.name)
    # No walker can solve an unsatisfiable formula: fallback to walker 0.
    unsat = random_ksat(20, clause_count(20, 6.0), seed=99)
    await run_case(dut, k, unsat, seed=5, max_flips=200, label="UNSAT alpha=6")
