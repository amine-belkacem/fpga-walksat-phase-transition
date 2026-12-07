"""cocotb testbench for hw/rtl/xorshift32.vhd.

The reference model is three lines of Python. The first expected value is also
checked by hand so that the test does not only compare the RTL with a model
that could share the same mistake.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, ReadOnly

MASK32 = 0xFFFFFFFF
SAFE_SEED = 0x2545F491


def xorshift32(x: int) -> int:
    x ^= (x << 13) & MASK32
    x ^= x >> 17
    x ^= (x << 5) & MASK32
    return x


def check(obtained: int, expected: int, what: str) -> None:
    assert obtained == expected, f"ECHEC {what}: obtenu=0x{obtained:08X} attendu=0x{expected:08X}"


async def start(dut) -> None:
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst.value = 1
    dut.load.value = 0
    dut.en.value = 0
    dut.seed_in.value = 0
    await ClockCycles(dut.clk, 2)
    dut.rst.value = 0


async def load_seed(dut, seed: int) -> None:
    dut.seed_in.value = seed
    dut.load.value = 1
    await RisingEdge(dut.clk)
    dut.load.value = 0
    await ReadOnly()
    await RisingEdge(dut.clk)


@cocotb.test()
async def first_step_from_seed_1(dut):
    """Hand calculation for x = 1:
    x ^= x << 13  ->  1 ^ 8192            = 8193
    x ^= x >> 17  ->  8193 >> 17 = 0      -> 8193
    x ^= x << 5   ->  8193 ^ 262176       = 270369 (0x00042021)
    """
    await start(dut)
    await load_seed(dut, 1)
    check(int(dut.rnd.value), 1, "etat apres chargement de la graine")

    dut.en.value = 1
    await RisingEdge(dut.clk)
    await ReadOnly()
    check(int(dut.rnd.value), 270369, "premier pas depuis x=1")


@cocotb.test()
async def thousand_steps_match_model(dut):
    await start(dut)
    seed = 0xDEADBEEF
    await load_seed(dut, seed)

    expected = seed
    dut.en.value = 1
    for step in range(1000):
        await RisingEdge(dut.clk)
        await ReadOnly()
        expected = xorshift32(expected)
        check(int(dut.rnd.value), expected, f"pas {step + 1}")


@cocotb.test()
async def enable_low_holds_state(dut):
    await start(dut)
    await load_seed(dut, 12345)
    dut.en.value = 0
    await ClockCycles(dut.clk, 5)
    await ReadOnly()
    check(int(dut.rnd.value), 12345, "etat avec en=0")


@cocotb.test()
async def zero_seed_is_replaced(dut):
    await start(dut)
    await load_seed(dut, 0)
    check(int(dut.rnd.value), SAFE_SEED, "graine nulle remplacee")


@cocotb.test()
async def rnd_next_is_the_next_draw(dut):
    """rnd_next must equal the model's next() of the current state, and become
    the state after one enabled edge."""
    await start(dut)
    await load_seed(dut, 1)
    check(int(dut.rnd_next.value), 270369, "rnd_next depuis x=1 (calcul a la main)")
    dut.en.value = 1
    expected = 1
    for step in range(200):
        # One ReadOnly per time step: check both outputs, then move to the edge.
        await ReadOnly()
        check(int(dut.rnd.value), expected, f"etat avant le pas {step}")
        check(int(dut.rnd_next.value), xorshift32(expected), f"rnd_next au pas {step}")
        await RisingEdge(dut.clk)
        expected = xorshift32(expected)
