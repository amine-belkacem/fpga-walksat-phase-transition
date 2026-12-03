"""Software baseline: flips per second and time-to-solution of the C WalkSAT.

    python scripts/bench_throughput.py --label pc-ryzen3-7320u
    python scripts/bench_throughput.py --label pi5            (on the Raspberry Pi 5)

Runs every instance of SATLIB uf100-430 (first 100 files) and uf250-1065 (100
files) ten times with different walker seeds, single thread, noise 0.567,
cutoff 10^7 flips. Each run is timed inside the C code (search only, see
csrc/walksat.h). One row per run goes to results/throughput_<label>.csv,
together with a header comment describing the machine.

Run it alone on an idle, plugged-in machine: anything else running shows up
in the numbers.
"""

from __future__ import annotations

import argparse
import csv
import os
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from satkit import cwalksat  # noqa: E402
from satkit.campaign import walker_seed  # noqa: E402
from satkit.checker import is_solution  # noqa: E402
from satkit.dimacs import read_dimacs  # noqa: E402

SETS = {"uf100-430": 100, "uf250-1065": 100}
REPETITIONS = 10
MAX_FLIPS = 10_000_000
NOISE = 0.567


def machine_description() -> list[str]:
    return [
        f"platform: {platform.platform()}",
        f"machine: {platform.machine()}",
        f"processor: {platform.processor() or 'unknown'}",
        f"logical cpus: {os.cpu_count()}",
        f"python: {platform.python_version()}",
        f"compiler flags: {' '.join(cwalksat.CFLAGS)}",
        f"date: {time.strftime('%Y-%m-%d %H:%M')}",
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", required=True, help="short machine name used in the output file name")
    args = parser.parse_args()

    cwalksat.build_library()
    output = ROOT / "results" / f"throughput_{args.label}.csv"
    output.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    for name, count in SETS.items():
        files = sorted((ROOT / "data" / "satlib" / name).rglob("*.cnf"))[:count]
        if len(files) != count:
            raise SystemExit(f"{name}: found {len(files)} files, run scripts/fetch_satlib.py first")
        for file_index, path in enumerate(files):
            cnf = read_dimacs(path)
            packed = cwalksat.PackedCNF.from_cnf(cnf)
            for rep in range(REPETITIONS):
                seed = walker_seed(1 + rep + 1000 * file_index)
                result = cwalksat.solve(packed, seed=seed, max_flips=MAX_FLIPS, noise=NOISE)
                if result.solved and not is_solution(cnf, result.values):
                    raise RuntimeError(f"wrong solution on {path.name}")
                rows.append(
                    {
                        "set": name,
                        "instance": path.name,
                        "rep": rep,
                        "seed": seed,
                        "solved": result.solved,
                        "flips": result.flips,
                        "seconds": f"{result.seconds:.9f}",
                    }
                )
        print(f"{name}: done", flush=True)

    with output.open("w", newline="", encoding="ascii") as handle:
        for line in machine_description():
            handle.write(f"# {line}\n")
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {output} ({len(rows)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
