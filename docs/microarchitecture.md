# Microarchitecture of one walker (version 1)

> Implemented in `hw/rtl/walker.vhd` (milestone 3). The RTL matches this document at every cycle on all 2 000 SATLIB uf20-91 and uf50-218 instances; see the README.

This document fixes what the VHDL of milestone 3 will do, cycle by cycle, before any of it is written. The cycle-exact model (`csrc/walksat.c` in model mode, and `satkit/hwmodel.py` as an independent second implementation) follows it, and the RTL will be compared with the model on cycle counts as well as on flipped variables.

Version 1 is deliberately plain: a finite state machine that finishes one flip before starting the next, with no overlap between phases. It is easy to verify and its cost is known exactly. Overlapping phases (pipelining the flip loop, prefetching the next clause during the flip) is a later optimization that will be measured against this baseline, not assumed.

## Scope

- 3-SAT only: every clause has exactly 3 literals over 3 distinct variables.
- n ≤ 256 variables, m ≤ 1 280 clauses (R1 of the specification).
- Algorithm: exactly the one specified in `satkit/walksat.py` (WalkSAT/SKC, xorshift32, three draws per flip, ties by `(r × t) >> 32`, fixed update order).

## Literal encoding

Variable v (1..n) has literal index `2(v−1)` for +v and `2(v−1)+1` for −v, so the opposite literal is `index xor 1`. With n ≤ 256 a literal index fits in 9 bits and a clause in 27 bits.

## Memories

All memories are synchronous block RAM (Cyclone V M10K): an address presented in cycle t gives its data in cycle t+1. Read-only memories are written once, when the instance is loaded.

| Memory | Content | Depth × width | Access |
|---|---|---|---|
| `clause_mem` | 3 literal indices per clause | m × 27 | read-only |
| `occ_range` ×3 | for each literal: start and end of its occurrence list, one word | 2n × 24 | read-only, one copy per break unit |
| `occ_list` ×3 | clause ids grouped by literal, increasing order | 3m × 11 | read-only, one copy per break unit |
| `num_true` ×3 | number of true literals of each clause (0..3) | m × 2 | read/write, written to all 3 copies at once |
| `unsat_list` | ids of the false clauses | m × 11 | read/write |
| `pos_mem` | position of each clause in `unsat_list` | m × 11 | read/write |
| `value` | current assignment | n flip-flops | registers |

Why three copies of `occ_range`, `occ_list` and `num_true`: the three break counts of a clause are computed in parallel, and each break unit reads its own occurrence list and the `num_true` of the clauses in it every cycle. An M10K has two ports; three readers plus the writer would not fit. The copies are cheap (see the memory estimate below), and the alternative, computing the three breaks one after the other, would roughly triple the break phase.

Storing start and end of a list in one 24-bit word (rather than reading `start[l]` and `start[l+1]`) leaves the second port of `occ_range` free, which matters when two walkers share it.

## Phases of one flip

