# fpga-walksat-phase-transition

[![tests](https://github.com/amine-belkacem/fpga-walksat-phase-transition/actions/workflows/tests.yml/badge.svg)](https://github.com/amine-belkacem/fpga-walksat-phase-transition/actions/workflows/tests.yml)

A parallel WalkSAT solver in VHDL, and an experimental look at where it breaks down around the 3-SAT phase transition.

> **Work in progress.** Milestone 1 (software reference) is done. The hardware solver comes in milestone 3.

## What this is, and what it is not

SAT is the reference NP-complete problem. Random 3-SAT has a sharp transition near α = m/n ≈ 4.27 clauses per variable: below it almost every formula is satisfiable, above it almost none is, and the hardest instances sit around the threshold.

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
| M1 | Software reference: Python WalkSAT (the specification), C WalkSAT (bit-exact), P(SAT) and difficulty curves, PC throughput | done (Pi 5 pending) |
| M2 | Cycle-exact C model of the hardware | next |
| M3 | One walker in VHDL, bit-exact against the model | |
| M4 | Synthesis, K walkers, resources versus K | |
| M5 | Measurement campaigns | |
| M6 | Report, v1.0 | |

## Results so far (software only)

### The phase transition, measured on my own instances

![P(SAT) versus alpha](figures/psat_vs_alpha.png)

200 random 3-SAT instances per point, each one labelled SAT or UNSAT by CaDiCaL. The three sizes cross near α ≈ 4.2 to 4.27 and the curve gets steeper as n grows, which is what a sharp threshold looks like at finite size. The first α where fewer than half of the instances are satisfiable is 4.40 for n = 50, 4.35 for n = 100 and 4.30 for n = 200. This is mostly a sanity check of the generator; it agrees with the known threshold (α ≈ 4.267, Mézard, Parisi and Zecchina, 2002).

### How hard the satisfiable ones are for WalkSAT

![WalkSAT difficulty](figures/walksat_difficulty.png)

WalkSAT only runs on instances CaDiCaL proved satisfiable: on an unsatisfiable one it would run to the cutoff and prove nothing. 7 175 of the 7 176 satisfiable instances were solved within 10⁷ flips, so at these sizes the success rate says nothing about where the solver gives up. The bottom panel is more telling. If the cost grew linearly with n, the three curves of flips per variable would sit on top of each other. They don't: at α = 4.20 the median is 4.3 flips per variable for n = 50, 9.7 for n = 100 and 40 for n = 200. The spread starts around α ≈ 3.9, well before the satisfiability threshold.

I will not read more into it than that. Seitz, Alava and Orponen (2005) report near-linear behaviour for WalkSAT up to α ≈ 4.2 at optimal noise, but on instances with up to a million variables; with n ≤ 200, finite-size effects are large, and these numbers neither confirm nor contradict an asymptotic result.

### Noise parameter

![Noise sweep](figures/noise_sweep.png)

On 66 satisfiable instances at n = 200 and α = 4.20 (kept apart from the instances of the main campaign), the median flip count is flat between p = 0.35 and 0.65 within the confidence intervals, and clearly worse above 0.70. I kept p = 0.567, inside the plateau and consistent with the literature (≈ 0.57 in Seitz et al., 0.55 in Hoos's work).

### Throughput of the software baseline

C WalkSAT, single thread, `-O3 -march=native`, p = 0.567, cutoff 10⁷ flips. Every SATLIB instance of the set run 10 times with different seeds; time measured inside the C code (search only). Machine: laptop with an AMD Ryzen 3 7320U (4 cores, 8 threads), Windows 11, on mains power, idle (5 % CPU load checked just before).

| Set | Runs | Solved | Flips/s, median (95 % CI) | Flips/s, IQR | Time to solution, median | 90th percentile |
|---|---|---|---|---|---|---|
| uf100-430 | 1 000 | 1 000 | 9.72 M (9.69 to 9.78) | 9.58 to 9.84 M | 0.159 ms | 0.874 ms |
| uf250-1065 | 1 000 | 1 000 | 9.46 M (9.44 to 9.47) | 9.34 to 9.55 M | 1.51 ms | 11.2 ms |

Flips per second only count runs of at least 10⁴ flips (76 runs for uf100, 597 for uf250), shorter ones are dominated by timer resolution. A second full run gave the same rates within 0.3 %, with identical flip counts in all 2 000 runs: only time varies between runs, the search itself is deterministic.

One thing I learned the hard way: a first rough measurement taken while the machine was busy with other jobs gave about 6 M flips/s, close to 40 % less (and it was a single instance, so only an order of magnitude). That is why the benchmark script records the machine and why I only run it idle.

The same script will run on a Raspberry Pi 5 (Linux, aarch64) as an embedded reference point.

## How the software reference is built

- `satkit/walksat.py` is the **specification**. It fixes every degree of freedom WalkSAT normally leaves open, because the C code, the cycle-exact model and the VHDL must all reproduce it bit for bit: one xorshift32 stream (the same as the VHDL), exactly three random draws per flip whatever path the step takes, ties broken by `(r × t) >> 32`, a fixed order of updates to the list of false clauses. Each piece (break counts, flips, the swap-with-last removal) is tested on small formulas worked out by hand in the test comments.
- `csrc/walksat.c` is the fast version: flat arrays, occurrence lists grouped by literal, no allocation in the loop. It must produce the **same sequence of flipped variables** as the Python reference on 192 combinations of size, α, noise and seed. I check the whole trace rather than the final assignment, because a wrong tie-break can still reach a solution on a lucky instance.
- `satkit/campaign.py` and `scripts/run_campaign.py` generate, label and solve; every solution goes through the independent checker before it is counted.

Making sure the tests can fail: a reversed tie-break in the C code is caught at flip 2 of the first instance; swapping the two update loops in the Python reference breaks 180 tests.

## Tests

271 tests, run on every push:

- DIMACS parsing, the solution checker, the generator, SAT/UNSAT labelling (milestone 0);
- the WalkSAT reference, hand-worked cases;
- C versus Python, flip by flip, on 192 cases;
- every SATLIB uf20-91 and uf50-218 instance (2 000 in all) solved by the C version and checked;
- statistics helpers (Wilson interval checked by hand on 5/10, censored medians);
- the cocotb testbench of the xorshift32 VHDL under GHDL.

Every failure prints `ECHEC` with the obtained and expected values.

## Reproducing

Python 3.12, GHDL 6.0 (mcode backend), a C compiler (gcc).

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip
python scripts/fetch_satlib.py                  # SATLIB sets, downloaded (not redistributed here)
python -m pytest -v

python scripts/run_campaign.py noise            # about 4 minutes on 4 cores
python scripts/run_campaign.py phase            # about 8 minutes on 4 cores
python scripts/make_figures.py
```

The campaigns count flips, which do not depend on machine load. `scripts/bench_throughput.py --label <machine>` measures time and must run on an idle machine.

On Windows, GHDL comes as a zip from the [GHDL releases page](https://github.com/ghdl/ghdl/releases); both its `bin` and `lib` folders must be on the PATH (cocotb loads `libghdlvpi.dll` from `lib`, and if it is missing GHDL only says "cannot load VPI module"). I use the [WinLibs](https://winlibs.com/) build of gcc. `scripts/env.ps1` sets up both for a PowerShell session:

```powershell
. .\scripts\env.ps1 -GhdlHome C:\path\to\ghdl-6.0.0 -GccHome C:\path\to\mingw64
```

## Third-party software and data

- [cocotb](https://www.cocotb.org/) (BSD-3-Clause), [GHDL](https://github.com/ghdl/ghdl) (GPL-2.0, used as a tool, not redistributed)
- [PySAT](https://pysathq.github.io/) (MIT), which bundles CaDiCaL (MIT)
- [SATLIB](https://www.cs.ubc.ca/~hoos/SATLIB/benchm.html) uniform random 3-SAT sets (Hoos and Stützle). I found no licence statement allowing redistribution, so the files are fetched by a script, not stored here.

## References

- M. Mézard, G. Parisi, R. Zecchina, *Analytic and algorithmic solution of random satisfiability problems*, Science 297, 2002.
- S. Seitz, M. Alava, P. Orponen, *Focused local search for random 3-satisfiability*, J. Stat. Mech. P06006, 2005 ([arXiv:cond-mat/0501707](https://arxiv.org/abs/cond-mat/0501707)).
- B. Selman, H. Kautz, B. Cohen, *Noise strategies for improving local search*, AAAI 1994.

## Licence

MIT, see [LICENSE](LICENSE).
