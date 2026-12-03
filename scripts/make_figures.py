"""Regenerate every figure and summary table from the CSV files in results/.

    python scripts/make_figures.py

Figures go to figures/, summaries are printed. A missing CSV only skips its
figure. Points are plotted exactly as measured (no smoothing); censored
medians (more than half of the runs hit the cutoff) are not drawn as a value.
"""

from __future__ import annotations

import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from satkit.stats import bootstrap_quantile_ci, wilson_interval  # noqa: E402

RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"

# Series colours: blue and orange only as a last resort (project rule).
TEAL, VIOLET, MAGENTA, YELLOW, GREEN = "#1baf7a", "#6250d6", "#e87ba4", "#eda100", "#008300"
GREY = "#8a8986"
SERIES = [TEAL, VIOLET, MAGENTA, YELLOW, GREEN]
THRESHOLD = 4.267  # random 3-SAT satisfiability threshold (Mezard, Parisi, Zecchina 2002)

plt.rcParams.update({"figure.dpi": 120, "savefig.dpi": 150, "font.size": 10, "axes.grid": True, "grid.alpha": 0.3})


def read_rows(path: Path) -> list[dict]:
    with path.open(encoding="ascii") as handle:
        return list(csv.DictReader(line for line in handle if not line.startswith("#")))


def as_bool(text: str) -> bool:
    return text == "True"


def threshold_line(ax, label: bool = True) -> None:
    ax.axvline(THRESHOLD, color=GREY, linestyle="--", linewidth=1)
    if label:
        ax.text(THRESHOLD + 0.02, 0.97, "α ≈ 4.267", color=GREY, transform=ax.get_xaxis_transform(), va="top")


def median_flips(rows: list[dict]) -> tuple[float, float, float]:
    """Median flips with bootstrap CI; runs that hit the cutoff count as +inf."""
    values = [int(r["ws_flips"]) if as_bool(r["ws_solved"]) else math.inf for r in rows]
    return bootstrap_quantile_ci(values)


def plot_errorbars(ax, xs, estimates, lows, highs, color, label, marker="o"):
    finite = [(x, e, lo, hi) for x, e, lo, hi in zip(xs, estimates, lows, highs) if math.isfinite(e)]
    if not finite:
        return
    x, e, lo, hi = zip(*finite)
    upper = [max(0.0, h - v) if math.isfinite(h) else 0.0 for v, h in zip(e, hi)]
    lower = [max(0.0, v - l) for v, l in zip(e, lo)]
    ax.errorbar(x, e, yerr=[lower, upper], color=color, marker=marker, markersize=4,
                linewidth=1.2, capsize=2, label=label)


def noise_figure() -> None:
    path = RESULTS / "noise_sweep.csv"
    if not path.exists():
        print(f"skip noise figure: {path.name} missing")
        return
    rows = [r for r in read_rows(path) if as_bool(r["sat"])]
    by_noise = defaultdict(list)
    for r in rows:
        by_noise[float(r["noise"])].append(r)

    noises = sorted(by_noise)
    stats = [median_flips(by_noise[p]) for p in noises]
    print("\nNoise sweep (n=200, alpha=4.20, satisfiable instances only)")
    print(f"{'p':>5} {'SAT inst':>8} {'solved':>7} {'median flips':>13} {'95% CI':>22}")
    for p, (est, lo, hi) in zip(noises, stats):
        solved = sum(as_bool(r["ws_solved"]) for r in by_noise[p])
        print(f"{p:5.2f} {len(by_noise[p]):8d} {solved:7d} {est:13.0f} [{lo:9.0f}, {hi:9.0f}]")

    fig, ax = plt.subplots(figsize=(6, 3.8))
    plot_errorbars(ax, noises, *zip(*stats), color=TEAL, label="median flips (95 % bootstrap CI)")
    for p, (est, _, _) in zip(noises, stats):
        if math.isfinite(est):
            ax.annotate(f"{est / 1e3:.0f}k", (p, est), textcoords="offset points", xytext=(0, 7),
                        ha="center", fontsize=8, color="#333333")
    ax.set_yscale("log")
    ax.set_xlabel("noise p")
    ax.set_ylabel("flips to solution")
    ax.set_title(f"WalkSAT noise sweep, n = 200, α = 4.20 ({len(by_noise[noises[0]])} SAT instances, 1 run each)",
                 fontsize=10)
    ax.legend(loc="upper center")
    fig.tight_layout()
    fig.savefig(FIGURES / "noise_sweep.png")
    plt.close(fig)


