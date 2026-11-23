"""Generate one random k-SAT instance in DIMACS format.

Example:
    python scripts/generate_instance.py --vars 100 --alpha 4.26 --seed 1 -o uf100_s1.cnf
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from satkit.generator import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
