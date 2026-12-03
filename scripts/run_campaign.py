"""Measurement campaigns of milestone 1 (software only).

    python scripts/run_campaign.py noise   -> results/noise_sweep.csv
    python scripts/run_campaign.py phase   -> results/phase_transition.csv

noise: n = 200, alpha = 4.20, instance indices 900..999 (kept apart from the
       phase campaign so the noise is not tuned on the instances it is then
       evaluated on), noise from 0.30 to 0.80.
phase: n in {50, 100, 200}, alpha from 3.5 to 5.0 in steps of 0.1 plus a finer
       grid around the threshold, 200 instances per point (indices 0..199).

Every instance is labelled by CaDiCaL; WalkSAT runs only on satisfiable ones,
with a fixed flip cutoff. Every solution is re-checked.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from satkit import cwalksat  # noqa: E402
from satkit.campaign import run_one  # noqa: E402

RESULTS = ROOT / "results"
MAX_FLIPS = 10_000_000
NOISE = 0.567

PHASE_ALPHAS = sorted(
    {round(3.5 + 0.1 * i, 2) for i in range(16)}            # 3.5 .. 5.0
    | {round(4.0 + 0.05 * i, 2) for i in range(9)}          # 4.0 .. 4.4
    | {4.26}
)


def _job(args):
    return run_one(*args)


def run(jobs: list[tuple], output: Path, workers: int) -> None:
    cwalksat.build_library()  # compile once, before the workers load it
    output.parent.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for done, row in enumerate(pool.map(_job, jobs, chunksize=4), start=1):
            rows.append(row)
            if done % 500 == 0 or done == len(jobs):
                print(f"{done}/{len(jobs)} instances, {time.perf_counter() - start:.0f} s", flush=True)
    with output.open("w", newline="", encoding="ascii") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {output} ({len(rows)} rows)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("campaign", choices=["noise", "phase"])
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = parser.parse_args()

    if args.campaign == "noise":
        noises = [round(0.30 + 0.05 * i, 2) for i in range(11)]
        jobs = [(200, 4.20, i, p, MAX_FLIPS) for p in noises for i in range(900, 1000)]
        run(jobs, RESULTS / "noise_sweep.csv", args.workers)
    else:
        jobs = [(n, a, i, NOISE, MAX_FLIPS) for n in (50, 100, 200) for a in PHASE_ALPHAS for i in range(200)]
        run(jobs, RESULTS / "phase_transition.csv", args.workers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