def phase_figures() -> None:
    path = RESULTS / "phase_transition.csv"
    if not path.exists():
        print(f"skip phase figures: {path.name} missing")
        return
    rows = read_rows(path)
    groups = defaultdict(list)
    for r in rows:
        groups[(int(r["n"]), float(r["alpha"]))].append(r)
    sizes = sorted({n for n, _ in groups})
    cutoff = int(rows[0]["max_flips"])

    # P(SAT) versus alpha
    fig, ax = plt.subplots(figsize=(6.5, 4))
    print("\nP(SAT) by CaDiCaL")
    for color, n in zip(SERIES, sizes):
        alphas = sorted(a for m, a in groups if m == n)
        p, lo, hi = [], [], []
        for a in alphas:
            k = sum(as_bool(r["sat"]) for r in groups[(n, a)])
            total = len(groups[(n, a)])
            low, high = wilson_interval(k, total)
            # Clamp: at 0/n or n/n the Wilson bound equals the estimate up to ~1e-16.
            p.append(k / total), lo.append(max(0.0, k / total - low)), hi.append(max(0.0, high - k / total))
        ax.errorbar(alphas, p, yerr=[lo, hi], color=color, marker="o", markersize=3.5,
                    linewidth=1.2, capsize=2, label=f"n = {n}")
        crossing = next((a for a, v in zip(alphas, p) if v < 0.5), None)
        print(f"  n={n}: first alpha with P(SAT) < 0.5: {crossing}")
    threshold_line(ax)
    ax.set_xlabel("clauses / variables  α = m / n")
    ax.set_ylabel("fraction satisfiable")
    ax.set_title(f"Random 3-SAT: P(SAT) from CaDiCaL ({len(groups[(sizes[0], 4.26)])} instances per point)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIGURES / "psat_vs_alpha.png")
    plt.close(fig)

    # WalkSAT difficulty on satisfiable instances. The bottom panel divides by
    # n: in a linear-time regime the three curves would sit on top of each
    # other, so their spread shows the cost growing faster than n.
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(6.5, 7), sharex=True)
    print(f"\nWalkSAT on satisfiable instances (cutoff {cutoff:.0e} flips)")
    total_runs, total_solved = 0, 0
    for color, n in zip(SERIES, sizes):
        alphas = sorted(a for m, a in groups if m == n)
        xs, est, lo, hi = [], [], [], []
        for a in alphas:
            sat_rows = [r for r in groups[(n, a)] if as_bool(r["sat"])]
            if len(sat_rows) < 10:  # too few satisfiable instances to say anything
                continue
            e, l, h = median_flips(sat_rows)
            xs.append(a), est.append(e), lo.append(l), hi.append(h)
            solved = sum(as_bool(r["ws_solved"]) for r in sat_rows)
            total_runs += len(sat_rows)
            total_solved += solved
            print(f"  n={n} alpha={a:.2f}: {len(sat_rows):3d} SAT, solved {solved:3d}, "
                  f"median flips {e:.0f}, per variable {e / n:.1f}")
        plot_errorbars(top, xs, est, lo, hi, color=color, label=f"n = {n}")
        plot_errorbars(bottom, xs, [v / n for v in est], [v / n for v in lo], [v / n for v in hi],
                       color=color, label=f"n = {n}")
    print(f"  solved {total_solved} of {total_runs} satisfiable instances within the cutoff")
    threshold_line(top)
    threshold_line(bottom, label=False)
    top.set_yscale("log")
    bottom.set_yscale("log")
    top.set_ylabel("median flips to solution")
    bottom.set_ylabel("median flips per variable")
    top.set_title(f"WalkSAT (C, p = 0.567), satisfiable instances only\n"
                  f"{total_solved}/{total_runs} solved within {cutoff:.0e} flips, 95 % bootstrap CI",
                  fontsize=10)
    top.legend(loc="upper left")
    bottom.legend(loc="upper left")
    bottom.set_xlabel("clauses / variables  α = m / n")
    fig.tight_layout()
    fig.savefig(FIGURES / "walksat_difficulty.png")
    plt.close(fig)


def throughput_tables() -> None:
    for path in sorted(RESULTS.glob("throughput_*.csv")):
        rows = read_rows(path)
        print(f"\n{path.name}")
        for name in sorted({r["set"] for r in rows}):
            runs = [r for r in rows if r["set"] == name]
            # Flips per second only on runs long enough for the timer to matter.
            rates = [int(r["flips"]) / float(r["seconds"]) for r in runs
                     if int(r["flips"]) >= 10_000 and float(r["seconds"]) > 0]
            times = [float(r["seconds"]) if as_bool(r["solved"]) else math.inf for r in runs]
            solved = sum(as_bool(r["solved"]) for r in runs)
            rate, rlo, rhi = bootstrap_quantile_ci(rates)
            q25, _, _ = bootstrap_quantile_ci(rates, q=0.25)
            q75, _, _ = bootstrap_quantile_ci(rates, q=0.75)
            t50, tlo, thi = bootstrap_quantile_ci(times)
            t90, _, _ = bootstrap_quantile_ci(times, q=0.9)
            print(f"  {name}: {len(runs)} runs, solved {solved}")
            print(f"    flips/s (runs >= 1e4 flips, n={len(rates)}): median {rate / 1e6:.2f} M "
                  f"[95% CI {rlo / 1e6:.2f}-{rhi / 1e6:.2f}], IQR {q25 / 1e6:.2f}-{q75 / 1e6:.2f} M")
            print(f"    time to solution: median {t50 * 1e3:.3f} ms [95% CI {tlo * 1e3:.3f}-{thi * 1e3:.3f}], "
                  f"90th percentile {t90 * 1e3:.3f} ms")


def main() -> int:
    FIGURES.mkdir(exist_ok=True)
    noise_figure()
    phase_figures()
    throughput_tables()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
