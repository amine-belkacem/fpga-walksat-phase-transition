# fpga-walksat-phase-transition

[![tests](https://github.com/amine-belkacem/fpga-walksat-phase-transition/actions/workflows/tests.yml/badge.svg)](https://github.com/amine-belkacem/fpga-walksat-phase-transition/actions/workflows/tests.yml)

A parallel WalkSAT solver in VHDL, and an experimental look at where it breaks down around the 3-SAT phase transition.

> **Work in progress.** This is milestone 0: the tooling around the solver. The solver itself comes in milestone 3.

## What this is, and what it is not

SAT is the reference NP-complete problem. Random 3-SAT has a sharp transition near α = m/n ≈ 4.26 clauses per variable: below it almost every formula is satisfiable, above it almost none is, and the hardest instances sit around the threshold.

I am building a stochastic local search solver (WalkSAT) with K independent walkers in VHDL, verifying it bit-exactly against a C model with cocotb, and synthesizing it for a Cyclone V. The questions:

1. from how many walkers does the FPGA beat a software implementation of the same algorithm?
2. at which α does the solver give up, and does that point move with K?
3. what does each extra walker cost in logic, memory and clock frequency?

**This study says nothing about P versus NP.** It is an experimental hardware study on finite sizes (n ≤ 256) and on one family of instances. I also have no FPGA board: hardware times will be *post-synthesis estimates* (simulated cycle count divided by the Fmax reported by Quartus timing analysis), and they are labelled that way everywhere.

The full requirements are in [docs/specification.md](docs/specification.md).

## Status

| Milestone | Content | State |
|---|---|---|
| M0 | Tooling: DIMACS I/O, solution checker, reproducible generator, SAT/UNSAT labelling, first cocotb testbench, CI | done |
| M1 | Software reference (Python + C WalkSAT), P(SAT) curve | next |
| M2 | Cycle-exact C model of the hardware | |
| M3 | One walker in VHDL, bit-exact against the model | |
| M4 | Synthesis, K walkers, resources versus K | |
| M5 | Measurement campaigns | |
| M6 | Report, v1.0 | |

## What is in the repository today

- `satkit/dimacs.py`: DIMACS reader and writer. It stops at the `%` line that ends SATLIB files; without that, the trailing `0` reads as an empty clause and every formula becomes UNSAT.
- `satkit/checker.py`: the independent solution checker. A dozen lines, no shared code with any solver. Every assignment returned by the hardware or by software goes through it before it counts as a solution. Checking an assignment in polynomial time is precisely what puts SAT in NP.
- `satkit/generator.py`: random k-SAT in the fixed clause length model, driven by SplitMix64. I do not use numpy's or Python's generators because neither promises the same stream across versions, and I want instance #137 at α = 4.20 to be the same file in two years.
- `satkit/labeling.py`: SAT/UNSAT labels from CaDiCaL (through PySAT). WalkSAT cannot prove unsatisfiability, so timings are only taken on instances CaDiCaL proved satisfiable.
- `hw/rtl/xorshift32.vhd`: the random generator that each walker will use, with its cocotb testbench in `hw/tb/`.

## Tests

40 tests: DIMACS parsing (including malformed files), checker cases worked out by hand in the comments, generator determinism and statistics, SAT/UNSAT labelling, and the cocotb testbench for xorshift32 running under GHDL. Every failure prints `ECHEC` with the obtained and expected values.

Before publishing I check that the tests can fail: a wrong expected value in the checker test, a wrong rounding in the generator test, and a shift of 6 instead of 5 in the VHDL all turn the suite red.

## Setup

Python 3.12 and GHDL 6.0 (mcode backend).

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
python -m pytest -v
```

On Windows, GHDL comes as a zip from the [GHDL releases page](https://github.com/ghdl/ghdl/releases). Both its `bin` and `lib` folders must be on the PATH: cocotb's VPI library loads `libghdlvpi.dll` from `lib`, and if it is missing GHDL only says "cannot load VPI module". `scripts/env.ps1` does this for a PowerShell session:

```powershell
. .\scripts\env.ps1 -GhdlHome C:\path\to\ghdl-6.0.0
.\.venv\Scripts\python -m pytest -v
```

## Third-party software

- [cocotb](https://www.cocotb.org/) (BSD-3-Clause), [GHDL](https://github.com/ghdl/ghdl) (GPL-2.0, used as a tool, not redistributed)
- [PySAT](https://pysathq.github.io/) (MIT), which bundles CaDiCaL (MIT)

## Licence

MIT, see [LICENSE](LICENSE).