| Phase | Cycles | What happens |
|---|---|---|
| PICK | 1 | `idx = (r_clause × n_unsat) >> 32`, read `unsat_list[idx]` |
| CLAUSE | 1 | read `clause_mem[c]` |
| RANGES | 1 | each unit j reads `occ_range[true literal of variable j]` (the opposite of literal j, since the clause is false) |
| BREAK | max(L₀, L₁, L₂) + 2 | unit j walks its list of length Lⱼ, one entry per cycle: read `occ_list`, next cycle read `num_true`, next cycle count it if it equals 1. Pipeline fill and drain: 2 cycles |
| CHOOSE | 1 | SKC rule on the three break values with `r_noise` and `r_choice` |
| FLIP_RANGE | 1 | read `occ_range` of the new true literal (the old true literal's range is already known from RANGES) |
| FLIP | 3 × (L_new_true + L_new_false) + R | for each occurrence, in the order of the specification: read `occ_list`, read `num_true`, write the new `num_true` to the 3 copies. A clause that becomes satisfied (0 → 1) leaves `unsat_list`: `pos_mem[c]` and `unsat_list[n_unsat − 1]` are read in the write cycle, the swap is written one cycle later, so **+1 cycle per removal** (R removals in all). A clause that becomes false (1 → 0) is appended in the write cycle itself (+0) |

Total for one flip:

```
cycles = 7 + max(L0, L1, L2) + 3 × (L_new_true + L_new_false) + R
```

where Lⱼ is the length of the occurrence list of the currently true literal of variable j, L_new_true and L_new_false are the list lengths of the flipped variable's new true and new false literal (L_new_false is the L of the chosen position), and R is the number of clauses that go from 0 to 1 true literal.

The "solved" test (`n_unsat = 0`) is decided at the end of FLIP and costs no extra cycle. The three random draws are produced by the xorshift32 during PICK, CLAUSE and RANGES, one per cycle, so they never add a cycle: `r_clause` is needed in PICK, `r_noise` and `r_choice` only in CHOOSE.

### Rough expectation, before measuring

Each literal occurs about 3α/2 times, so 6.4 times at α = 4.26. That gives about 7 + 9 + 3 × 12.8 + 1 ≈ 55 cycles per flip, so about 1.8 M flips/s at 100 MHz, against 9.5 M flips/s measured for one core of my PC. If that holds, one walker is about five times slower than software, and the FPGA can only win through the number of walkers (hypothesis H1). The model gives the real distribution.

### What the model measured

On SATLIB uf250-1065 (α = 4.26), 1 000 runs: **58.6 cycles per flip** (median, 95 % CI 58.5 to 58.6), close to the 55 estimated above. On random instances the cost does not depend on n and grows linearly with α, from about 50 cycles at α = 3.5 to 61 at α = 4.5, because occurrence lists grow with α (figure `figures/cycles_per_flip.png`).

Where the cycles go (20 uf250 instances, 836 125 flips):

| Part | Cycles per flip | Share |
|---|---|---|
| fixed phases | 7.0 | 12 % |
| BREAK, max(L) | 9.2 | 16 % |
| FLIP, 3 × occurrences | 40.8 | 70 % |
| removals R | 1.3 | 2 % |

The flip loop dominates. Pipelining it to one occurrence per cycle would bring the step to about 31 cycles, close to a factor 2. It needs forwarding between consecutive updates of `unsat_list` and `pos_mem` (a removal reads the slot an earlier removal may have just written), so it is left for after version 1 works and is verified, and its gain will be measured, not assumed.

## Initialization (per run, counted in the solve time)

| Phase | Cycles | What happens |
|---|---|---|
| ASSIGN | n | one xorshift32 draw per variable, top bit into `value[v]` |
| COUNT | m + 1 | read `clause_mem[c]` in cycle c, compute `num_true` from the registers and write it (and append c to `unsat_list` if it is 0) in cycle c+1 |

```
init_cycles = n + m + 1
```

## Loading the instance (counted separately)

Writing the read-only memories through a 1-word-per-cycle interface: m clause words, 2n range words and 3m list words, written to the three copies in parallel, so `4m + 2n` cycles. Software spends the equivalent time building its occurrence lists, which is also excluded from its timer (see `csrc/walksat.h`), so the comparison stays like for like.

## Memory estimate per walker (to be checked by Quartus in milestone 4)

M10K blocks hold 10 240 bits, in shapes from 8K × 1 to 256 × 40. For n = 256 and m = 1 280:

| Memory | Size | Shape used | M10K |
|---|---|---|---|
| `clause_mem` | 1 280 × 27 | 2K × 5, 6 wide | 6 |
| `occ_range` ×3 | 512 × 24 | 512 × 20 + 512 × 20 → 2 each | 6 |
| `occ_list` ×3 | 3 840 × 11 | 2K × 5, 2 deep × 3 wide → 6 each | 18 |
| `num_true` ×3 | 1 280 × 2 | 2K × 5 → 1 each | 3 |
| `unsat_list` | 1 280 × 11 | 2K × 5, 3 wide | 3 |
| `pos_mem` | 1 280 × 11 | 2K × 5, 3 wide | 3 |
| **Total** | | | **39** |

The 5CSEMA5 has 397 M10K, so about 10 walkers if nothing is shared. The read-only memories (30 of the 39 blocks) can be shared by two walkers through the two ports, giving about 24 blocks per walker and room for about 16 walkers. These are estimates from block shapes; Quartus may pack differently, and logic (ALMs) or routing may run out first. Milestone 4 measures it.
