# fpga-walksat-phase-transition

[![tests](https://github.com/amine-belkacem/fpga-walksat-phase-transition/actions/workflows/tests.yml/badge.svg)](https://github.com/amine-belkacem/fpga-walksat-phase-transition/actions/workflows/tests.yml)

A parallel WalkSAT solver in VHDL, and an experimental look at where it breaks down around the 3-SAT phase transition.

> **Work in progress.** The solver exists in VHDL with K walkers, matches the cycle-exact model, and has been synthesized for K = 1 to 10 (milestone 4). The measurement campaigns come in milestone 5.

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
| M2 | Microarchitecture of one walker, cycle-exact model (C, checked against an independent Python model) | done |
| M3 | One walker in VHDL, bit- and cycle-exact against the model | done |
| M4 | Synthesis, K walkers, resources versus K | done |
| M5 | Measurement campaigns | next |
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

## One hardware walker, before writing any VHDL (milestone 2)

The microarchitecture is fixed in [docs/microarchitecture.md](docs/microarchitecture.md): one walker is a state machine over block RAM, with three break units in parallel and no overlap between phases (version 1, plain on purpose). Its cost per flip is a closed formula:

```
cycles = 7 + max(L0, L1, L2) + 3 × (L_new_true + L_new_false) + R
```

I implemented the cycle count twice, in two different ways: the C code counts cycles while it executes each flip, `satkit/hwmodel.py` prices each flip from the state before it. They agree on every step of 72 runs; a deliberately wrong removal cost in the C is caught at the first flip. The model mode shares the search code with the timed software solver, and on 3 549 runs it reproduces the flip counts of milestone 1 exactly.

![Cycles per flip](figures/cycles_per_flip.png)

| uf250-1065, 1 000 runs (same seeds as the software benchmark) | |
|---|---|
| cycles per flip, median | 58.6 (95 % CI 58.5 to 58.6) |
| cycles to solution, median / 90th percentile | 832 618 / 6 252 826 |
| loading the instance (excluded, like the software's list building) | 4 760 cycles |
| share of the flip loop in the cost | 70 % |

What this means, with a big caveat: **if** the design reached 100 MHz (the target of the specification; the real Fmax comes from Quartus in milestone 4), one walker would make 1.71 M flips/s and take, run by run, 5.5 times as long as one core of my PC (median ratio, 95 % CI 5.48 to 5.51). So hypothesis H1 looks right: a single walker loses, any FPGA advantage has to come from running many walkers. The flip loop is the obvious target for a version 2 (one occurrence per cycle instead of three, about 31 cycles per flip), to be measured once version 1 works.

## One walker in VHDL (milestone 3)

[`hw/rtl/walker.vhd`](hw/rtl/walker.vhd) implements the version-1 walker of the microarchitecture document: a state machine in two-process style (one combinational process computes every next value and every memory command, one clocked process registers them), 12 block RAMs (`hw/rtl/bram_sdp.vhd`, inferred as M10K by Quartus) and the xorshift32 generator, which gained a combinational `rnd_next` output so that a draw costs one cycle and no latency.

The cocotb testbench ([`hw/tb/test_walker.py`](hw/tb/test_walker.py)) loads an instance through the walker's loading port, runs it, and compares with the C model:

- the sequence of flipped variables;
- **the cost of every single flip, in cycles** (the walker pulses `step_end` on the last cycle of each flip);
- the initialization cycles (n + m + 1) and the total;
- solved flag, flip count and final assignment, which also goes through the independent checker.

Results:

| Test | Result |
|---|---|
| 8 random cases (greedy only, random walk only, seed 0, flip cutoff, n up to 100) | identical, about 650 000 cycles compared |
| **every SATLIB uf20-91 and uf50-218 instance (2 000)** | **all identical to the model at every flip and every cycle, all solved** ([log summary](results/rtl_satlib_r6.txt)) |

That run took 13 h 45 of simulation (GHDL, about 38 M simulated cycles); CI runs the 8 random cases and 20 instances of each set on every push.

Making sure it can fail: one extra cycle in the BREAK phase is caught at the first flip of the first case (60 cycles instead of 59); a tie-break that always takes the first candidate is caught at flip 19 of the second case. The first case solves in 3 flips without ever meeting a tie, which is why the smoke suite has several regimes rather than one instance.

What this does not show: how fast it runs on a real device. That is the next section.

## Synthesis and K walkers (milestone 4)

### The portfolio

[`hw/rtl/solver_top.vhd`](hw/rtl/solver_top.vhd) runs K walkers side by side on the same instance, loaded once into all of them. Walker k gets the seed `seed + k × 0x9E3779B9` (mod 2³²), so the walkers explore different paths. The first one to find a solution wins; on the same cycle, the lowest index wins. The others are then stopped, and if nobody finds a solution before the flip cutoff the result of walker 0 is reported. `satkit/portfolio.py` is the reference for this. The testbench compares the winner, its cycle count, its flips and its assignment with the reference for K = 1, 2 and 4, on 6 uf20 instances and on one unsatisfiable formula (α = 6, where every walker runs out and walker 0 must be reported). On one of them, uf20-0101 with seed 1004, the winner needs 1 988 cycles with one walker and 407 with four; on another, uf20-0102, walker 0 is the fastest anyway and four walkers change nothing (527 cycles). Six instances are not a result, but they show the effect milestone 5 will measure.

Writing the portfolio exposed a real bug in the walker. A walker that loses keeps running, and if a new instance is loaded meanwhile, it reads the memories being written. Each walker now has an `abort` input that sends it back to idle at once; the arbiter pulses it as soon as there is a winner.

### Synthesis

Quartus Prime Lite 25.1, Cyclone V 5CSEMA5F31C6 (the FPGA of the DE1-SoC board), 100 MHz constraint, Fmax from the slow 1100 mV 85 °C model, one fitter seed. The data ports are virtual pins, so the numbers describe the solver only, without the I/O of a real board. `scripts/synth.py` writes the project, runs the flow and parses the reports into [`results/synthesis.csv`](results/synthesis.csv).

![Resources and Fmax versus K](figures/resources_vs_k.png)

| K | ALM | ALM % | Registers | M10K | M10K % | DSP | Fmax (MHz) |
|---|---|---|---|---|---|---|---|
| 1 | 1 496 | 4.7 | 769 | 39 | 9.8 | 2 | 101.6 |
| 2 | 2 947 | 9.2 | 1 535 | 78 | 19.6 | 4 | 99.8 |
| 4 | 5 735 | 17.9 | 3 066 | 156 | 39.3 | 8 | 92.3 |
| 8 | 11 402 | 35.6 | 6 127 | 312 | 78.6 | 16 | 95.8 |
| 10 | 14 187 | 44.2 | 7 658 | 390 | 98.2 | 20 | 95.6 |

What I read from it:

- **Memory is the limit, not logic.** Each walker takes exactly the 39 M10K I estimated in milestone 2, and ten of them take 390 of the 397 blocks while less than half of the logic is used. An eleventh walker cannot fit without sharing memories between walkers.
- **The cost is linear.** About 1 420 ALM per walker; the arbiter is lost in the noise.
- **The clock holds.** Fmax stays between 92 and 102 MHz. It is not monotonic in K: the critical path is the same one, inside a walker, for every K, and the fitter just places it differently. With one seed per design I would not read anything into the dip at K = 4.

The 100 MHz was not there at first. The first synthesis of the walker gave 67.6 MHz, with a long path in the phase that chooses the variable to flip. Part of that work only depends on random draws known several cycles earlier, so I moved it there; the cycle count did not change and Fmax went to 100.5 MHz. The details are in [docs/microarchitecture.md](docs/microarchitecture.md#timing-milestone-4).

Two practical traps cost me time. Quartus Lite refused the VHDL-2008 conditional assignments inside processes (`x := a when c else b`), which GHDL accepts, so I rewrote them as `if` statements. And a wildcard virtual-pin assignment also caught the clock, which turned it into a ripple clock and made the fit run for ages; the script now assigns virtual pins port by port and fails if Quartus reports a ripple clock.

### What it means for speed, before milestone 5

At 95.6 MHz and 58.6 cycles per flip, one walker makes 1.63 M flips/s, and ten walkers 16.3 M flips/s in total, against 9.46 M flips/s for one core of my PC. That total is only an upper bound on what the portfolio is worth. Ten walkers do not solve an instance ten times faster: the portfolio wins when one of the ten gets lucky, so the gain depends on the spread of the solve time and has to be measured run by run. That is the first campaign of milestone 5.

## How the software reference is built

- `satkit/walksat.py` is the **specification**. It fixes every degree of freedom WalkSAT normally leaves open, because the C code, the cycle-exact model and the VHDL must all reproduce it bit for bit: one xorshift32 stream (the same as the VHDL), exactly three random draws per flip whatever path the step takes, ties broken by `(r × t) >> 32`, a fixed order of updates to the list of false clauses. Each piece (break counts, flips, the swap-with-last removal) is tested on small formulas worked out by hand in the test comments.
- `csrc/walksat.c` is the fast version: flat arrays, occurrence lists grouped by literal, no allocation in the loop. It must produce the **same sequence of flipped variables** as the Python reference on 192 combinations of size, α, noise and seed. I check the whole trace rather than the final assignment, because a wrong tie-break can still reach a solution on a lucky instance.
- `satkit/campaign.py` and `scripts/run_campaign.py` generate, label and solve; every solution goes through the independent checker before it is counted.

Making sure the tests can fail: a reversed tie-break in the C code is caught at flip 2 of the first instance; swapping the two update loops in the Python reference breaks 180 tests.

## Tests

362 tests, run on every push:

- DIMACS parsing, the solution checker, the generator, SAT/UNSAT labelling (milestone 0);
- the WalkSAT reference, hand-worked cases;
- C versus Python, flip by flip, on 192 cases;
- every SATLIB uf20-91 and uf50-218 instance (2 000 in all) solved by the C version and checked;
- the cycle model: step costs worked out by hand, C against Python on every step of 72 runs;
- statistics helpers (Wilson interval checked by hand on 5/10, censored medians);
- the cocotb testbenches under GHDL: xorshift32, and the walker against the C model at every flip and every cycle (8 random cases, 20 uf20 and 20 uf50 instances; all 2 000 locally with `WALKER_SATLIB_COUNT=1000`).
- the portfolio of K walkers (K = 1, 2, 4) against `satkit/portfolio.py`: winner, cycles, flips and assignment on 6 uf20 instances and one unsatisfiable formula.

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
python scripts/run_cycle_campaign.py            # about 15 seconds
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
