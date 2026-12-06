"""Cycle-model campaign of milestone 2 -> results/cycle_model.csv

    python scripts/run_cycle_campaign.py

Two parts, both with the version-1 walker model (docs/microarchitecture.md):

random: the satisfiable instances of results/phase_transition.csv (same
        seeds, regenerated), at most 50 per (n, alpha) point, same walker seed
        as in milestone 1, so the flip counts are the same ones;
satlib: SATLIB uf250-1065, 100 instances x 10 seeds, exactly the runs of
        scripts/bench_throughput.py, so cycles can be set against measured
        software time run by run.

Cycles are counted, not timed: the result does not depend on machine load.
"""

from __future__ import annotations

import csv
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from satkit import cwalksat, hwmodel  # noqa: E402
from satkit.campaign import walker_seed  # noqa: E402
from satkit.checker import is_solution  # noqa: E402
from satkit.dimacs import read_dimacs  # noqa: E402
from satkit.generator import random_ksat  # noqa: E402

MAX_FLIPS = 10_000_000
NOISE = 0.567
PER_POINT = 50
OUTPUT = ROOT / "results" / "cycle_model.csv"


def _random_job(args):
    n, alpha, m, index, seed = args
    cnf = random_ksat(n, m, seed=seed)
    return _model_row("random", f"n{n}_a{alpha:.2f}_i{index}", n, alpha, cnf, walker_seed(seed), 0)


def _satlib_job(args):
    file_index, path, rep = args
    cnf = read_dimacs(path)
    seed = walker_seed(1 + rep + 1000 * file_index)  # same formula as bench_throughput.py
    return _model_row("satlib", Path(path).name, cnf.num_vars, round(cnf.ratio, 2), cnf, seed, rep)


def _model_row(kind, name, n, alpha, cnf, seed, rep):
    result = cwalksat.model_solve(cnf, seed=seed, max_flips=MAX_FLIPS, noise=NOISE)
    if result.solved and not is_solution(cnf, result.values):
        raise RuntimeError(f"model returned a wrong solution on {name}")
    return {
        "kind": kind,
        "instance": name,
        "n": n,
        "alpha": alpha,
        "m": cnf.num_clauses,
        "rep": rep,
        "seed": seed,
        "solved": result.solved,
        "flips": result.flips,
        "search_cycles": result.search_cycles,
        "init_cycles": hwmodel.init_cycles(cnf.num_vars, cnf.num_clauses),
        "load_cycles": hwmodel.load_cycles(cnf.num_vars, cnf.num_clauses),
    }


def main() -> int:
    cwalksat.build_library()
    with (ROOT / "results" / "phase_transition.csv").open(encoding="ascii") as handle:
        phase = [r for r in csv.DictReader(handle) if r["sat"] == "True"]
    taken: dict[tuple[int, float], int] = {}
    random_jobs = []
    for r in sorted(phase, key=lambda r: (int(r["n"]), float(r["alpha"]), int(r["index"]))):
        key = (int(r["n"]), float(r["alpha"]))
        if taken.get(key, 0) < PER_POINT:
            taken[key] = taken.get(key, 0) + 1
            random_jobs.append((key[0], key[1], int(r["m"]), int(r["index"]), int(r["seed"])))

    files = sorted((ROOT / "data" / "satlib" / "uf250-1065").rglob("*.cnf"))[:100]
    if len(files) != 100:
        raise SystemExit("uf250-1065 missing, run scripts/fetch_satlib.py uf250-1065")
    satlib_jobs = [(i, str(path), rep) for i, path in enumerate(files) for rep in range(10)]

    start = time.perf_counter()
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(_random_job, random_jobs, chunksize=8))
        print(f"random: {len(rows)} runs, {time.perf_counter() - start:.0f} s", flush=True)
        rows += list(pool.map(_satlib_job, satlib_jobs, chunksize=8))
    print(f"total: {len(rows)} runs, {time.perf_counter() - start:.0f} s")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", newline="", encoding="ascii") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
