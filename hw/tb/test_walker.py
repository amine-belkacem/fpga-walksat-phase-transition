"""cocotb testbench for hw/rtl/walker.vhd against the cycle-exact C model.

For every run the RTL must match csrc/walksat.c (model mode) on:
  - the sequence of flipped variables;
  - the cost of every single step, in cycles;
  - the initialization cycles (n + m + 1) and the total;
  - solved / flips, and the final assignment (also re-checked by the checker).

Which instances to run comes from environment variables set by tests/test_rtl.py:
  WALKER_SUITE = "smoke" (random instances, several regimes) or "satlib"
  WALKER_SET   = SATLIB set name, WALKER_COUNT = how many files of it.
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

from satkit import cwalksat, hwmodel  # noqa: E402
from satkit.campaign import walker_seed  # noqa: E402
from satkit.checker import is_solution  # noqa: E402
from satkit.dimacs import CNF, read_dimacs  # noqa: E402
from satkit.generator import clause_count, random_ksat  # noqa: E402
from satkit.walksat import noise_threshold  # noqa: E402

SEL_CLAUSE, SEL_RANGE, SEL_OCC = 0b00, 0b01, 0b10
LIT_W, OCC_W = 9, 12


def check(obtained, expected, what: str) -> None:
    assert obtained == expected, f"ECHEC {what}: obtenu={obtained!r} attendu={expected!r}"


def lit_index(literal: int) -> int:
    return 2 * (literal - 1) if literal > 0 else 2 * (-literal - 1) + 1


def memory_images(cnf: CNF) -> tuple[list[int], list[int], list[int]]:
    """clause_mem, occ_range and occ_list words, as docs/microarchitecture.md lays them out."""
    clause_words = [
        sum(lit_index(lit) << (LIT_W * j) for j, lit in enumerate(clause)) for clause in cnf.clauses
    ]
    lists: list[list[int]] = [[] for _ in range(2 * cnf.num_vars)]
    for c, clause in enumerate(cnf.clauses):
        for lit in clause:
            lists[lit_index(lit)].append(c)
    range_words, occ_words = [], []
    for occ in lists:
        start = len(occ_words)
        occ_words.extend(occ)
        range_words.append(start | (len(occ_words) << OCC_W))
    return clause_words, range_words, occ_words


class WalkerDriver:
    def __init__(self, dut) -> None:
        self.dut = dut

    async def reset(self) -> None:
        dut = self.dut
        cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
        dut.rst.value = 1
        dut.load_we.value = 0
        dut.load_sel.value = 0
        dut.load_addr.value = 0
        dut.load_data.value = 0
        dut.start.value = 0
        dut.num_vars.value = 0
        dut.num_clauses.value = 0
        dut.seed.value = 0
        dut.p_threshold.value = 0
        dut.max_flips.value = 0
        await ClockCycles(dut.clk, 2)
        dut.rst.value = 0
        await RisingEdge(dut.clk)

    async def load(self, cnf: CNF) -> None:
        dut = self.dut
        clause_words, range_words, occ_words = memory_images(cnf)
        dut.load_we.value = 1
        for sel, words in ((SEL_CLAUSE, clause_words), (SEL_RANGE, range_words), (SEL_OCC, occ_words)):
            dut.load_sel.value = sel
            for address, word in enumerate(words):
                dut.load_addr.value = address
                dut.load_data.value = word
                await RisingEdge(dut.clk)
        dut.load_we.value = 0

    async def run(self, cnf: CNF, seed: int, max_flips: int, noise: float) -> dict:
        dut = self.dut
        dut.num_vars.value = cnf.num_vars
        dut.num_clauses.value = cnf.num_clauses
        dut.seed.value = seed & 0xFFFFFFFF
        dut.p_threshold.value = noise_threshold(noise)
        dut.max_flips.value = max_flips
        dut.start.value = 1
        await RisingEdge(dut.clk)
        dut.start.value = 0

        trace, step_marks, init_mark = [], [], None
        while True:
            await ReadOnly()
            counted = int(dut.cycles.value)  # cycles counted before this one
            if dut.flip_valid.value == 1:
                trace.append(int(dut.flip_var.value))
            if dut.init_end.value == 1:
                init_mark = counted
            if dut.step_end.value == 1:
                step_marks.append(counted)
            if dut.done.value == 1:
                break
            await RisingEdge(dut.clk)

        assignment = int(dut.assignment.value)
        total = int(dut.cycles.value)
        flips = int(dut.flips.value)
        solved = dut.solved.value == 1
        await RisingEdge(dut.clk)  # leave the ReadOnly phase before anyone drives inputs
        marks = [init_mark] + step_marks
        return {
            "trace": trace,
            "init_cycles": init_mark + 1 if init_mark is not None else None,
            "step_cycles": [b - a for a, b in zip(marks, marks[1:])],
            "total_cycles": total,
            "solved": solved,
            "flips": flips,
            "values": [bool((assignment >> v) & 1) for v in range(cnf.num_vars)],
        }


async def compare_with_model(driver: WalkerDriver, cnf: CNF, seed: int, max_flips: int,
                             noise: float, label: str) -> dict:
    model = cwalksat.model_solve(cnf, seed=seed, max_flips=max_flips, noise=noise, record_steps=True)
    await driver.load(cnf)
    rtl = await driver.run(cnf, seed, max_flips, noise)

    check(rtl["init_cycles"], hwmodel.init_cycles(cnf.num_vars, cnf.num_clauses), f"{label} cycles d'init")
    check(rtl["flips"], model.flips, f"{label} nombre de pas")
    if rtl["trace"] != model.trace:
        first = next((i for i, (a, b) in enumerate(zip(rtl["trace"], model.trace)) if a != b),
                     min(len(rtl["trace"]), len(model.trace)))
        got = rtl["trace"][first] if first < len(rtl["trace"]) else None
        want = model.trace[first] if first < len(model.trace) else None
        raise AssertionError(f"ECHEC {label} trace differente au pas {first}: obtenu={got} attendu={want}")
    if rtl["step_cycles"] != model.step_cycles:
        first = next(i for i, (a, b) in enumerate(zip(rtl["step_cycles"], model.step_cycles)) if a != b)
        raise AssertionError(
            f"ECHEC {label} cout du pas {first}: obtenu={rtl['step_cycles'][first]} "
            f"attendu={model.step_cycles[first]}"
        )
    check(rtl["total_cycles"], rtl["init_cycles"] + model.search_cycles, f"{label} cycles totaux")
    check(rtl["solved"], model.solved, f"{label} resolu")
    check(rtl["values"], model.values, f"{label} affectation finale")
    if rtl["solved"]:
        check(is_solution(cnf, rtl["values"]), True, f"{label} verificateur")
    return rtl


SMOKE_CASES = [
    # (n, alpha, instance seed, walker seed, max_flips, noise)
    (20, 3.0, 1, 1, 2000, 0.567),
    (20, 4.26, 2, 7, 2000, 0.567),
    (50, 4.26, 3, 11, 3000, 0.567),
    (50, 4.6, 4, 5, 300, 0.567),     # likely stops on the flip cutoff
    (30, 4.26, 5, 0, 2000, 0.567),   # seed 0 -> SAFE_SEED, as in the model
    (30, 4.0, 6, 3, 2000, 0.0),      # pure greedy
    (30, 4.0, 7, 3, 2000, 1.0),      # pure random walk (still freebies first)
    (100, 4.26, 8, 21, 1500, 0.567),
]


@cocotb.test()
async def walker_matches_model(dut):
    driver = WalkerDriver(dut)
    await driver.reset()
    suite = os.environ.get("WALKER_SUITE", "smoke")
    if suite == "smoke":
        for n, alpha, inst_seed, seed, max_flips, noise in SMOKE_CASES:
            cnf = random_ksat(n, clause_count(n, alpha), seed=inst_seed)
            rtl = await compare_with_model(driver, cnf, seed, max_flips, noise,
                                           f"n={n} a={alpha} p={noise}")
            dut._log.info(f"n={n} alpha={alpha} noise={noise}: {rtl['flips']} flips, "
                          f"{rtl['total_cycles']} cycles, solved={rtl['solved']}")
    else:
        name = os.environ["WALKER_SET"]
        count = int(os.environ.get("WALKER_COUNT", "1000"))
        files = sorted((ROOT / "data" / "satlib" / name).rglob("*.cnf"))[:count]
        check(len(files), count, f"fichiers {name}")
        unsolved = []
        for index, path in enumerate(files):
            cnf = read_dimacs(path)
            rtl = await compare_with_model(driver, cnf, walker_seed(index + 1), 1_000_000, 0.567, path.name)
            if not rtl["solved"]:
                unsolved.append(path.name)
        check(unsolved, [], f"{name}: instances non resolues")
        dut._log.info(f"{name}: {count} instances, all bit- and cycle-exact, all solved")
