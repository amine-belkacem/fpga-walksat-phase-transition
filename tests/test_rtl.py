"""Runs the cocotb testbenches under GHDL from pytest.

A missing simulator is a failure, not a skip: a CI run that quietly skipped
every RTL test would look green while testing nothing.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RTL = ROOT / "hw" / "rtl"
TB = ROOT / "hw" / "tb"
BUILD = ROOT / "build" / "sim"


def run_cocotb(toplevel: str, sources: list[str], test_module: str, env: dict[str, str] | None = None,
               build_name: str | None = None, parameters: dict[str, int] | None = None) -> None:
    if shutil.which("ghdl") is None:
        pytest.fail("ECHEC: ghdl introuvable dans le PATH (voir README, section Setup)")

    from cocotb_tools.runner import get_runner

    runner = get_runner("ghdl")
    build_dir = BUILD / (build_name or toplevel)
    runner.build(
        sources=[RTL / name for name in sources],
        hdl_toplevel=toplevel,
        build_dir=build_dir,
        build_args=["--std=08"],
        parameters=parameters or {},
        always=True,
    )
    # GHDL looks for the compiled library in the current directory, so the
    # simulation runs in build_dir. The runner forwards sys.path to the
    # simulator's embedded Python, which is how it finds the testbench module.
    if str(TB) not in sys.path:
        sys.path.insert(0, str(TB))
    results = runner.test(
        hdl_toplevel=toplevel,
        test_module=test_module,
        test_dir=build_dir,
        build_dir=build_dir,
        test_args=["--std=08"],
        extra_env=env or {},
        parameters=parameters or {},
    )
    # runner.test() raises on simulator errors; failed cocotb tests are reported
    # in the results file, which get_results turns into counts.
    from cocotb_tools.runner import get_results

    num_tests, num_failed = get_results(results)
    assert num_tests > 0, "ECHEC: aucun test cocotb n'a tourne"
    assert num_failed == 0, f"ECHEC: {num_failed} test(s) cocotb sur {num_tests} en echec (voir le journal)"


@pytest.mark.rtl
def test_xorshift32_rtl():
    run_cocotb("xorshift32", ["xorshift32.vhd"], "test_xorshift32")


WALKER_SOURCES = ["walksat_pkg.vhd", "bram_sdp.vhd", "xorshift32.vhd", "walker.vhd"]

# How many SATLIB instances the RTL runs. CI keeps it short; requirement R6
# (every uf20-91 and uf50-218 instance) is run locally with
#   WALKER_SATLIB_COUNT=1000 python -m pytest tests/test_rtl.py
SATLIB_COUNT = os.environ.get("WALKER_SATLIB_COUNT", "20")


@pytest.mark.rtl
def test_walker_smoke_rtl():
    run_cocotb("walker", WALKER_SOURCES, "test_walker", env={"WALKER_SUITE": "smoke"},
               build_name="walker_smoke")


@pytest.mark.rtl
@pytest.mark.parametrize("name", ["uf20-91", "uf50-218"])
def test_walker_satlib_rtl(name):
    run_cocotb("walker", WALKER_SOURCES, "test_walker",
               env={"WALKER_SUITE": "satlib", "WALKER_SET": name, "WALKER_COUNT": SATLIB_COUNT},
               build_name=f"walker_{name}")


@pytest.mark.rtl
@pytest.mark.parametrize("k", [1, 2, 4])
def test_solver_top_rtl(k):
    run_cocotb("solver_top", WALKER_SOURCES + ["solver_top.vhd"], "test_solver_top",
               env={"SOLVER_K": str(k)}, build_name=f"solver_top_k{k}", parameters={"K": k})
