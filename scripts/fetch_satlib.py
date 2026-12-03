"""Download SATLIB uniform random 3-SAT benchmark sets into data/satlib/.

SATLIB (Hoos and Stuetzle) does not state a licence for redistribution, so the
instances are not committed to this repository; this script fetches them from
the original site instead. Each archive is extracted with tarfile's "data"
filter (no absolute paths, no links outside the target folder).

Usage:
    python scripts/fetch_satlib.py               # uf20-91, uf50-218, uf100-430, uf250-1065
    python scripts/fetch_satlib.py uf20-91
"""

from __future__ import annotations

import io
import sys
import tarfile
import urllib.request
from pathlib import Path

BASE_URL = "https://www.cs.ubc.ca/~hoos/SATLIB/Benchmarks/SAT/RND3SAT"
SETS = {
    # name: (variables, clauses, number of instances)
    "uf20-91": (20, 91, 1000),
    "uf50-218": (50, 218, 1000),
    "uf100-430": (100, 430, 1000),
    "uf250-1065": (250, 1065, 100),
}
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "satlib"


def fetch(name: str) -> Path:
    if name not in SETS:
        raise SystemExit(f"unknown set {name!r}, choose among {', '.join(SETS)}")
    target = DATA_DIR / name
    expected = SETS[name][2]
    if target.exists() and len(list(target.rglob("*.cnf"))) == expected:
        print(f"{name}: already present ({expected} files)")
        return target

    url = f"{BASE_URL}/{name}.tar.gz"
    print(f"{name}: downloading {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "satlib-fetch"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read()

    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        archive.extractall(target, filter="data")

    found = len(list(target.rglob("*.cnf")))
    if found != expected:
        raise SystemExit(f"{name}: expected {expected} .cnf files, found {found}")
    print(f"{name}: {found} instances in {target}")
    return target


def main(argv: list[str]) -> int:
    for name in argv or list(SETS):
        fetch(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
