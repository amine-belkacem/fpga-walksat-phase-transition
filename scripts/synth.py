"""Synthesize, place and route one design with Quartus, then read back
resources and Fmax.

    python scripts/synth.py --top walker
    python scripts/synth.py --top solver_top --k 8

Target: Cyclone V 5CSEMA5F31C6 (the DE1-SoC device), Quartus Prime Lite.
Every port except clk is a virtual pin: the walker has over 400 port bits, far
more than the package has pins, and in a real system they would be internal
anyway. Timing constraint: 100 MHz on clk (the target of requirement R7); the
reported Fmax is what timing analysis finds, whatever the constraint.

The project lives in build/quartus/<name>/ (not committed). One summary row is
appended to results/synthesis.csv.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RTL = ROOT / "hw" / "rtl"
DEVICE = "5CSEMA5F31C6"
FAMILY = "Cyclone V"
CLOCK_PERIOD_NS = 10.0
QUARTUS_BIN = Path(os.environ.get("QUARTUS_BIN", r"C:\altera_lite\25.1std\quartus\bin64"))

SOURCES = ["walksat_pkg.vhd", "bram_sdp.vhd", "xorshift32.vhd", "walker.vhd", "solver_top.vhd"]

# Every port except clk becomes a virtual pin. They are listed one by one:
# a wildcard "-to *" also catches clk, and a later "OFF -to clk" does not undo
# it (the clock then arrives through a virtual pin and timing analysis treats
# it as a ripple clock, which is how I found out).
COMMON_PORTS = ["rst", "load_we", "load_sel", "load_addr", "load_data", "num_vars", "num_clauses",
                "seed", "p_threshold", "max_flips", "start", "busy", "done", "solved", "flips",
                "cycles", "assignment"]
PORTS = {
    "walker": COMMON_PORTS + ["abort", "flip_valid", "flip_var", "init_end", "step_end"],
    "solver_top": COMMON_PORTS + ["winner"],
}


def tool(name: str) -> str:
    exe = QUARTUS_BIN / (name + (".exe" if sys.platform == "win32" else ""))
    if not exe.exists():
        found = shutil.which(name)
        if not found:
            raise SystemExit(f"{name} not found (set QUARTUS_BIN)")
        return found
    return str(exe)


def write_project(project_dir: Path, name: str, top: str, k: int | None) -> None:
    project_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        "load_package project",
        f"project_new {name} -overwrite",
        f'set_global_assignment -name FAMILY "{FAMILY}"',
        f"set_global_assignment -name DEVICE {DEVICE}",
        f"set_global_assignment -name TOP_LEVEL_ENTITY {top}",
        "set_global_assignment -name VHDL_INPUT_VERSION VHDL_2008",
        "set_global_assignment -name SDC_FILE timing.sdc",
        "set_global_assignment -name NUM_PARALLEL_PROCESSORS ALL",
        # Seed fixed so that a rerun gives the same placement and the same Fmax.
        "set_global_assignment -name SEED 1",
    ]
    for source in SOURCES:
        if top == "walker" and source == "solver_top.vhd":
            continue
        lines.append(f'set_global_assignment -name VHDL_FILE "{(RTL / source).as_posix()}"')
    if k is not None:
        lines.append(f"set_parameter -name K {k}")
    for port in PORTS[top]:
        lines.append(f"set_instance_assignment -name VIRTUAL_PIN ON -to {port}")
        lines.append(f"set_instance_assignment -name VIRTUAL_PIN ON -to {port}[*]")
    lines.append("project_close")
    (project_dir / "setup.tcl").write_text("\n".join(lines) + "\n", encoding="ascii")
    (project_dir / "timing.sdc").write_text(
        f"create_clock -name clk -period {CLOCK_PERIOD_NS:.3f} [get_ports clk]\n"
        "derive_clock_uncertainty\n",
        encoding="ascii",
    )


def run(command: list[str], cwd: Path, log: Path) -> None:
    with log.open("a", encoding="utf-8", errors="replace") as handle:
        handle.write(f"\n$ {' '.join(command)}\n")
        handle.flush()
        completed = subprocess.run(command, cwd=cwd, stdout=handle, stderr=subprocess.STDOUT)
    if completed.returncode != 0:
        raise SystemExit(f"{command[0]} failed, see {log}")


def first_int(pattern: str, text: str) -> int | None:
    match = re.search(pattern, text)
    return int(match.group(1).replace(",", "")) if match else None


def parse_reports(project_dir: Path, name: str) -> dict:
    # Reports land in the project folder unless an output directory is set.
    out = project_dir / "output_files" if (project_dir / "output_files").exists() else project_dir
    fit = (out / f"{name}.fit.summary").read_text(encoding="utf-8", errors="replace")
    sta = (out / f"{name}.sta.rpt").read_text(encoding="utf-8", errors="replace")
    if "ripple clock" in (project_dir / "flow.log").read_text(encoding="utf-8", errors="replace"):
        raise SystemExit("clk was treated as a ripple clock: virtual pin assignment is wrong")
    result = {
        "alm": first_int(r"Logic utilization \(in ALMs\)\s*:\s*([\d,]+)", fit),
        "alm_total": first_int(r"Logic utilization \(in ALMs\)\s*:\s*[\d,]+\s*/\s*([\d,]+)", fit),
        "registers": first_int(r"Total registers\s*:\s*([\d,]+)", fit),
        "block_memory_bits": first_int(r"Total block memory bits\s*:\s*([\d,]+)", fit),
        "m10k": first_int(r"Total RAM Blocks\s*:\s*([\d,]+)", fit),
        "m10k_total": first_int(r"Total RAM Blocks\s*:\s*[\d,]+\s*/\s*([\d,]+)", fit),
        "dsp": first_int(r"Total DSP Blocks\s*:\s*([\d,]+)", fit),
    }
    # Fmax of clk in the slow, hot corner: the number that counts for sign-off.
    # The title also appears in the report's table of contents; the panel
    # itself is the line that starts with "; ".
    section = re.search(r"^; Slow 1100mV 85C Model Fmax Summary.*?(?=^\+-+\+\s*$\n[^;+])", sta, re.S | re.M)
    fmax = restricted = None
    if section:
        row = re.search(r";\s*([\d.]+)\s*MHz\s*;\s*([\d.]+)\s*MHz\s*;\s*clk\s*;", section.group(0))
        if row:
            fmax, restricted = float(row.group(1)), float(row.group(2))
    if fmax is None:
        raise SystemExit("Fmax of clk not found in the slow 85C model, check the timing report")
    # Worst setup slack at the 10 ns constraint, same corner.
    slack = re.search(r"^; Slow 1100mV 85C Model Setup Summary.*?;\s*clk\s*;\s*(-?[\d.]+)\s*;", sta, re.S | re.M)
    result["setup_slack_ns"] = float(slack.group(1)) if slack else None
    result["fmax_mhz"] = fmax
    result["restricted_fmax_mhz"] = restricted
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--top", choices=["walker", "solver_top"], required=True)
    parser.add_argument("--k", type=int, help="number of walkers (solver_top only)")
    parser.add_argument("--parse-only", action="store_true",
                        help="read the reports of an existing build instead of compiling again")
    args = parser.parse_args()
    if (args.top == "solver_top") != (args.k is not None):
        parser.error("--k is required with solver_top and only with it")

    name = args.top if args.k is None else f"{args.top}_k{args.k}"
    project_dir = ROOT / "build" / "quartus" / name
    elapsed = None
    if not args.parse_only:
        if project_dir.exists():
            shutil.rmtree(project_dir)
        write_project(project_dir, name, args.top, args.k)
        log = project_dir / "flow.log"
        start = time.perf_counter()
        run([tool("quartus_sh"), "-t", "setup.tcl"], project_dir, log)
        run([tool("quartus_map"), name], project_dir, log)
        run([tool("quartus_fit"), name], project_dir, log)
        run([tool("quartus_sta"), name], project_dir, log)
        elapsed = round(time.perf_counter() - start)

    result = {"design": name, "k": args.k or 1, "device": DEVICE, **parse_reports(project_dir, name),
              "compile_s": elapsed, "date": time.strftime("%Y-%m-%d")}
    print(result)

    # One row per design: a new run replaces the old row of the same design.
    output = ROOT / "results" / "synthesis.csv"
    rows = []
    if output.exists():
        with output.open(encoding="ascii") as handle:
            rows = [r for r in csv.DictReader(handle) if r["design"] != name]
    rows.append({key: "" if value is None else value for key, value in result.items()})
    rows.sort(key=lambda r: (r["design"].split("_k")[0], int(r["k"])))
    with output.open("w", newline="", encoding="ascii") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(result))
        writer.writeheader()
        writer.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
