"""Python binding for the C WalkSAT (csrc/walksat.c) through ctypes.

The library is compiled on demand with the C compiler named by $CC (default
gcc), with -O3 -march=native. Compiling for the host CPU is the fair setting
for a speed comparison: the FPGA design is also specialized for its target.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from satkit.dimacs import CNF
from satkit.walksat import DEFAULT_NOISE, noise_threshold

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [ROOT / "csrc" / "walksat.c"]
LIB_DIR = ROOT / "build" / "c"
LIB_NAME = "walksat.dll" if sys.platform == "win32" else "libwalksat.so"
CFLAGS = ["-O3", "-march=native", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared"]
if sys.platform == "win32":
    # Otherwise the DLL needs libgcc_s_*.dll at load time, i.e. GCC on the PATH.
    CFLAGS.append("-static-libgcc")
else:
    CFLAGS.append("-fPIC")

ERRORS = {
    -1: "invalid argument",
    -2: "out of memory",
    -3: "a clause repeats a variable",
    -4: "cycle model needs exactly 3 literals per clause",
}


def build_library(force: bool = False) -> Path:
    """Compile the shared library if it is missing or older than its sources."""
    target = LIB_DIR / LIB_NAME
    sources = SOURCES + [ROOT / "csrc" / "walksat.h"]
    up_to_date = target.exists() and all(
        target.stat().st_mtime >= s.stat().st_mtime for s in sources
    )
    if up_to_date and not force:
        return target
    compiler = os.environ.get("CC", "gcc")
    if shutil.which(compiler) is None:
        raise RuntimeError(f"C compiler {compiler!r} not found on PATH (set $CC)")
    LIB_DIR.mkdir(parents=True, exist_ok=True)
    command = [compiler, *CFLAGS, "-o", str(target), *map(str, SOURCES)]
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(f"compilation failed:\n{' '.join(command)}\n{completed.stderr}")
    return target


_library: ctypes.CDLL | None = None


def _load() -> ctypes.CDLL:
    global _library
    if _library is None:
        library = ctypes.CDLL(str(build_library()))
        library.walksat_solve.restype = ctypes.c_int
        library.walksat_solve.argtypes = [
            ctypes.POINTER(ctypes.c_int32),   # lits
            ctypes.POINTER(ctypes.c_int32),   # clause_start
            ctypes.c_int32,                   # num_vars
            ctypes.c_int32,                   # num_clauses
            ctypes.c_uint32,                  # seed
            ctypes.c_uint64,                  # max_flips
            ctypes.c_uint64,                  # p_threshold
            ctypes.POINTER(ctypes.c_uint8),   # values_out
            ctypes.POINTER(ctypes.c_int32),   # trace_out (nullable)
            ctypes.POINTER(ctypes.c_uint64),  # flips_out
            ctypes.POINTER(ctypes.c_double),  # seconds_out
        ]
        library.hwmodel_solve.restype = ctypes.c_int
        library.hwmodel_solve.argtypes = library.walksat_solve.argtypes[:9] + [
            ctypes.POINTER(ctypes.c_uint64),  # flips_out
            ctypes.POINTER(ctypes.c_uint64),  # search_cycles_out
            ctypes.POINTER(ctypes.c_uint32),  # step_cycles_out (nullable)
        ]
        _library = library
    return _library


@dataclass(frozen=True)
class PackedCNF:
    """Formula flattened once, so repeated solves do not pay for conversion."""

    num_vars: int
    num_clauses: int
    lits: np.ndarray
    clause_start: np.ndarray

    @classmethod
    def from_cnf(cls, cnf: CNF) -> "PackedCNF":
        lengths = [len(clause) for clause in cnf.clauses]
        clause_start = np.zeros(cnf.num_clauses + 1, dtype=np.int32)
        np.cumsum(lengths, out=clause_start[1:])
        lits = np.fromiter(
            (lit for clause in cnf.clauses for lit in clause),
            dtype=np.int32,
            count=int(clause_start[-1]),
        )
        return cls(cnf.num_vars, cnf.num_clauses, lits, clause_start)


@dataclass(frozen=True)
class CWalkSATResult:
    solved: bool
    flips: int
    values: list[bool]
    seconds: float
    trace: list[int] | None


def _ptr(array: np.ndarray, ctype):
    return array.ctypes.data_as(ctypes.POINTER(ctype))


def solve(
    formula: CNF | PackedCNF,
    seed: int,
    max_flips: int,
    noise: float = DEFAULT_NOISE,
    record_trace: bool = False,
) -> CWalkSATResult:
    packed = formula if isinstance(formula, PackedCNF) else PackedCNF.from_cnf(formula)
    if max_flips < 0:
        raise ValueError("max_flips must be >= 0")
    if record_trace and max_flips > 50_000_000:
        raise ValueError("trace of more than 50M flips requested, that is a lot of memory")

    values = np.zeros(max(packed.num_vars, 1), dtype=np.uint8)
    trace = np.zeros(max_flips, dtype=np.int32) if record_trace else None
    flips = ctypes.c_uint64(0)
    seconds = ctypes.c_double(0.0)
    status = _load().walksat_solve(
        _ptr(packed.lits, ctypes.c_int32),
        _ptr(packed.clause_start, ctypes.c_int32),
        packed.num_vars,
        packed.num_clauses,
        seed & 0xFFFFFFFF,
        max_flips,
        noise_threshold(noise),
        _ptr(values, ctypes.c_uint8),
        _ptr(trace, ctypes.c_int32) if trace is not None else None,
        ctypes.byref(flips),
        ctypes.byref(seconds),
    )
    if status < 0:
        raise RuntimeError(f"walksat_solve failed: {ERRORS.get(status, status)}")
    return CWalkSATResult(
        solved=status == 1,
        flips=flips.value,
        values=[bool(x) for x in values[: packed.num_vars]],
        seconds=seconds.value,
        trace=trace[: flips.value].tolist() if trace is not None else None,
    )


@dataclass(frozen=True)
class CHwModelResult:
    solved: bool
    flips: int
    values: list[bool]
    search_cycles: int
    step_cycles: list[int] | None
    trace: list[int] | None


def model_solve(
    formula: CNF | PackedCNF,
    seed: int,
    max_flips: int,
    noise: float = DEFAULT_NOISE,
    record_steps: bool = False,
) -> CHwModelResult:
    """Cycle-exact model of the version-1 walker (docs/microarchitecture.md).

    Initialization and loading cycles are closed formulas, see satkit.hwmodel.
    """
    packed = formula if isinstance(formula, PackedCNF) else PackedCNF.from_cnf(formula)
    if max_flips < 0:
        raise ValueError("max_flips must be >= 0")
    if record_steps and max_flips > 50_000_000:
        raise ValueError("per-step record of more than 50M flips requested")

    values = np.zeros(max(packed.num_vars, 1), dtype=np.uint8)
    trace = np.zeros(max_flips, dtype=np.int32) if record_steps else None
    steps = np.zeros(max_flips, dtype=np.uint32) if record_steps else None
    flips = ctypes.c_uint64(0)
    cycles = ctypes.c_uint64(0)
    status = _load().hwmodel_solve(
        _ptr(packed.lits, ctypes.c_int32),
        _ptr(packed.clause_start, ctypes.c_int32),
        packed.num_vars,
        packed.num_clauses,
        seed & 0xFFFFFFFF,
        max_flips,
        noise_threshold(noise),
        _ptr(values, ctypes.c_uint8),
        _ptr(trace, ctypes.c_int32) if trace is not None else None,
        ctypes.byref(flips),
        ctypes.byref(cycles),
        _ptr(steps, ctypes.c_uint32) if steps is not None else None,
    )
    if status < 0:
        raise RuntimeError(f"hwmodel_solve failed: {ERRORS.get(status, status)}")
    n = flips.value
    return CHwModelResult(
        solved=status == 1,
        flips=n,
        values=[bool(x) for x in values[: packed.num_vars]],
        search_cycles=cycles.value,
        step_cycles=steps[:n].tolist() if steps is not None else None,
        trace=trace[:n].tolist() if trace is not None else None,
    )
